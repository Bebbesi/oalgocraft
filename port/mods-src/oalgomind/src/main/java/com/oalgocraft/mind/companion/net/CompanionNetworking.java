package com.oalgocraft.mind.companion.net;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.companion.ai.CompanionGazeTracker;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.companion.voice.CompanionVoiceManager;
import com.oalgocraft.mind.companion.voice.PcmWavCodec;
import com.oalgocraft.mind.companion.voice.VoiceUtteranceBuffer;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.ref.WeakReference;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;
import net.neoforged.fml.loading.FMLEnvironment;
import net.neoforged.neoforge.network.PacketDistributor;
import net.neoforged.neoforge.network.event.RegisterPayloadHandlersEvent;
import net.neoforged.neoforge.network.handling.IPayloadContext;
import net.neoforged.neoforge.network.registration.PayloadRegistrar;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Networking coordinator for OalgoMind AI companions, co-op debug RPCs, delta-only roster sync,
 * chunked POV frame relay, and chunked Simple Voice Chat relay.
 *
 * <p>Strictly free of client-side and optional voicechat-mod imports. Client-only operations are
 * invoked lazily via cached {@link MethodHandle}s only when {@code FMLEnvironment.getDist().isClient()}.
 */
public final class CompanionNetworking {
    public static final int MAX_CONCURRENT_UTTERANCE_ASSEMBLIES = 8;
    public static final long UTTERANCE_ASSEMBLY_TTL_MS = 30_000L;
    public static final long DEFAULT_RPC_TIMEOUT_MS = 10_000L;
    public static final int MAX_CATALOG_SYNCS_PER_MINUTE = 12;
    private static final long CATALOG_SYNC_WINDOW_MS = 60_000L;
    private static final int MAX_TRACKED_PLAYER_SYNC_STATES = 512;

    private static final CustomPacketPayload[] EMPTY_EXTRA_PAYLOADS = new CustomPacketPayload[0];
    private static final String EMPTY_JSON_OBJECT = "{}";
    private static final String EMPTY_JSON_ARRAY = "[]";
    private static final char[] HEX_DIGITS = "0123456789abcdef".toCharArray();

    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.companion.net");
    private static final ConcurrentHashMap<String, CompletableFuture<JsonObject>> PENDING_REQUESTS =
            new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<UUID, CatalogSyncRateState> CATALOG_SYNC_RATES =
            new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<UUID, PlayerSyncState> PLAYER_SYNC_STATES =
            new ConcurrentHashMap<>();
    private static final Map<String, JsonObject> CLIENT_ROSTER_CACHE = new LinkedHashMap<>();
    private static final Map<String, UtteranceAssembly> CLIENT_UTTERANCES = new LinkedHashMap<>();
    private static final AtomicBoolean ROSTER_DIRTY = new AtomicBoolean(false);

    private static final AtomicLong SKIPPED_UNCHANGED_ROSTER_SYNCS = new AtomicLong(0L);
    private static final AtomicLong DELTA_ROSTER_SYNCS_SENT = new AtomicLong(0L);
    private static final AtomicLong FULL_ROSTER_SYNCS_SENT = new AtomicLong(0L);

    private static final AtomicReference<MethodHandle> CLIENT_SEND_TO_SERVER = new AtomicReference<>();
    private static final AtomicReference<MethodHandle> CLIENT_UPDATE_FROM_JSON = new AtomicReference<>();
    private static final AtomicReference<MethodHandle> CLIENT_OPEN_HUB = new AtomicReference<>();
    private static final AtomicReference<MethodHandle> CLIENT_OPEN_RADIAL = new AtomicReference<>();
    private static final AtomicReference<MethodHandle> CLIENT_MINECRAFT_GET = new AtomicReference<>();
    private static final AtomicReference<MethodHandle> CLIENT_GET_SINGLEPLAYER = new AtomicReference<>();
    private static final AtomicReference<MethodHandle> CLIENT_GET_CONNECTION = new AtomicReference<>();
    private static final AtomicReference<MethodHandle> CLIENT_SET_FEEDBACK = new AtomicReference<>();
    private static final AtomicReference<MethodHandle> CLIENT_REQUEST_ROSTER_REFRESH = new AtomicReference<>();
    private static final AtomicReference<MethodHandle> CLIENT_POV_CAPTURE_REQUEST = new AtomicReference<>();
    private static final AtomicReference<MethodHandle> CLIENT_POV_STREAM_CONFIG = new AtomicReference<>();
    private static final AtomicReference<MethodHandle> POV_FRAME_BUS_ACCEPT_BOUND = new AtomicReference<>();

    private static final ScheduledExecutorService TIMEOUT_SCHEDULER = Executors.newSingleThreadScheduledExecutor(r -> {
        Thread t = new Thread(r, "oalgomind-companion-rpc-timeout");
        t.setDaemon(true);
        return t;
    });

    private CompanionNetworking() {
    }

    /**
     * Compact, immutable per-companion state snapshot used for delta-only S2C sync packets.
     * Captures identity, mood, task, expression/animation, gaze, avatar, spatial, vitals, and
     * voice fields without building intermediate Gson object trees.
     */
    public record CompanionSyncState(
            String uuid,
            String name,
            String role,
            String skinId,
            boolean slim,
            String aiMode,
            String statusText,
            String activeTask,
            String mood,
            float health,
            float maxHealth,
            int foodLevel,
            double distance,
            double x,
            double y,
            double z,
            float yaw,
            float pitch,
            String dimension,
            boolean speaking,
            boolean voiceHearing,
            String lastMessage,
            String ownerName,
            String fbxModel,
            String fbxPose,
            String fbxMenuJson,
            String fbxGoGoLocoJson,
            String expressionWeightsJson,
            String animationJson,
            float gazeYaw,
            float gazePitch,
            String gazePriority,
            String voiceProfileJson
    ) {
        public CompanionSyncState {
            uuid = nonNull(uuid);
            name = nonNull(name);
            role = nonNull(role);
            skinId = nonNull(skinId);
            aiMode = nonNull(aiMode);
            statusText = nonNull(statusText);
            activeTask = nonNull(activeTask);
            mood = nonNull(mood);
            health = quantizeTenthFloat(health, 0.0f);
            maxHealth = Math.max(1.0f, quantizeTenthFloat(maxHealth, 20.0f));
            foodLevel = Math.max(0, Math.min(20, foodLevel));
            distance = quantizeTenthDouble(distance, -1.0);
            x = quantizeHundredthDouble(x, 0.0);
            y = quantizeHundredthDouble(y, 0.0);
            z = quantizeHundredthDouble(z, 0.0);
            yaw = quantizeTenthFloat(yaw, 0.0f);
            pitch = quantizeTenthFloat(pitch, 0.0f);
            dimension = nonNull(dimension);
            lastMessage = nonNull(lastMessage);
            ownerName = nonNull(ownerName);
            fbxModel = nonNull(fbxModel);
            fbxPose = nonNull(fbxPose);
            fbxMenuJson = fbxMenuJson == null || fbxMenuJson.isEmpty() ? EMPTY_JSON_OBJECT : fbxMenuJson;
            fbxGoGoLocoJson = fbxGoGoLocoJson == null || fbxGoGoLocoJson.isEmpty()
                    ? CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON : fbxGoGoLocoJson;
            expressionWeightsJson = nonNull(expressionWeightsJson);
            animationJson = nonNull(animationJson);
            gazeYaw = quantizeTenthFloat(gazeYaw, 0.0f);
            gazePitch = quantizeTenthFloat(gazePitch, 0.0f);
            gazePriority = gazePriority == null || gazePriority.isEmpty() ? "NONE" : gazePriority;
            voiceProfileJson = voiceProfileJson == null || voiceProfileJson.isEmpty()
                    ? CompanionProfile.DEFAULT_VOICE_PROFILE_JSON : voiceProfileJson;
        }

        /** Returns a copy with updated quantized distance, or {@code this} if unchanged. */
        public CompanionSyncState withDistance(double rawDistance) {
            double q = quantizeTenthDouble(rawDistance, -1.0);
            if (Double.doubleToRawLongBits(q) == Double.doubleToRawLongBits(this.distance)) {
                return this;
            }
            return new CompanionSyncState(
                    uuid, name, role, skinId, slim, aiMode, statusText, activeTask, mood,
                    health, maxHealth, foodLevel, q, x, y, z, yaw, pitch, dimension,
                    speaking, voiceHearing, lastMessage, ownerName, fbxModel, fbxPose,
                    fbxMenuJson, fbxGoGoLocoJson, expressionWeightsJson, animationJson,
                    gazeYaw, gazePitch, gazePriority, voiceProfileJson
            );
        }

        /** Extracts a compact state snapshot directly from a live companion entity (zero Gson allocation). */
        public static CompanionSyncState fromEntity(OalgoCompanionEntity c, ServerPlayer viewer) {
            double dist = -1.0;
            if (viewer != null && c.level() == viewer.level()) {
                dist = Math.sqrt(c.distanceToSqr(viewer));
            }
            String status = c.getStatusText();
            String task = c.getActiveTask();
            float hp = c.getHealth();
            float maxHp = c.getMaxHealth();
            boolean speaking = c.isSpeaking();
            String mood = deriveMood(status, task, c.isRecentlyInCombat(), hp, maxHp, speaking);
            CompanionProfile prof = c.getProfile();
            CompanionGazeTracker.GazePriority gazePrio = c.getSyncedGazePriority();
            String dim = c.level() != null ? c.level().dimension().identifier().toString() : "";
            return new CompanionSyncState(
                    c.getStringUUID(),
                    c.getCompanionName(),
                    c.getRole(),
                    c.getSkinId(),
                    c.isSlim(),
                    c.getAiMode(),
                    status,
                    task,
                    mood,
                    hp,
                    maxHp,
                    c.getFoodLevel(),
                    dist,
                    c.getX(),
                    c.getY(),
                    c.getZ(),
                    c.getYRot(),
                    c.getXRot(),
                    dim,
                    speaking,
                    c.isVoiceHearing(),
                    c.getLastMessage(),
                    prof != null ? prof.ownerName() : "",
                    c.getFbxModel(),
                    c.getFbxPose(),
                    c.getFbxMenuJson(),
                    c.getFbxGoGoLocoJson(),
                    c.getFbxExpressionWeightsJson(),
                    c.getAnimationJson(),
                    c.getSyncedGazeYawDeg(),
                    c.getSyncedGazePitchDeg(),
                    gazePrio != null ? gazePrio.name() : "NONE",
                    c.getVoiceProfileJson()
            );
        }
    }

    /** Result of computing a per-player roster + voice delta packet. */
    public record RosterDeltaPacket(
            String rosterJson,
            String voiceStatusJson,
            boolean fullSync,
            boolean hasChanges
    ) {
        public static final RosterDeltaPacket UNCHANGED = new RosterDeltaPacket("", "", false, false);
    }

    /** Result of applying an incoming S2C roster packet (full or delta) to the client cache. */
    public record ClientRosterApplyResult(
            String mergedRosterJson,
            String voiceStatusJson,
            boolean wasDelta,
            boolean needsFullRefresh
    ) {
    }

    /**
     * Registers all 10 custom companion payloads (including 3 POV capture/stream payloads) on the
     * NeoForge mod event bus.
     */
    public static void registerPayloads(RegisterPayloadHandlersEvent event) {
        PayloadRegistrar registrar = event.registrar(CompanionPayloads.PROTOCOL_VERSION).optional();
        registrar.playToServer(
                CompanionPayloads.CompanionActionC2SPayload.TYPE,
                CompanionPayloads.CompanionActionC2SPayload.CODEC,
                CompanionNetworking::handleActionC2S
        );
        registrar.playToServer(
                CompanionPayloads.CompanionVoiceChunkC2SPayload.TYPE,
                CompanionPayloads.CompanionVoiceChunkC2SPayload.CODEC,
                CompanionNetworking::handleVoiceChunkC2S
        );
        registrar.playToServer(
                CompanionPayloads.FbxCatalogSyncPayload.TYPE,
                CompanionPayloads.FbxCatalogSyncPayload.CODEC,
                CompanionNetworking::handleFbxCatalogSyncC2S
        );
        registrar.playToServer(
                CompanionPovPayloads.PovFrameChunkPayload.TYPE,
                CompanionPovPayloads.PovFrameChunkPayload.CODEC,
                CompanionNetworking::handlePovFrameChunkC2S
        );
        registrar.playToClient(
                CompanionPayloads.CompanionResponseS2CPayload.TYPE,
                CompanionPayloads.CompanionResponseS2CPayload.CODEC,
                CompanionNetworking::handleResponseS2C
        );
        registrar.playToClient(
                CompanionPayloads.CompanionRosterS2CPayload.TYPE,
                CompanionPayloads.CompanionRosterS2CPayload.CODEC,
                CompanionNetworking::handleRosterS2C
        );
        registrar.playToClient(
                CompanionPayloads.CompanionEventS2CPayload.TYPE,
                CompanionPayloads.CompanionEventS2CPayload.CODEC,
                CompanionNetworking::handleEventS2C
        );
        registrar.playToClient(
                CompanionPayloads.CompanionVoiceUtteranceS2CPayload.TYPE,
                CompanionPayloads.CompanionVoiceUtteranceS2CPayload.CODEC,
                CompanionNetworking::handleVoiceUtteranceS2C
        );
        registrar.playToClient(
                CompanionPovPayloads.PovCaptureRequestPayload.TYPE,
                CompanionPovPayloads.PovCaptureRequestPayload.CODEC,
                CompanionNetworking::handlePovCaptureRequestS2C
        );
        registrar.playToClient(
                CompanionPovPayloads.PovStreamConfigPayload.TYPE,
                CompanionPovPayloads.PovStreamConfigPayload.CODEC,
                CompanionNetworking::handlePovStreamConfigS2C
        );
        LOG.info("[oalgomind] Registered companion network payloads (protocol v{})",
                CompanionPayloads.PROTOCOL_VERSION);
    }

    public static void markRosterDirty() {
        ROSTER_DIRTY.set(true);
    }

    public static boolean consumeRosterDirty() {
        return ROSTER_DIRTY.getAndSet(false);
    }

    public static long skippedUnchangedRosterSyncs() {
        return SKIPPED_UNCHANGED_ROSTER_SYNCS.get();
    }

    public static long deltaRosterSyncsSent() {
        return DELTA_ROSTER_SYNCS_SENT.get();
    }

    public static long fullRosterSyncsSent() {
        return FULL_ROSTER_SYNCS_SENT.get();
    }

    public static void clearSyncStateForPlayer(UUID playerUuid) {
        if (playerUuid != null) {
            PLAYER_SYNC_STATES.remove(playerUuid);
        }
    }

    // -------------------------------------------------------------------------
    // Server-side C2S handlers
    // -------------------------------------------------------------------------

    private static void handleActionC2S(CompanionPayloads.CompanionActionC2SPayload payload, IPayloadContext ctx) {
        ctx.enqueueWork(() -> {
            if (!(ctx.player() instanceof ServerPlayer player)) {
                return;
            }
            String reqId = payload.requestId() != null ? payload.requestId() : "";
            JsonObject result;
            try {
                JsonObject actionObj = parseJsonObject(payload.actionJson());
                result = CompanionRpcHandler.handleServerAction(player, actionObj);
            } catch (Throwable t) {
                LOG.warn("[oalgomind] C2S companion action failed for {}: {}",
                        player.getName().getString(), t.getMessage());
                result = JsonUtil.err("ACTION_FAILED",
                        t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName());
            }
            sendToPlayer(player, new CompanionPayloads.CompanionResponseS2CPayload(reqId, result.toString()));
            if (consumeRosterDirty()) {
                pushRosterToPlayerInternal(player, false);
            }
        });
    }

    private static void handleVoiceChunkC2S(CompanionPayloads.CompanionVoiceChunkC2SPayload payload, IPayloadContext ctx) {
        ctx.enqueueWork(() -> {
            if (!(ctx.player() instanceof ServerPlayer player)) {
                return;
            }
            String reqId = payload.requestId() != null ? payload.requestId() : "";
            if (!CompanionManager.isAuthorizedForAi(player)) {
                sendVoiceError(player, reqId, "OP_REQUIRED", "OP permission required to use OalgoMind");
                return;
            }
            MinecraftServer server = player.level().getServer();
            UUID companionUuid = tryParseUuid(payload.companionUuid());
            if (companionUuid == null) {
                sendVoiceError(player, reqId, "INVALID_UUID", "Invalid companion UUID");
                return;
            }
            CompanionManager manager = CompanionManager.get(server);
            Optional<OalgoCompanionEntity> targetOpt = manager.findByUuid(companionUuid);
            if (targetOpt.isEmpty()) {
                sendVoiceError(player, reqId, "NOT_FOUND", "Companion not found: " + companionUuid);
                return;
            }
            OalgoCompanionEntity companion = targetOpt.get();
            boolean isOp = CompanionManager.isOp(player);
            CompanionRpcHandler.PermissionDecision perm = CompanionRpcHandler.checkPermission(
                    server.isSingleplayer(),
                    isOp,
                    player.getUUID(),
                    companion.getOwnerUuid(),
                    false,
                    true,
                    CompanionManager.isOpOnly()
            );
            if (!perm.allowed()) {
                sendVoiceError(player, reqId, perm.code(), perm.reason());
                return;
            }
            if (!CompanionPayloads.isValidVoiceChunkRange(payload.chunkIndex(), payload.totalChunks())) {
                sendVoiceError(player, reqId, "INVALID_CHUNK_RANGE",
                        "Voice chunk bounds invalid (max " + CompanionPayloads.MAX_VOICE_CHUNKS + " chunks)");
                return;
            }
            if (payload.data().length > CompanionPayloads.MAX_VOICE_CHUNK_BYTES) {
                sendVoiceError(player, reqId, "CHUNK_TOO_LARGE", "Voice chunk exceeds 32 KiB limit");
                return;
            }
            JsonObject result = CompanionVoiceManager.getInstance().acceptUploadChunk(
                    reqId,
                    companionUuid,
                    payload.chunkIndex(),
                    payload.totalChunks(),
                    payload.data(),
                    payload.format(),
                    payload.label(),
                    payload.interrupt()
            );
            if (payload.chunkIndex() >= payload.totalChunks() - 1 || !JsonUtil.getBool(result, "ok", true)) {
                sendToPlayer(player, new CompanionPayloads.CompanionResponseS2CPayload(reqId, result.toString()));
            }
        });
    }

    private static void sendVoiceError(ServerPlayer player, String reqId, String code, String msg) {
        JsonObject err = JsonUtil.err(code, msg);
        sendToPlayer(player, new CompanionPayloads.CompanionResponseS2CPayload(reqId, err.toString()));
    }

    private static void handleFbxCatalogSyncC2S(CompanionPayloads.FbxCatalogSyncPayload payload, IPayloadContext ctx) {
        ctx.enqueueWork(() -> {
            if (!(ctx.player() instanceof ServerPlayer player)) {
                return;
            }
            if (!CompanionManager.isAuthorizedForAi(player)) {
                return;
            }
            MinecraftServer server = player.level().getServer();
            boolean isOp = CompanionManager.isOp(player);
            boolean singleplayer = server != null && server.isSingleplayer();
            String normModel = CompanionProfile.normalizeFbxModel(payload.modelKey());
            boolean ownsModel = singleplayer;
            if (!ownsModel && server != null) {
                CompanionManager manager = CompanionManager.get(server);
                if (manager != null) {
                    for (OalgoCompanionEntity comp : manager.list(player, false)) {
                        if (normModel.equalsIgnoreCase(comp.getFbxModel())) {
                            ownsModel = true;
                            break;
                        }
                    }
                }
            }
            Optional<FbxModelCatalogReader.SyncedCatalog> existing =
                    FbxModelCatalogReader.getSyncedCatalogEntry(normModel);
            boolean existingUploaderOnline = existing.isPresent()
                    && existing.get().uploaderUuid() != null
                    && !existing.get().uploaderUuid().equals(player.getUUID())
                    && server != null
                    && server.getPlayerList().getPlayer(existing.get().uploaderUuid()) != null;

            boolean accepted = acceptCatalogSync(
                    player.getUUID(),
                    isOp,
                    ownsModel,
                    existingUploaderOnline,
                    normModel,
                    payload.catalogJson(),
                    System.currentTimeMillis()
            );
            if (accepted) {
                FbxModelCatalogReader.getSyncedCatalog(normModel).ifPresent(cat ->
                        LOG.debug("[oalgomind] Synced C2S FBX catalog for '{}' from {} (items={}, sets={})",
                                normModel, player.getName().getString(), cat.items().size(), cat.outfitSets().size()));
            }
        });
    }

    /**
     * Pure-Java server-side admission gate for {@link CompanionPayloads.FbxCatalogSyncPayload}.
     * Enforces model normalization, 32 KiB UTF-8 cap, per-player rate limiting, authoritative disk
     * precedence, and anti-poisoning ownership checks.
     */
    public static boolean acceptCatalogSync(
            UUID playerUuid,
            boolean isOp,
            boolean ownsModel,
            boolean existingUploaderOnline,
            String modelKey,
            String catalogJson,
            long nowMs
    ) {
        if (playerUuid == null || catalogJson == null || catalogJson.isBlank()) {
            return false;
        }
        String normModel = CompanionProfile.normalizeFbxModel(modelKey);
        if (normModel.isEmpty() || CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(normModel)) {
            return false;
        }
        if (CompanionPayloads.utf8ByteLength(catalogJson) > CompanionPayloads.MAX_CATALOG_JSON_BYTES) {
            return false;
        }
        if (!allowCatalogSyncRate(playerUuid, nowMs)) {
            return false;
        }
        // Server-local disk catalog is always authoritative when present.
        if (FbxModelCatalogReader.resolveSettingsFile(normModel).isPresent()) {
            return false;
        }
        // Anti-poisoning: do not let a third party overwrite another online player's synced catalog
        // unless the sender is OP or owns an active companion using this model.
        if (existingUploaderOnline && !isOp && !ownsModel) {
            return false;
        }
        return FbxModelCatalogReader.putSyncedCatalog(normModel, catalogJson, playerUuid);
    }

    private static boolean allowCatalogSyncRate(UUID playerUuid, long nowMs) {
        if (CATALOG_SYNC_RATES.size() > 512) {
            CATALOG_SYNC_RATES.entrySet().removeIf(e -> nowMs - e.getValue().windowStartMs > CATALOG_SYNC_WINDOW_MS);
        }
        CatalogSyncRateState state = CATALOG_SYNC_RATES.computeIfAbsent(
                playerUuid, k -> new CatalogSyncRateState(nowMs));
        synchronized (state) {
            if (nowMs - state.windowStartMs >= CATALOG_SYNC_WINDOW_MS) {
                state.windowStartMs = nowMs;
                state.count = 0;
            }
            if (state.count >= MAX_CATALOG_SYNCS_PER_MINUTE) {
                return false;
            }
            state.count++;
            return true;
        }
    }

    public static void sendFbxCatalogSync(String modelKey, String catalogJson) {
        if (!isClientDist() || modelKey == null || modelKey.isBlank() || catalogJson == null || catalogJson.isBlank()) {
            return;
        }
        try {
            sendToServer(new CompanionPayloads.FbxCatalogSyncPayload(modelKey, catalogJson));
        } catch (Throwable t) {
            LOG.debug("[oalgomind] Failed to send FbxCatalogSyncPayload for {}: {}", modelKey, t.getMessage());
        }
    }

    /**
     * Pure-Java OP/singleplayer admission policy for C2S POV frame chunk uploads.
     */
    public static boolean isAuthorizedForPovUpload(boolean isSingleplayer, boolean isOp) {
        return isSingleplayer || isOp;
    }

    private static void handlePovFrameChunkC2S(
            CompanionPovPayloads.PovFrameChunkPayload payload,
            IPayloadContext ctx
    ) {
        ctx.enqueueWork(() -> {
            if (!(ctx.player() instanceof ServerPlayer player)) {
                return;
            }
            MinecraftServer server = player.level() != null ? player.level().getServer() : null;
            boolean isSingleplayer = server != null && server.isSingleplayer();
            boolean isOp = CompanionManager.isOp(player);
            if (!isAuthorizedForPovUpload(isSingleplayer, isOp)) {
                LOG.debug("[oalgomind] Rejected C2S POV frame chunk from non-OP player {}",
                        player.getName().getString());
                return;
            }
            if (!CompanionPovPayloads.isValidChunkRange(payload.chunkIndex(), payload.totalChunks())
                    || payload.data().length > CompanionPovPayloads.MAX_CHUNK_BYTES) {
                return;
            }
            invokeFrameBusAcceptChunk(player.getUUID(), payload);
        });
    }

    public static void sendPovFrameChunk(CompanionPovPayloads.PovFrameChunkPayload chunk) {
        if (!isClientDist() || chunk == null) {
            return;
        }
        try {
            sendToServer(chunk);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] Failed to send PovFrameChunkPayload: {}", t.getMessage());
        }
    }

    // -------------------------------------------------------------------------
    // Server -> Client push helpers (delta-only state sync + zero-copy reuse)
    // -------------------------------------------------------------------------

    public static void sendToPlayer(ServerPlayer player, CustomPacketPayload payload) {
        if (player == null || payload == null) {
            return;
        }
        try {
            PacketDistributor.sendToPlayer(player, payload);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] Failed to send {} to {}: {}",
                    payload.type().id(), player.getName().getString(), t.getMessage());
        }
    }

    public static void sendPovCaptureRequest(
            ServerPlayer player,
            CompanionPovPayloads.PovCaptureRequestPayload request
    ) {
        if (player == null || request == null) {
            return;
        }
        sendToPlayer(player, request);
    }

    public static void sendPovStreamConfig(
            ServerPlayer player,
            CompanionPovPayloads.PovStreamConfigPayload config
    ) {
        if (player == null || config == null) {
            return;
        }
        sendToPlayer(player, config);
    }

    public static void pushOpenHub(ServerPlayer player) {
        if (!CompanionManager.isAuthorizedForAi(player)) {
            return;
        }
        sendToPlayer(player, new CompanionPayloads.CompanionEventS2CPayload("companion.open_hub", EMPTY_JSON_OBJECT));
    }

    /**
     * Pushes a guaranteed full roster + voice baseline snapshot to {@code player} (e.g. on login,
     * dimension change, or explicit command) and seeds their per-player delta tracker so subsequent
     * periodic broadcasts skip unchanged fields and unchanged packets.
     */
    public static void pushRosterToPlayer(ServerPlayer player) {
        pushRosterToPlayerInternal(player, true);
    }

    private static void pushRosterToPlayerInternal(ServerPlayer player, boolean forceFull) {
        if (player == null || !CompanionManager.isAuthorizedForAi(player)) {
            return;
        }
        MinecraftServer server = player.level().getServer();
        if (server == null) {
            return;
        }
        CompanionManager manager = CompanionManager.get(server);
        List<OalgoCompanionEntity> visible = manager.list(player, CompanionManager.isOp(player));
        List<CompanionSyncState> states = new ArrayList<>(visible.size());
        for (int i = 0; i < visible.size(); i++) {
            states.add(CompanionSyncState.fromEntity(visible.get(i), player));
        }
        String voiceJson = buildVoiceStatusForPlayer(player.getUUID()).toString();
        dispatchDeltaSyncForPlayer(player, states, voiceJson, forceFull);
    }

    public static void pushOpenRadial(ServerPlayer player, OalgoCompanionEntity companion) {
        if (player == null || companion == null || !CompanionManager.isAuthorizedForAi(player)) {
            return;
        }
        String uuid = companion.getStringUUID();
        StringBuilder sb = new StringBuilder(160);
        sb.append("{\"target\":");
        appendJsonString(sb, uuid);
        sb.append(",\"uuid\":");
        appendJsonString(sb, uuid);
        sb.append(",\"name\":");
        appendJsonString(sb, companion.getCompanionName());
        sb.append(",\"fbxModel\":");
        appendJsonString(sb, companion.getFbxModel());
        sb.append('}');
        sendToPlayer(player, new CompanionPayloads.CompanionEventS2CPayload("companion.open_radial", sb.toString()));
    }

    /**
     * Periodic and dirty-triggered roster broadcast across all authorized online players.
     *
     * <p>Extracts companion state and base voice status once per tick (avoiding per-player
     * {@code toSnapshotJson()} and {@code statusJson()} rebuilds), computes per-player delta-only
     * payloads skipping unchanged mood/task/expression/gaze/avatar/spatial/voice fields, and skips
     * sending packets altogether when nothing changed.
     */
    public static void pushRosterToAllOwners(MinecraftServer server) {
        if (server == null) {
            return;
        }
        List<ServerPlayer> players = server.getPlayerList().getPlayers();
        if (players.isEmpty()) {
            if (!PLAYER_SYNC_STATES.isEmpty()) {
                PLAYER_SYNC_STATES.clear();
            }
            return;
        }

        List<ServerPlayer> authorized = null;
        for (int i = 0; i < players.size(); i++) {
            ServerPlayer player = players.get(i);
            if (CompanionManager.isAuthorizedForAi(player)) {
                if (authorized == null) {
                    authorized = new ArrayList<>(players.size() - i);
                }
                authorized.add(player);
            }
        }
        if (authorized == null) {
            return;
        }

        // Evict sync states belonging to disconnected players so long-running servers never leak.
        if (PLAYER_SYNC_STATES.size() > authorized.size()) {
            pruneDisconnectedSyncStates(server);
        }

        CompanionManager manager = CompanionManager.get(server);
        CompanionVoiceManager vm = CompanionVoiceManager.getInstance();
        JsonObject sharedBaseVoice = buildBaseVoiceStatusJson(vm);
        String voiceNotMutedJson = null;
        String voiceMutedJson = null;

        // Share viewer-independent companion state extraction across multiple authorized players.
        Map<UUID, CompanionSyncState> baseStateCache = authorized.size() > 1 ? new HashMap<>() : null;

        for (int i = 0; i < authorized.size(); i++) {
            ServerPlayer player = authorized.get(i);
            boolean isOp = CompanionManager.isOp(player);
            List<OalgoCompanionEntity> visible = manager.list(player, isOp);
            List<CompanionSyncState> states = new ArrayList<>(visible.size());
            for (int j = 0; j < visible.size(); j++) {
                OalgoCompanionEntity comp = visible.get(j);
                if (baseStateCache != null) {
                    CompanionSyncState base = baseStateCache.get(comp.getUUID());
                    if (base == null) {
                        base = CompanionSyncState.fromEntity(comp, null);
                        baseStateCache.put(comp.getUUID(), base);
                    }
                    double dist = comp.level() == player.level()
                            ? Math.sqrt(comp.distanceToSqr(player))
                            : -1.0;
                    states.add(base.withDistance(dist));
                } else {
                    states.add(CompanionSyncState.fromEntity(comp, player));
                }
            }

            boolean mutedByMe = vm.isMuted(player.getUUID());
            String voiceJson;
            if (mutedByMe) {
                if (voiceMutedJson == null) {
                    voiceMutedJson = serializeVoiceStatusWithMuted(sharedBaseVoice, true);
                }
                voiceJson = voiceMutedJson;
            } else {
                if (voiceNotMutedJson == null) {
                    voiceNotMutedJson = serializeVoiceStatusWithMuted(sharedBaseVoice, false);
                }
                voiceJson = voiceNotMutedJson;
            }

            dispatchDeltaSyncForPlayer(player, states, voiceJson, false);
        }
    }

    private static void dispatchDeltaSyncForPlayer(
            ServerPlayer player,
            List<CompanionSyncState> currentCompanions,
            String currentVoiceStatusJson,
            boolean forceFull
    ) {
        UUID playerUuid = player.getUUID();
        PlayerSyncState existing = PLAYER_SYNC_STATES.get(playerUuid);
        boolean effectiveFull = forceFull || existing == null || existing.playerRef.get() != player;
        RosterDeltaPacket delta = computePlayerSyncDeltaInternal(
                playerUuid, player, currentCompanions, currentVoiceStatusJson, effectiveFull);
        if (!delta.hasChanges()) {
            SKIPPED_UNCHANGED_ROSTER_SYNCS.incrementAndGet();
            return;
        }
        if (delta.fullSync()) {
            FULL_ROSTER_SYNCS_SENT.incrementAndGet();
        } else {
            DELTA_ROSTER_SYNCS_SENT.incrementAndGet();
        }
        sendToPlayer(player, new CompanionPayloads.CompanionRosterS2CPayload(
                delta.rosterJson(),
                delta.voiceStatusJson()
        ));
    }

    /**
     * Pure-Java delta-only roster &amp; voice state packet builder for a specific player UUID.
     *
     * <p>When {@code forceFull} is {@code false} and a prior baseline exists for {@code playerUuid},
     * emits ONLY changed fields per companion (omitting unchanged mood, task, expression, gaze,
     * avatar, spatial, vitals, and voice fields) and omits unchanged roster or voice halves. When
     * nothing changed at all, returns {@link RosterDeltaPacket#UNCHANGED} so callers skip sending
     * any packet.
     */
    public static RosterDeltaPacket computePlayerSyncDelta(
            UUID playerUuid,
            List<CompanionSyncState> currentCompanions,
            String currentVoiceStatusJson,
            boolean forceFull
    ) {
        return computePlayerSyncDeltaInternal(playerUuid, null, currentCompanions, currentVoiceStatusJson, forceFull);
    }

    private static RosterDeltaPacket computePlayerSyncDeltaInternal(
            UUID playerUuid,
            ServerPlayer player,
            List<CompanionSyncState> currentCompanions,
            String currentVoiceStatusJson,
            boolean forceFull
    ) {
        if (playerUuid == null) {
            return RosterDeltaPacket.UNCHANGED;
        }
        List<CompanionSyncState> safeList = currentCompanions != null ? currentCompanions : List.of();
        String safeVoice = currentVoiceStatusJson != null ? currentVoiceStatusJson : "";

        if (PLAYER_SYNC_STATES.size() > MAX_TRACKED_PLAYER_SYNC_STATES && !PLAYER_SYNC_STATES.containsKey(playerUuid)) {
            PLAYER_SYNC_STATES.clear();
        }

        PlayerSyncState state = PLAYER_SYNC_STATES.computeIfAbsent(playerUuid, k -> new PlayerSyncState(player));
        synchronized (state) {
            boolean sendFull = forceFull || !state.initialized || (player != null && state.playerRef.get() != player);
            if (player != null && state.playerRef.get() != player) {
                state.playerRef = new WeakReference<>(player);
            }

            if (sendFull) {
                String fullRosterJson = serializeFullRosterArray(safeList);
                state.lastCompanions.clear();
                for (int i = 0; i < safeList.size(); i++) {
                    CompanionSyncState cur = safeList.get(i);
                    state.lastCompanions.put(cur.uuid(), cur);
                }
                state.lastVoiceStatusJson = safeVoice;
                state.initialized = true;
                return new RosterDeltaPacket(fullRosterJson, safeVoice, true, true);
            }

            // Compute delta roster JSON skipping all unchanged companions and all unchanged fields.
            String deltaRosterJson = computeDeltaRosterJsonLocked(state.lastCompanions, safeList);
            String wireVoiceJson = safeVoice.equals(state.lastVoiceStatusJson) ? "" : safeVoice;

            if (deltaRosterJson.isEmpty() && wireVoiceJson.isEmpty()) {
                return RosterDeltaPacket.UNCHANGED;
            }

            if (!deltaRosterJson.isEmpty()) {
                state.lastCompanions.clear();
                for (int i = 0; i < safeList.size(); i++) {
                    CompanionSyncState cur = safeList.get(i);
                    state.lastCompanions.put(cur.uuid(), cur);
                }
            }
            if (!wireVoiceJson.isEmpty()) {
                state.lastVoiceStatusJson = safeVoice;
            }
            return new RosterDeltaPacket(deltaRosterJson, wireVoiceJson, false, true);
        }
    }

    private static String computeDeltaRosterJsonLocked(
            Map<String, CompanionSyncState> prevByUuid,
            List<CompanionSyncState> currentList
    ) {
        if (currentList.isEmpty()) {
            return prevByUuid.isEmpty() ? "" : EMPTY_JSON_ARRAY;
        }

        // Fast check for removed companion UUIDs without allocating a set when sizes & keys match.
        List<String> removed = null;
        if (!prevByUuid.isEmpty()) {
            for (String prevUuid : prevByUuid.keySet()) {
                if (!containsUuid(currentList, prevUuid)) {
                    if (removed == null) {
                        removed = new ArrayList<>(2);
                    }
                    removed.add(prevUuid);
                }
            }
        }

        StringBuilder updatesSb = null;
        int updateCount = 0;
        for (int i = 0; i < currentList.size(); i++) {
            CompanionSyncState cur = currentList.get(i);
            CompanionSyncState prev = prevByUuid.get(cur.uuid());
            if (prev == null) {
                if (updatesSb == null) {
                    updatesSb = new StringBuilder(Math.max(256, currentList.size() * 256));
                }
                if (updateCount++ > 0) {
                    updatesSb.append(',');
                }
                appendCompanionFullJson(updatesSb, cur, true);
            } else if (!prev.equals(cur)) {
                if (updatesSb == null) {
                    updatesSb = new StringBuilder(192);
                }
                int mark = updatesSb.length();
                if (updateCount > 0) {
                    updatesSb.append(',');
                }
                if (appendCompanionDeltaJson(updatesSb, prev, cur)) {
                    updateCount++;
                } else {
                    updatesSb.setLength(mark);
                }
            }
        }

        if (updateCount == 0 && removed == null) {
            return "";
        }

        int estCap = 32 + (updatesSb != null ? updatesSb.length() : 0) + (removed != null ? removed.size() * 40 : 0);
        StringBuilder out = new StringBuilder(estCap);
        out.append("{\"delta\":true");
        if (removed != null && !removed.isEmpty()) {
            out.append(",\"removed\":[");
            for (int i = 0; i < removed.size(); i++) {
                if (i > 0) {
                    out.append(',');
                }
                appendJsonString(out, removed.get(i));
            }
            out.append(']');
        }
        if (updatesSb != null && updateCount > 0) {
            out.append(",\"updates\":[").append(updatesSb).append(']');
        }
        out.append('}');
        return out.toString();
    }

    private static boolean containsUuid(List<CompanionSyncState> list, String uuid) {
        for (int i = 0; i < list.size(); i++) {
            if (uuid.equals(list.get(i).uuid())) {
                return true;
            }
        }
        return false;
    }

    private static String serializeFullRosterArray(List<CompanionSyncState> list) {
        if (list.isEmpty()) {
            return EMPTY_JSON_ARRAY;
        }
        StringBuilder sb = new StringBuilder(list.size() * 512 + 16);
        sb.append('[');
        for (int i = 0; i < list.size(); i++) {
            if (i > 0) {
                sb.append(',');
            }
            appendCompanionFullJson(sb, list.get(i), false);
        }
        sb.append(']');
        return sb.toString();
    }

    private static void appendCompanionFullJson(StringBuilder sb, CompanionSyncState s, boolean includeFullMarker) {
        sb.append('{');
        if (includeFullMarker) {
            sb.append("\"full\":true,");
        }
        sb.append("\"uuid\":");
        appendJsonString(sb, s.uuid());
        sb.append(",\"name\":");
        appendJsonString(sb, s.name());
        sb.append(",\"role\":");
        appendJsonString(sb, s.role());
        sb.append(",\"skinId\":");
        appendJsonString(sb, s.skinId());
        sb.append(",\"slim\":").append(s.slim());
        sb.append(",\"aiMode\":");
        appendJsonString(sb, s.aiMode());
        sb.append(",\"statusText\":");
        appendJsonString(sb, s.statusText());
        sb.append(",\"activeTask\":");
        appendJsonString(sb, s.activeTask());
        sb.append(",\"mood\":");
        appendJsonString(sb, s.mood());
        sb.append(",\"health\":").append(s.health());
        sb.append(",\"maxHealth\":").append(s.maxHealth());
        sb.append(",\"foodLevel\":").append(s.foodLevel());
        sb.append(",\"distance\":").append(s.distance());
        sb.append(",\"x\":").append(s.x());
        sb.append(",\"y\":").append(s.y());
        sb.append(",\"z\":").append(s.z());
        sb.append(",\"yaw\":").append(s.yaw());
        sb.append(",\"pitch\":").append(s.pitch());
        sb.append(",\"dimension\":");
        appendJsonString(sb, s.dimension());
        sb.append(",\"speaking\":").append(s.speaking());
        sb.append(",\"voiceHearing\":").append(s.voiceHearing());
        sb.append(",\"lastMessage\":");
        appendJsonString(sb, s.lastMessage());
        sb.append(",\"ownerName\":");
        appendJsonString(sb, s.ownerName());
        sb.append(",\"fbxModel\":");
        appendJsonString(sb, s.fbxModel());
        sb.append(",\"fbxPose\":");
        appendJsonString(sb, s.fbxPose());
        sb.append(",\"fbxMenuJson\":");
        appendJsonString(sb, s.fbxMenuJson());
        sb.append(",\"fbxGoGoLocoJson\":");
        appendJsonString(sb, s.fbxGoGoLocoJson());
        sb.append(",\"expressionWeightsJson\":");
        appendJsonString(sb, s.expressionWeightsJson());
        sb.append(",\"animationJson\":");
        appendJsonString(sb, s.animationJson());
        sb.append(",\"gazeYaw\":").append(s.gazeYaw());
        sb.append(",\"gazePitch\":").append(s.gazePitch());
        sb.append(",\"gazePriority\":");
        appendJsonString(sb, s.gazePriority());
        sb.append(",\"voiceProfileJson\":");
        appendJsonString(sb, s.voiceProfileJson());
        sb.append('}');
    }

    private static boolean appendCompanionDeltaJson(
            StringBuilder sb,
            CompanionSyncState prev,
            CompanionSyncState cur
    ) {
        int startLen = sb.length();
        sb.append("{\"uuid\":");
        appendJsonString(sb, cur.uuid());
        boolean changed = false;

        if (!prev.name().equals(cur.name())) {
            sb.append(",\"name\":");
            appendJsonString(sb, cur.name());
            changed = true;
        }
        if (!prev.role().equals(cur.role())) {
            sb.append(",\"role\":");
            appendJsonString(sb, cur.role());
            changed = true;
        }
        if (!prev.skinId().equals(cur.skinId())) {
            sb.append(",\"skinId\":");
            appendJsonString(sb, cur.skinId());
            changed = true;
        }
        if (prev.slim() != cur.slim()) {
            sb.append(",\"slim\":").append(cur.slim());
            changed = true;
        }
        if (!prev.aiMode().equals(cur.aiMode())) {
            sb.append(",\"aiMode\":");
            appendJsonString(sb, cur.aiMode());
            changed = true;
        }
        if (!prev.statusText().equals(cur.statusText())) {
            sb.append(",\"statusText\":");
            appendJsonString(sb, cur.statusText());
            changed = true;
        }
        if (!prev.activeTask().equals(cur.activeTask())) {
            sb.append(",\"activeTask\":");
            appendJsonString(sb, cur.activeTask());
            changed = true;
        }
        if (!prev.mood().equals(cur.mood())) {
            sb.append(",\"mood\":");
            appendJsonString(sb, cur.mood());
            changed = true;
        }
        if (Float.floatToRawIntBits(prev.health()) != Float.floatToRawIntBits(cur.health())) {
            sb.append(",\"health\":").append(cur.health());
            changed = true;
        }
        if (Float.floatToRawIntBits(prev.maxHealth()) != Float.floatToRawIntBits(cur.maxHealth())) {
            sb.append(",\"maxHealth\":").append(cur.maxHealth());
            changed = true;
        }
        if (prev.foodLevel() != cur.foodLevel()) {
            sb.append(",\"foodLevel\":").append(cur.foodLevel());
            changed = true;
        }
        if (Double.doubleToRawLongBits(prev.distance()) != Double.doubleToRawLongBits(cur.distance())) {
            sb.append(",\"distance\":").append(cur.distance());
            changed = true;
        }
        if (Double.doubleToRawLongBits(prev.x()) != Double.doubleToRawLongBits(cur.x())) {
            sb.append(",\"x\":").append(cur.x());
            changed = true;
        }
        if (Double.doubleToRawLongBits(prev.y()) != Double.doubleToRawLongBits(cur.y())) {
            sb.append(",\"y\":").append(cur.y());
            changed = true;
        }
        if (Double.doubleToRawLongBits(prev.z()) != Double.doubleToRawLongBits(cur.z())) {
            sb.append(",\"z\":").append(cur.z());
            changed = true;
        }
        if (Float.floatToRawIntBits(prev.yaw()) != Float.floatToRawIntBits(cur.yaw())) {
            sb.append(",\"yaw\":").append(cur.yaw());
            changed = true;
        }
        if (Float.floatToRawIntBits(prev.pitch()) != Float.floatToRawIntBits(cur.pitch())) {
            sb.append(",\"pitch\":").append(cur.pitch());
            changed = true;
        }
        if (!prev.dimension().equals(cur.dimension())) {
            sb.append(",\"dimension\":");
            appendJsonString(sb, cur.dimension());
            changed = true;
        }
        if (prev.speaking() != cur.speaking()) {
            sb.append(",\"speaking\":").append(cur.speaking());
            changed = true;
        }
        if (prev.voiceHearing() != cur.voiceHearing()) {
            sb.append(",\"voiceHearing\":").append(cur.voiceHearing());
            changed = true;
        }
        if (!prev.lastMessage().equals(cur.lastMessage())) {
            sb.append(",\"lastMessage\":");
            appendJsonString(sb, cur.lastMessage());
            changed = true;
        }
        if (!prev.ownerName().equals(cur.ownerName())) {
            sb.append(",\"ownerName\":");
            appendJsonString(sb, cur.ownerName());
            changed = true;
        }
        if (!prev.fbxModel().equals(cur.fbxModel())) {
            sb.append(",\"fbxModel\":");
            appendJsonString(sb, cur.fbxModel());
            changed = true;
        }
        if (!prev.fbxPose().equals(cur.fbxPose())) {
            sb.append(",\"fbxPose\":");
            appendJsonString(sb, cur.fbxPose());
            changed = true;
        }
        if (!prev.fbxMenuJson().equals(cur.fbxMenuJson())) {
            sb.append(",\"fbxMenuJson\":");
            appendJsonString(sb, cur.fbxMenuJson());
            changed = true;
        }
        if (!prev.fbxGoGoLocoJson().equals(cur.fbxGoGoLocoJson())) {
            sb.append(",\"fbxGoGoLocoJson\":");
            appendJsonString(sb, cur.fbxGoGoLocoJson());
            changed = true;
        }
        if (!prev.expressionWeightsJson().equals(cur.expressionWeightsJson())) {
            sb.append(",\"expressionWeightsJson\":");
            appendJsonString(sb, cur.expressionWeightsJson());
            changed = true;
        }
        if (!prev.animationJson().equals(cur.animationJson())) {
            sb.append(",\"animationJson\":");
            appendJsonString(sb, cur.animationJson());
            changed = true;
        }
        if (Float.floatToRawIntBits(prev.gazeYaw()) != Float.floatToRawIntBits(cur.gazeYaw())) {
            sb.append(",\"gazeYaw\":").append(cur.gazeYaw());
            changed = true;
        }
        if (Float.floatToRawIntBits(prev.gazePitch()) != Float.floatToRawIntBits(cur.gazePitch())) {
            sb.append(",\"gazePitch\":").append(cur.gazePitch());
            changed = true;
        }
        if (!prev.gazePriority().equals(cur.gazePriority())) {
            sb.append(",\"gazePriority\":");
            appendJsonString(sb, cur.gazePriority());
            changed = true;
        }
        if (!prev.voiceProfileJson().equals(cur.voiceProfileJson())) {
            sb.append(",\"voiceProfileJson\":");
            appendJsonString(sb, cur.voiceProfileJson());
            changed = true;
        }

        if (!changed) {
            sb.setLength(startLen);
            return false;
        }
        sb.append('}');
        return true;
    }

    private static void pruneDisconnectedSyncStates(MinecraftServer server) {
        var playerList = server.getPlayerList();
        PLAYER_SYNC_STATES.keySet().removeIf(uuid -> playerList.getPlayer(uuid) == null);
    }

    public static void pushEventToOwners(
            MinecraftServer server,
            UUID ownerUuid,
            String topic,
            JsonObject eventJson
    ) {
        if (server == null || topic == null || topic.isBlank()) {
            return;
        }
        List<ServerPlayer> players = server.getPlayerList().getPlayers();
        if (players.isEmpty()) {
            return;
        }
        CompanionPayloads.CompanionEventS2CPayload payload = null;
        for (int i = 0; i < players.size(); i++) {
            ServerPlayer player = players.get(i);
            if (!CompanionManager.isAuthorizedForAi(player)) {
                continue;
            }
            if (ownerUuid == null || ownerUuid.equals(player.getUUID()) || CompanionManager.isOp(player)) {
                if (payload == null) {
                    String serialized = eventJson != null ? eventJson.toString() : EMPTY_JSON_OBJECT;
                    payload = new CompanionPayloads.CompanionEventS2CPayload(topic, serialized);
                }
                sendToPlayer(player, payload);
            }
        }
    }

    public static void pushVoiceHeardMetaToOwners(
            MinecraftServer server,
            VoiceUtteranceBuffer.CompletedUtterance utterance,
            JsonObject meta
    ) {
        if (server == null || utterance == null || meta == null) {
            return;
        }
        List<ServerPlayer> targets = resolveUtteranceRecipients(server, utterance);
        if (targets.isEmpty()) {
            return;
        }
        CompanionPayloads.CompanionEventS2CPayload payload =
                new CompanionPayloads.CompanionEventS2CPayload("companion.voice_heard", meta.toString());
        for (int i = 0; i < targets.size(); i++) {
            sendToPlayer(targets.get(i), payload);
        }
    }

    private static List<ServerPlayer> resolveUtteranceRecipients(
            MinecraftServer server,
            VoiceUtteranceBuffer.CompletedUtterance utterance
    ) {
        if (utterance.companionIds().isEmpty()) {
            return List.of();
        }
        List<ServerPlayer> online = server.getPlayerList().getPlayers();
        if (online.isEmpty()) {
            return List.of();
        }
        CompanionManager manager = CompanionManager.get(server);
        Set<UUID> recipientUuids = new HashSet<>(utterance.companionIds().size() * 2);
        for (UUID compId : utterance.companionIds()) {
            manager.findByUuid(compId).ifPresent(c -> {
                UUID owner = c.getOwnerUuid();
                if (owner != null) {
                    recipientUuids.add(owner);
                }
            });
        }
        if (recipientUuids.isEmpty()) {
            return List.of();
        }
        List<ServerPlayer> targets = null;
        for (int i = 0; i < online.size(); i++) {
            ServerPlayer player = online.get(i);
            if (!CompanionManager.isAuthorizedForAi(player)) {
                continue;
            }
            if (recipientUuids.contains(player.getUUID()) || CompanionManager.isOp(player)) {
                if (targets == null) {
                    targets = new ArrayList<>(online.size() - i);
                }
                targets.add(player);
            }
        }
        return targets != null ? targets : List.of();
    }

    public static void pushUtteranceToOwners(
            MinecraftServer server,
            VoiceUtteranceBuffer.CompletedUtterance utterance
    ) {
        if (server == null || utterance == null) {
            return;
        }
        byte[] wav = utterance.wav16k();
        if (wav == null || wav.length == 0 || wav.length > PcmWavCodec.MAX_AUDIO_BYTES) {
            return;
        }
        List<ServerPlayer> targets = resolveUtteranceRecipients(server, utterance);
        if (targets.isEmpty()) {
            return;
        }

        String metaStr = CompanionVoiceManager.utteranceToMetaJson(utterance).toString();
        int chunkSize = CompanionPayloads.MAX_VOICE_CHUNK_BYTES;
        int totalChunks = (wav.length + chunkSize - 1) / chunkSize;
        for (int i = 0; i < totalChunks; i++) {
            int offset = i * chunkSize;
            int end = Math.min(wav.length, offset + chunkSize);
            byte[] slice = Arrays.copyOfRange(wav, offset, end);
            CompanionPayloads.CompanionVoiceUtteranceS2CPayload pkt =
                    CompanionPayloads.createVoiceUtteranceOwned(
                            utterance.utteranceId(),
                            i,
                            totalChunks,
                            i == 0 ? metaStr : EMPTY_JSON_OBJECT,
                            slice
                    );
            for (int t = 0; t < targets.size(); t++) {
                sendToPlayer(targets.get(t), pkt);
            }
        }
    }

    private static JsonObject buildBaseVoiceStatusJson(CompanionVoiceManager vm) {
        // vm.statusJson() already allocates and returns a fresh JsonObject (no redundant deepCopy).
        JsonObject status = vm.statusJson();
        boolean hearingEnabled = JsonUtil.getBool(status, "hearing_enabled", vm.isHearingEnabled());
        int speakingCount = JsonUtil.getInt(status, "speaking_count", 0);
        int recentCount = JsonUtil.getInt(status, "recent_utterance_count", 0);
        boolean anyoneSpeaking = speakingCount > 0;
        String lastHeardSnippet = "";
        if (recentCount > 0) {
            List<VoiceUtteranceBuffer.CompletedUtterance> recent = vm.getRecentUtterances(1);
            if (!recent.isEmpty()) {
                VoiceUtteranceBuffer.CompletedUtterance first = recent.get(0);
                lastHeardSnippet = first.speakerName() + " (" + first.durationMs() + "ms)";
            }
        }

        // Emit camelCase aliases alongside CompanionVoiceManager snake_case keys for UI/MCP parity.
        status.addProperty("hearingEnabled", hearingEnabled);
        status.addProperty("hearingRadius", JsonUtil.getDouble(status, "hearing_radius", vm.getHearingRadius()));
        status.addProperty("voiceDistance", JsonUtil.getDouble(status, "voice_distance", vm.getVoiceDistance()));
        status.addProperty("allowGroupChat", JsonUtil.getBool(status, "allow_group_chat", vm.isAllowGroupChat()));
        status.addProperty("anyoneSpeaking", anyoneSpeaking);
        status.addProperty("activeSpeaker", anyoneSpeaking ? (speakingCount + " active") : "");
        status.addProperty("recentCount", recentCount);
        status.addProperty("lastHeardSnippet", lastHeardSnippet);
        return status;
    }

    private static String serializeVoiceStatusWithMuted(JsonObject sharedBase, boolean mutedByMe) {
        sharedBase.addProperty("mutedByMe", mutedByMe);
        sharedBase.addProperty("muted", mutedByMe);
        return sharedBase.toString();
    }

    public static JsonObject buildVoiceStatusForPlayer(UUID playerUuid) {
        CompanionVoiceManager vm = CompanionVoiceManager.getInstance();
        JsonObject status = buildBaseVoiceStatusJson(vm);
        boolean mutedByMe = playerUuid != null && vm.isMuted(playerUuid);
        status.addProperty("mutedByMe", mutedByMe);
        status.addProperty("muted", mutedByMe);
        return status;
    }

    // -------------------------------------------------------------------------
    // Client-side S2C handlers (zero net.minecraft.client.* imports!)
    // -------------------------------------------------------------------------

    private static void handleResponseS2C(CompanionPayloads.CompanionResponseS2CPayload payload, IPayloadContext ctx) {
        String reqId = payload.requestId();
        CompletableFuture<JsonObject> future = reqId != null ? PENDING_REQUESTS.remove(reqId) : null;
        JsonObject result = parseJsonObject(payload.resultJson());
        if (future != null) {
            future.complete(result);
        } else if (isClientDist()) {
            String msg = JsonUtil.getBool(result, "ok", false)
                    ? JsonUtil.getString(result, "message", JsonUtil.getString(result, "summary", "OK"))
                    : JsonUtil.getString(result, "error", "Error");
            if (msg != null && !msg.isBlank()) {
                setClientFeedback(msg);
            }
        }
    }

    private static void handleRosterS2C(CompanionPayloads.CompanionRosterS2CPayload payload, IPayloadContext ctx) {
        if (!isClientDist()) {
            return;
        }
        ctx.enqueueWork(() -> {
            ClientRosterApplyResult applied = applyClientRosterSync(
                    payload.rosterJson(),
                    payload.voiceStatusJson()
            );
            if (!applied.mergedRosterJson().isEmpty() || !applied.voiceStatusJson().isEmpty()) {
                invokeClientUpdateFromJson(applied.mergedRosterJson(), applied.voiceStatusJson());
            }
            if (applied.needsFullRefresh()) {
                invokeClientRequestRosterRefresh();
            }
        });
    }

    /**
     * Pure-Java client-side roster sync applicator supporting both legacy full JSON arrays/objects
     * and delta-only envelopes ({@code {"delta":true,"removed":[...],"updates":[...]}}).
     */
    public static ClientRosterApplyResult applyClientRosterSync(String rosterJson, String voiceStatusJson) {
        String safeVoice = voiceStatusJson != null ? voiceStatusJson : "";
        if (rosterJson == null || rosterJson.isBlank()) {
            return new ClientRosterApplyResult("", safeVoice, false, false);
        }
        String trimmed = rosterJson.trim();
        try {
            JsonElement root = JsonParser.parseString(trimmed);
            if (root.isJsonObject()) {
                JsonObject obj = root.getAsJsonObject();
                if (JsonUtil.getBool(obj, "delta", false)) {
                    boolean needsFull = false;
                    String mergedJson;
                    synchronized (CLIENT_ROSTER_CACHE) {
                        if (obj.has("removed") && obj.get("removed").isJsonArray()) {
                            JsonArray rem = obj.getAsJsonArray("removed");
                            for (int i = 0; i < rem.size(); i++) {
                                JsonElement el = rem.get(i);
                                if (el != null && el.isJsonPrimitive()) {
                                    CLIENT_ROSTER_CACHE.remove(el.getAsString());
                                }
                            }
                        }
                        if (obj.has("updates") && obj.get("updates").isJsonArray()) {
                            JsonArray updates = obj.getAsJsonArray("updates");
                            for (int i = 0; i < updates.size(); i++) {
                                JsonElement el = updates.get(i);
                                if (el == null || !el.isJsonObject()) {
                                    continue;
                                }
                                JsonObject upd = el.getAsJsonObject();
                                String uuid = JsonUtil.getString(upd, "uuid", "");
                                if (uuid.isEmpty()) {
                                    continue;
                                }
                                boolean isFullEntry = JsonUtil.getBool(upd, "full", false);
                                JsonObject existing = CLIENT_ROSTER_CACHE.get(uuid);
                                if (isFullEntry || existing == null) {
                                    upd.remove("full");
                                    CLIENT_ROSTER_CACHE.put(uuid, upd);
                                    if (!isFullEntry && existing == null) {
                                        needsFull = true;
                                    }
                                } else {
                                    for (Map.Entry<String, JsonElement> entry : upd.entrySet()) {
                                        String key = entry.getKey();
                                        if (!"full".equals(key)) {
                                            existing.add(key, entry.getValue());
                                        }
                                    }
                                }
                            }
                        }
                        mergedJson = serializeClientRosterCacheLocked();
                    }
                    return new ClientRosterApplyResult(mergedJson, safeVoice, true, needsFull);
                }
                // Full object wrapping companions/roster array.
                JsonArray arr = null;
                if (obj.has("companions") && obj.get("companions").isJsonArray()) {
                    arr = obj.getAsJsonArray("companions");
                } else if (obj.has("roster") && obj.get("roster").isJsonArray()) {
                    arr = obj.getAsJsonArray("roster");
                }
                if (arr != null) {
                    replaceClientRosterCache(arr);
                }
                return new ClientRosterApplyResult(trimmed, safeVoice, false, false);
            }
            if (root.isJsonArray()) {
                replaceClientRosterCache(root.getAsJsonArray());
                return new ClientRosterApplyResult(trimmed, safeVoice, false, false);
            }
        } catch (Throwable ignored) {
            // Fall through and let downstream client bridge safely ignore malformed packets.
        }
        return new ClientRosterApplyResult(trimmed, safeVoice, false, false);
    }

    private static void replaceClientRosterCache(JsonArray arr) {
        synchronized (CLIENT_ROSTER_CACHE) {
            CLIENT_ROSTER_CACHE.clear();
            for (int i = 0; i < arr.size(); i++) {
                JsonElement el = arr.get(i);
                if (el != null && el.isJsonObject()) {
                    JsonObject entry = el.getAsJsonObject();
                    String uuid = JsonUtil.getString(entry, "uuid", "");
                    if (!uuid.isEmpty()) {
                        CLIENT_ROSTER_CACHE.put(uuid, entry);
                    }
                }
            }
        }
    }

    private static String serializeClientRosterCacheLocked() {
        if (CLIENT_ROSTER_CACHE.isEmpty()) {
            return EMPTY_JSON_ARRAY;
        }
        JsonArray arr = new JsonArray(CLIENT_ROSTER_CACHE.size());
        for (JsonObject entry : CLIENT_ROSTER_CACHE.values()) {
            arr.add(entry);
        }
        return arr.toString();
    }

    private static void handleEventS2C(CompanionPayloads.CompanionEventS2CPayload payload, IPayloadContext ctx) {
        if (!isClientDist()) {
            return;
        }
        ctx.enqueueWork(() -> {
            String topic = payload.topic() != null ? payload.topic() : "companion.event";
            if ("companion.open_hub".equals(topic)) {
                invokeClientOpenHub();
                return;
            }
            if ("companion.open_radial".equals(topic)) {
                JsonObject json = parseJsonObject(payload.eventJson());
                String target = JsonUtil.getString(json, "target",
                        JsonUtil.getString(json, "uuid", JsonUtil.getString(json, "name", "")));
                invokeClientOpenRadial(target);
                return;
            }
            JsonObject json = parseJsonObject(payload.eventJson());
            MindContext.get().publish(topic, "INFO", json);
        });
    }

    private static void handlePovCaptureRequestS2C(
            CompanionPovPayloads.PovCaptureRequestPayload payload,
            IPayloadContext ctx
    ) {
        if (!isClientDist() || payload == null) {
            return;
        }
        ctx.enqueueWork(() -> invokeClientPovCaptureRequest(payload));
    }

    private static void handlePovStreamConfigS2C(
            CompanionPovPayloads.PovStreamConfigPayload payload,
            IPayloadContext ctx
    ) {
        if (!isClientDist() || payload == null) {
            return;
        }
        ctx.enqueueWork(() -> invokeClientPovStreamConfig(payload));
    }

    private static void handleVoiceUtteranceS2C(
            CompanionPayloads.CompanionVoiceUtteranceS2CPayload payload,
            IPayloadContext ctx
    ) {
        if (!isClientDist()) {
            return;
        }
        String utteranceId = payload.utteranceId();
        int idx = payload.chunkIndex();
        int total = payload.totalChunks();
        byte[] data = payload.data();
        if (utteranceId == null || utteranceId.isBlank()
                || !CompanionPayloads.isValidVoiceChunkRange(idx, total)
                || data.length > CompanionPayloads.MAX_VOICE_CHUNK_BYTES) {
            return;
        }
        VoiceUtteranceBuffer.CompletedUtterance completed = assembleClientUtterance(
                utteranceId, idx, total, payload.metaJson(), data
        );
        if (completed != null) {
            CompanionVoiceManager.getInstance().recordUtterance(completed);
            MindContext.get().publish(
                    "companion.voice_heard",
                    "INFO",
                    CompanionVoiceManager.utteranceToMetaJson(completed)
            );
        }
    }

    static VoiceUtteranceBuffer.CompletedUtterance assembleClientUtterance(
            String utteranceId,
            int idx,
            int total,
            String metaJson,
            byte[] data
    ) {
        if (utteranceId == null || utteranceId.isBlank()
                || !CompanionPayloads.isValidVoiceChunkRange(idx, total)
                || data == null || data.length > CompanionPayloads.MAX_VOICE_CHUNK_BYTES) {
            return null;
        }
        long now = System.currentTimeMillis();
        synchronized (CLIENT_UTTERANCES) {
            Iterator<Map.Entry<String, UtteranceAssembly>> it = CLIENT_UTTERANCES.entrySet().iterator();
            while (it.hasNext()) {
                UtteranceAssembly stale = it.next().getValue();
                if (now - stale.createdAtMs > UTTERANCE_ASSEMBLY_TTL_MS) {
                    stale.releaseBuffers();
                    it.remove();
                }
            }
            UtteranceAssembly asm = CLIENT_UTTERANCES.get(utteranceId);
            if (asm == null) {
                if (CLIENT_UTTERANCES.size() >= MAX_CONCURRENT_UTTERANCE_ASSEMBLIES) {
                    Iterator<Map.Entry<String, UtteranceAssembly>> oldestIt = CLIENT_UTTERANCES.entrySet().iterator();
                    if (oldestIt.hasNext()) {
                        oldestIt.next().getValue().releaseBuffers();
                        oldestIt.remove();
                    }
                }
                asm = new UtteranceAssembly(total, now);
                CLIENT_UTTERANCES.put(utteranceId, asm);
            }
            if (asm.totalChunks != total || asm.totalBytes + data.length > PcmWavCodec.MAX_AUDIO_BYTES) {
                asm.releaseBuffers();
                CLIENT_UTTERANCES.remove(utteranceId);
                return null;
            }
            if (idx == 0 && metaJson != null && metaJson.length() > 2) {
                asm.meta = parseJsonObject(metaJson);
            }
            if (asm.chunks[idx] == null) {
                byte[] pooled = CompanionPovPayloads.acquireChunkBuffer();
                if (data.length > 0) {
                    System.arraycopy(data, 0, pooled, 0, data.length);
                }
                asm.chunks[idx] = pooled;
                asm.chunkLengths[idx] = data.length;
                asm.received++;
                asm.totalBytes += data.length;
            }
            if (asm.received < asm.totalChunks) {
                return null;
            }
            CLIENT_UTTERANCES.remove(utteranceId);
            byte[] wav = new byte[asm.totalBytes];
            try {
                int offset = 0;
                for (int i = 0; i < asm.totalChunks; i++) {
                    byte[] chunk = asm.chunks[i];
                    if (chunk == null) {
                        return null;
                    }
                    int len = asm.chunkLengths[i];
                    if (len > 0) {
                        System.arraycopy(chunk, 0, wav, offset, len);
                        offset += len;
                    }
                }
            } finally {
                asm.releaseBuffers();
            }
            JsonObject meta = asm.meta != null ? asm.meta : new JsonObject();
            UUID speakerUuid = tryParseUuid(JsonUtil.getString(meta, "speaker_uuid",
                    JsonUtil.getString(meta, "speakerUuid", "")));
            if (speakerUuid == null) {
                speakerUuid = new UUID(0L, 0L);
            }
            String speakerName = JsonUtil.getString(meta, "speaker_name",
                    JsonUtil.getString(meta, "speakerName", "player"));
            long durationMs = JsonUtil.getLong(meta, "duration_ms",
                    JsonUtil.getLong(meta, "durationMs", 0L));
            double rms = JsonUtil.getDouble(meta, "rms", 0.0);
            boolean whispering = JsonUtil.getBool(meta, "whispering", false);
            long ts = JsonUtil.getLong(meta, "timestamp_ms",
                    JsonUtil.getLong(meta, "timestampMs", now));
            List<UUID> companionIds = new ArrayList<>();
            String cidKey = meta.has("companion_ids") ? "companion_ids" : "companionIds";
            if (meta.has(cidKey) && meta.get(cidKey).isJsonArray()) {
                JsonArray cidArr = meta.getAsJsonArray(cidKey);
                for (int i = 0; i < cidArr.size(); i++) {
                    UUID u = tryParseUuid(cidArr.get(i).getAsString());
                    if (u != null) {
                        companionIds.add(u);
                    }
                }
            }
            return new VoiceUtteranceBuffer.CompletedUtterance(
                    utteranceId, speakerUuid, speakerName, wav, durationMs, rms, companionIds, whispering, ts
            );
        }
    }

    // -------------------------------------------------------------------------
    // Client -> Server RPC senders (MethodHandle-isolated, zero client imports)
    // -------------------------------------------------------------------------

    public static CompletableFuture<JsonObject> sendActionAsync(JsonObject action, long timeoutMs) {
        CompletableFuture<JsonObject> future = new CompletableFuture<>();
        if (!isClientDist()) {
            future.complete(JsonUtil.err("NOT_CLIENT", "sendActionAsync requires client distribution"));
            return future;
        }
        String reqId = UUID.randomUUID().toString();
        PENDING_REQUESTS.put(reqId, future);
        long effTimeout = Math.max(500L, Math.min(60_000L, timeoutMs > 0 ? timeoutMs : DEFAULT_RPC_TIMEOUT_MS));
        ScheduledFuture<?> timer = TIMEOUT_SCHEDULER.schedule(() -> {
            CompletableFuture<JsonObject> pending = PENDING_REQUESTS.remove(reqId);
            if (pending != null) {
                pending.completeExceptionally(new TimeoutException("Companion RPC timed out after " + effTimeout + "ms"));
            }
        }, effTimeout, TimeUnit.MILLISECONDS);
        future.whenComplete((r, e) -> timer.cancel(false));

        try {
            sendToServer(new CompanionPayloads.CompanionActionC2SPayload(
                    reqId,
                    action != null ? action.toString() : EMPTY_JSON_OBJECT
            ));
        } catch (Throwable t) {
            PENDING_REQUESTS.remove(reqId);
            future.complete(JsonUtil.err("SEND_FAILED", t.getMessage()));
        }
        return future;
    }

    public static CompletableFuture<JsonObject> sendVoiceChunksAsync(
            UUID companionUuid,
            byte[] audioBytes,
            String format,
            String label,
            boolean interrupt,
            long timeoutMs
    ) {
        CompletableFuture<JsonObject> future = new CompletableFuture<>();
        if (audioBytes == null || audioBytes.length == 0) {
            future.complete(JsonUtil.err("EMPTY_AUDIO", "Audio payload is empty"));
            return future;
        }
        if (audioBytes.length > PcmWavCodec.MAX_AUDIO_BYTES) {
            future.complete(JsonUtil.err("AUDIO_TOO_LARGE", "Audio payload exceeds 2 MiB limit"));
            return future;
        }
        String reqId = UUID.randomUUID().toString();
        PENDING_REQUESTS.put(reqId, future);
        long effTimeout = Math.max(1000L, Math.min(60_000L, timeoutMs > 0 ? timeoutMs : DEFAULT_RPC_TIMEOUT_MS));
        ScheduledFuture<?> timer = TIMEOUT_SCHEDULER.schedule(() -> {
            CompletableFuture<JsonObject> pending = PENDING_REQUESTS.remove(reqId);
            if (pending != null) {
                pending.completeExceptionally(new TimeoutException("Voice upload timed out after " + effTimeout + "ms"));
            }
        }, effTimeout, TimeUnit.MILLISECONDS);
        future.whenComplete((r, e) -> timer.cancel(false));

        try {
            int chunkSize = CompanionPayloads.MAX_VOICE_CHUNK_BYTES;
            int totalChunks = (audioBytes.length + chunkSize - 1) / chunkSize;
            String normFormat = (format != null && !format.isBlank()) ? format.trim() : "auto";
            String safeLabel = label != null ? label : "";
            String uuidStr = companionUuid.toString();
            for (int i = 0; i < totalChunks; i++) {
                int start = i * chunkSize;
                int end = Math.min(audioBytes.length, start + chunkSize);
                byte[] slice = Arrays.copyOfRange(audioBytes, start, end);
                sendToServer(CompanionPayloads.createVoiceChunkOwned(
                        reqId, uuidStr, i, totalChunks, normFormat, safeLabel, interrupt, slice
                ));
            }
        } catch (Throwable t) {
            PENDING_REQUESTS.remove(reqId);
            future.complete(JsonUtil.err("SEND_FAILED", t.getMessage()));
        }
        return future;
    }

    public static void sendToServer(CustomPacketPayload payload) throws ReflectiveOperationException {
        MethodHandle mh = CLIENT_SEND_TO_SERVER.get();
        if (mh == null) {
            Class<?> cls = Class.forName("net.neoforged.neoforge.client.network.ClientPacketDistributor");
            mh = MethodHandles.publicLookup().findStatic(
                    cls,
                    "sendToServer",
                    MethodType.methodType(void.class, CustomPacketPayload.class, CustomPacketPayload[].class)
            );
            CLIENT_SEND_TO_SERVER.set(mh);
        }
        try {
            mh.invokeExact(payload, EMPTY_EXTRA_PAYLOADS);
        } catch (ReflectiveOperationException e) {
            throw e;
        } catch (RuntimeException | Error e) {
            throw e;
        } catch (Throwable t) {
            throw new ReflectiveOperationException("ClientPacketDistributor.sendToServer failed", t);
        }
    }

    /**
     * Installs {@code CompanionClientBridge} hooks strictly on the physical client via reflection.
     */
    public static void installClientBridgeHooks() {
        if (!isClientDist()) {
            return;
        }
        try {
            Class<?> bridgeCls = Class.forName("com.oalgocraft.mind.companion.client.CompanionClientBridge");
            Class<?> hooksIface = Class.forName("com.oalgocraft.mind.companion.client.CompanionClientBridge$CompanionClientHooks");
            Object proxy = Proxy.newProxyInstance(
                    hooksIface.getClassLoader(),
                    new Class<?>[]{hooksIface},
                    (obj, method, args) -> {
                        String name = method.getName();
                        if ("sendAction".equals(name) && args != null && args.length == 1 && args[0] instanceof JsonObject action) {
                            sendActionAsync(action, DEFAULT_RPC_TIMEOUT_MS).whenComplete((res, err) -> {
                                if (err != null) {
                                    setClientFeedback("Error: " + err.getMessage());
                                } else if (res != null) {
                                    String msg = JsonUtil.getBool(res, "ok", false)
                                            ? JsonUtil.getString(res, "message", JsonUtil.getString(res, "summary", "OK"))
                                            : JsonUtil.getString(res, "error", "Failed");
                                    setClientFeedback(msg != null ? msg : "OK");
                                }
                            });
                            return null;
                        }
                        if ("publishLocalEvent".equals(name) && args != null && args.length == 2) {
                            String topic = args[0] instanceof String s ? s : "companion.local";
                            JsonObject payload = args[1] instanceof JsonObject jo ? jo : new JsonObject();
                            MindContext.get().publish(topic, "INFO", payload);
                            return null;
                        }
                        if ("requestRosterRefresh".equals(name)) {
                            JsonObject req = new JsonObject();
                            req.addProperty("action", "companion.list");
                            sendActionAsync(req, 5000L).whenComplete((res, err) -> {
                                if (err == null && res != null && res.has("companions")) {
                                    String voiceStr = res.has("voice") ? res.get("voice").toString() : EMPTY_JSON_OBJECT;
                                    ClientRosterApplyResult applied =
                                            applyClientRosterSync(res.get("companions").toString(), voiceStr);
                                    invokeClientUpdateFromJson(applied.mergedRosterJson(), applied.voiceStatusJson());
                                }
                            });
                            return null;
                        }
                        if ("sendFbxCatalogSync".equals(name) && args != null && args.length == 2
                                && args[0] instanceof String modelKey && args[1] instanceof String catalogJson) {
                            sendFbxCatalogSync(modelKey, catalogJson);
                            return null;
                        }
                        if ("toString".equals(name)) {
                            return "OalgoMindClientBridgeHooks";
                        }
                        if ("hashCode".equals(name)) {
                            return System.identityHashCode(obj);
                        }
                        if ("equals".equals(name)) {
                            return obj == (args != null && args.length == 1 ? args[0] : null);
                        }
                        return null;
                    }
            );
            Method setHooks = bridgeCls.getMethod("setHooks", hooksIface);
            setHooks.invoke(null, proxy);
            LOG.info("[oalgomind] Installed CompanionClientBridge hooks");
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Failed to install CompanionClientBridge hooks: {}", t.getMessage());
        }
    }

    public static MinecraftServer getClientIntegratedServer() {
        if (!isClientDist()) {
            return null;
        }
        try {
            Object mc = getClientMinecraftInstance();
            if (mc == null) {
                return null;
            }
            MethodHandle mh = CLIENT_GET_SINGLEPLAYER.get();
            if (mh == null) {
                Method m = mc.getClass().getMethod("getSingleplayerServer");
                mh = MethodHandles.publicLookup().unreflect(m)
                        .asType(MethodType.methodType(Object.class, Object.class));
                CLIENT_GET_SINGLEPLAYER.set(mh);
            }
            Object srv = mh.invokeExact(mc);
            return srv instanceof MinecraftServer ms ? ms : null;
        } catch (Throwable ignored) {
            return null;
        }
    }

    public static boolean hasClientServerConnection() {
        if (!isClientDist()) {
            return false;
        }
        try {
            Object mc = getClientMinecraftInstance();
            if (mc == null) {
                return false;
            }
            MethodHandle mh = CLIENT_GET_CONNECTION.get();
            if (mh == null) {
                Method m = mc.getClass().getMethod("getConnection");
                mh = MethodHandles.publicLookup().unreflect(m)
                        .asType(MethodType.methodType(Object.class, Object.class));
                CLIENT_GET_CONNECTION.set(mh);
            }
            return mh.invokeExact(mc) != null;
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static Object getClientMinecraftInstance() throws Throwable {
        MethodHandle mh = CLIENT_MINECRAFT_GET.get();
        if (mh == null) {
            Class<?> cls = Class.forName("net.minecraft.client.Minecraft");
            Method m = cls.getMethod("getInstance");
            mh = MethodHandles.publicLookup().unreflect(m)
                    .asType(MethodType.methodType(Object.class));
            CLIENT_MINECRAFT_GET.set(mh);
        }
        return mh.invokeExact();
    }

    private static void invokeClientUpdateFromJson(String rosterJson, String voiceStatusJson) {
        try {
            MethodHandle mh = CLIENT_UPDATE_FROM_JSON.get();
            if (mh == null) {
                Class<?> cls = Class.forName("com.oalgocraft.mind.companion.client.CompanionClientBridge");
                mh = MethodHandles.publicLookup().findStatic(
                        cls, "updateFromJson", MethodType.methodType(void.class, String.class, String.class));
                CLIENT_UPDATE_FROM_JSON.set(mh);
            }
            mh.invokeExact(rosterJson, voiceStatusJson);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] updateFromJson invoke failed: {}", t.getMessage());
        }
    }

    private static void invokeClientOpenHub() {
        try {
            MethodHandle mh = CLIENT_OPEN_HUB.get();
            if (mh == null) {
                Class<?> cls = Class.forName("com.oalgocraft.mind.companion.client.CompanionClientSetup");
                mh = MethodHandles.publicLookup().findStatic(
                        cls, "openHubScreen", MethodType.methodType(void.class));
                CLIENT_OPEN_HUB.set(mh);
            }
            mh.invokeExact();
        } catch (Throwable t) {
            LOG.debug("[oalgomind] openHubScreen invoke failed: {}", t.getMessage());
        }
    }

    private static void invokeClientOpenRadial(String targetNameOrUuid) {
        try {
            MethodHandle mh = CLIENT_OPEN_RADIAL.get();
            if (mh == null) {
                Class<?> cls = Class.forName("com.oalgocraft.mind.companion.client.CompanionClientSetup");
                mh = MethodHandles.publicLookup().findStatic(
                        cls, "openCompanionRadialByNameOrUuid", MethodType.methodType(void.class, String.class));
                CLIENT_OPEN_RADIAL.set(mh);
            }
            mh.invokeExact(targetNameOrUuid != null ? targetNameOrUuid : "");
        } catch (Throwable t) {
            LOG.debug("[oalgomind] openCompanionRadialByNameOrUuid invoke failed: {}", t.getMessage());
        }
    }

    private static void setClientFeedback(String feedback) {
        try {
            MethodHandle mh = CLIENT_SET_FEEDBACK.get();
            if (mh == null) {
                Class<?> cls = Class.forName("com.oalgocraft.mind.companion.client.CompanionClientBridge");
                mh = MethodHandles.publicLookup().findStatic(
                        cls, "setLastFeedback", MethodType.methodType(void.class, String.class));
                CLIENT_SET_FEEDBACK.set(mh);
            }
            mh.invokeExact(feedback);
        } catch (Throwable ignored) {
        }
    }

    private static void invokeClientRequestRosterRefresh() {
        try {
            MethodHandle mh = CLIENT_REQUEST_ROSTER_REFRESH.get();
            if (mh == null) {
                Class<?> cls = Class.forName("com.oalgocraft.mind.companion.client.CompanionClientBridge");
                mh = MethodHandles.publicLookup().findStatic(
                        cls, "requestRosterRefresh", MethodType.methodType(void.class));
                CLIENT_REQUEST_ROSTER_REFRESH.set(mh);
            }
            mh.invokeExact();
        } catch (Throwable ignored) {
        }
    }

    private static void invokeClientPovCaptureRequest(CompanionPovPayloads.PovCaptureRequestPayload payload) {
        try {
            MethodHandle mh = CLIENT_POV_CAPTURE_REQUEST.get();
            if (mh == null) {
                Class<?> cls = Class.forName("com.oalgocraft.mind.companion.client.CompanionClientPovStreamer");
                mh = MethodHandles.publicLookup().findStatic(
                        cls,
                        "handleCaptureRequest",
                        MethodType.methodType(void.class, CompanionPovPayloads.PovCaptureRequestPayload.class)
                );
                CLIENT_POV_CAPTURE_REQUEST.set(mh);
            }
            mh.invokeExact(payload);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] CompanionClientPovStreamer.handleCaptureRequest invoke failed: {}", t.getMessage());
        }
    }

    private static void invokeClientPovStreamConfig(CompanionPovPayloads.PovStreamConfigPayload payload) {
        try {
            MethodHandle mh = CLIENT_POV_STREAM_CONFIG.get();
            if (mh == null) {
                Class<?> cls = Class.forName("com.oalgocraft.mind.companion.client.CompanionClientPovStreamer");
                mh = MethodHandles.publicLookup().findStatic(
                        cls,
                        "handleStreamConfig",
                        MethodType.methodType(void.class, CompanionPovPayloads.PovStreamConfigPayload.class)
                );
                CLIENT_POV_STREAM_CONFIG.set(mh);
            }
            mh.invokeExact(payload);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] CompanionClientPovStreamer.handleStreamConfig invoke failed: {}", t.getMessage());
        }
    }

    private static void invokeFrameBusAcceptChunk(
            UUID senderUuid,
            CompanionPovPayloads.PovFrameChunkPayload payload
    ) {
        try {
            MethodHandle bound = POV_FRAME_BUS_ACCEPT_BOUND.get();
            if (bound == null) {
                Class<?> cls = Class.forName("com.oalgocraft.mind.companion.ai.CompanionPovFrameBus");
                Object bus = cls.getMethod("get").invoke(null);
                if (bus == null) {
                    return;
                }
                MethodHandle virtual = MethodHandles.publicLookup().findVirtual(
                        cls,
                        "acceptChunk",
                        MethodType.methodType(void.class, UUID.class, CompanionPovPayloads.PovFrameChunkPayload.class)
                );
                bound = virtual.bindTo(bus);
                POV_FRAME_BUS_ACCEPT_BOUND.set(bound);
            }
            bound.invokeExact(senderUuid, payload);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] CompanionPovFrameBus.acceptChunk invoke failed: {}", t.getMessage());
        }
    }

    public static void cleanupServer() {
        ROSTER_DIRTY.set(false);
        CATALOG_SYNC_RATES.clear();
        PLAYER_SYNC_STATES.clear();
        SKIPPED_UNCHANGED_ROSTER_SYNCS.set(0L);
        DELTA_ROSTER_SYNCS_SENT.set(0L);
        FULL_ROSTER_SYNCS_SENT.set(0L);
        FbxModelCatalogReader.clearSyncedCatalogs();
        CompanionPovPayloads.clearBufferPools();
    }

    public static void cleanupClient() {
        PENDING_REQUESTS.forEach((id, fut) -> fut.cancel(true));
        PENDING_REQUESTS.clear();
        synchronized (CLIENT_ROSTER_CACHE) {
            CLIENT_ROSTER_CACHE.clear();
        }
        synchronized (CLIENT_UTTERANCES) {
            for (UtteranceAssembly asm : CLIENT_UTTERANCES.values()) {
                asm.releaseBuffers();
            }
            CLIENT_UTTERANCES.clear();
        }
        CompanionPovPayloads.clearBufferPools();
    }

    private static boolean isClientDist() {
        try {
            return FMLEnvironment.getDist().isClient();
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static JsonObject parseJsonObject(String raw) {
        if (raw == null || raw.isBlank()) {
            return new JsonObject();
        }
        try {
            var el = JsonParser.parseString(raw);
            return el != null && el.isJsonObject() ? el.getAsJsonObject() : new JsonObject();
        } catch (Throwable ignored) {
            return new JsonObject();
        }
    }

    private static UUID tryParseUuid(String raw) {
        if (raw == null || raw.isBlank()) {
            return null;
        }
        try {
            return UUID.fromString(raw.trim());
        } catch (IllegalArgumentException ignored) {
            return null;
        }
    }

    private static String nonNull(String s) {
        return s != null ? s : "";
    }

    private static float quantizeTenthFloat(float value, float fallback) {
        if (!Float.isFinite(value)) {
            return fallback;
        }
        float q = Math.round(value * 10.0f) / 10.0f;
        return q == 0.0f ? 0.0f : q;
    }

    private static double quantizeTenthDouble(double value, double fallback) {
        if (!Double.isFinite(value)) {
            return fallback;
        }
        double q = Math.round(value * 10.0) / 10.0;
        return q == 0.0 ? 0.0 : q;
    }

    private static double quantizeHundredthDouble(double value, double fallback) {
        if (!Double.isFinite(value)) {
            return fallback;
        }
        double q = Math.round(value * 100.0) / 100.0;
        return q == 0.0 ? 0.0 : q;
    }

    private static String deriveMood(
            String statusText,
            String activeTask,
            boolean recentlyInCombat,
            float health,
            float maxHealth,
            boolean speaking
    ) {
        if (recentlyInCombat) {
            return "combat";
        }
        if (maxHealth > 0.0f && health < maxHealth * 0.35f) {
            return "hurt";
        }
        if (statusText != null && !statusText.isEmpty()) {
            String low = statusText.toLowerCase(Locale.ROOT);
            if (low.startsWith("defend") || low.startsWith("shoot") || low.startsWith("block") || low.startsWith("attack")) {
                return "combat";
            }
        }
        if (speaking) {
            return "speaking";
        }
        if (activeTask != null && !activeTask.isEmpty()) {
            return "focused";
        }
        return "neutral";
    }

    static void appendJsonString(StringBuilder sb, String value) {
        sb.append('"');
        if (value == null || value.isEmpty()) {
            sb.append('"');
            return;
        }
        int len = value.length();
        int chunkStart = 0;
        for (int i = 0; i < len; i++) {
            char c = value.charAt(i);
            String escape = null;
            switch (c) {
                case '"' -> escape = "\\\"";
                case '\\' -> escape = "\\\\";
                case '\b' -> escape = "\\b";
                case '\f' -> escape = "\\f";
                case '\n' -> escape = "\\n";
                case '\r' -> escape = "\\r";
                case '\t' -> escape = "\\t";
                default -> {
                    if (c < 0x20) {
                        if (i > chunkStart) {
                            sb.append(value, chunkStart, i);
                        }
                        sb.append("\\u00");
                        sb.append(HEX_DIGITS[(c >> 4) & 0xF]);
                        sb.append(HEX_DIGITS[c & 0xF]);
                        chunkStart = i + 1;
                    }
                }
            }
            if (escape != null) {
                if (i > chunkStart) {
                    sb.append(value, chunkStart, i);
                }
                sb.append(escape);
                chunkStart = i + 1;
            }
        }
        if (chunkStart < len) {
            sb.append(value, chunkStart, len);
        }
        sb.append('"');
    }

    private static final class PlayerSyncState {
        WeakReference<ServerPlayer> playerRef;
        final Map<String, CompanionSyncState> lastCompanions = new LinkedHashMap<>();
        String lastVoiceStatusJson = "";
        boolean initialized;

        PlayerSyncState(ServerPlayer player) {
            this.playerRef = new WeakReference<>(player);
        }
    }

    private static final class CatalogSyncRateState {
        long windowStartMs;
        int count;

        CatalogSyncRateState(long windowStartMs) {
            this.windowStartMs = windowStartMs;
        }
    }

    private static final class UtteranceAssembly {
        final int totalChunks;
        final long createdAtMs;
        final byte[][] chunks;
        final int[] chunkLengths;
        int received;
        int totalBytes;
        JsonObject meta;

        UtteranceAssembly(int totalChunks, long createdAtMs) {
            this.totalChunks = totalChunks;
            this.createdAtMs = createdAtMs;
            this.chunks = new byte[totalChunks][];
            this.chunkLengths = new int[totalChunks];
        }

        void releaseBuffers() {
            for (int i = 0; i < chunks.length; i++) {
                byte[] buf = chunks[i];
                if (buf != null) {
                    chunks[i] = null;
                    CompanionPovPayloads.releaseChunkBuffer(buf);
                }
            }
        }
    }
}
