package com.oalgocraft.mind.companion.entity;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.core.OalgoMindConfig;
import java.lang.reflect.Method;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.WeakHashMap;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.BiConsumer;
import java.util.function.Consumer;
import net.minecraft.core.UUIDUtil;
import net.minecraft.core.registries.Registries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.IntArrayTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.StringTag;
import net.minecraft.nbt.Tag;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.permissions.Permissions;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.Vec3;
import net.neoforged.fml.loading.FMLEnvironment;
import org.jetbrains.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Per-{@link MinecraftServer} registry tracking active {@link OalgoCompanionEntity} instances by
 * UUID and name, enforcing ownership/OP permissions and per-owner spawn limits.
 * <p>
 * Exposes static lifecycle hooks ({@link #setOnEntityInit}, {@link #setOnEntityTick},
 * {@link #setEventPublisher}) so {@code ai} and {@code bridge} subsystems attach cleanly without
 * introducing circular package dependencies.
 */
public final class CompanionManager {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind");
    private static final int MIN_PER_OWNER = 1;
    private static final int MAX_PER_OWNER_HARD_CAP = 32;
    private static final String FBX_BRIDGE_CLASS = "com.oalgocraft.mind.companion.client.FbxCompanionBridge";
    private static final String COMPANION_ENTITY_ID = "oalgomind:ai_companion";

    private static final Comparator<OalgoCompanionEntity> BY_NAME_THEN_UUID =
            Comparator.comparing(OalgoCompanionEntity::getCompanionName, String.CASE_INSENSITIVE_ORDER)
                    .thenComparing(OalgoCompanionEntity::getStringUUID);
    private static final Comparator<OalgoCompanionEntity> BY_NAME =
            Comparator.comparing(OalgoCompanionEntity::getCompanionName, String.CASE_INSENSITIVE_ORDER);

    private static final Object MANAGERS_LOCK = new Object();
    private static final Map<MinecraftServer, CompanionManager> MANAGERS = new WeakHashMap<>();
    private static volatile @Nullable MinecraftServer lastServer;
    private static volatile @Nullable CompanionManager lastManager;
    private static volatile int managerCount = 0;

    private static volatile @Nullable Path cachedGameDir;
    private static volatile boolean carryOnReflectionProbed = false;
    private static volatile @Nullable Method carryOnGetDataMethod;
    private static volatile @Nullable Method carryOnIsCarryingMethod;
    private static volatile @Nullable Method carryOnGetNbtMethod;
    private static volatile @Nullable Method carryOnGetContentNbtMethod;

    private static volatile int maxPerOwner = 4;
    private static volatile boolean opOnly = OalgoMindConfig.DEFAULT_COMPANION_OP_ONLY;
    private static volatile Consumer<OalgoCompanionEntity> onEntityInit;
    private static volatile Consumer<OalgoCompanionEntity> onEntityTick;
    private static volatile BiConsumer<String, JsonObject> eventPublisher;

    private static final long RECLAIM_MISS_COOLDOWN_MS = 5_000L;

    private record ForcedChunkTicket(ResourceKey<Level> dimension, int chunkX, int chunkZ) {
    }

    /**
     * Pure-Java outcome classification for companion recovery lookup.
     */
    public enum RecoveryAction {
        ALREADY_ACTIVE,
        RECLAIMED_FROM_CHUNK,
        DEFERRED_ENTITIES_UNLOADED,
        BLOCKED_CARRIED_BY_PLAYER,
        RESPAWNED_FROM_SAVED_DATA,
        NOT_FOUND
    }

    /**
     * Pure-Java outcome for anti-duplication guard when two distinct companion entities share
     * the same {@code (ownerUuid, companionName)}.
     */
    public enum DuplicateResolution {
        KEEP_EXISTING_DISCARD_INCOMING,
        KEEP_INCOMING_DISCARD_EXISTING
    }

    private final @Nullable MinecraftServer server;
    private final ConcurrentHashMap<UUID, OalgoCompanionEntity> active = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<UUID, Long> reclaimMissCooldownMs = new ConcurrentHashMap<>();
    private final Object forcedChunkLock = new Object();
    private final Map<UUID, ForcedChunkTicket> forcedChunksByCompanion = new ConcurrentHashMap<>();
    private final Map<ForcedChunkTicket, Integer> forcedChunkRefCounts = new ConcurrentHashMap<>();
    private volatile boolean reclaiming = false;

    public CompanionManager() {
        this(null);
    }

    private CompanionManager(@Nullable MinecraftServer server) {
        this.server = server;
    }

    // ---- Static server registry & hooks ----

    public static CompanionManager get(MinecraftServer server) {
        if (server == null) {
            return null;
        }
        if (server == lastServer) {
            CompanionManager cached = lastManager;
            if (cached != null) {
                return cached;
            }
        }
        synchronized (MANAGERS_LOCK) {
            CompanionManager mgr = MANAGERS.computeIfAbsent(server, CompanionManager::new);
            lastServer = server;
            lastManager = mgr;
            managerCount = MANAGERS.size();
            return mgr;
        }
    }

    private static @Nullable CompanionManager findManagerInternal(@Nullable MinecraftServer server) {
        if (server == null) {
            return null;
        }
        if (server == lastServer) {
            return lastManager;
        }
        synchronized (MANAGERS_LOCK) {
            return MANAGERS.get(server);
        }
    }

    /**
     * Pure-Java recovery fallback decision predicate (legacy 3-arg overload).
     */
    public static RecoveryAction decideRecoveryAction(
            boolean foundInActive,
            boolean hasSavedRecord,
            boolean foundInLoadedChunk
    ) {
        return decideRecoveryAction(foundInActive, hasSavedRecord, foundInLoadedChunk, true, false, true);
    }

    /**
     * Pure-Java recovery fallback decision predicate enforcing non-destructive poll reclaim,
     * entity-section load verification, and CarryOn player-carry refusal before any respawn.
     */
    public static RecoveryAction decideRecoveryAction(
            boolean foundInActive,
            boolean hasSavedRecord,
            boolean foundInLoadedChunk,
            boolean entitiesLoadedInChunk,
            boolean carriedByPlayer,
            boolean allowRespawn
    ) {
        if (foundInActive) {
            return RecoveryAction.ALREADY_ACTIVE;
        }
        if (!hasSavedRecord) {
            return RecoveryAction.NOT_FOUND;
        }
        if (foundInLoadedChunk) {
            return RecoveryAction.RECLAIMED_FROM_CHUNK;
        }
        if (!allowRespawn) {
            return RecoveryAction.NOT_FOUND;
        }
        if (!entitiesLoadedInChunk) {
            return RecoveryAction.DEFERRED_ENTITIES_UNLOADED;
        }
        if (carriedByPlayer) {
            return RecoveryAction.BLOCKED_CARRIED_BY_PLAYER;
        }
        return RecoveryAction.RESPAWNED_FROM_SAVED_DATA;
    }

    /**
     * Pure-Java anti-duplication tie-breaker: preserves whichever companion has more non-empty
     * inventory slots (preserving the already-active entity on ties).
     */
    public static DuplicateResolution resolveDuplicate(int existingInventorySlots, int incomingInventorySlots) {
        return incomingInventorySlots > existingInventorySlots
                ? DuplicateResolution.KEEP_INCOMING_DISCARD_EXISTING
                : DuplicateResolution.KEEP_EXISTING_DISCARD_INCOMING;
    }

    /**
     * Pure-Java identity check matching two companions with the same {@code (ownerUuid, companionName)}.
     */
    public static boolean isSameCompanionIdentity(
            @Nullable String ownerUuidA,
            @Nullable String nameA,
            @Nullable String ownerUuidB,
            @Nullable String nameB
    ) {
        if (!equalsTrimmedIgnoreCaseNonEmpty(nameA, nameB)) {
            return false;
        }
        return equalsTrimmedIgnoreCaseAllowEmpty(ownerUuidA, ownerUuidB);
    }

    private static boolean equalsTrimmedIgnoreCaseNonEmpty(@Nullable String a, @Nullable String b) {
        if (a == null || b == null) {
            return false;
        }
        int aStart = 0, aEnd = a.length();
        while (aStart < aEnd && a.charAt(aStart) <= ' ') aStart++;
        while (aEnd > aStart && a.charAt(aEnd - 1) <= ' ') aEnd--;
        int aLen = aEnd - aStart;
        if (aLen == 0) {
            return false;
        }
        int bStart = 0, bEnd = b.length();
        while (bStart < bEnd && b.charAt(bStart) <= ' ') bStart++;
        while (bEnd > bStart && b.charAt(bEnd - 1) <= ' ') bEnd--;
        if (aLen != (bEnd - bStart)) {
            return false;
        }
        return a.regionMatches(true, aStart, b, bStart, aLen);
    }

    private static boolean equalsTrimmedIgnoreCaseAllowEmpty(@Nullable String a, @Nullable String b) {
        int aStart = 0, aEnd = a == null ? 0 : a.length();
        while (aStart < aEnd && a.charAt(aStart) <= ' ') aStart++;
        while (aEnd > aStart && a.charAt(aEnd - 1) <= ' ') aEnd--;
        int bStart = 0, bEnd = b == null ? 0 : b.length();
        while (bStart < bEnd && b.charAt(bStart) <= ' ') bStart++;
        while (bEnd > bStart && b.charAt(bEnd - 1) <= ' ') bEnd--;
        int aLen = aEnd - aStart;
        if (aLen != (bEnd - bStart)) {
            return false;
        }
        return aLen == 0 || a.regionMatches(true, aStart, b, bStart, aLen);
    }

    /**
     * Pure-Java NBT scanner detecting whether a CarryOn or player-persistent tag references
     * {@code oalgomind:ai_companion} or the specific {@code companionUuid}.
     */
    public static boolean nbtContainsCompanion(@Nullable Tag tag, @Nullable UUID companionUuid) {
        if (tag == null) {
            return false;
        }
        String uuidStr = companionUuid != null ? companionUuid.toString() : null;
        int[] uuidInts = companionUuid != null ? UUIDUtil.uuidToIntArray(companionUuid) : null;
        return nbtContainsCompanionRecursive(tag, uuidStr, uuidInts, 0);
    }

    private static boolean nbtContainsCompanionRecursive(
            @Nullable Tag tag,
            @Nullable String uuidStr,
            int @Nullable [] uuidInts,
            int depth
    ) {
        if (tag == null || depth > 16) {
            return false;
        }
        if (tag instanceof StringTag st) {
            return stringContainsCompanion(st.value(), uuidStr);
        }
        if (tag instanceof IntArrayTag iat && uuidInts != null) {
            int[] arr = iat.getAsIntArray();
            if (arr.length == 4
                    && arr[0] == uuidInts[0]
                    && arr[1] == uuidInts[1]
                    && arr[2] == uuidInts[2]
                    && arr[3] == uuidInts[3]) {
                return true;
            }
            return false;
        }
        if (tag instanceof CompoundTag ct) {
            for (String key : ct.keySet()) {
                if (nbtContainsCompanionRecursive(ct.get(key), uuidStr, uuidInts, depth + 1)) {
                    return true;
                }
            }
            return false;
        }
        if (tag instanceof ListTag lt) {
            for (int i = 0; i < lt.size(); i++) {
                if (nbtContainsCompanionRecursive(lt.get(i), uuidStr, uuidInts, depth + 1)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean stringContainsCompanion(@Nullable String raw, @Nullable String uuidStr) {
        if (raw == null) {
            return false;
        }
        int len = raw.length();
        if (len < COMPANION_ENTITY_ID.length()) {
            return false;
        }
        if (containsIgnoreCaseAscii(raw, COMPANION_ENTITY_ID)) {
            return true;
        }
        return uuidStr != null && len >= uuidStr.length() && containsIgnoreCaseAscii(raw, uuidStr);
    }

    private static boolean containsIgnoreCaseAscii(String haystack, String needle) {
        int nLen = needle.length();
        int max = haystack.length() - nLen;
        if (max < 0) {
            return false;
        }
        char firstLo = Character.toLowerCase(needle.charAt(0));
        char firstHi = Character.toUpperCase(needle.charAt(0));
        for (int i = 0; i <= max; i++) {
            char c = haystack.charAt(i);
            if ((c == firstLo || c == firstHi) && haystack.regionMatches(true, i, needle, 0, nLen)) {
                return true;
            }
        }
        return false;
    }

    public static void updateForcedChunk(
            @Nullable MinecraftServer server,
            @Nullable UUID companionId,
            @Nullable ServerLevel level,
            int chunkX,
            int chunkZ
    ) {
        if (server == null || companionId == null || level == null) {
            return;
        }
        CompanionManager mgr = get(server);
        if (mgr != null) {
            mgr.setForcedChunkInternal(companionId, level, chunkX, chunkZ);
        }
    }

    public static void releaseForcedChunk(@Nullable MinecraftServer server, @Nullable UUID companionId) {
        if (server == null || companionId == null) {
            return;
        }
        CompanionManager mgr = findManagerInternal(server);
        if (mgr != null) {
            mgr.releaseForcedChunkInternal(companionId);
        }
    }

    public static void onPlayerLoggedOut(@Nullable MinecraftServer server, @Nullable UUID playerUuid) {
        if (server == null || playerUuid == null) {
            return;
        }
        CompanionManager mgr = findManagerInternal(server);
        if (mgr == null || mgr.active.isEmpty()) {
            return;
        }
        for (OalgoCompanionEntity c : mgr.active.values()) {
            if (c != null && c.isOwner(playerUuid)) {
                c.invalidateCachedOwner();
                mgr.releaseForcedChunkInternal(c.getUUID());
            }
        }
    }

    /**
     * Handles {@code PlayerChangedDimensionEvent}: proactively wakes saved companions for the
     * player and teleports {@code FOLLOW}/{@code GUARD} companions across dimensions.
     */
    public static void handlePlayerChangedDimension(@Nullable ServerPlayer player) {
        if (player == null || !(player.level() instanceof ServerLevel targetLevel)) {
            return;
        }
        CompanionManager mgr = get(targetLevel.getServer());
        if (mgr == null) {
            return;
        }
        for (OalgoCompanionEntity c : mgr.list(player, false)) {
            if (c == null || c.isRemoved() || !c.isAlive()) {
                continue;
            }
            if (c.level().dimension().equals(targetLevel.dimension())) {
                continue;
            }
            com.oalgocraft.mind.companion.ai.CompanionActionExecutor.BehaviorState bState =
                    com.oalgocraft.mind.companion.ai.CompanionActionExecutor.getBehavior(c.getUUID());
            boolean shouldFollowAcross = bState != null
                    && (bState.mode == com.oalgocraft.mind.companion.ai.CompanionActionExecutor.BehaviorMode.FOLLOW
                    || bState.mode == com.oalgocraft.mind.companion.ai.CompanionActionExecutor.BehaviorMode.GUARD)
                    && !com.oalgocraft.mind.companion.ai.CompanionTaskQueue.get(c).hasActiveTask();
            if (shouldFollowAcross) {
                com.oalgocraft.mind.companion.ai.CompanionPathNavigator.teleportNear(
                        c, targetLevel, player.blockPosition());
                c.setStatusText(bState.mode == com.oalgocraft.mind.companion.ai.CompanionActionExecutor.BehaviorMode.GUARD
                        ? "Guarding owner" : "Following owner");
            }
        }
    }

    public static Optional<CompanionManager> findManager(MinecraftServer server) {
        return Optional.ofNullable(findManagerInternal(server));
    }

    public static void cleanupServer(MinecraftServer server) {
        if (server == null) {
            return;
        }
        CompanionManager removed;
        synchronized (MANAGERS_LOCK) {
            removed = MANAGERS.remove(server);
            if (server == lastServer) {
                lastServer = null;
                lastManager = null;
            }
            managerCount = MANAGERS.size();
        }
        if (removed != null) {
            removed.cleanup();
        }
    }

    public static void cleanupAll() {
        List<CompanionManager> all;
        synchronized (MANAGERS_LOCK) {
            all = new ArrayList<>(MANAGERS.values());
            MANAGERS.clear();
            lastServer = null;
            lastManager = null;
            managerCount = 0;
        }
        for (CompanionManager mgr : all) {
            mgr.cleanup();
        }
    }

    public static int getMaxPerOwner() {
        return maxPerOwner;
    }

    public static void setMaxPerOwner(int max) {
        maxPerOwner = Math.max(MIN_PER_OWNER, Math.min(MAX_PER_OWNER_HARD_CAP, max));
    }

    public static boolean isOpOnly() {
        return opOnly;
    }

    public static void setOpOnly(boolean enabled) {
        opOnly = enabled;
    }

    /**
     * Pure-Java policy check controlling whether AI companions listen to or accept commands from a player.
     * Singleplayer always allows access so offline QA works seamlessly.
     */
    public static boolean canListenTo(boolean isSingleplayer, boolean isOp, boolean opOnlyMode) {
        return isSingleplayer || !opOnlyMode || isOp;
    }

    /**
     * Returns whether {@code player} is authorized to interact with, talk to, or control OalgoMind AI.
     * Console/automation callers ({@code player == null}) are always authorized.
     */
    public static boolean isAuthorizedForAi(ServerPlayer player) {
        if (player == null) {
            return true;
        }
        MinecraftServer server = player.level() != null ? player.level().getServer() : null;
        boolean isSingleplayer = server != null && server.isSingleplayer();
        return canListenTo(isSingleplayer, isOp(player), opOnly);
    }

    public static void setOnEntityInit(Consumer<OalgoCompanionEntity> hook) {
        onEntityInit = hook;
    }

    public static void setOnEntityTick(Consumer<OalgoCompanionEntity> hook) {
        onEntityTick = hook;
    }

    public static void setEventPublisher(BiConsumer<String, JsonObject> publisher) {
        eventPublisher = publisher;
    }

    public static void publishEvent(String topic, JsonObject payload) {
        BiConsumer<String, JsonObject> pub = eventPublisher;
        if (pub == null || topic == null || topic.isBlank()) {
            return;
        }
        try {
            pub.accept(topic, payload != null ? payload : new JsonObject());
        } catch (Exception | LinkageError t) {
            LOG.warn("[oalgomind] Companion event publisher failed for {}: {}", topic, t.toString());
        }
    }

    static void invokeEntityInitHooks(OalgoCompanionEntity entity) {
        Consumer<OalgoCompanionEntity> hook = onEntityInit;
        if (hook == null || entity == null) {
            return;
        }
        try {
            hook.accept(entity);
        } catch (Exception | LinkageError t) {
            LOG.warn("[oalgomind] Companion onEntityInit hook failed for {}: {}",
                    entity.getCompanionName(), t.toString());
        }
    }

    static void invokeEntityTickHooks(OalgoCompanionEntity entity) {
        Consumer<OalgoCompanionEntity> hook = onEntityTick;
        if (hook == null || entity == null) {
            return;
        }
        try {
            hook.accept(entity);
        } catch (Exception | LinkageError t) {
            LOG.warn("[oalgomind] Companion onEntityTick hook failed for {}: {}",
                    entity.getCompanionName(), t.toString());
        }
    }

    /**
     * Anti-duplication guard invoked on {@code EntityJoinLevelEvent} and entity registration.
     * If a live, non-removed {@link OalgoCompanionEntity} with the same
     * {@code (ownerUuid, companionName)} and a different UUID is already active, preserves
     * whichever has more non-empty inventory slots and cleanly discards the duplicate (1 INFO log).
     *
     * @return {@code true} if {@code incoming} should remain active/join; {@code false} if
     *         {@code incoming} was discarded as a duplicate.
     */
    public static boolean checkAndDeduplicateOnJoin(
            @Nullable ServerLevel level,
            @Nullable OalgoCompanionEntity incoming
    ) {
        if (level == null || incoming == null || incoming.isRemoved()) {
            return true;
        }
        CompanionManager mgr = get(level.getServer());
        if (mgr == null) {
            return true;
        }
        return mgr.deduplicateIncoming(level, incoming);
    }

    private boolean deduplicateIncoming(ServerLevel level, OalgoCompanionEntity incoming) {
        if (active.isEmpty()) {
            return true;
        }
        OalgoCompanionEntity existing = null;
        for (OalgoCompanionEntity candidate : active.values()) {
            if (candidate == null || candidate == incoming || candidate.isRemoved() || !candidate.isAlive()) {
                continue;
            }
            if (candidate.getUUID().equals(incoming.getUUID())) {
                continue;
            }
            if (isSameCompanionIdentity(
                    candidate.getOwnerUuidStr(), candidate.getCompanionName(),
                    incoming.getOwnerUuidStr(), incoming.getCompanionName())) {
                existing = candidate;
                break;
            }
        }
        if (existing == null) {
            return true;
        }

        int existingSlots = existing.getInventory().totalNonEmptySlotCount();
        int incomingSlots = incoming.getInventory().totalNonEmptySlotCount();
        DuplicateResolution resolution = resolveDuplicate(existingSlots, incomingSlots);
        CompanionSavedData saved = CompanionSavedData.get(level.getServer());

        if (resolution == DuplicateResolution.KEEP_EXISTING_DISCARD_INCOMING) {
            LOG.info("[oalgomind] Anti-duplication guard: discarding incoming duplicate companion '{}' (uuid={}, items={}) in favor of active '{}' (uuid={}, items={})",
                    incoming.getCompanionName(), incoming.getStringUUID(), incomingSlots,
                    existing.getCompanionName(), existing.getStringUUID(), existingSlots);
            if (saved != null) {
                saved.remove(incoming.getUUID());
            }
            incoming.discard();
            return false;
        }

        LOG.info("[oalgomind] Anti-duplication guard: replacing active duplicate companion '{}' (uuid={}, items={}) with incoming '{}' (uuid={}, items={})",
                existing.getCompanionName(), existing.getStringUUID(), existingSlots,
                incoming.getCompanionName(), incoming.getStringUUID(), incomingSlots);
        active.remove(existing.getUUID(), existing);
        if (saved != null) {
            saved.remove(existing.getUUID());
        }
        existing.discard();
        return true;
    }

    static boolean registerLoaded(ServerLevel level, OalgoCompanionEntity entity) {
        if (level == null || entity == null) {
            return false;
        }
        CompanionManager mgr = get(level.getServer());
        if (mgr == null) {
            return false;
        }
        if (!mgr.deduplicateIncoming(level, entity)) {
            return false;
        }
        mgr.active.put(entity.getUUID(), entity);
        return true;
    }

    static void unregister(OalgoCompanionEntity entity) {
        if (entity == null || !(entity.level() instanceof ServerLevel sl)) {
            return;
        }
        CompanionManager mgr = findManagerInternal(sl.getServer());
        if (mgr != null) {
            mgr.active.remove(entity.getUUID(), entity);
        }
    }

    public static Optional<OalgoCompanionEntity> findEntityAcrossServers(UUID uuid) {
        if (uuid == null) {
            return Optional.empty();
        }
        CompanionManager fastMgr = lastManager;
        if (fastMgr != null && managerCount <= 1) {
            return fastMgr.findByUuid(uuid);
        }
        List<CompanionManager> snapshot;
        synchronized (MANAGERS_LOCK) {
            if (MANAGERS.isEmpty()) {
                return Optional.empty();
            }
            snapshot = new ArrayList<>(MANAGERS.values());
        }
        for (int i = 0; i < snapshot.size(); i++) {
            Optional<OalgoCompanionEntity> found = snapshot.get(i).findByUuid(uuid);
            if (found.isPresent()) {
                return found;
            }
        }
        return Optional.empty();
    }

    public static boolean isOp(ServerPlayer player) {
        return player != null && player.permissions().hasPermission(Permissions.COMMANDS_GAMEMASTER);
    }

    public static boolean canControl(ServerPlayer requester, OalgoCompanionEntity companion) {
        if (companion == null) {
            return false;
        }
        if (requester != null && !isAuthorizedForAi(requester)) {
            return false;
        }
        if (requester == null || isOp(requester)) {
            return true;
        }
        return companion.isOwner(requester);
    }

    public static JsonArray toJsonArray(List<OalgoCompanionEntity> companions) {
        JsonArray arr = new JsonArray();
        if (companions == null) {
            return arr;
        }
        for (OalgoCompanionEntity c : companions) {
            if (c != null && !c.isRemoved()) {
                arr.add(c.toSnapshotJson());
            }
        }
        return arr;
    }

    // ---- Smart Default FBX Model Auto-Selection (pure Java, zero optional-mod imports) ----

    /**
     * Pure-Java resolver for smart default FBX model auto-selection on companion summon.
     * <ul>
     *   <li>If {@code requestedModel} is explicitly {@code "none"} (or alias {@code off}/{@code png}/{@code vanilla}),
     *       returns {@code "none"} and NEVER auto-selects an FBX model.</li>
     *   <li>If {@code requestedModel} is explicitly non-blank, returns it unchanged.</li>
     *   <li>If {@code requestedModel} is blank, checks {@code configuredDefault} first (respecting {@code "none"} if set).</li>
     *   <li>Otherwise picks the first valid model from {@code availableModels}, or {@code ""} if none exist.</li>
     * </ul>
     */
    public static String resolveSmartDefaultFbxModel(
            String requestedModel,
            String configuredDefault,
            List<String> availableModels
    ) {
        String normReq = CompanionProfile.normalizeFbxModel(requestedModel);
        if (CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(normReq)) {
            return CompanionProfile.FBX_MODEL_NONE;
        }
        if (!normReq.isEmpty()) {
            return normReq;
        }
        String normCfg = CompanionProfile.normalizeFbxModel(configuredDefault);
        if (CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(normCfg)) {
            return CompanionProfile.FBX_MODEL_NONE;
        }
        if (!normCfg.isEmpty()) {
            return normCfg;
        }
        if (availableModels != null) {
            for (String candidate : availableModels) {
                String normCand = CompanionProfile.normalizeFbxModel(candidate);
                if (!normCand.isEmpty() && !CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(normCand)) {
                    return normCand;
                }
            }
        }
        return "";
    }

    /**
     * Discovers available FBX models from the local game directory ({@code config/fbxskins/} and
     * {@code fbxskins/}) and, on client/integrated-server distributions, via reflection against
     * {@code FbxCompanionBridge.listAvailableModels()}. Never throws and never imports client or
     * optional FBXCraft classes.
     */
    public static List<String> discoverAvailableFbxModels() {
        Set<String> found = new LinkedHashSet<>();
        if (isClientDistSafe()) {
            for (String m : queryClientFbxModelsSafe()) {
                String norm = CompanionProfile.normalizeFbxModel(m);
                if (!norm.isEmpty() && !CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(norm)) {
                    found.add(norm);
                }
            }
        }
        Path gameDir = resolveGameDirSafe();
        scanFbxModelDir(gameDir.resolve("config").resolve("fbxskins"), found);
        scanFbxModelDir(gameDir.resolve("fbxskins"), found);
        List<String> sorted = new ArrayList<>(found);
        sorted.sort(String.CASE_INSENSITIVE_ORDER);
        return sorted;
    }

    private static String resolveDefaultFbxModelFromConfig() {
        return MindContext.get()
                .findService(OalgoMindConfig.class)
                .map(OalgoMindConfig::defaultFbxModel)
                .orElse("");
    }

    private static boolean isClientDistSafe() {
        try {
            return FMLEnvironment.getDist().isClient();
        } catch (Throwable ignored) {
            return false;
        }
    }

    @SuppressWarnings("unchecked")
    private static List<String> queryClientFbxModelsSafe() {
        try {
            Class<?> cls = Class.forName(FBX_BRIDGE_CLASS);
            Method m = cls.getMethod("listAvailableModels");
            Object res = m.invoke(null);
            if (res instanceof List<?> raw) {
                List<String> out = new ArrayList<>(raw.size());
                for (Object item : raw) {
                    if (item instanceof String s && !s.isBlank()) {
                        out.add(s);
                    }
                }
                return out;
            }
        } catch (Throwable ignored) {
        }
        return List.of();
    }

    private static Path resolveGameDirSafe() {
        Path cached = cachedGameDir;
        if (cached != null) {
            return cached;
        }
        Path resolved = null;
        try {
            Class<?> fmlPaths = Class.forName("net.neoforged.fml.loading.FMLPaths");
            Object gp = fmlPaths.getField("GAMEDIR").get(null);
            Method getM = gp.getClass().getMethod("get");
            Object res = getM.invoke(gp);
            if (res instanceof Path p) {
                resolved = p.toAbsolutePath().normalize();
            }
        } catch (Throwable ignored) {
        }
        if (resolved == null) {
            resolved = Path.of(".").toAbsolutePath().normalize();
        }
        cachedGameDir = resolved;
        return resolved;
    }

    private static void scanFbxModelDir(Path dir, Set<String> out) {
        if (dir == null || !Files.isDirectory(dir)) {
            return;
        }
        try (DirectoryStream<Path> stream = Files.newDirectoryStream(dir)) {
            for (Path entry : stream) {
                String name = entry.getFileName().toString();
                if (Files.isDirectory(entry)) {
                    boolean hasModel = false;
                    try (DirectoryStream<Path> inner = Files.newDirectoryStream(entry)) {
                        for (Path p : inner) {
                            if (Files.isRegularFile(p) && isFbxModelFile(p.getFileName().toString())) {
                                hasModel = true;
                                break;
                            }
                        }
                    } catch (Throwable ignored) {
                    }
                    if (hasModel) {
                        String clean = CompanionProfile.normalizeFbxModel(name);
                        if (!clean.isEmpty() && !CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(clean)) {
                            out.add(clean);
                        }
                    }
                } else if (Files.isRegularFile(entry) && isFbxModelFile(name)) {
                    int dot = name.lastIndexOf('.');
                    String stem = dot > 0 ? name.substring(0, dot) : name;
                    String clean = CompanionProfile.normalizeFbxModel(stem);
                    if (!clean.isEmpty() && !CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(clean)) {
                        out.add(clean);
                    }
                }
            }
        } catch (Throwable ignored) {
        }
    }

    private static boolean isFbxModelFile(String filename) {
        if (filename == null) {
            return false;
        }
        int len = filename.length();
        return len > 4 && (filename.regionMatches(true, len - 4, ".fbx", 0, 4)
                || filename.regionMatches(true, len - 4, ".bfx", 0, 4));
    }

    // ---- Instance operations ----

    /**
     * Spawns a new AI companion in {@code level} owned by {@code owner} (nullable for console/OP
     * spawns). Enforces {@link #getMaxPerOwner()} per owner UUID and performs smart default FBX
     * model auto-selection when {@code profile.fbxModel()} is blank (unless explicitly {@code "none"}).
     */
    public OalgoCompanionEntity spawn(
            ServerLevel level,
            ServerPlayer owner,
            CompanionProfile profile,
            Vec3 pos
    ) {
        if (level == null || pos == null) {
            throw new IllegalArgumentException("level and pos are required to spawn a companion");
        }
        CompanionProfile base = profile != null ? profile : CompanionProfile.defaultPreset();
        CompanionProfile effective = owner != null
                ? base.withOwner(owner.getUUID(), owner.getName().getString())
                : base;

        // Smart default FBX model auto-selection when fbxModel is blank (never overrides explicit "none").
        if (effective.fbxModel().isEmpty()) {
            String autoModel = resolveSmartDefaultFbxModel(
                    effective.fbxModel(),
                    resolveDefaultFbxModelFromConfig(),
                    discoverAvailableFbxModels()
            );
            if (!autoModel.isEmpty() && !CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(autoModel)) {
                effective = effective.withFbxModel(autoModel);
            }
        }

        if (owner != null) {
            int currentCount = countForOwner(owner.getUUID());
            if (currentCount >= maxPerOwner) {
                throw new IllegalStateException("Companion limit reached (" + currentCount + "/" + maxPerOwner + ")");
            }
        }

        OalgoCompanionEntity entity = new OalgoCompanionEntity(CompanionRegistry.AI_COMPANION.get(), level);
        float yaw = owner != null ? owner.getYRot() + 180.0F : 0.0F;
        entity.snapTo(pos.x, pos.y, pos.z, yaw, 0.0F);
        entity.setYHeadRot(yaw);
        entity.setYBodyRot(yaw);
        entity.applyProfile(effective);

        if (!level.addFreshEntity(entity)) {
            throw new IllegalStateException("Failed to add companion entity to level "
                    + level.dimension().identifier());
        }
        active.put(entity.getUUID(), entity);

        JsonObject evt = entity.toSnapshotJson();
        evt.addProperty("event", "spawned");
        publishEvent("companion.spawned", evt);
        return entity;
    }

    /**
     * Dismisses (discards) the companion with {@code uuid}, if tracked and still loaded.
     */
    public boolean dismiss(UUID uuid) {
        if (uuid == null) {
            return false;
        }
        OalgoCompanionEntity entity = active.remove(uuid);
        if (entity == null) {
            return false;
        }
        JsonObject evt = new JsonObject();
        evt.addProperty("uuid", entity.getStringUUID());
        evt.addProperty("name", entity.getCompanionName());
        evt.addProperty("ownerUuid", entity.getOwnerUuidStr());
        evt.addProperty("event", "dismissed");
        entity.discard();
        publishEvent("companion.dismissed", evt);
        return true;
    }

    /**
     * Dismisses a named companion (or all owned companions when {@code nameOrAll} is {@code "all"}
     * or {@code "*"}). Enforces owner or OP permission.
     */
    public int dismissByName(ServerPlayer requester, String nameOrAll) {
        String key = nameOrAll == null ? "" : nameOrAll.trim();
        if (key.equalsIgnoreCase("all") || key.equals("*")) {
            List<OalgoCompanionEntity> targets = list(requester, requester == null);
            int removed = 0;
            for (OalgoCompanionEntity target : targets) {
                if (canControl(requester, target) && dismiss(target.getUUID())) {
                    removed++;
                }
            }
            return removed;
        }
        Optional<OalgoCompanionEntity> found = find(requester, key);
        if (found.isEmpty()) {
            return 0;
        }
        OalgoCompanionEntity entity = found.get();
        if (!canControl(requester, entity)) {
            return 0;
        }
        return dismiss(entity.getUUID()) ? 1 : 0;
    }

    /**
     * Teleports a companion cleanly (supports cross-dimension transfers).
     */
    public boolean teleport(OalgoCompanionEntity companion, ServerLevel targetLevel, Vec3 pos) {
        if (companion == null || targetLevel == null || pos == null || companion.isRemoved()) {
            return false;
        }
        boolean ok = companion.teleportTo(
                targetLevel, pos.x, pos.y, pos.z, Set.of(), companion.getYRot(), companion.getXRot(), false);
        if (ok) {
            OalgoCompanionEntity effective = companion;
            if (companion.isRemoved()) {
                OalgoCompanionEntity relocated = active.get(companion.getUUID());
                if (relocated != null && !relocated.isRemoved()) {
                    effective = relocated;
                }
            } else {
                active.put(companion.getUUID(), companion);
            }
            JsonObject evt = new JsonObject();
            evt.addProperty("uuid", effective.getStringUUID());
            evt.addProperty("name", effective.getCompanionName());
            evt.addProperty("dimension", targetLevel.dimension().identifier().toString());
            evt.addProperty("x", pos.x);
            evt.addProperty("y", pos.y);
            evt.addProperty("z", pos.z);
            publishEvent("companion.teleported", evt);
        }
        return ok;
    }

    /**
     * Looks up a companion by UUID or case-insensitive name, enforcing owner or OP permissions.
     * Proactively reclaims unloaded-to-chunk companions from {@link CompanionSavedData} if missing
     * from {@code active}.
     */
    public Optional<OalgoCompanionEntity> find(ServerPlayer requester, String nameOrUuid) {
        Optional<OalgoCompanionEntity> activeMatch = findInActive(requester, nameOrUuid);
        if (activeMatch.isPresent() || server == null) {
            return activeMatch;
        }
        return reclaimMatchingFromSavedChunk(requester, nameOrUuid);
    }

    private Optional<OalgoCompanionEntity> findInActive(ServerPlayer requester, String nameOrUuid) {
        if (active.isEmpty()) {
            return Optional.empty();
        }
        if (nameOrUuid == null || nameOrUuid.isBlank()) {
            OalgoCompanionEntity best = null;
            for (OalgoCompanionEntity c : active.values()) {
                if (c == null || c.isRemoved()) {
                    if (c != null) {
                        active.remove(c.getUUID(), c);
                    }
                    continue;
                }
                if (requester != null && c.isOwner(requester)) {
                    if (best == null || BY_NAME_THEN_UUID.compare(c, best) < 0) {
                        best = c;
                    }
                }
            }
            return Optional.ofNullable(best);
        }
        String query = nameOrUuid.trim();
        UUID parsed = CompanionProfile.parseUuidFast(query);
        if (parsed != null) {
            OalgoCompanionEntity byId = active.get(parsed);
            if (byId != null) {
                if (byId.isRemoved()) {
                    active.remove(parsed, byId);
                    return Optional.empty();
                }
                if (canControl(requester, byId)) {
                    return Optional.of(byId);
                }
            }
            return Optional.empty();
        }

        int queryLen = query.length();
        OalgoCompanionEntity ownedExact = null;
        OalgoCompanionEntity globalExact = null;
        OalgoCompanionEntity ownedPrefix = null;
        OalgoCompanionEntity globalPrefix = null;

        for (OalgoCompanionEntity c : active.values()) {
            if (c == null || c.isRemoved()) {
                if (c != null) {
                    active.remove(c.getUUID(), c);
                }
                continue;
            }
            if (!canControl(requester, c)) {
                continue;
            }
            String compName = c.getCompanionName();
            boolean isOwned = requester != null && c.isOwner(requester);
            if (compName.length() == queryLen && compName.equalsIgnoreCase(query)) {
                if (isOwned) {
                    ownedExact = c;
                    break;
                }
                if (globalExact == null) {
                    globalExact = c;
                }
            } else if (compName.length() >= queryLen
                    && compName.regionMatches(true, 0, query, 0, queryLen)) {
                if (isOwned && ownedPrefix == null) {
                    ownedPrefix = c;
                } else if (globalPrefix == null) {
                    globalPrefix = c;
                }
            }
        }
        if (ownedExact != null) {
            return Optional.of(ownedExact);
        }
        if (globalExact != null) {
            return Optional.of(globalExact);
        }
        if (ownedPrefix != null) {
            return Optional.of(ownedPrefix);
        }
        return Optional.ofNullable(globalPrefix);
    }

    /**
     * Recovers a companion that may have been unloaded to a chunk or lost from the world:
     * <ol>
     *   <li>Checks {@code active} first.</li>
     *   <li>Queries {@link CompanionSavedData} for a matching saved record.</li>
     *   <li>Synchronously loads the saved chunk in the saved {@link ServerLevel} and looks up the
     *       entity by UUID; if found, re-registers it in {@code active} and teleports it to
     *       {@code targetLevel}/{@code targetPos} (preserving inventory, equipment, HP, outfit).</li>
     *   <li>If absent from the loaded chunk, respawns the companion from {@link CompanionSavedData}
     *       at {@code targetPos} (or its last-known saved coordinates).</li>
     * </ol>
     */
    public Optional<OalgoCompanionEntity> recallOrRestore(
            @Nullable MinecraftServer srv,
            @Nullable ServerPlayer requester,
            @Nullable String nameOrUuid,
            @Nullable ServerLevel targetLevel,
            @Nullable Vec3 targetPos
    ) {
        MinecraftServer effectiveServer = srv != null ? srv : this.server;
        Optional<OalgoCompanionEntity> inActive = findInActive(requester, nameOrUuid);
        if (inActive.isPresent()) {
            return inActive;
        }
        if (effectiveServer == null) {
            return Optional.empty();
        }
        CompanionSavedData saved = CompanionSavedData.get(effectiveServer);
        if (saved == null) {
            return Optional.empty();
        }
        UUID ownerUuid = requester != null ? requester.getUUID() : null;
        boolean restrictToOwner = requester != null && !isOp(requester) && !effectiveServer.isSingleplayer();
        Optional<CompanionSavedData.SavedCompanionRecord> recOpt =
                saved.findMatching(ownerUuid, nameOrUuid, restrictToOwner);
        if (recOpt.isEmpty()) {
            return Optional.empty();
        }
        CompanionSavedData.SavedCompanionRecord rec = recOpt.get();
        ServerLevel savedLevel = resolveServerLevel(effectiveServer, rec.dimensionId());

        // Step 3: Load saved chunk and attempt lossless entity reclaim by UUID.
        OalgoCompanionEntity reclaimed = tryLoadEntityFromSavedChunk(savedLevel, rec);
        if (reclaimed != null) {
            active.put(reclaimed.getUUID(), reclaimed);
            reclaimMissCooldownMs.remove(rec.uuid());
            OalgoCompanionEntity effective = reclaimed;
            if (targetLevel != null && targetPos != null) {
                teleport(reclaimed, targetLevel, targetPos);
                if (reclaimed.isRemoved()) {
                    OalgoCompanionEntity relocated = active.get(reclaimed.getUUID());
                    if (relocated != null && !relocated.isRemoved()) {
                        effective = relocated;
                    }
                }
            }
            saved.upsert(CompanionSavedData.SavedCompanionRecord.fromEntity(effective));
            LOG.info("[oalgomind] Reclaimed companion '{}' ({}) from saved chunk ({}, {}) in {}",
                    effective.getCompanionName(), effective.getStringUUID(),
                    rec.chunkX(), rec.chunkZ(), rec.dimensionId());
            return Optional.of(effective);
        }

        // Step 4: Entity absent from loaded chunk — verify safety guards before respawning.
        // Guard (a): Ensure entity sections are actually loaded in the saved chunk (chunk block
        // loading is synchronous, but entity section loading can be async).
        if (savedLevel != null) {
            long chunkLong = ChunkPos.pack(rec.chunkX(), rec.chunkZ());
            if (!savedLevel.areEntitiesLoaded(chunkLong)) {
                try {
                    savedLevel.getChunk(rec.chunkX(), rec.chunkZ());
                } catch (Throwable ignored) {
                }
                LOG.info("[oalgomind] Deferring respawn of companion '{}' ({}): entity section not loaded at chunk ({}, {}) in {}",
                        rec.name(), rec.uuid(), rec.chunkX(), rec.chunkZ(), rec.dimensionId());
                return Optional.empty();
            }
        }
        // Guard (b): Refuse respawn if any online player is currently carrying this companion via CarryOn.
        if (isCarriedByAnyOnlinePlayer(effectiveServer, rec.uuid())) {
            LOG.info("[oalgomind] Refusing respawn of companion '{}' ({}): currently carried by an online player",
                    rec.name(), rec.uuid());
            return Optional.empty();
        }

        ServerLevel spawnLevel = targetLevel != null ? targetLevel : savedLevel;
        if (spawnLevel == null) {
            spawnLevel = effectiveServer.overworld();
        }
        if (spawnLevel == null) {
            return Optional.empty();
        }
        Vec3 spawnPos = targetPos != null ? targetPos : new Vec3(rec.x(), rec.y(), rec.z());
        CompanionProfile restoredProfile = rec.toRestoredProfile();
        saved.remove(rec.uuid());
        reclaimMissCooldownMs.remove(rec.uuid());

        OalgoCompanionEntity entity = new OalgoCompanionEntity(CompanionRegistry.AI_COMPANION.get(), spawnLevel);
        float yaw = requester != null ? requester.getYRot() + 180.0F : 0.0F;
        entity.snapTo(spawnPos.x, spawnPos.y, spawnPos.z, yaw, 0.0F);
        entity.setYHeadRot(yaw);
        entity.setYBodyRot(yaw);
        entity.applyProfile(restoredProfile);
        entity.setCombatStyle(rec.restoredCombatStyle());
        if (rec.inventory() != null && !rec.inventory().isEmpty()) {
            entity.getInventory().restoreFromSavedSnapshot(rec.inventory());
            entity.syncEquipmentFromInventory();
        }

        if (!spawnLevel.addFreshEntity(entity)) {
            LOG.warn("[oalgomind] Failed to respawn recovered companion '{}' in {}",
                    restoredProfile.name(), spawnLevel.dimension().identifier());
            return Optional.empty();
        }
        active.put(entity.getUUID(), entity);
        saved.upsert(CompanionSavedData.SavedCompanionRecord.fromEntity(entity));

        JsonObject evt = entity.toSnapshotJson();
        evt.addProperty("event", "recovered");
        evt.addProperty("previousUuid", rec.uuid().toString());
        publishEvent("companion.recovered", evt);
        if (LOG.isInfoEnabled()) {
            LOG.info("[oalgomind] Respawned companion '{}' ({} -> {}) from CompanionSavedData (restored {} inventory slots) at {}, {}, {} in {}",
                    entity.getCompanionName(), rec.uuid(), entity.getStringUUID(),
                    entity.getInventory().totalNonEmptySlotCount(),
                    String.format(Locale.ROOT, "%.1f", spawnPos.x),
                    String.format(Locale.ROOT, "%.1f", spawnPos.y),
                    String.format(Locale.ROOT, "%.1f", spawnPos.z),
                    spawnLevel.dimension().identifier());
        }
        return Optional.of(entity);
    }

    /**
     * Scans all online {@link ServerPlayer}s for CarryOn entity NBT (via CarryOn's
     * {@code CarryOnDataManager} reflection bridge and {@code player.getPersistentData()})
     * referencing {@code companionUuid} or {@code oalgomind:ai_companion}.
     */
    public static boolean isCarriedByAnyOnlinePlayer(
            @Nullable MinecraftServer srv,
            @Nullable UUID companionUuid
    ) {
        if (srv == null) {
            return false;
        }
        List<ServerPlayer> players = srv.getPlayerList().getPlayers();
        if (players == null || players.isEmpty()) {
            return false;
        }
        for (int i = 0; i < players.size(); i++) {
            ServerPlayer player = players.get(i);
            if (player == null) {
                continue;
            }
            try {
                if (nbtContainsCompanion(player.getPersistentData(), companionUuid)) {
                    return true;
                }
            } catch (Throwable ignored) {
            }
            if (isPlayerCarryingCompanionViaCarryOn(player, companionUuid)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isPlayerCarryingCompanionViaCarryOn(
            ServerPlayer player,
            @Nullable UUID companionUuid
    ) {
        if (!carryOnReflectionProbed) {
            try {
                Class<?> mgrCls = Class.forName("tschipp.carryon.common.carry.CarryOnDataManager");
                carryOnGetDataMethod = mgrCls.getMethod("getCarryData", Player.class);
            } catch (Throwable ignored) {
                carryOnGetDataMethod = null;
            } finally {
                carryOnReflectionProbed = true;
            }
        }
        Method getCarryData = carryOnGetDataMethod;
        if (getCarryData == null) {
            return false;
        }
        try {
            Object carryData = getCarryData.invoke(null, player);
            if (carryData == null) {
                return false;
            }
            Method isCarryingM = carryOnIsCarryingMethod;
            if (isCarryingM == null) {
                Class<?> dataCls = carryData.getClass();
                isCarryingM = dataCls.getMethod("isCarrying");
                carryOnIsCarryingMethod = isCarryingM;
                try {
                    carryOnGetNbtMethod = dataCls.getMethod("getNbt");
                } catch (NoSuchMethodException ignored) {
                }
                try {
                    carryOnGetContentNbtMethod = dataCls.getMethod("getContentNbt");
                } catch (NoSuchMethodException ignored) {
                }
            }
            Object carryingObj = isCarryingM.invoke(carryData);
            if (!(carryingObj instanceof Boolean carrying) || !carrying) {
                return false;
            }
            Method getNbt = carryOnGetNbtMethod;
            if (getNbt != null) {
                Object res = getNbt.invoke(carryData);
                if (res instanceof Tag tag && nbtContainsCompanion(tag, companionUuid)) {
                    return true;
                }
            }
            Method getContentNbt = carryOnGetContentNbtMethod;
            if (getContentNbt != null) {
                Object res = getContentNbt.invoke(carryData);
                if (res instanceof Tag tag && nbtContainsCompanion(tag, companionUuid)) {
                    return true;
                }
            }
            String uuidStr = companionUuid != null ? companionUuid.toString() : null;
            return stringContainsCompanion(carryData.toString(), uuidStr);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] CarryOn player inspection failed: {}", t.toString());
            return false;
        }
    }

    /**
     * Non-destructive chunk reclaim ONLY: attempts to load the saved chunk and reclaim an
     * existing companion entity by UUID without ever respawning a new entity.
     */
    public Optional<OalgoCompanionEntity> reclaimMatchingFromSavedChunk(
            @Nullable ServerPlayer requester,
            @Nullable String nameOrUuid
    ) {
        if (server == null || reclaiming) {
            return Optional.empty();
        }
        CompanionSavedData saved = CompanionSavedData.get(server);
        if (saved == null || saved.size() == 0) {
            return Optional.empty();
        }
        UUID ownerUuid = requester != null ? requester.getUUID() : null;
        boolean restrictToOwner = requester != null && !isOp(requester) && !server.isSingleplayer();
        Optional<CompanionSavedData.SavedCompanionRecord> recOpt =
                saved.findMatching(ownerUuid, nameOrUuid, restrictToOwner);
        if (recOpt.isEmpty()) {
            return Optional.empty();
        }
        CompanionSavedData.SavedCompanionRecord rec = recOpt.get();
        if (isOnReclaimCooldown(rec.uuid())) {
            return Optional.empty();
        }
        reclaiming = true;
        try {
            ServerLevel savedLevel = resolveServerLevel(server, rec.dimensionId());
            OalgoCompanionEntity reclaimed = tryLoadEntityFromSavedChunk(savedLevel, rec);
            if (reclaimed != null && canControl(requester, reclaimed)) {
                active.put(reclaimed.getUUID(), reclaimed);
                reclaimMissCooldownMs.remove(rec.uuid());
                return Optional.of(reclaimed);
            }
            reclaimMissCooldownMs.put(rec.uuid(), System.currentTimeMillis());
            return Optional.empty();
        } finally {
            reclaiming = false;
        }
    }

    private void reclaimMissingForOnlineOwners(@Nullable ServerPlayer requester, boolean includeAll) {
        if (server == null || reclaiming) {
            return;
        }
        CompanionSavedData saved = CompanionSavedData.get(server);
        if (saved == null || saved.size() == 0) {
            return;
        }
        reclaiming = true;
        try {
            for (CompanionSavedData.SavedCompanionRecord rec : saved.allRecords()) {
                if (active.containsKey(rec.uuid()) || isOnReclaimCooldown(rec.uuid())) {
                    continue;
                }
                Optional<UUID> ownerIdOpt = rec.ownerUuidParsed();
                boolean ownerOnline = ownerIdOpt.isPresent()
                        && server.getPlayerList().getPlayer(ownerIdOpt.get()) != null;
                boolean matchesRequester = requester != null && rec.isOwnedBy(requester.getUUID());
                if (!ownerOnline && !matchesRequester) {
                    continue;
                }
                if (!includeAll && requester != null && !matchesRequester) {
                    continue;
                }
                ServerLevel savedLevel = resolveServerLevel(server, rec.dimensionId());
                OalgoCompanionEntity reclaimed = tryLoadEntityFromSavedChunk(savedLevel, rec);
                if (reclaimed != null) {
                    active.put(reclaimed.getUUID(), reclaimed);
                    reclaimMissCooldownMs.remove(rec.uuid());
                } else {
                    reclaimMissCooldownMs.put(rec.uuid(), System.currentTimeMillis());
                }
            }
        } finally {
            reclaiming = false;
        }
    }

    private boolean isOnReclaimCooldown(UUID uuid) {
        Long lastMiss = reclaimMissCooldownMs.get(uuid);
        return lastMiss != null && (System.currentTimeMillis() - lastMiss) < RECLAIM_MISS_COOLDOWN_MS;
    }

    private static @Nullable OalgoCompanionEntity tryLoadEntityFromSavedChunk(
            @Nullable ServerLevel savedLevel,
            CompanionSavedData.SavedCompanionRecord rec
    ) {
        if (savedLevel == null || rec == null) {
            return null;
        }
        try {
            savedLevel.getChunk(rec.chunkX(), rec.chunkZ());
            Entity ent = savedLevel.getEntity(rec.uuid());
            if (ent instanceof OalgoCompanionEntity comp && !comp.isRemoved() && comp.isAlive()) {
                return comp;
            }
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Failed to load saved chunk ({}, {}) in {} for companion {}: {}",
                    rec.chunkX(), rec.chunkZ(), rec.dimensionId(), rec.uuid(), t.toString());
        }
        return null;
    }

    private static @Nullable ServerLevel resolveServerLevel(MinecraftServer srv, @Nullable String dimensionId) {
        if (srv == null) {
            return null;
        }
        if (dimensionId != null && !dimensionId.isBlank()) {
            try {
                Identifier id = Identifier.parse(dimensionId.trim());
                ResourceKey<Level> key = ResourceKey.create(Registries.DIMENSION, id);
                ServerLevel level = srv.getLevel(key);
                if (level != null) {
                    return level;
                }
            } catch (Throwable ignored) {
            }
        }
        return srv.overworld();
    }

    private void setForcedChunkInternal(UUID companionId, ServerLevel level, int chunkX, int chunkZ) {
        ResourceKey<Level> dim = level.dimension();
        ForcedChunkTicket existing = forcedChunksByCompanion.get(companionId);
        if (existing != null
                && existing.dimension() == dim
                && existing.chunkX() == chunkX
                && existing.chunkZ() == chunkZ) {
            return;
        }
        ForcedChunkTicket next = new ForcedChunkTicket(dim, chunkX, chunkZ);
        synchronized (forcedChunkLock) {
            ForcedChunkTicket prev = forcedChunksByCompanion.get(companionId);
            if (next.equals(prev)) {
                return;
            }
            if (prev != null) {
                decrementForcedChunkLocked(prev);
            }
            forcedChunksByCompanion.put(companionId, next);
            int count = forcedChunkRefCounts.getOrDefault(next, 0) + 1;
            forcedChunkRefCounts.put(next, count);
            if (count == 1) {
                try {
                    level.setChunkForced(chunkX, chunkZ, true);
                } catch (Throwable t) {
                    LOG.warn("[oalgomind] Failed to force-load chunk ({}, {}) in {}: {}",
                            chunkX, chunkZ, level.dimension().identifier(), t.toString());
                }
            }
        }
    }

    private void releaseForcedChunkInternal(UUID companionId) {
        if (!forcedChunksByCompanion.containsKey(companionId)) {
            return;
        }
        synchronized (forcedChunkLock) {
            ForcedChunkTicket prev = forcedChunksByCompanion.remove(companionId);
            if (prev != null) {
                decrementForcedChunkLocked(prev);
            }
        }
    }

    private void decrementForcedChunkLocked(ForcedChunkTicket ticket) {
        int remaining = forcedChunkRefCounts.getOrDefault(ticket, 0) - 1;
        if (remaining > 0) {
            forcedChunkRefCounts.put(ticket, remaining);
            return;
        }
        forcedChunkRefCounts.remove(ticket);
        if (server != null) {
            ServerLevel lvl = server.getLevel(ticket.dimension());
            if (lvl != null) {
                try {
                    lvl.setChunkForced(ticket.chunkX(), ticket.chunkZ(), false);
                } catch (Throwable ignored) {
                }
            }
        }
    }

    public Optional<OalgoCompanionEntity> findByUuid(UUID uuid) {
        if (uuid == null) {
            return Optional.empty();
        }
        OalgoCompanionEntity c = active.get(uuid);
        if (c == null || c.isRemoved()) {
            active.remove(uuid);
            return Optional.empty();
        }
        return Optional.of(c);
    }

    /**
     * Lists active companions visible to {@code requester}. When {@code all} is {@code true},
     * non-OP players still only see their own companions. Proactively wakes saved companions for
     * online owners from their last-known chunks if missing from {@code active}.
     */
    public List<OalgoCompanionEntity> list(ServerPlayer requester, boolean all) {
        pruneStale();
        boolean includeAll = all && (requester == null || isOp(requester));
        if (server != null) {
            reclaimMissingForOnlineOwners(requester, includeAll);
        }
        return listActiveOnly(requester, includeAll);
    }

    private List<OalgoCompanionEntity> listActiveOnly(ServerPlayer requester, boolean includeAll) {
        if (active.isEmpty()) {
            return List.of();
        }
        List<OalgoCompanionEntity> result = null;
        for (OalgoCompanionEntity c : active.values()) {
            if (c == null || c.isRemoved()) {
                if (c != null) {
                    active.remove(c.getUUID(), c);
                }
                continue;
            }
            if (includeAll || (requester != null && c.isOwner(requester))) {
                if (result == null) {
                    result = new ArrayList<>(Math.min(4, active.size()));
                }
                result.add(c);
            }
        }
        if (result == null) {
            return List.of();
        }
        if (result.size() > 1) {
            result.sort(BY_NAME_THEN_UUID);
        }
        return result;
    }

    public List<OalgoCompanionEntity> allActive() {
        if (active.isEmpty()) {
            return List.of();
        }
        List<OalgoCompanionEntity> result = null;
        for (OalgoCompanionEntity c : active.values()) {
            if (c == null || c.isRemoved()) {
                if (c != null) {
                    active.remove(c.getUUID(), c);
                }
                continue;
            }
            if (result == null) {
                result = new ArrayList<>(active.size());
            }
            result.add(c);
        }
        if (result == null) {
            return List.of();
        }
        if (result.size() > 1) {
            result.sort(BY_NAME);
        }
        return result;
    }

    /**
     * Finds alive, unmuted, voice-enabled companions in {@code level} within {@code radius} blocks
     * of {@code pos}, sorted nearest-first.
     */
    public List<OalgoCompanionEntity> findInVoiceRange(ServerLevel level, Vec3 pos, double radius) {
        if (level == null || pos == null || radius <= 0.0 || active.isEmpty()) {
            return List.of();
        }
        double radiusSq = radius * radius;
        ResourceKey<Level> targetDim = level.dimension();
        List<OalgoCompanionEntity> result = null;
        for (OalgoCompanionEntity c : active.values()) {
            if (c == null || c.isRemoved()) {
                if (c != null) {
                    active.remove(c.getUUID(), c);
                }
                continue;
            }
            if (!c.isAlive()) {
                continue;
            }
            if (!c.getProfile().voiceEnabled() || c.isMuted()) {
                continue;
            }
            if (c.level() != level && c.level().dimension() != targetDim) {
                continue;
            }
            if (c.distanceToSqr(pos) <= radiusSq) {
                if (result == null) {
                    result = new ArrayList<>(2);
                }
                result.add(c);
            }
        }
        if (result == null) {
            return List.of();
        }
        int n = result.size();
        if (n == 2) {
            if (result.get(0).distanceToSqr(pos) > result.get(1).distanceToSqr(pos)) {
                OalgoCompanionEntity tmp = result.get(0);
                result.set(0, result.get(1));
                result.set(1, tmp);
            }
        } else if (n > 2) {
            // Insertion sort on precomputed squared distances avoids Comparator/lambda allocations.
            double[] dists = new double[n];
            for (int i = 0; i < n; i++) {
                dists[i] = result.get(i).distanceToSqr(pos);
            }
            for (int i = 1; i < n; i++) {
                OalgoCompanionEntity keyEnt = result.get(i);
                double keyDist = dists[i];
                int j = i - 1;
                while (j >= 0 && dists[j] > keyDist) {
                    result.set(j + 1, result.get(j));
                    dists[j + 1] = dists[j];
                    j--;
                }
                result.set(j + 1, keyEnt);
                dists[j + 1] = keyDist;
            }
        }
        return result;
    }

    public int countForOwner(UUID ownerUuid) {
        if (ownerUuid == null || active.isEmpty()) {
            return 0;
        }
        int count = 0;
        for (OalgoCompanionEntity c : active.values()) {
            if (c == null || c.isRemoved()) {
                if (c != null) {
                    active.remove(c.getUUID(), c);
                }
                continue;
            }
            if (c.isOwner(ownerUuid)) {
                count++;
            }
        }
        return count;
    }

    public int size() {
        pruneStale();
        return active.size();
    }

    public void cleanup() {
        synchronized (forcedChunkLock) {
            if (server != null) {
                for (ForcedChunkTicket ticket : forcedChunkRefCounts.keySet()) {
                    ServerLevel lvl = server.getLevel(ticket.dimension());
                    if (lvl != null) {
                        try {
                            lvl.setChunkForced(ticket.chunkX(), ticket.chunkZ(), false);
                        } catch (Throwable ignored) {
                        }
                    }
                }
            }
            forcedChunksByCompanion.clear();
            forcedChunkRefCounts.clear();
        }
        reclaimMissCooldownMs.clear();
        active.clear();
    }

    private void pruneStale() {
        if (active.isEmpty()) {
            return;
        }
        for (Map.Entry<UUID, OalgoCompanionEntity> e : active.entrySet()) {
            OalgoCompanionEntity v = e.getValue();
            if (v == null || v.isRemoved()) {
                active.remove(e.getKey(), v);
            }
        }
    }
}
