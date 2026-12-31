package com.oalgocraft.mind.companion.entity;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.ArrayList;
import java.util.Comparator;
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
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.permissions.Permissions;
import net.minecraft.world.phys.Vec3;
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

    private static final Object MANAGERS_LOCK = new Object();
    private static final Map<MinecraftServer, CompanionManager> MANAGERS = new WeakHashMap<>();

    private static volatile int maxPerOwner = 4;
    private static volatile Consumer<OalgoCompanionEntity> onEntityInit;
    private static volatile Consumer<OalgoCompanionEntity> onEntityTick;
    private static volatile BiConsumer<String, JsonObject> eventPublisher;

    private final ConcurrentHashMap<UUID, OalgoCompanionEntity> active = new ConcurrentHashMap<>();

    public CompanionManager() {
    }

    // ---- Static server registry & hooks ----

    public static CompanionManager get(MinecraftServer server) {
        if (server == null) {
            return null;
        }
        synchronized (MANAGERS_LOCK) {
            return MANAGERS.computeIfAbsent(server, s -> new CompanionManager());
        }
    }

    public static Optional<CompanionManager> findManager(MinecraftServer server) {
        if (server == null) {
            return Optional.empty();
        }
        synchronized (MANAGERS_LOCK) {
            return Optional.ofNullable(MANAGERS.get(server));
        }
    }

    public static void cleanupServer(MinecraftServer server) {
        if (server == null) {
            return;
        }
        CompanionManager removed;
        synchronized (MANAGERS_LOCK) {
            removed = MANAGERS.remove(server);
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

    static void registerLoaded(ServerLevel level, OalgoCompanionEntity entity) {
        if (level == null || entity == null) {
            return;
        }
        CompanionManager mgr = get(level.getServer());
        if (mgr != null) {
            mgr.active.put(entity.getUUID(), entity);
        }
    }

    static void unregister(OalgoCompanionEntity entity) {
        if (entity == null || !(entity.level() instanceof ServerLevel sl)) {
            return;
        }
        findManager(sl.getServer()).ifPresent(mgr -> mgr.active.remove(entity.getUUID(), entity));
    }

    public static Optional<OalgoCompanionEntity> findEntityAcrossServers(UUID uuid) {
        if (uuid == null) {
            return Optional.empty();
        }
        List<CompanionManager> snapshot;
        synchronized (MANAGERS_LOCK) {
            snapshot = new ArrayList<>(MANAGERS.values());
        }
        for (CompanionManager mgr : snapshot) {
            Optional<OalgoCompanionEntity> found = mgr.findByUuid(uuid);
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

    // ---- Instance operations ----

    /**
     * Spawns a new AI companion in {@code level} owned by {@code owner} (nullable for console/OP
     * spawns). Enforces {@link #getMaxPerOwner()} per owner UUID.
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
            active.put(companion.getUUID(), companion);
            JsonObject evt = new JsonObject();
            evt.addProperty("uuid", companion.getStringUUID());
            evt.addProperty("name", companion.getCompanionName());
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
     */
    public Optional<OalgoCompanionEntity> find(ServerPlayer requester, String nameOrUuid) {
        pruneStale();
        if (nameOrUuid == null || nameOrUuid.isBlank()) {
            List<OalgoCompanionEntity> owned = list(requester, false);
            return owned.isEmpty() ? Optional.empty() : Optional.of(owned.getFirst());
        }
        String query = nameOrUuid.trim();
        Optional<UUID> parsed = CompanionProfile.parseOwnerUuid(query);
        if (parsed.isPresent()) {
            OalgoCompanionEntity byId = active.get(parsed.get());
            if (byId != null && !byId.isRemoved() && canControl(requester, byId)) {
                return Optional.of(byId);
            }
            return Optional.empty();
        }

        String lower = query.toLowerCase(Locale.ROOT);
        OalgoCompanionEntity ownedExact = null;
        OalgoCompanionEntity globalExact = null;
        OalgoCompanionEntity ownedPrefix = null;
        OalgoCompanionEntity globalPrefix = null;

        for (OalgoCompanionEntity c : active.values()) {
            if (c.isRemoved()) {
                continue;
            }
            if (!canControl(requester, c)) {
                continue;
            }
            String nameLower = c.getCompanionName().toLowerCase(Locale.ROOT);
            boolean isOwned = requester != null && c.isOwner(requester);
            if (nameLower.equals(lower)) {
                if (isOwned) {
                    ownedExact = c;
                    break;
                }
                if (globalExact == null) {
                    globalExact = c;
                }
            } else if (nameLower.startsWith(lower)) {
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
     * non-OP players still only see their own companions.
     */
    public List<OalgoCompanionEntity> list(ServerPlayer requester, boolean all) {
        pruneStale();
        boolean includeAll = all && (requester == null || isOp(requester));
        List<OalgoCompanionEntity> result = new ArrayList<>();
        for (OalgoCompanionEntity c : active.values()) {
            if (c.isRemoved()) {
                continue;
            }
            if (includeAll || (requester != null && c.isOwner(requester))) {
                result.add(c);
            }
        }
        result.sort(Comparator.comparing(OalgoCompanionEntity::getCompanionName, String.CASE_INSENSITIVE_ORDER)
                .thenComparing(OalgoCompanionEntity::getStringUUID));
        return result;
    }

    public List<OalgoCompanionEntity> allActive() {
        pruneStale();
        List<OalgoCompanionEntity> result = new ArrayList<>();
        for (OalgoCompanionEntity c : active.values()) {
            if (!c.isRemoved()) {
                result.add(c);
            }
        }
        result.sort(Comparator.comparing(OalgoCompanionEntity::getCompanionName, String.CASE_INSENSITIVE_ORDER));
        return result;
    }

    /**
     * Finds alive, unmuted, voice-enabled companions in {@code level} within {@code radius} blocks
     * of {@code pos}, sorted nearest-first.
     */
    public List<OalgoCompanionEntity> findInVoiceRange(ServerLevel level, Vec3 pos, double radius) {
        pruneStale();
        if (level == null || pos == null || radius <= 0.0) {
            return List.of();
        }
        double radiusSq = radius * radius;
        List<OalgoCompanionEntity> result = new ArrayList<>();
        for (OalgoCompanionEntity c : active.values()) {
            if (c.isRemoved() || !c.isAlive()) {
                continue;
            }
            if (!c.getProfile().voiceEnabled() || c.isMuted()) {
                continue;
            }
            if (!c.level().dimension().equals(level.dimension())) {
                continue;
            }
            if (c.distanceToSqr(pos) <= radiusSq) {
                result.add(c);
            }
        }
        result.sort(Comparator.comparingDouble(c -> c.distanceToSqr(pos)));
        return result;
    }

    public int countForOwner(UUID ownerUuid) {
        if (ownerUuid == null) {
            return 0;
        }
        pruneStale();
        int count = 0;
        for (OalgoCompanionEntity c : active.values()) {
            if (!c.isRemoved() && c.isOwner(ownerUuid)) {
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
        active.clear();
    }

    private void pruneStale() {
        active.entrySet().removeIf(e -> e.getValue() == null || e.getValue().isRemoved());
    }
}
