package com.oalgocraft.mind.companion.net;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.companion.voice.CompanionVoiceManager;
import com.oalgocraft.mind.companion.voice.PcmWavCodec;
import com.oalgocraft.mind.companion.voice.VoiceUtteranceBuffer;
import java.io.ByteArrayOutputStream;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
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
 * Networking coordinator for OalgoMind AI companions, co-op debug RPCs, roster sync,
 * and chunked Simple Voice Chat relay.
 *
 * <p>Strictly free of client-side and optional voicechat-mod imports. Client-only operations are invoked lazily via
 * reflection only when {@code FMLEnvironment.getDist().isClient()}.
 */
public final class CompanionNetworking {
    public static final int MAX_CONCURRENT_UTTERANCE_ASSEMBLIES = 8;
    public static final long UTTERANCE_ASSEMBLY_TTL_MS = 30_000L;
    public static final long DEFAULT_RPC_TIMEOUT_MS = 10_000L;
    public static final int MAX_CATALOG_SYNCS_PER_MINUTE = 12;
    private static final long CATALOG_SYNC_WINDOW_MS = 60_000L;

    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.companion.net");
    private static final ConcurrentHashMap<String, CompletableFuture<JsonObject>> PENDING_REQUESTS =
            new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<UUID, CatalogSyncRateState> CATALOG_SYNC_RATES =
            new ConcurrentHashMap<>();
    private static final Map<String, UtteranceAssembly> CLIENT_UTTERANCES = new LinkedHashMap<>();
    private static final AtomicBoolean ROSTER_DIRTY = new AtomicBoolean(false);
    private static final AtomicReference<Method> CLIENT_SEND_TO_SERVER = new AtomicReference<>();
    private static final AtomicReference<Method> CLIENT_UPDATE_FROM_JSON = new AtomicReference<>();
    private static final AtomicReference<Method> CLIENT_OPEN_HUB = new AtomicReference<>();
    private static final AtomicReference<Method> CLIENT_OPEN_RADIAL = new AtomicReference<>();
    private static final AtomicReference<Method> CLIENT_MINECRAFT_GET = new AtomicReference<>();
    private static final AtomicReference<Method> CLIENT_GET_SINGLEPLAYER = new AtomicReference<>();
    private static final AtomicReference<Method> CLIENT_GET_CONNECTION = new AtomicReference<>();
    private static final AtomicReference<Method> CLIENT_SET_FEEDBACK = new AtomicReference<>();
    private static final AtomicReference<Method> CLIENT_POV_CAPTURE_REQUEST = new AtomicReference<>();
    private static final AtomicReference<Method> CLIENT_POV_STREAM_CONFIG = new AtomicReference<>();
    private static final AtomicReference<Method> POV_FRAME_BUS_GET = new AtomicReference<>();
    private static final AtomicReference<Method> POV_FRAME_BUS_ACCEPT_CHUNK = new AtomicReference<>();
    private static final ScheduledExecutorService TIMEOUT_SCHEDULER = Executors.newSingleThreadScheduledExecutor(r -> {
        Thread t = new Thread(r, "oalgomind-companion-rpc-timeout");
        t.setDaemon(true);
        return t;
    });

    private CompanionNetworking() {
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
                pushRosterToPlayer(player);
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
        if (catalogJson.getBytes(StandardCharsets.UTF_8).length > CompanionPayloads.MAX_CATALOG_JSON_BYTES) {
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
    // Server -> Client push helpers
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
        sendToPlayer(player, new CompanionPayloads.CompanionEventS2CPayload("companion.open_hub", "{}"));
    }

    public static void pushRosterToPlayer(ServerPlayer player) {
        if (player == null || !CompanionManager.isAuthorizedForAi(player)) {
            return;
        }
        MinecraftServer server = player.level().getServer();
        if (server == null) {
            return;
        }
        CompanionManager manager = CompanionManager.get(server);
        List<OalgoCompanionEntity> visible = manager.list(player, CompanionManager.isOp(player));
        JsonArray rosterArr = new JsonArray();
        for (OalgoCompanionEntity c : visible) {
            JsonObject snap = c.toSnapshotJson();
            double dist = c.level() == player.level() ? c.distanceTo(player) : -1.0;
            snap.addProperty("distance", Math.round(dist * 10.0) / 10.0);
            rosterArr.add(snap);
        }
        JsonObject voiceJson = buildVoiceStatusForPlayer(player.getUUID());
        sendToPlayer(player, new CompanionPayloads.CompanionRosterS2CPayload(
                rosterArr.toString(),
                voiceJson.toString()
        ));
    }

    public static void pushOpenRadial(ServerPlayer player, OalgoCompanionEntity companion) {
        if (player == null || companion == null || !CompanionManager.isAuthorizedForAi(player)) {
            return;
        }
        JsonObject payload = new JsonObject();
        payload.addProperty("target", companion.getStringUUID());
        payload.addProperty("uuid", companion.getStringUUID());
        payload.addProperty("name", companion.getCompanionName());
        payload.addProperty("fbxModel", companion.getFbxModel());
        sendToPlayer(player, new CompanionPayloads.CompanionEventS2CPayload("companion.open_radial", payload.toString()));
    }

    public static void pushRosterToAllOwners(MinecraftServer server) {
        if (server == null) {
            return;
        }
        List<ServerPlayer> players = server.getPlayerList().getPlayers();
        if (players.isEmpty()) {
            return;
        }
        for (ServerPlayer player : players) {
            if (!CompanionManager.isAuthorizedForAi(player)) {
                continue;
            }
            pushRosterToPlayer(player);
        }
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
        String serialized = (eventJson != null ? eventJson : new JsonObject()).toString();
        CompanionPayloads.CompanionEventS2CPayload payload =
                new CompanionPayloads.CompanionEventS2CPayload(topic, serialized);
        for (ServerPlayer player : server.getPlayerList().getPlayers()) {
            if (!CompanionManager.isAuthorizedForAi(player)) {
                continue;
            }
            if (ownerUuid == null || ownerUuid.equals(player.getUUID()) || CompanionManager.isOp(player)) {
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
        for (ServerPlayer target : targets) {
            sendToPlayer(target, payload);
        }
    }

    private static List<ServerPlayer> resolveUtteranceRecipients(
            MinecraftServer server,
            VoiceUtteranceBuffer.CompletedUtterance utterance
    ) {
        if (utterance.companionIds().isEmpty()) {
            return List.of();
        }
        CompanionManager manager = CompanionManager.get(server);
        Set<UUID> recipientUuids = new HashSet<>();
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
        List<ServerPlayer> targets = new ArrayList<>();
        for (ServerPlayer player : server.getPlayerList().getPlayers()) {
            if (!CompanionManager.isAuthorizedForAi(player)) {
                continue;
            }
            if (recipientUuids.contains(player.getUUID()) || CompanionManager.isOp(player)) {
                targets.add(player);
            }
        }
        return targets;
    }

    public static void pushUtteranceToOwners(
            MinecraftServer server,
            VoiceUtteranceBuffer.CompletedUtterance utterance
    ) {
        if (server == null || utterance == null) {
            return;
        }
        JsonObject meta = CompanionVoiceManager.utteranceToMetaJson(utterance);
        byte[] wav = utterance.wav16k();
        if (wav == null || wav.length == 0 || wav.length > PcmWavCodec.MAX_AUDIO_BYTES) {
            return;
        }
        List<ServerPlayer> targets = resolveUtteranceRecipients(server, utterance);
        if (targets.isEmpty()) {
            return;
        }

        String metaStr = meta.toString();
        int chunkSize = CompanionPayloads.MAX_VOICE_CHUNK_BYTES;
        int totalChunks = (wav.length + chunkSize - 1) / chunkSize;
        for (int i = 0; i < totalChunks; i++) {
            int offset = i * chunkSize;
            int end = Math.min(wav.length, offset + chunkSize);
            byte[] slice = Arrays.copyOfRange(wav, offset, end);
            CompanionPayloads.CompanionVoiceUtteranceS2CPayload pkt =
                    new CompanionPayloads.CompanionVoiceUtteranceS2CPayload(
                            utterance.utteranceId(),
                            i,
                            totalChunks,
                            i == 0 ? metaStr : "{}",
                            slice
                    );
            for (ServerPlayer target : targets) {
                sendToPlayer(target, pkt);
            }
        }
    }

    public static JsonObject buildVoiceStatusForPlayer(UUID playerUuid) {
        CompanionVoiceManager vm = CompanionVoiceManager.getInstance();
        JsonObject status = vm.statusJson().deepCopy();
        boolean hearingEnabled = JsonUtil.getBool(status, "hearing_enabled", vm.isHearingEnabled());
        boolean mutedByMe = playerUuid != null && vm.isMuted(playerUuid);
        int speakingCount = JsonUtil.getInt(status, "speaking_count", 0);
        int recentCount = vm.getRecentUtterances(CompanionVoiceManager.MAX_RECENT_UTTERANCES).size();
        boolean anyoneSpeaking = speakingCount > 0;
        List<VoiceUtteranceBuffer.CompletedUtterance> recent = vm.getRecentUtterances(1);

        // Emit camelCase aliases alongside CompanionVoiceManager snake_case keys for UI/MCP parity.
        status.addProperty("hearingEnabled", hearingEnabled);
        status.addProperty("hearingRadius", JsonUtil.getDouble(status, "hearing_radius", vm.getHearingRadius()));
        status.addProperty("voiceDistance", JsonUtil.getDouble(status, "voice_distance", vm.getVoiceDistance()));
        status.addProperty("allowGroupChat", JsonUtil.getBool(status, "allow_group_chat", vm.isAllowGroupChat()));
        status.addProperty("mutedByMe", mutedByMe);
        status.addProperty("muted", mutedByMe);
        status.addProperty("anyoneSpeaking", anyoneSpeaking);
        status.addProperty("activeSpeaker", anyoneSpeaking ? (speakingCount + " active") : "");
        status.addProperty("recentCount", recentCount);
        status.addProperty("lastHeardSnippet", recent.isEmpty() ? "" : (recent.get(0).speakerName() + " (" + recent.get(0).durationMs() + "ms)"));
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
        ctx.enqueueWork(() -> invokeClientUpdateFromJson(payload.rosterJson(), payload.voiceStatusJson()));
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

    private static VoiceUtteranceBuffer.CompletedUtterance assembleClientUtterance(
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
            CLIENT_UTTERANCES.entrySet().removeIf(e -> now - e.getValue().createdAtMs > UTTERANCE_ASSEMBLY_TTL_MS);
            UtteranceAssembly asm = CLIENT_UTTERANCES.get(utteranceId);
            if (asm == null) {
                if (CLIENT_UTTERANCES.size() >= MAX_CONCURRENT_UTTERANCE_ASSEMBLIES) {
                    String oldest = CLIENT_UTTERANCES.keySet().iterator().next();
                    CLIENT_UTTERANCES.remove(oldest);
                }
                asm = new UtteranceAssembly(total, now);
                CLIENT_UTTERANCES.put(utteranceId, asm);
            }
            if (asm.totalChunks != total || asm.totalBytes + data.length > PcmWavCodec.MAX_AUDIO_BYTES) {
                CLIENT_UTTERANCES.remove(utteranceId);
                return null;
            }
            if (idx == 0 && metaJson != null && metaJson.length() > 2) {
                asm.meta = parseJsonObject(metaJson);
            }
            if (asm.chunks[idx] == null) {
                asm.chunks[idx] = data.clone();
                asm.received++;
                asm.totalBytes += data.length;
            }
            if (asm.received < asm.totalChunks) {
                return null;
            }
            CLIENT_UTTERANCES.remove(utteranceId);
            ByteArrayOutputStream out = new ByteArrayOutputStream(asm.totalBytes);
            for (byte[] chunk : asm.chunks) {
                if (chunk == null) {
                    return null;
                }
                out.writeBytes(chunk);
            }
            byte[] wav = out.toByteArray();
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
                meta.getAsJsonArray(cidKey).forEach(el -> {
                    UUID u = tryParseUuid(el.getAsString());
                    if (u != null) {
                        companionIds.add(u);
                    }
                });
            }
            return new VoiceUtteranceBuffer.CompletedUtterance(
                    utteranceId, speakerUuid, speakerName, wav, durationMs, rms, companionIds, whispering, ts
            );
        }
    }

    // -------------------------------------------------------------------------
    // Client -> Server RPC senders (reflection-isolated)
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
                    (action != null ? action : new JsonObject()).toString()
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
                sendToServer(new CompanionPayloads.CompanionVoiceChunkC2SPayload(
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
        Method m = CLIENT_SEND_TO_SERVER.get();
        if (m == null) {
            Class<?> cls = Class.forName("net.neoforged.neoforge.client.network.ClientPacketDistributor");
            m = cls.getMethod("sendToServer", CustomPacketPayload.class, CustomPacketPayload[].class);
            CLIENT_SEND_TO_SERVER.set(m);
        }
        m.invoke(null, payload, new CustomPacketPayload[0]);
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
                                    String voiceStr = res.has("voice") ? res.get("voice").toString() : "{}";
                                    invokeClientUpdateFromJson(res.get("companions").toString(), voiceStr);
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
            Method m = CLIENT_GET_SINGLEPLAYER.get();
            if (m == null) {
                m = mc.getClass().getMethod("getSingleplayerServer");
                CLIENT_GET_SINGLEPLAYER.set(m);
            }
            Object srv = m.invoke(mc);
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
            Method m = CLIENT_GET_CONNECTION.get();
            if (m == null) {
                m = mc.getClass().getMethod("getConnection");
                CLIENT_GET_CONNECTION.set(m);
            }
            return m.invoke(mc) != null;
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static Object getClientMinecraftInstance() throws ReflectiveOperationException {
        Method m = CLIENT_MINECRAFT_GET.get();
        if (m == null) {
            Class<?> cls = Class.forName("net.minecraft.client.Minecraft");
            m = cls.getMethod("getInstance");
            CLIENT_MINECRAFT_GET.set(m);
        }
        return m.invoke(null);
    }

    private static void invokeClientUpdateFromJson(String rosterJson, String voiceStatusJson) {
        try {
            Method m = CLIENT_UPDATE_FROM_JSON.get();
            if (m == null) {
                Class<?> cls = Class.forName("com.oalgocraft.mind.companion.client.CompanionClientBridge");
                m = cls.getMethod("updateFromJson", String.class, String.class);
                CLIENT_UPDATE_FROM_JSON.set(m);
            }
            m.invoke(null, rosterJson, voiceStatusJson);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] updateFromJson invoke failed: {}", t.getMessage());
        }
    }

    private static void invokeClientOpenHub() {
        try {
            Method m = CLIENT_OPEN_HUB.get();
            if (m == null) {
                Class<?> cls = Class.forName("com.oalgocraft.mind.companion.client.CompanionClientSetup");
                m = cls.getMethod("openHubScreen");
                CLIENT_OPEN_HUB.set(m);
            }
            m.invoke(null);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] openHubScreen invoke failed: {}", t.getMessage());
        }
    }

    private static void invokeClientOpenRadial(String targetNameOrUuid) {
        try {
            Method m = CLIENT_OPEN_RADIAL.get();
            if (m == null) {
                Class<?> cls = Class.forName("com.oalgocraft.mind.companion.client.CompanionClientSetup");
                m = cls.getMethod("openCompanionRadialByNameOrUuid", String.class);
                CLIENT_OPEN_RADIAL.set(m);
            }
            m.invoke(null, targetNameOrUuid != null ? targetNameOrUuid : "");
        } catch (Throwable t) {
            LOG.debug("[oalgomind] openCompanionRadialByNameOrUuid invoke failed: {}", t.getMessage());
        }
    }

    private static void setClientFeedback(String feedback) {
        try {
            Method m = CLIENT_SET_FEEDBACK.get();
            if (m == null) {
                Class<?> cls = Class.forName("com.oalgocraft.mind.companion.client.CompanionClientBridge");
                m = cls.getMethod("setLastFeedback", String.class);
                CLIENT_SET_FEEDBACK.set(m);
            }
            m.invoke(null, feedback);
        } catch (Throwable ignored) {
        }
    }

    private static void invokeClientPovCaptureRequest(CompanionPovPayloads.PovCaptureRequestPayload payload) {
        try {
            Method m = CLIENT_POV_CAPTURE_REQUEST.get();
            if (m == null) {
                Class<?> cls = Class.forName("com.oalgocraft.mind.companion.client.CompanionClientPovStreamer");
                m = cls.getMethod("handleCaptureRequest", CompanionPovPayloads.PovCaptureRequestPayload.class);
                CLIENT_POV_CAPTURE_REQUEST.set(m);
            }
            m.invoke(null, payload);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] CompanionClientPovStreamer.handleCaptureRequest invoke failed: {}", t.getMessage());
        }
    }

    private static void invokeClientPovStreamConfig(CompanionPovPayloads.PovStreamConfigPayload payload) {
        try {
            Method m = CLIENT_POV_STREAM_CONFIG.get();
            if (m == null) {
                Class<?> cls = Class.forName("com.oalgocraft.mind.companion.client.CompanionClientPovStreamer");
                m = cls.getMethod("handleStreamConfig", CompanionPovPayloads.PovStreamConfigPayload.class);
                CLIENT_POV_STREAM_CONFIG.set(m);
            }
            m.invoke(null, payload);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] CompanionClientPovStreamer.handleStreamConfig invoke failed: {}", t.getMessage());
        }
    }

    private static void invokeFrameBusAcceptChunk(
            UUID senderUuid,
            CompanionPovPayloads.PovFrameChunkPayload payload
    ) {
        try {
            Method getMethod = POV_FRAME_BUS_GET.get();
            Method acceptMethod = POV_FRAME_BUS_ACCEPT_CHUNK.get();
            if (getMethod == null || acceptMethod == null) {
                Class<?> cls = Class.forName("com.oalgocraft.mind.companion.ai.CompanionPovFrameBus");
                getMethod = cls.getMethod("get");
                acceptMethod = cls.getMethod(
                        "acceptChunk",
                        UUID.class,
                        CompanionPovPayloads.PovFrameChunkPayload.class
                );
                POV_FRAME_BUS_GET.set(getMethod);
                POV_FRAME_BUS_ACCEPT_CHUNK.set(acceptMethod);
            }
            Object bus = getMethod.invoke(null);
            if (bus != null) {
                acceptMethod.invoke(bus, senderUuid, payload);
            }
        } catch (Throwable t) {
            LOG.debug("[oalgomind] CompanionPovFrameBus.acceptChunk invoke failed: {}", t.getMessage());
        }
    }

    public static void cleanupServer() {
        ROSTER_DIRTY.set(false);
        CATALOG_SYNC_RATES.clear();
        FbxModelCatalogReader.clearSyncedCatalogs();
    }

    public static void cleanupClient() {
        PENDING_REQUESTS.forEach((id, fut) -> fut.cancel(true));
        PENDING_REQUESTS.clear();
        synchronized (CLIENT_UTTERANCES) {
            CLIENT_UTTERANCES.clear();
        }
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
        int received;
        int totalBytes;
        JsonObject meta;

        UtteranceAssembly(int totalChunks, long createdAtMs) {
            this.totalChunks = totalChunks;
            this.createdAtMs = createdAtMs;
            this.chunks = new byte[totalChunks][];
        }
    }
}
