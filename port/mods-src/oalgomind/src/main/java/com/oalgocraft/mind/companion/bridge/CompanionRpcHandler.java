package com.oalgocraft.mind.companion.bridge;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.bridge.EventBusStream;
import com.oalgocraft.mind.companion.ai.AzyServerPovSynthesizer;
import com.oalgocraft.mind.companion.ai.CompanionActionExecutor;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter;
import com.oalgocraft.mind.companion.ai.CompanionCraftingHelper;
import com.oalgocraft.mind.companion.ai.CompanionGazeController;
import com.oalgocraft.mind.companion.ai.CompanionMeleeCombat;
import com.oalgocraft.mind.companion.ai.CompanionPathNavigator;
import com.oalgocraft.mind.companion.ai.CompanionPovFrameBus;
import com.oalgocraft.mind.companion.ai.CompanionRangedCombat;
import com.oalgocraft.mind.companion.ai.CompanionSceneAnalyzer;
import com.oalgocraft.mind.companion.ai.CompanionSchematicStudio;
import com.oalgocraft.mind.companion.ai.CompanionStorageNetworkBridge;
import com.oalgocraft.mind.companion.ai.CompanionTaskQueue;
import com.oalgocraft.mind.companion.ai.CompanionWorldQuery;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader;
import com.oalgocraft.mind.companion.debug.CompanionDebugEngine;
import com.oalgocraft.mind.companion.debug.DebugReportFormatter;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.companion.net.CompanionNetworking;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads;
import com.oalgocraft.mind.companion.voice.CompanionVoiceManager;
import com.oalgocraft.mind.companion.voice.CompanionVoiceProsody;
import com.oalgocraft.mind.companion.voice.PcmWavCodec;
import com.oalgocraft.mind.companion.voice.VoiceUtteranceBuffer;
import com.oalgocraft.mind.core.OalgoMindConfig;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Base64;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import java.util.stream.Stream;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.projectile.ProjectileUtil;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import net.neoforged.fml.loading.FMLEnvironment;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Unified RPC dispatcher for all {@code companion.*} and {@code debug.*} methods.
 *
 * <p>Executes directly on the server thread when running on a dedicated server or integrated
 * singleplayer server, and routes transparently over {@link CompanionNetworking} C2S/S2C payloads
 * when attached to a remote multiplayer server. Strictly free of client-side
 * and optional voicechat-mod imports.
 */
public final class CompanionRpcHandler {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.companion.rpc");
    private static final long DEFAULT_TIMEOUT_MS = 10_000L;
    private static final double CROSSHAIR_INSPECT_RANGE = 16.0;
    private static final double POV_CLIENT_MAX_DISTANCE = 96.0;
    private static final long POV_DEFAULT_CACHE_MAX_AGE_MS = 1_500L;
    private static final long POV_DEFAULT_CLIENT_TIMEOUT_MS = 1_200L;
    private static final long POV_MIN_CLIENT_TIMEOUT_MS = 100L;
    private static final long POV_MAX_CLIENT_TIMEOUT_MS = 10_000L;

    private static final AtomicReference<MinecraftServer> ACTIVE_SERVER = new AtomicReference<>();
    private static final AtomicReference<Method> CLIENT_POV_METHOD = new AtomicReference<>();
    private static final String FBX_BRIDGE_CLASS = "com.oalgocraft.mind.companion.client.FbxCompanionBridge";
    private static final boolean IS_CLIENT_DIST = resolveClientDist();
    private static final AtomicLong POV_REQUEST_SEQ = new AtomicLong(System.nanoTime());
    private static final String[] BATCH_OBJECT_KEYS = {"values", "overrides", "toggles", "items", "menu"};
    private static final Object MISSING_REFLECT_SENTINEL = new Object();
    private static final AtomicReference<Object> FBX_BRIDGE_CLASS_CACHE = new AtomicReference<>();
    private static final ConcurrentHashMap<String, Object> FBX_BRIDGE_METHOD_CACHE = new ConcurrentHashMap<>();
    private static final AtomicReference<Path> CACHED_GAME_DIR = new AtomicReference<>();
    private static final Map<String, FbxModelCatalogReader.GoGoLocoPoseInfo> BASE_GOGOLOCO_POSES =
            buildBaseGoGoLocoPoses();
    private static final Map<String, String> POSE_CATEGORY_MAP = buildPoseCategoryMap();

    public static final Set<String> ALL_METHODS = Set.of(
            "companion.spawn",
            "companion.dismiss",
            "companion.recover",
            "companion.list",
            "companion.status",
            "companion.say",
            "companion.order",
            "companion.mode",
            "companion.teleport",
            "companion.follow",
            "companion.stay",
            "companion.goto",
            "companion.mine",
            "companion.chop",
            "companion.break",
            "companion.place",
            "companion.interact",
            "companion.craft",
            "companion.smelt",
            "companion.craft_tree",
            "companion.store",
            "companion.take",
            "companion.scan_storage",
            "companion.search_storage",
            "companion.withdraw",
            "companion.deposit",
            "companion.terminal_autocraft",
            "companion.give",
            "companion.drop",
            "companion.equip",
            "companion.attack",
            "companion.shoot",
            "companion.combat_style",
            "companion.guard",
            "companion.build_schematic",
            "companion.create_schematic",
            "companion.list_schematics",
            "companion.inventory",
            "companion.stop",
            "companion.pov",
            "companion.pov_stream",
            "companion.task_status",
            "companion.scan_area",
            "companion.look_around",
            "companion.look_at",
            "companion.lookup_recipe",
            "companion.play_animation",
            "companion.list_animations",
            "companion.hug",
            "companion.caress",
            "companion.dance",
            "companion.set_avatar",
            "companion.list_avatars",
            "companion.set_outfit",
            "companion.list_outfits",
            "companion.set_pose",
            "companion.get_avatar_catalog",
            "companion.apply_outfit_set",
            "companion.set_outfit_batch",
            "companion.reset_outfit",
            "companion.set_gogoloco",
            "companion.list_gogoloco",
            "companion.compound_appearance",
            "companion.set_expression",
            "companion.set_auto_emote",
            "companion.save_favorite_outfit",
            "companion.apply_favorite_outfit",
            "companion.speak_audio",
            "companion.voice_status",
            "companion.voice_recent",
            "companion.voice_audio",
            "companion.voice_stop",
            "companion.voice_config",
            "companion.voice_profile",
            "companion.voice_test",
            "debug.inspect_block",
            "debug.inspect_entity",
            "debug.inspect_area",
            "debug.test_block",
            "debug.test_item",
            "debug.test_recipe",
            "debug.test_entity",
            "debug.audit_mod",
            "debug.server_perf",
            "debug.server_logs"
    );

    private static final Set<String> OP_ONLY_ACTIONS = Set.of(
            "debug.test_block",
            "debug.test_item",
            "debug.test_entity",
            "debug.server_logs"
    );

    private static final Set<String> READ_ONLY_ACTIONS = Set.of(
            "companion.list",
            "companion.status",
            "companion.task_status",
            "companion.scan_area",
            "companion.look_around",
            "companion.scan_storage",
            "companion.search_storage",
            "companion.lookup_recipe",
            "companion.craft_tree",
            "companion.list_schematics",
            "companion.list_animations",
            "companion.inventory",
            "companion.list_avatars",
            "companion.list_outfits",
            "companion.get_avatar_catalog",
            "companion.list_gogoloco",
            "companion.voice_status",
            "companion.voice_recent",
            "companion.voice_audio",
            "companion.pov",
            "debug.inspect_block",
            "debug.inspect_entity",
            "debug.inspect_area",
            "debug.inspect_crosshair",
            "debug.test_recipe",
            "debug.audit_mod",
            "debug.server_perf"
    );

    private CompanionRpcHandler() {
    }

    /** Immutable result of a pure-Java companion/debug authorization decision. */
    public record PermissionDecision(boolean allowed, String code, String reason) {
        public static PermissionDecision allow() {
            return new PermissionDecision(true, "OK", "");
        }

        public static PermissionDecision deny(String code, String reason) {
            return new PermissionDecision(false, code, reason);
        }
    }

    /**
     * Pure static owner/OP permission checker (legacy 6-arg overload kept for existing callers/tests).
     */
    public static PermissionDecision checkPermission(
            boolean isSingleplayer,
            boolean isOp,
            UUID requesterUuid,
            UUID ownerUuid,
            boolean requiresOp,
            boolean isMutating
    ) {
        return checkPermission(isSingleplayer, isOp, requesterUuid, ownerUuid, requiresOp, isMutating, false);
    }

    /**
     * Pure static owner/OP permission checker with server-wide {@code opOnlyMode} enforcement.
     */
    public static PermissionDecision checkPermission(
            boolean isSingleplayer,
            boolean isOp,
            UUID requesterUuid,
            UUID ownerUuid,
            boolean requiresOp,
            boolean isMutating,
            boolean opOnlyMode
    ) {
        if (isSingleplayer || isOp) {
            return PermissionDecision.allow();
        }
        if (opOnlyMode) {
            return PermissionDecision.deny("OP_REQUIRED", "OP permission required to use OalgoMind");
        }
        if (requiresOp) {
            return PermissionDecision.deny("OP_REQUIRED", "OP permission required for this action");
        }
        if (!isMutating) {
            return PermissionDecision.allow();
        }
        if (ownerUuid == null) {
            return PermissionDecision.deny("OP_REQUIRED", "OP permission required to control unowned companion");
        }
        if (requesterUuid != null && requesterUuid.equals(ownerUuid)) {
            return PermissionDecision.allow();
        }
        return PermissionDecision.deny("NOT_OWNER", "Only the companion owner or an OP may perform this action");
    }

    /**
     * Pure static permission guard for {@code companion.build_schematic}'s
     * {@code autoSupplyFromInventory=false} (creative free-block placement) option: strictly
     * requires OP or singleplayer even when server-wide {@code opOnlyMode} is disabled.
     */
    public static PermissionDecision checkBuildSchematicAutoSupplyPermission(
            boolean isSingleplayer,
            boolean isOp,
            boolean autoSupplyFromInventory
    ) {
        if (autoSupplyFromInventory || isSingleplayer || isOp) {
            return PermissionDecision.allow();
        }
        return PermissionDecision.deny("OP_REQUIRED",
                "OP permission required to disable autoSupplyFromInventory (creative placement)");
    }

    public static boolean requiresOp(String method) {
        if (method == null) {
            return false;
        }
        if (OP_ONLY_ACTIONS.contains(method)) {
            return true;
        }
        String norm = normalizeMethodFast(method);
        return norm != method && OP_ONLY_ACTIONS.contains(norm);
    }

    public static boolean isMutating(String method) {
        if (method == null) {
            return true;
        }
        if ("debug.inspect_crosshair".equals(method) || READ_ONLY_ACTIONS.contains(method)) {
            return false;
        }
        String norm = normalizeMethodFast(method);
        if (norm == method) {
            return true;
        }
        if ("debug.inspect_crosshair".equals(norm)) {
            return false;
        }
        return !READ_ONLY_ACTIONS.contains(norm);
    }

    /**
     * Pure-Java policy check: ONLY explicit {@code companion.recover} may trigger a destructive
     * respawn from {@code CompanionSavedData}. Background polls and normal RPCs
     * ({@code companion.status}, {@code companion.teleport}, {@code companion.follow}, etc.)
     * MUST ONLY perform non-destructive chunk reclaim.
     */
    public static boolean allowsDestructiveRespawn(String method) {
        if (method == null) {
            return false;
        }
        if ("companion.recover".equals(method)) {
            return true;
        }
        String norm = normalizeMethodFast(method);
        return norm != method && "companion.recover".equals(norm);
    }

    private static String normalizeMethodFast(String method) {
        int len = method.length();
        if (len == 0) {
            return method;
        }
        boolean needsNorm = method.charAt(0) <= ' ' || method.charAt(len - 1) <= ' ';
        if (!needsNorm) {
            for (int i = 0; i < len; i++) {
                char c = method.charAt(i);
                if (c >= 'A' && c <= 'Z') {
                    needsNorm = true;
                    break;
                }
            }
        }
        return needsNorm ? method.trim().toLowerCase(Locale.ROOT) : method;
    }

    public static void setServer(MinecraftServer server) {
        ACTIVE_SERVER.set(server);
        if (server == null) {
            CompanionPovFrameBus.get().clearAll();
        }
    }

    public static MinecraftServer getServer() {
        return ACTIVE_SERVER.get();
    }

    public static void registerAll() {
        registerAll(MindContext.get());
    }

    public static void registerAll(MindContext context) {
        if (context == null) {
            return;
        }
        for (String method : ALL_METHODS) {
            context.registerRpc(method, params -> dispatchRpc(method, params != null ? params : new JsonObject()));
        }
        wirePovFrameEventPublisher(context);
    }

    /**
     * Wires {@link CompanionPovFrameBus} so completed client POV frames publish live
     * {@code "companion.pov_frame"} SSE events through {@link MindContext} / {@code EventBusStream}.
     */
    public static void wirePovFrameEventPublisher(MindContext context) {
        if (context == null) {
            return;
        }
        CompanionPovFrameBus.get().setEventPublisher((topic, payload) -> {
            String safeTopic = (topic == null || topic.isBlank())
                    ? CompanionPovFrameBus.EVENT_TOPIC
                    : topic;
            JsonObject safePayload = payload != null ? payload.deepCopy() : new JsonObject();
            if (!safePayload.has("companionName") && !safePayload.has("name")) {
                UUID compUuid = tryParseUuid(JsonUtil.getString(safePayload, "companionUuid", ""));
                MinecraftServer srv = ACTIVE_SERVER.get();
                if (compUuid != null && srv != null) {
                    CompanionManager.findManager(srv)
                            .flatMap(mgr -> mgr.findByUuid(compUuid))
                            .ifPresent(c -> {
                                safePayload.addProperty("companionName", c.getCompanionName());
                                safePayload.addProperty("name", c.getCompanionName());
                            });
                }
            }
            if (context.events() instanceof EventBusStream bus) {
                bus.publishOwned(safeTopic, "INFO", safePayload);
            } else {
                context.publish(safeTopic, "INFO", safePayload);
            }
        });
    }

    /**
     * Client/loopback RPC entry point: dispatches directly to the local server if present,
     * otherwise forwards asynchronously via C2S/S2C networking on multiplayer servers.
     */
    public static JsonObject dispatchRpc(String method, JsonObject params) {
        JsonObject p = params != null ? params : new JsonObject();

        // Client-local camera capture when available.
        if ("companion.pov".equals(method) && isClientDist()) {
            JsonObject pov = invokeClientPovCapture(p);
            if (pov != null && JsonUtil.getBool(pov, "ok", false)) {
                MinecraftServer sp = ACTIVE_SERVER.get();
                if (sp == null) {
                    sp = CompanionNetworking.getClientIntegratedServer();
                }
                boolean hasRenderedFrame = pov.has("base64")
                        || "client_pov".equals(JsonUtil.getString(pov, "mode", ""));
                if (hasRenderedFrame || sp == null) {
                    boolean includeScene = JsonUtil.getBool(p, "includeScene",
                            JsonUtil.getBool(p, "include_scene", true));
                    if (includeScene && !pov.has("scene") && sp != null) {
                        ServerPlayer spActor = resolveLoopbackActor(sp, p);
                        enrichClientPovWithScene(sp, spActor, true, p, pov);
                    }
                    return pov;
                }
            }
        }
        // Client-local FBX avatar/outfit discovery works even when connected to a remote server or title screen.
        if ("companion.list_avatars".equals(method)) {
            return buildListAvatarsResult();
        }
        if ("companion.list_outfits".equals(method) && isClientDist()) {
            String explicitModel = JsonUtil.getString(p, "model", JsonUtil.getString(p, "fbxModel", ""));
            String companionKey = JsonUtil.getString(p, "uuid", JsonUtil.getString(p, "companion", JsonUtil.getString(p, "name", "")));
            if (!explicitModel.isBlank() && companionKey.isBlank()) {
                return buildListOutfitsResult(explicitModel, null);
            }
        }
        if ("companion.get_avatar_catalog".equals(method) && isClientDist()) {
            String explicitModel = JsonUtil.getString(p, "model", JsonUtil.getString(p, "fbxModel", ""));
            String companionKey = JsonUtil.getString(p, "uuid", JsonUtil.getString(p, "companion", JsonUtil.getString(p, "name", "")));
            if (!explicitModel.isBlank() && companionKey.isBlank()) {
                boolean includeRaw = JsonUtil.getBool(p, "includeRaw", JsonUtil.getBool(p, "include_raw", false));
                return buildAvatarCatalogResult(explicitModel, null, includeRaw);
            }
        }

        // Check local dedicated server or integrated singleplayer server first.
        MinecraftServer localServer = ACTIVE_SERVER.get();
        if (localServer == null) {
            localServer = CompanionNetworking.getClientIntegratedServer();
        }
        if (localServer != null) {
            final MinecraftServer serverRef = localServer;
            ServerPlayer actor = resolveLoopbackActor(serverRef, p);
            // Loopback HTTP/JSON-RPC callers already authenticated with a 256-bit Bearer token.
            boolean privilegedLoopback = true;
            if ("companion.speak_audio".equals(method)) {
                return handleSpeakAudioDirect(serverRef, actor, privilegedLoopback, p);
            }
            if ("companion.pov".equals(method)) {
                return handlePovDirect(serverRef, actor, privilegedLoopback, p);
            }
            return executeOnServerThread(serverRef, () -> handleServerActionInternal(serverRef, actor, privilegedLoopback, method, p));
        }

        // Multiplayer client path.
        if (isClientDist() && CompanionNetworking.hasClientServerConnection()) {
            if ("companion.speak_audio".equals(method)) {
                return dispatchSpeakAudioRemote(p);
            }
            if ("companion.voice_recent".equals(method)) {
                int limit = JsonUtil.getInt(p, "limit", CompanionVoiceManager.MAX_RECENT_UTTERANCES);
                JsonObject local = CompanionVoiceManager.getInstance().recentJson(limit);
                if (JsonUtil.getInt(local, "count", 0) > 0) {
                    return local;
                }
            }
            if ("companion.voice_audio".equals(method)) {
                String uid = JsonUtil.getString(p, "utteranceId", "");
                Optional<byte[]> audio = CompanionVoiceManager.getInstance().getUtteranceAudio(uid);
                if (audio.isPresent()) {
                    JsonObject o = JsonUtil.ok();
                    o.addProperty("utteranceId", uid);
                    o.addProperty("format", "wav");
                    o.addProperty("sampleRate", PcmWavCodec.SAMPLE_RATE_STT);
                    o.addProperty("bytes", audio.get().length);
                    o.addProperty("audioBase64", Base64.getEncoder().encodeToString(audio.get()));
                    return o;
                }
            }
            JsonObject action = p.deepCopy();
            action.addProperty("action", method);
            return awaitRemote(CompanionNetworking.sendActionAsync(action, DEFAULT_TIMEOUT_MS), method);
        }

        // Read-only fallback for voice state even without active world.
        if ("companion.voice_status".equals(method)) {
            return CompanionNetworking.buildVoiceStatusForPlayer(null);
        }
        if ("companion.voice_recent".equals(method)) {
            return CompanionVoiceManager.getInstance().recentJson(
                    JsonUtil.getInt(p, "limit", CompanionVoiceManager.MAX_RECENT_UTTERANCES));
        }
        if ("companion.list_outfits".equals(method)) {
            String modelKey = JsonUtil.getString(p, "model", JsonUtil.getString(p, "fbxModel", defaultFbxModelFromConfig()));
            return buildListOutfitsResult(modelKey, null);
        }
        if ("companion.get_avatar_catalog".equals(method)) {
            String modelKey = JsonUtil.getString(p, "model", JsonUtil.getString(p, "fbxModel", defaultFbxModelFromConfig()));
            boolean includeRaw = JsonUtil.getBool(p, "includeRaw", JsonUtil.getBool(p, "include_raw", false));
            return buildAvatarCatalogResult(modelKey, null, includeRaw);
        }
        if ("companion.list_gogoloco".equals(method)) {
            String category = JsonUtil.getString(p, "category", "");
            return buildListGoGoLocoResult((OalgoCompanionEntity) null, category);
        }
        if ("companion.list_animations".equals(method)) {
            String category = JsonUtil.getString(p, "category", JsonUtil.getString(p, "cat", ""));
            String query = JsonUtil.getString(p, "query", JsonUtil.getString(p, "q", ""));
            return CompanionAnimationController.listAnimationsJson(category, query);
        }
        if ("companion.list_schematics".equals(method)) {
            return CompanionSchematicStudio.listSchematics((Path) null);
        }
        return JsonUtil.err("NO_SERVER", "No integrated, dedicated, or remote server is currently active");
    }

    /**
     * Server-side entry point for C2S {@code CompanionActionC2SPayload}. Always verifies
     * owner/OP permissions against {@code player}.
     */
    public static JsonObject handleServerAction(ServerPlayer player, JsonObject actionObj) {
        if (player == null) {
            return JsonUtil.err("NO_PLAYER", "Missing server player");
        }
        MinecraftServer server = player.level().getServer();
        if (server == null) {
            return JsonUtil.err("NO_SERVER", "Missing MinecraftServer");
        }
        String method = JsonUtil.getString(actionObj, "action",
                JsonUtil.getString(actionObj, "method", ""));
        if (method == null || method.isBlank()) {
            return JsonUtil.err("MISSING_ACTION", "Missing 'action' field");
        }
        return handleServerActionInternal(server, player, false, method.trim(), actionObj);
    }

    private static JsonObject handleServerActionInternal(
            MinecraftServer server,
            ServerPlayer requester,
            boolean privilegedLoopback,
            String method,
            JsonObject p
    ) {
        boolean isSingleplayer = server.isSingleplayer() || privilegedLoopback;
        boolean isOp = privilegedLoopback || (requester != null && CompanionManager.isOp(requester));
        boolean opOnlyMode = CompanionManager.isOpOnly();
        UUID reqUuid = requester != null ? requester.getUUID() : null;
        CompanionManager manager = CompanionManager.get(server);
        CompanionVoiceManager vm = CompanionVoiceManager.getInstance();
        CompanionDebugEngine dbg = CompanionDebugEngine.getInstance();

        // Enforce server-wide OP-only gate on ALL companion/debug RPCs when enabled.
        if (!isSingleplayer && opOnlyMode && !isOp) {
            PermissionDecision opOnlyGate = checkPermission(
                    isSingleplayer, isOp, reqUuid, null, false, isMutating(method), opOnlyMode);
            return JsonUtil.err(opOnlyGate.code(), opOnlyGate.reason());
        }

        // Check global OP gate for dangerous debug mutations first.
        if (requiresOp(method)) {
            PermissionDecision opGate = checkPermission(isSingleplayer, isOp, reqUuid, null, true, true, opOnlyMode);
            if (!opGate.allowed()) {
                return JsonUtil.err(opGate.code(), opGate.reason());
            }
        }

        try {
            return switch (method) {
                case "companion.spawn" -> handleSpawn(server, manager, requester, p);
                case "companion.dismiss" -> handleDismiss(manager, requester, isSingleplayer, isOp, p);
                case "companion.recover" -> handleRecover(server, manager, requester, isSingleplayer, isOp, p);
                case "companion.list" -> handleList(manager, requester, isOp || isSingleplayer, p);
                case "companion.status" -> withCompanionOrRecover(server, manager, requester, isSingleplayer, isOp, false, p,
                        c -> {
                            JsonObject o = c.toSnapshotJson();
                            o.addProperty("ok", true);
                            o.add("taskQueue", CompanionTaskQueue.get(c).statusJson());
                            return o;
                        });
                case "companion.task_status" -> withCompanion(manager, requester, isSingleplayer, isOp, false, p,
                        c -> {
                            int histLimit = JsonUtil.getInt(p, "historyLimit", 8);
                            CompanionActionExecutor.BehaviorState bState = CompanionActionExecutor.getBehavior(c.getUUID());
                            String modeStr = (bState != null && bState.mode != null) ? bState.mode.name() : "IDLE";
                            return CompanionTaskQueue.get(c).taskStatusJson(
                                    c.getCompanionName(),
                                    c.level().dimension().identifier().toString(),
                                    modeStr,
                                    c.getStatusText(),
                                    c.getActiveTask(),
                                    histLimit,
                                    System.currentTimeMillis()
                            );
                        });
                case "companion.scan_area" -> withCompanion(manager, requester, isSingleplayer, isOp, false, p,
                        c -> {
                            int radius = JsonUtil.getInt(p, "radius", CompanionWorldQuery.DEFAULT_SCAN_RADIUS);
                            int yRange = JsonUtil.getInt(p, "yRange", CompanionWorldQuery.DEFAULT_Y_RANGE);
                            int maxCat = JsonUtil.getInt(p, "maxTargetsPerCategory",
                                    CompanionWorldQuery.DEFAULT_MAX_PER_CATEGORY);
                            List<Integer> padSizes = parseIntList(p, "padSizes");
                            return CompanionWorldQuery.scanArea(c, radius, yRange, padSizes, maxCat);
                        });
                case "companion.look_around" -> withCompanion(manager, requester, isSingleplayer, isOp, false, p,
                        c -> {
                            if (!(c.level() instanceof ServerLevel level)) {
                                return JsonUtil.err("NO_LEVEL", "Missing server level");
                            }
                            int range = JsonUtil.getInt(p, "range", JsonUtil.getInt(p, "radius", 40));
                            String direction = JsonUtil.getString(p, "direction", "owner");
                            return CompanionWorldQuery.lookAround(level, c, range, direction);
                        });
                case "companion.look_at" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            if (!(c.level() instanceof ServerLevel level)) {
                                return JsonUtil.err("NO_LEVEL", "Missing server level");
                            }
                            JsonObject res = CompanionGazeController.lookAt(level, c, p);
                            if (JsonUtil.getBool(res, "ok", false)) {
                                res.addProperty("name", c.getCompanionName());
                                res.addProperty("uuid", c.getStringUUID());
                                CompanionNetworking.markRosterDirty();
                            }
                            return res;
                        });
                case "companion.lookup_recipe" -> {
                    Optional<OalgoCompanionEntity> optComp = resolveCompanion(manager, requester, isOp || isSingleplayer, p);
                    ServerLevel level = resolveLevel(server, requester, optComp.orElse(null), p);
                    String explicitInput = JsonUtil.getString(p, "input", "");
                    String query = JsonUtil.getString(p, "query",
                            JsonUtil.getString(p, "item",
                                    JsonUtil.getString(p, "output", explicitInput)));
                    String defaultMode = (!explicitInput.isBlank() && !p.has("query")
                            && !p.has("item") && !p.has("output")) ? "input" : "output";
                    String mode = JsonUtil.getString(p, "mode", defaultMode);
                    String typeFilter = JsonUtil.getString(p, "type", "");
                    int limit = JsonUtil.getInt(p, "limit", CompanionWorldQuery.DEFAULT_RECIPE_LIMIT);
                    yield CompanionWorldQuery.lookupRecipe(level, optComp.orElse(null), query, mode, typeFilter, limit);
                }
                case "companion.craft_tree" -> {
                    Optional<OalgoCompanionEntity> optComp = resolveCompanion(manager, requester, isOp || isSingleplayer, p);
                    ServerLevel level = resolveLevel(server, requester, optComp.orElse(null), p);
                    String item = JsonUtil.getString(p, "item", JsonUtil.getString(p, "query", ""));
                    int count = JsonUtil.getInt(p, "count", 1);
                    int maxDepth = JsonUtil.getInt(p, "maxDepth", JsonUtil.getInt(p, "max_depth", 4));
                    int storageRadius = JsonUtil.getInt(p, "storageRadius",
                            JsonUtil.getInt(p, "storage_radius", JsonUtil.getInt(p, "radius", 16)));
                    yield CompanionWorldQuery.buildCraftTree(level, optComp.orElse(null), item, count, maxDepth, storageRadius);
                }
                case "companion.scan_storage" -> withCompanion(manager, requester, isSingleplayer, isOp, false, p,
                        c -> {
                            if (!(c.level() instanceof ServerLevel level)) {
                                return JsonUtil.err("NO_LEVEL", "Missing server level");
                            }
                            int radius = JsonUtil.getInt(p, "radius", 16);
                            String query = JsonUtil.getString(p, "query", "");
                            int maxContainers = JsonUtil.getInt(p, "maxContainers",
                                    JsonUtil.getInt(p, "max_containers", 24));
                            int maxItems = JsonUtil.getInt(p, "maxItems",
                                    JsonUtil.getInt(p, "max_items",
                                            JsonUtil.getInt(p, "maxItemsPerContainer", 32)));
                            return CompanionStorageNetworkBridge.scanNearbyStorage(
                                    level, c.blockPosition(), radius, query, maxContainers, maxItems);
                        });
                case "companion.search_storage" -> withCompanion(manager, requester, isSingleplayer, isOp, false, p,
                        c -> {
                            if (!(c.level() instanceof ServerLevel level)) {
                                return JsonUtil.err("NO_LEVEL", "Missing server level");
                            }
                            String query = JsonUtil.getString(p, "query", JsonUtil.getString(p, "item", ""));
                            int radius = JsonUtil.getInt(p, "radius", 16);
                            int limit = JsonUtil.getInt(p, "limit", 24);
                            return CompanionStorageNetworkBridge.searchStorage(
                                    level, c.blockPosition(), radius, query, limit);
                        });
                case "companion.withdraw" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String query = JsonUtil.getString(p, "query", JsonUtil.getString(p, "item", ""));
                            int count = JsonUtil.getInt(p, "count", 64);
                            int radius = JsonUtil.getInt(p, "radius", 16);
                            BlockPos preferredPos = readOptionalBlockPos(p);
                            return CompanionStorageNetworkBridge.withdrawFromNearbyStorage(
                                    c, query, count, radius, preferredPos);
                        });
                case "companion.deposit" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String filter = JsonUtil.getString(p, "filter", JsonUtil.getString(p, "query", ""));
                            int radius = JsonUtil.getInt(p, "radius", 16);
                            BlockPos preferredPos = readOptionalBlockPos(p);
                            return CompanionStorageNetworkBridge.depositToNearbyStorage(
                                    c, filter, radius, preferredPos);
                        });
                case "companion.terminal_autocraft" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String item = JsonUtil.getString(p, "item", JsonUtil.getString(p, "query", ""));
                            int count = JsonUtil.getInt(p, "count", 1);
                            int radius = JsonUtil.getInt(p, "radius", 16);
                            BlockPos preferredPos = readOptionalBlockPos(p);
                            return CompanionStorageNetworkBridge.requestTerminalAutocraft(
                                    c, item, count, radius, preferredPos);
                        });
                case "companion.smelt" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String item = JsonUtil.getString(p, "item", JsonUtil.getString(p, "query", ""));
                            int count = JsonUtil.getInt(p, "count", 1);
                            int storageRadius = JsonUtil.getInt(p, "storageRadius",
                                    JsonUtil.getInt(p, "storage_radius", JsonUtil.getInt(p, "radius", 16)));
                            return CompanionCraftingHelper.smelt(c, item, count, storageRadius);
                        });
                case "companion.say" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String text = JsonUtil.getString(p, "text", JsonUtil.getString(p, "message", ""));
                            if (text.isBlank()) {
                                return JsonUtil.err("MISSING_TEXT", "Missing 'text'");
                            }
                            CompanionChatRouter.notifyExternalReply(c.getUUID());
                            c.sayToNearby(text);
                            boolean speak = JsonUtil.getBool(p, "speak", false);
                            if (speak) {
                                JsonObject ttsEv = new JsonObject();
                                ttsEv.addProperty("companionUuid", c.getUUID().toString());
                                ttsEv.addProperty("companionName", c.getCompanionName());
                                ttsEv.addProperty("text", text);
                                CompanionManager.publishEvent("companion.tts_request", ttsEv);
                            }
                            CompanionNetworking.markRosterDirty();
                            JsonObject o = JsonUtil.ok();
                            o.addProperty("name", c.getCompanionName());
                            o.addProperty("uuid", c.getUUID().toString());
                            o.addProperty("text", text);
                            o.addProperty("ttsRequested", speak);
                            return o;
                        });
                case "companion.order" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String text = JsonUtil.getString(p, "text", JsonUtil.getString(p, "order", ""));
                            if (text.isBlank()) {
                                return JsonUtil.err("MISSING_TEXT", "Missing 'text'");
                            }
                            CompanionNetworking.markRosterDirty();
                            return CompanionChatRouter.handleOrder(c, requester, text);
                        });
                case "companion.mode" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String mode = JsonUtil.getString(p, "aiMode", JsonUtil.getString(p, "mode", "hybrid"));
                            String norm = CompanionProfile.normalizeAiMode(mode);
                            c.setAiMode(norm);
                            CompanionNetworking.markRosterDirty();
                            JsonObject o = JsonUtil.ok();
                            o.addProperty("name", c.getCompanionName());
                            o.addProperty("aiMode", norm);
                            o.addProperty("message", c.getCompanionName() + " mode -> " + norm);
                            return o;
                        });
                case "companion.teleport" -> withCompanionOrRecover(server, manager, requester, isSingleplayer, isOp, true, p,
                        c -> handleTeleport(server, manager, requester, c, p));
                case "companion.follow" -> withCompanionOrRecover(server, manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String requestedName = extractExplicitPlayerName(p, "target", "targetPlayer", "player", "toPlayer");
                            ServerPlayer target = resolveNamedOrDefaultPlayer(server, requester, c, requestedName);
                            if (target == null) {
                                return requestedName != null
                                        ? JsonUtil.err("PLAYER_OFFLINE", "Target player is not online: " + requestedName)
                                        : JsonUtil.err("NO_PLAYER", "No target player to follow");
                            }
                            double minDist = JsonUtil.getDouble(p, "minDist", 2.5);
                            double maxDist = JsonUtil.getDouble(p, "maxDist", 6.0);
                            CompanionNetworking.markRosterDirty();
                            return CompanionActionExecutor.follow(c, target, minDist, maxDist);
                        });
                case "companion.stay" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            CompanionNetworking.markRosterDirty();
                            return CompanionActionExecutor.stay(c);
                        });
                case "companion.goto" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            double x = JsonUtil.getDouble(p, "x", c.getX());
                            double y = JsonUtil.getDouble(p, "y", c.getY());
                            double z = JsonUtil.getDouble(p, "z", c.getZ());
                            CompanionNetworking.markRosterDirty();
                            return CompanionActionExecutor.gotoPos(c, x, y, z);
                        });
                case "companion.mine" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String query = JsonUtil.getString(p, "query", "iron_ore");
                            int count = JsonUtil.getInt(p, "count", 8);
                            int radius = JsonUtil.getInt(p, "radius", 16);
                            CompanionNetworking.markRosterDirty();
                            return CompanionActionExecutor.mine(c, query, count, radius);
                        });
                case "companion.chop" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            int count = JsonUtil.getInt(p, "count", 8);
                            int radius = JsonUtil.getInt(p, "radius", 16);
                            boolean replant = JsonUtil.getBool(p, "replant", true);
                            CompanionNetworking.markRosterDirty();
                            return CompanionActionExecutor.chop(c, count, radius, replant);
                        });
                case "companion.break" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            BlockPos pos = readBlockPos(p, c.blockPosition());
                            return CompanionActionExecutor.breakBlock(c, pos);
                        });
                case "companion.place" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            boolean hasCoords = p != null && (p.has("x") || p.has("y") || p.has("z"));
                            BlockPos pos = hasCoords ? readBlockPos(p, c.blockPosition().relative(c.getDirection())) : null;
                            String item = JsonUtil.getString(p, "item", "");
                            Direction face = parseDirection(JsonUtil.getString(p, "face", "up"));
                            return CompanionActionExecutor.placeBlock(c, pos, item, face);
                        });
                case "companion.interact" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String entityUuid = JsonUtil.getString(p, "entityUuid", "");
                            if (!entityUuid.isBlank()) {
                                UUID targetId = tryParseUuid(entityUuid);
                                if (targetId == null) {
                                    return JsonUtil.err("INVALID_UUID", "Invalid entityUuid");
                                }
                                return CompanionActionExecutor.interactEntity(c, targetId);
                            }
                            BlockPos pos = readBlockPos(p, c.blockPosition().relative(c.getDirection()));
                            Direction face = parseDirection(JsonUtil.getString(p, "face", "up"));
                            return CompanionActionExecutor.interactBlock(c, pos, face);
                        });
                case "companion.craft" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String item = JsonUtil.getString(p, "item",
                                    JsonUtil.getString(p, "recipe", JsonUtil.getString(p, "query", "")));
                            int count = JsonUtil.getInt(p, "count", 1);
                            boolean pullFromStorage = JsonUtil.getBool(p, "pullFromStorage",
                                    JsonUtil.getBool(p, "pull_from_storage", true));
                            int storageRadius = JsonUtil.getInt(p, "storageRadius",
                                    JsonUtil.getInt(p, "storage_radius", JsonUtil.getInt(p, "radius", 16)));
                            boolean allowTerminalAutocraft = JsonUtil.getBool(p, "allowTerminalAutocraft",
                                    JsonUtil.getBool(p, "allow_terminal_autocraft", false));
                            return CompanionCraftingHelper.craft(
                                    c, item, count, pullFromStorage, storageRadius, allowTerminalAutocraft);
                        });
                case "companion.store" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            BlockPos pos = readBlockPos(p, c.blockPosition().below());
                            String filter = JsonUtil.getString(p, "filter", "");
                            return CompanionActionExecutor.storeToContainer(c, pos, filter);
                        });
                case "companion.take" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            BlockPos pos = readBlockPos(p, c.blockPosition().below());
                            String query = JsonUtil.getString(p, "query", "");
                            int count = JsonUtil.getInt(p, "count", 64);
                            return CompanionActionExecutor.takeFromContainer(c, pos, query, count);
                        });
                case "companion.give" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String query = JsonUtil.getString(p, "query", "");
                            int count = JsonUtil.getInt(p, "count", 1);
                            return CompanionActionExecutor.giveToOwner(c, query, count);
                        });
                case "companion.drop" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String query = JsonUtil.getString(p, "query", "");
                            int count = JsonUtil.getInt(p, "count", 0);
                            JsonObject res = CompanionActionExecutor.dropItem(c, query, count);
                            CompanionNetworking.markRosterDirty();
                            return res;
                        });
                case "companion.equip" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String query = JsonUtil.getBool(p, "auto", false) ? "auto" : JsonUtil.getString(p, "query", "auto");
                            return CompanionActionExecutor.equip(c, query);
                        });
                case "companion.attack" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String target = JsonUtil.getString(p, "targetUuid",
                                    JsonUtil.getString(p, "entityType", JsonUtil.getString(p, "type", "")));
                            CompanionNetworking.markRosterDirty();
                            return CompanionActionExecutor.attack(c, target);
                        });
                case "companion.shoot" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String targetUuid = JsonUtil.getString(p, "targetUuid",
                                    JsonUtil.getString(p, "target_uuid", ""));
                            String entityType = JsonUtil.getString(p, "entityType",
                                    JsonUtil.getString(p, "entity_type", JsonUtil.getString(p, "type", "")));
                            String weapon = JsonUtil.getString(p, "weapon", "auto");
                            CompanionNetworking.markRosterDirty();
                            return CompanionActionExecutor.shoot(c, targetUuid, entityType, weapon);
                        });
                case "companion.combat_style" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String style = JsonUtil.getString(p, "style",
                                    JsonUtil.getString(p, "combatStyle",
                                            JsonUtil.getString(p, "combat_style", "")));
                            CompanionNetworking.markRosterDirty();
                            return CompanionActionExecutor.setCombatStyle(c, style);
                        });
                case "companion.guard" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String requestedName = extractExplicitPlayerName(p, "target", "targetPlayer", "player", "toPlayer");
                            ServerPlayer target = resolveNamedOrDefaultPlayer(server, requester, c, requestedName);
                            if (target == null) {
                                return requestedName != null
                                        ? JsonUtil.err("PLAYER_OFFLINE", "Target player is not online: " + requestedName)
                                        : JsonUtil.err("NO_PLAYER", "No player to guard");
                            }
                            double radius = JsonUtil.getDouble(p, "radius", 12.0);
                            CompanionNetworking.markRosterDirty();
                            return CompanionActionExecutor.guard(c, target, radius);
                        });
                case "companion.build_schematic" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String schematic = JsonUtil.getString(p, "schematic",
                                    JsonUtil.getString(p, "schematicName",
                                            JsonUtil.getString(p, "schematic_name",
                                                    JsonUtil.getString(p, "path",
                                                            JsonUtil.getString(p, "name", "")))));
                            int ox = JsonUtil.getInt(p, "originX", JsonUtil.getInt(p, "x", c.blockPosition().getX()));
                            int oy = JsonUtil.getInt(p, "originY", JsonUtil.getInt(p, "y", c.blockPosition().getY()));
                            int oz = JsonUtil.getInt(p, "originZ", JsonUtil.getInt(p, "z", c.blockPosition().getZ()));
                            boolean dryRun = JsonUtil.getBool(p, "dryRun", JsonUtil.getBool(p, "dry_run", false));
                            Map<String, String> paletteOverrides = extractStringMap(p, "palette");
                            boolean autoSupply = JsonUtil.getBool(p, "autoSupplyFromInventory",
                                    JsonUtil.getBool(p, "auto_supply", JsonUtil.getBool(p, "autoSupply", true)));
                            PermissionDecision supplyPerm = checkBuildSchematicAutoSupplyPermission(
                                    isSingleplayer, isOp, autoSupply);
                            if (!supplyPerm.allowed()) {
                                return JsonUtil.err(supplyPerm.code(), supplyPerm.reason());
                            }
                            String rotation = JsonUtil.getString(p, "rotation", "NONE");
                            String mirror = JsonUtil.getString(p, "mirror", "NONE");
                            boolean allowSubstitution = JsonUtil.getBool(p, "allowSubstitution",
                                    JsonUtil.getBool(p, "interchangeableMaterials", true));
                            CompanionNetworking.markRosterDirty();
                            return CompanionActionExecutor.buildSchematic(
                                    c, schematic, new BlockPos(ox, oy, oz), dryRun,
                                    paletteOverrides, autoSupply, rotation, mirror, allowSubstitution);
                        });
                case "companion.create_schematic" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> handleCreateSchematic(server, requester, c, p));
                case "companion.list_schematics" -> {
                    ServerLevel level = resolveLevel(server, requester, null, p);
                    yield CompanionActionExecutor.listSchematics(level);
                }
                case "companion.play_animation" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> handlePlayAnimation(c, p));
                case "companion.list_animations" -> {
                    String category = JsonUtil.getString(p, "category", JsonUtil.getString(p, "cat", ""));
                    String query = JsonUtil.getString(p, "query",
                            JsonUtil.getString(p, "q", JsonUtil.getString(p, "search", "")));
                    yield CompanionAnimationController.listAnimationsJson(category, query);
                }
                case "companion.hug" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> handleSocialAffection(server, requester, c, p, true));
                case "companion.caress" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> handleSocialAffection(server, requester, c, p, false));
                case "companion.dance" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> handleDance(c, p));
                case "companion.inventory" -> withCompanion(manager, requester, isSingleplayer, isOp, false, p,
                        c -> {
                            JsonObject o = JsonUtil.ok();
                            o.addProperty("name", c.getCompanionName());
                            o.add("inventory", c.getInventory().toJson());
                            return o;
                        });
                case "companion.stop" -> handleStop(manager, vm, requester, isSingleplayer, isOp, p);
                case "companion.pov" -> handlePovDirect(server, requester, privilegedLoopback, p);
                case "companion.pov_stream" -> handlePovStream(server, manager, requester, isSingleplayer, isOp, p);
                case "companion.set_avatar" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> {
                            String rawModel = JsonUtil.getString(p, "model",
                                    JsonUtil.getString(p, "fbxModel", ""));
                            String norm = CompanionProfile.normalizeFbxModel(rawModel);
                            c.setFbxModel(norm);
                            CompanionNetworking.markRosterDirty();
                            JsonObject o = JsonUtil.ok();
                            o.addProperty("name", c.getCompanionName());
                            o.addProperty("uuid", c.getStringUUID());
                            o.addProperty("fbxModel", c.getFbxModel());
                            String display = (norm.isEmpty() || CompanionProfile.FBX_MODEL_NONE.equals(norm))
                                    ? "none (PNG)" : norm;
                            o.addProperty("message", c.getCompanionName() + " avatar -> " + display);
                            return o;
                        });
                case "companion.list_avatars" -> buildListAvatarsResult();
                case "companion.set_outfit" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> handleSetOutfit(c, p));
                case "companion.list_outfits" -> {
                    Optional<OalgoCompanionEntity> target = resolveCompanion(manager, requester, isOp || isSingleplayer, p);
                    String explicitModel = JsonUtil.getString(p, "model", JsonUtil.getString(p, "fbxModel", ""));
                    String resolvedModel = !explicitModel.isBlank()
                            ? CompanionProfile.normalizeFbxModel(explicitModel)
                            : target.map(c -> effectiveModelFor(c.getFbxModel())).orElse(defaultFbxModelFromConfig());
                    yield buildListOutfitsResult(resolvedModel, target.orElse(null));
                }
                case "companion.set_pose" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> handleSetPose(c, p));
                case "companion.get_avatar_catalog" -> {
                    Optional<OalgoCompanionEntity> target = resolveCompanion(manager, requester, isOp || isSingleplayer, p);
                    String explicitModel = JsonUtil.getString(p, "model", JsonUtil.getString(p, "fbxModel", ""));
                    String resolvedModel = !explicitModel.isBlank()
                            ? CompanionProfile.normalizeFbxModel(explicitModel)
                            : target.map(c -> effectiveModelFor(c.getFbxModel())).orElse(defaultFbxModelFromConfig());
                    boolean includeRaw = JsonUtil.getBool(p, "includeRaw", JsonUtil.getBool(p, "include_raw", false));
                    yield buildAvatarCatalogResult(resolvedModel, target.orElse(null), includeRaw);
                }
                case "companion.apply_outfit_set" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> handleApplyOutfitSet(c, p));
                case "companion.set_outfit_batch" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> handleSetOutfitBatch(c, p));
                case "companion.reset_outfit" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        CompanionRpcHandler::handleResetOutfit);
                case "companion.set_gogoloco" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> handleSetGoGoLoco(c, p));
                case "companion.list_gogoloco" -> {
                    Optional<OalgoCompanionEntity> target = resolveCompanion(manager, requester, isOp || isSingleplayer, p);
                    String category = JsonUtil.getString(p, "category", "");
                    yield buildListGoGoLocoResult(target.orElse(null), category);
                }
                case "companion.compound_appearance" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> handleCompoundAppearance(c, p));
                case "companion.set_expression" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> handleSetExpression(c, p));
                case "companion.set_auto_emote" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> handleSetAutoEmote(c, p));
                case "companion.save_favorite_outfit" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> handleSaveFavoriteOutfit(c, p));
                case "companion.apply_favorite_outfit" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> handleApplyFavoriteOutfit(c, p));
                case "companion.speak_audio" -> handleSpeakAudioDirect(server, requester, privilegedLoopback, p);
                case "companion.voice_status" -> CompanionNetworking.buildVoiceStatusForPlayer(reqUuid);
                case "companion.voice_recent" -> {
                    int limit = JsonUtil.getInt(p, "limit", CompanionVoiceManager.MAX_RECENT_UTTERANCES);
                    List<VoiceUtteranceBuffer.CompletedUtterance> allRecent =
                            vm.getRecentUtterances(CompanionVoiceManager.MAX_RECENT_UTTERANCES);
                    JsonArray arr = new JsonArray();
                    int cappedLimit = Math.max(1, Math.min(CompanionVoiceManager.MAX_RECENT_UTTERANCES, limit));
                    for (VoiceUtteranceBuffer.CompletedUtterance u : allRecent) {
                        if (!canAccessUtterance(isSingleplayer, isOp, reqUuid, u, manager)) {
                            continue;
                        }
                        arr.add(CompanionVoiceManager.utteranceToMetaJson(u));
                        if (arr.size() >= cappedLimit) {
                            break;
                        }
                    }
                    JsonObject o = JsonUtil.ok();
                    o.addProperty("count", arr.size());
                    o.add("utterances", arr);
                    yield o;
                }
                case "companion.voice_audio" -> {
                    String uid = JsonUtil.getString(p, "utteranceId", "");
                    Optional<VoiceUtteranceBuffer.CompletedUtterance> uOpt = vm.getUtterance(uid);
                    if (uOpt.isEmpty()) {
                        yield JsonUtil.err("NOT_FOUND", "Utterance audio not found in memory: " + uid);
                    }
                    VoiceUtteranceBuffer.CompletedUtterance u = uOpt.get();
                    if (!canAccessUtterance(isSingleplayer, isOp, reqUuid, u, manager)) {
                        yield JsonUtil.err("NOT_OWNER", "Only the speaker, a listening companion owner, or an OP may access this audio");
                    }
                    byte[] audio = u.wav16k();
                    JsonObject o = JsonUtil.ok();
                    o.addProperty("utteranceId", uid);
                    o.addProperty("format", "wav");
                    o.addProperty("sampleRate", PcmWavCodec.SAMPLE_RATE_STT);
                    o.addProperty("bytes", audio.length);
                    o.addProperty("audioBase64", Base64.getEncoder().encodeToString(audio));
                    yield o;
                }
                case "companion.voice_stop" -> {
                    boolean all = JsonUtil.getBool(p, "all", false);
                    if (all && (isSingleplayer || isOp)) {
                        vm.stopAll();
                        yield JsonUtil.ok();
                    }
                    String target = JsonUtil.getString(p, "name", JsonUtil.getString(p, "uuid", ""));
                    if (target.isBlank()) {
                        for (OalgoCompanionEntity c : manager.list(requester, isOp || isSingleplayer)) {
                            vm.stopSpeaking(c.getUUID());
                        }
                        yield JsonUtil.ok();
                    }
                    yield withCompanion(manager, requester, isSingleplayer, isOp, true, p, c -> {
                        vm.stopSpeaking(c.getUUID());
                        JsonObject o = JsonUtil.ok();
                        o.addProperty("stopped", c.getCompanionName());
                        return o;
                    });
                }
                case "companion.voice_config" -> handleVoiceConfig(server, vm, requester, isSingleplayer, isOp, p);
                case "companion.voice_profile" -> {
                    boolean mutating = hasVoiceProfileMutation(p);
                    yield withCompanion(manager, requester, isSingleplayer, isOp, mutating, p,
                            c -> handleVoiceProfile(c, p, mutating));
                }
                case "companion.voice_test" -> withCompanion(manager, requester, isSingleplayer, isOp, true, p,
                        c -> handleVoiceTest(c, vm, p));
                case "debug.inspect_block" -> {
                    ServerLevel level = resolveLevel(server, requester, null, p);
                    BlockPos defaultPos = requester != null ? requester.blockPosition().below() : level.getRespawnData().pos();
                    BlockPos pos = readBlockPos(p, defaultPos);
                    JsonObject res = dbg.inspectBlock(level, pos);
                    res.addProperty("summary", DebugReportFormatter.formatBlockInspection(res, "en"));
                    yield res;
                }
                case "debug.inspect_crosshair" -> handleInspectCrosshair(server, dbg, requester);
                case "debug.inspect_entity" -> {
                    String uuidStr = JsonUtil.getString(p, "uuid", "");
                    Entity found = null;
                    if (!uuidStr.isBlank()) {
                        UUID u = tryParseUuid(uuidStr);
                        if (u != null) {
                            for (ServerLevel lvl : server.getAllLevels()) {
                                found = lvl.getEntity(u);
                                if (found != null) {
                                    break;
                                }
                            }
                        }
                    } else if (requester != null) {
                        found = raycastEntity(requester, CROSSHAIR_INSPECT_RANGE);
                    }
                    if (found == null) {
                        yield JsonUtil.err("NOT_FOUND", "No target entity found");
                    }
                    JsonObject res = dbg.inspectEntity(found);
                    res.addProperty("summary", DebugReportFormatter.formatEntityInspection(res, "en"));
                    yield res;
                }
                case "debug.inspect_area" -> {
                    ServerLevel level = resolveLevel(server, requester, null, p);
                    BlockPos center = readBlockPos(p, requester != null ? requester.blockPosition() : level.getRespawnData().pos());
                    int radius = JsonUtil.getInt(p, "radius", 24);
                    JsonObject res = dbg.inspectArea(level, center, radius);
                    res.addProperty("summary", DebugReportFormatter.formatAreaInspection(res, "en"));
                    yield res;
                }
                case "debug.test_block" -> {
                    OalgoCompanionEntity c = pickCompanionForDebug(manager, requester, isOp || isSingleplayer, p);
                    if (c == null) {
                        yield JsonUtil.err("NO_COMPANION", "Summon a companion first");
                    }
                    String blockId = JsonUtil.getString(p, "blockId", "");
                    BlockPos defaultPos = c.blockPosition().relative(c.getDirection(), 2);
                    BlockPos pos = readBlockPos(p, defaultPos);
                    boolean interact = JsonUtil.getBool(p, "interact", true);
                    boolean cleanup = JsonUtil.getBool(p, "cleanup", true);
                    yield dbg.testBlock(c, blockId, pos, interact, cleanup, requester);
                }
                case "debug.test_item" -> {
                    OalgoCompanionEntity c = pickCompanionForDebug(manager, requester, isOp || isSingleplayer, p);
                    if (c == null) {
                        yield JsonUtil.err("NO_COMPANION", "Summon a companion first");
                    }
                    String itemId = JsonUtil.getString(p, "itemId", "");
                    String action = JsonUtil.getString(p, "action", "use");
                    yield dbg.testItem(c, itemId, action, requester);
                }
                case "debug.test_recipe" -> {
                    ServerLevel level = resolveLevel(server, requester, null, p);
                    String output = JsonUtil.getString(p, "output", JsonUtil.getString(p, "recipe", ""));
                    yield dbg.testRecipe(level, output);
                }
                case "debug.test_entity" -> {
                    OalgoCompanionEntity c = pickCompanionForDebug(manager, requester, isOp || isSingleplayer, p);
                    if (c == null) {
                        yield JsonUtil.err("NO_COMPANION", "Summon a companion first");
                    }
                    String entityTypeId = JsonUtil.getString(p, "entityTypeId", "");
                    boolean cleanup = JsonUtil.getBool(p, "cleanup", true);
                    yield dbg.testEntity(c, entityTypeId, cleanup, requester);
                }
                case "debug.audit_mod" -> {
                    ServerLevel level = resolveLevel(server, requester, null, p);
                    String modId = JsonUtil.getString(p, "modId", "");
                    int radius = JsonUtil.getInt(p, "radius", 24);
                    BlockPos center = requester != null ? requester.blockPosition() : level.getRespawnData().pos();
                    yield dbg.auditMod(level, modId, center, radius);
                }
                case "debug.server_perf" -> {
                    JsonObject res = dbg.serverPerf(server);
                    res.addProperty("summary", DebugReportFormatter.formatServerPerf(res, "en"));
                    yield res;
                }
                case "debug.server_logs" -> {
                    long since = JsonUtil.getLong(p, "since", 0L);
                    int limit = JsonUtil.getInt(p, "limit", 100);
                    String level = JsonUtil.getString(p, "level", "WARN");
                    String search = JsonUtil.getString(p, "search", null);
                    yield dbg.serverLogs(since, limit, level, search);
                }
                default -> JsonUtil.err("UNKNOWN_ACTION", "Unknown companion/debug action: " + method);
            };
        } catch (Throwable t) {
            LOG.warn("[oalgomind] RPC {} failed: {}", method, t.getMessage());
            return JsonUtil.err("INTERNAL_ERROR", t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName());
        }
    }

    private static JsonObject handleSpawn(
            MinecraftServer server,
            CompanionManager manager,
            ServerPlayer requester,
            JsonObject p
    ) {
        ServerLevel level = requester != null ? (ServerLevel) requester.level() : server.overworld();
        String presetName = JsonUtil.getString(p, "preset", "Antigravity");
        CompanionProfile base = CompanionProfile.findPreset(presetName)
                .orElseGet(CompanionProfile::defaultPreset);
        String customName = JsonUtil.getString(p, "name", "");
        if (!customName.isBlank()) {
            base = base.withName(customName.trim());
        }
        if (p.has("role")) {
            base = base.withRole(JsonUtil.getString(p, "role", base.role()));
        }
        if (p.has("skinId")) {
            String skinId = JsonUtil.getString(p, "skinId", base.skinId());
            boolean slim = JsonUtil.getBool(p, "slim", base.slim());
            base = base.withSkin(skinId, slim);
        }
        if (p.has("aiMode")) {
            base = base.withAiMode(JsonUtil.getString(p, "aiMode", base.aiMode()));
        }
        if (p.has("autoChat")) {
            base = base.withAutoChat(JsonUtil.getBool(p, "autoChat", base.autoChat()));
        }
        if (p.has("voiceEnabled")) {
            base = base.withVoiceEnabled(JsonUtil.getBool(p, "voiceEnabled", base.voiceEnabled()));
        }
        if (p.has("fbxModel") || p.has("model")) {
            String rawModel = JsonUtil.getString(p, "fbxModel", JsonUtil.getString(p, "model", ""));
            base = base.withFbxModel(rawModel);
        }
        if (p.has("fbxPose") || p.has("pose")) {
            String rawPose = JsonUtil.getString(p, "fbxPose", JsonUtil.getString(p, "pose", ""));
            base = base.withFbxPose(rawPose);
        }
        if (p.has("fbxMenuJson") && p.get("fbxMenuJson").isJsonPrimitive()) {
            base = base.withFbxMenuJson(JsonUtil.getString(p, "fbxMenuJson", CompanionProfile.EMPTY_FBX_MENU_JSON));
        } else if (p.has("fbxMenu") && p.get("fbxMenu").isJsonObject()) {
            base = base.withFbxMenuJson(CompanionProfile.serializeFbxMenuOverrides(
                    CompanionProfile.parseFbxMenuOverrides(p.getAsJsonObject("fbxMenu"))));
        }
        if (p.has("fbxGoGoLocoJson") && p.get("fbxGoGoLocoJson").isJsonPrimitive()) {
            base = base.withFbxGoGoLocoJson(JsonUtil.getString(p, "fbxGoGoLocoJson", CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON));
        } else if (p.has("fbxGoGoLoco") && p.get("fbxGoGoLoco").isJsonObject()) {
            base = base.withGoGoLoco(CompanionProfile.GoGoLocoState.fromJson(p.getAsJsonObject("fbxGoGoLoco")));
        } else if (p.has("heightOffset") || p.has("height_offset") || p.has("poseLock") || p.has("pose_lock")
                || p.has("autoStand") || p.has("auto_stand")) {
            CompanionProfile.GoGoLocoState curGogo = base.goGoLocoState();
            Float h = extractOptionalFloat(p, "heightOffset", "height_offset");
            Boolean lock = extractOptionalBool(p, "poseLock", "pose_lock");
            Boolean autoStand = extractOptionalBool(p, "autoStand", "auto_stand");
            base = base.withGoGoLoco(
                    h != null ? h : curGogo.heightOffset(),
                    lock != null ? lock : curGogo.poseLock(),
                    autoStand != null ? autoStand : curGogo.autoStand()
            );
        }
        if (requester != null) {
            base = base.withOwner(requester.getUUID(), requester.getName().getString());
        }
        Vec3 pos = resolvePos(requester, null, p);
        if (requester != null && !p.has("x") && !p.has("y") && !p.has("z")) {
            pos = requester.position().add(requester.getLookAngle().normalize().scale(2.0));
        }
        OalgoCompanionEntity entity = manager.spawn(level, requester, base, pos);
        CompanionNetworking.markRosterDirty();
        JsonObject o = entity.toSnapshotJson();
        o.addProperty("ok", true);
        o.addProperty("message", "Summoned " + entity.getCompanionName());
        return o;
    }

    private static JsonObject handleDismiss(
            CompanionManager manager,
            ServerPlayer requester,
            boolean isSingleplayer,
            boolean isOp,
            JsonObject p
    ) {
        boolean all = JsonUtil.getBool(p, "all", false);
        String target = all ? "all" : JsonUtil.getString(p, "uuid", JsonUtil.getString(p, "name", "all"));
        if (!"all".equalsIgnoreCase(target)) {
            Optional<OalgoCompanionEntity> found = resolveCompanion(manager, requester, isOp || isSingleplayer, p);
            if (found.isPresent()) {
                OalgoCompanionEntity c = found.get();
                PermissionDecision perm = checkPermission(isSingleplayer, isOp,
                        requester != null ? requester.getUUID() : null, c.getOwnerUuid(), false, true,
                        CompanionManager.isOpOnly());
                if (!perm.allowed()) {
                    return JsonUtil.err(perm.code(), perm.reason());
                }
                boolean ok = manager.dismiss(c.getUUID());
                CompanionNetworking.markRosterDirty();
                JsonObject o = JsonUtil.ok();
                o.addProperty("dismissed", ok ? 1 : 0);
                o.addProperty("name", c.getCompanionName());
                return o;
            }
        }
        int count = manager.dismissByName(requester, target);
        CompanionNetworking.markRosterDirty();
        JsonObject o = JsonUtil.ok();
        o.addProperty("dismissed", count);
        o.addProperty("message", "Dismissed " + count + " companion(s)");
        return o;
    }

    private static JsonObject handleRecover(
            MinecraftServer server,
            CompanionManager manager,
            ServerPlayer requester,
            boolean isSingleplayer,
            boolean isOp,
            JsonObject p
    ) {
        String key = JsonUtil.getString(p, "companion_id",
                JsonUtil.getString(p, "uuid",
                        JsonUtil.getString(p, "companion",
                                JsonUtil.getString(p, "name", ""))));
        ServerPlayer targetPlayer = resolveRecoveryTargetPlayer(server, requester, p);
        ServerPlayer effectiveRequester = requester != null ? requester : targetPlayer;
        ServerLevel targetLevel = (targetPlayer != null && targetPlayer.level() instanceof ServerLevel sl)
                ? sl : null;
        Vec3 targetPos = (targetPlayer != null && targetLevel != null)
                ? CompanionPathNavigator.findSafeLandingPos(targetLevel, targetPlayer.blockPosition())
                : null;

        Optional<OalgoCompanionEntity> recoveredOpt =
                manager.recallOrRestore(server, effectiveRequester, key, targetLevel, targetPos);
        if (recoveredOpt.isEmpty()) {
            return JsonUtil.err("NOT_FOUND", "Companion not found in active registry or saved data");
        }
        OalgoCompanionEntity c = recoveredOpt.get();
        PermissionDecision perm = checkPermission(
                isSingleplayer,
                isOp,
                requester != null ? requester.getUUID() : null,
                c.getOwnerUuid(),
                false,
                true,
                CompanionManager.isOpOnly()
        );
        if (!perm.allowed()) {
            return JsonUtil.err(perm.code(), perm.reason());
        }
        CompanionNetworking.markRosterDirty();
        JsonObject o = JsonUtil.ok();
        o.addProperty("recovered", true);
        o.addProperty("uuid", c.getStringUUID());
        o.addProperty("name", c.getCompanionName());
        o.add("companion", c.toSnapshotJson());
        return o;
    }

    private static ServerPlayer resolveRecoveryTargetPlayer(
            MinecraftServer server,
            ServerPlayer requester,
            JsonObject p
    ) {
        if (server == null) {
            return requester;
        }
        String explicit = JsonUtil.getString(p, "player", JsonUtil.getString(p, "owner", "")).trim();
        if (!explicit.isEmpty()) {
            ServerPlayer byName = server.getPlayerList().getPlayerByName(explicit);
            if (byName != null) {
                return byName;
            }
        }
        if (requester != null) {
            return requester;
        }
        for (ServerPlayer sp : server.getPlayerList().getPlayers()) {
            if (CompanionManager.isOp(sp)) {
                return sp;
            }
        }
        List<ServerPlayer> all = server.getPlayerList().getPlayers();
        return all.isEmpty() ? null : all.getFirst();
    }

    private static JsonObject handleList(
            CompanionManager manager,
            ServerPlayer requester,
            boolean allowAll,
            JsonObject p
    ) {
        boolean all = allowAll && JsonUtil.getBool(p, "all", requester == null);
        List<OalgoCompanionEntity> list = manager.list(requester, all);
        JsonArray arr = new JsonArray(list.size());
        for (OalgoCompanionEntity c : list) {
            JsonObject snap = c.toSnapshotJson();
            if (requester != null && c.level() == requester.level()) {
                snap.addProperty("distance", Math.round(c.distanceTo(requester) * 10.0) / 10.0);
            }
            arr.add(snap);
        }
        JsonObject o = JsonUtil.ok();
        o.add("companions", arr);
        o.addProperty("count", arr.size());
        o.add("voice", CompanionNetworking.buildVoiceStatusForPlayer(requester != null ? requester.getUUID() : null));
        return o;
    }

    private static JsonObject handleStop(
            CompanionManager manager,
            CompanionVoiceManager vm,
            ServerPlayer requester,
            boolean isSingleplayer,
            boolean isOp,
            JsonObject p
    ) {
        boolean all = JsonUtil.getBool(p, "all", false);
        if (all) {
            int stopped = 0;
            for (OalgoCompanionEntity c : manager.list(requester, isOp || isSingleplayer)) {
                CompanionActionExecutor.stop(c);
                vm.stopSpeaking(c.getUUID());
                stopped++;
            }
            CompanionNetworking.markRosterDirty();
            JsonObject o = JsonUtil.ok();
            o.addProperty("stopped", stopped);
            return o;
        }
        return withCompanion(manager, requester, isSingleplayer, isOp, true, p, c -> {
            vm.stopSpeaking(c.getUUID());
            CompanionNetworking.markRosterDirty();
            return CompanionActionExecutor.stop(c);
        });
    }

    private static JsonObject handleVoiceConfig(
            MinecraftServer server,
            CompanionVoiceManager vm,
            ServerPlayer requester,
            boolean isSingleplayer,
            boolean isOp,
            JsonObject p
    ) {
        if (requester != null && (p.has("muted") || p.has("mutedByMe"))) {
            boolean muted = p.has("mutedByMe")
                    ? JsonUtil.getBool(p, "mutedByMe", false)
                    : JsonUtil.getBool(p, "muted", false);
            vm.setMuted(requester.getUUID(), muted);
        }
        boolean hasGlobalChange = p.has("hearingEnabled") || p.has("hearing_enabled")
                || p.has("hearingRadius") || p.has("hearing_radius")
                || p.has("voiceDistance") || p.has("voice_distance")
                || p.has("allowGroupChat") || p.has("allow_group_chat");
        if (hasGlobalChange) {
            PermissionDecision perm = checkPermission(isSingleplayer, isOp,
                    requester != null ? requester.getUUID() : null, null, true, true,
                    CompanionManager.isOpOnly());
            if (!perm.allowed()) {
                return JsonUtil.err(perm.code(), perm.reason());
            }
            vm.setConfig(p);
        }
        CompanionNetworking.pushRosterToAllOwners(server);
        return CompanionNetworking.buildVoiceStatusForPlayer(requester != null ? requester.getUUID() : null);
    }

    private static boolean hasVoiceProfileMutation(JsonObject p) {
        if (p == null) {
            return false;
        }
        return p.has("voiceId") || p.has("voice_id")
                || p.has("voiceLang") || p.has("voice_lang") || p.has("lang")
                || p.has("voiceSpeed") || p.has("voice_speed") || p.has("speed")
                || p.has("voicePitch") || p.has("voice_pitch") || p.has("pitch")
                || p.has("voiceVolume") || p.has("voice_volume") || p.has("volume")
                || p.has("voiceStyle") || p.has("voice_style") || p.has("style")
                || p.has("bargeInEnabled") || p.has("barge_in_enabled")
                || p.has("bargeIn") || p.has("barge_in");
    }

    private static JsonObject handleVoiceProfile(OalgoCompanionEntity c, JsonObject p, boolean mutating) {
        CompanionProfile.VoiceProfile current = c.getVoiceProfile();
        CompanionProfile.VoiceProfile effective = current;
        if (mutating) {
            effective = CompanionProfile.VoiceProfile.mergeFromJson(current, p);
            c.setVoiceProfile(effective);
            CompanionNetworking.markRosterDirty();
        }
        String emotion = JsonUtil.getString(p, "emotion", CompanionVoiceProsody.EMOTION_NEUTRAL);
        CompanionVoiceProsody.ResolvedProsody prosody = CompanionVoiceProsody.applyToProfile(effective, emotion);

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", c.getCompanionName());
        o.addProperty("uuid", c.getStringUUID());
        o.addProperty("updated", mutating);
        o.addProperty("voiceProfileJson", effective.toJsonString());
        o.add("voiceProfile", effective.toJson());
        o.add("prosody", prosody.toJson());
        o.addProperty("message", c.getCompanionName() + " voice profile"
                + (mutating ? " updated" : "")
                + " (lang=" + effective.voiceLang()
                + ", speed=" + effective.voiceSpeed()
                + ", pitch=" + effective.voicePitch()
                + ", vol=" + effective.voiceVolume()
                + ", style=" + effective.voiceStyle()
                + ", bargeIn=" + effective.bargeInEnabled() + ")");
        return o;
    }

    private static JsonObject handleVoiceTest(OalgoCompanionEntity c, CompanionVoiceManager vm, JsonObject p) {
        String emotion = CompanionVoiceProsody.normalizeEmotion(
                JsonUtil.getString(p, "emotion", CompanionVoiceProsody.EMOTION_NEUTRAL));
        boolean interrupt = JsonUtil.getBool(p, "interrupt", true);
        CompanionProfile.VoiceProfile vp = c.getVoiceProfile();
        CompanionVoiceProsody.ResolvedProsody prosody = CompanionVoiceProsody.applyToProfile(vp, emotion);
        byte[] wav = CompanionVoiceProsody.generateTestSpeechWav(vp, emotion);
        JsonObject speakRes = vm.speakWavOrPcm(c.getUUID(), wav, "wav", "voice_test:" + emotion, interrupt);

        JsonObject o = speakRes != null ? speakRes.deepCopy() : JsonUtil.ok();
        o.addProperty("name", c.getCompanionName());
        o.addProperty("uuid", c.getStringUUID());
        o.addProperty("emotion", emotion);
        o.addProperty("wav_bytes", wav.length);
        o.add("voiceProfile", vp.toJson());
        o.add("prosody", prosody.toJson());
        if (JsonUtil.getBool(o, "ok", false)) {
            o.addProperty("message", "Played voice test clip on " + c.getCompanionName()
                    + " (" + JsonUtil.getLong(o, "duration_ms", 0L) + "ms, emotion=" + emotion + ")");
        } else {
            o.addProperty("sink_available", false);
            o.addProperty("message", "Voice playback sink unavailable for " + c.getCompanionName()
                    + " (generated " + wav.length + " bytes test WAV)");
        }
        return o;
    }

    private static JsonObject handleInspectCrosshair(
            MinecraftServer server,
            CompanionDebugEngine dbg,
            ServerPlayer requester
    ) {
        if (requester == null) {
            return JsonUtil.err("NO_PLAYER", "Crosshair inspection requires a player");
        }
        Entity hitEnt = raycastEntity(requester, CROSSHAIR_INSPECT_RANGE);
        if (hitEnt != null) {
            JsonObject res = dbg.inspectEntity(hitEnt);
            res.addProperty("summary", DebugReportFormatter.formatEntityInspection(res, "en"));
            return res;
        }
        Vec3 eye = requester.getEyePosition();
        Vec3 end = eye.add(requester.getLookAngle().scale(CROSSHAIR_INSPECT_RANGE));
        BlockHitResult hit = requester.level().clip(new ClipContext(
                eye, end, ClipContext.Block.OUTLINE, ClipContext.Fluid.ANY, requester));
        BlockPos pos = hit.getType() == HitResult.Type.BLOCK ? hit.getBlockPos() : requester.blockPosition().below();
        JsonObject res = dbg.inspectBlock((ServerLevel) requester.level(), pos);
        res.addProperty("summary", DebugReportFormatter.formatBlockInspection(res, "en"));
        return res;
    }

    private static JsonObject handleSpeakAudioDirect(
            MinecraftServer server,
            ServerPlayer requester,
            boolean privilegedLoopback,
            JsonObject p
    ) {
        byte[] decoded = decodeBase64Audio(p);
        if (decoded == null) {
            return JsonUtil.err("INVALID_AUDIO", "Missing, invalid, or oversized (>2 MiB) audioBase64");
        }
        CompanionManager manager = CompanionManager.get(server);
        Optional<OalgoCompanionEntity> targetOpt = executeOnServerThreadOpt(server,
                () -> resolveCompanionOrRecover(server, manager, requester,
                        privilegedLoopback || (requester != null && CompanionManager.isOp(requester)), p));
        if (targetOpt.isEmpty()) {
            return JsonUtil.err("NOT_FOUND", "Companion not found");
        }
        OalgoCompanionEntity c = targetOpt.get();
        boolean isSingleplayer = server.isSingleplayer() || privilegedLoopback;
        boolean isOp = privilegedLoopback || (requester != null && CompanionManager.isOp(requester));
        PermissionDecision perm = checkPermission(isSingleplayer, isOp,
                requester != null ? requester.getUUID() : null, c.getOwnerUuid(), false, true,
                CompanionManager.isOpOnly());
        if (!perm.allowed()) {
            return JsonUtil.err(perm.code(), perm.reason());
        }
        String format = JsonUtil.getString(p, "format", "auto");
        String label = JsonUtil.getString(p, "label", "");
        boolean interrupt = JsonUtil.getBool(p, "interrupt", false);
        return CompanionVoiceManager.getInstance().speakWavOrPcm(c.getUUID(), decoded, format, label, interrupt);
    }

    private static JsonObject dispatchSpeakAudioRemote(JsonObject p) {
        byte[] decoded = decodeBase64Audio(p);
        if (decoded == null) {
            return JsonUtil.err("INVALID_AUDIO", "Missing, invalid, or oversized (>2 MiB) audioBase64");
        }
        String uuidStr = JsonUtil.getString(p, "uuid", "");
        UUID targetUuid = tryParseUuid(uuidStr);
        if (targetUuid == null) {
            JsonObject listRes = awaitRemote(CompanionNetworking.sendActionAsync(actionWithName("companion.list", ""), 5000L), "companion.list");
            if (listRes.has("companions") && listRes.get("companions").isJsonArray()) {
                JsonArray arr = listRes.getAsJsonArray("companions");
                String wantName = JsonUtil.getString(p, "name", "");
                for (var el : arr) {
                    if (el.isJsonObject()) {
                        JsonObject jo = el.getAsJsonObject();
                        if (wantName.isBlank() || wantName.equalsIgnoreCase(JsonUtil.getString(jo, "name", ""))) {
                            targetUuid = tryParseUuid(JsonUtil.getString(jo, "uuid", ""));
                            if (targetUuid != null) {
                                break;
                            }
                        }
                    }
                }
            }
        }
        if (targetUuid == null) {
            return JsonUtil.err("NOT_FOUND", "Companion UUID not resolved for voice upload");
        }
        String format = JsonUtil.getString(p, "format", "auto");
        String label = JsonUtil.getString(p, "label", "");
        boolean interrupt = JsonUtil.getBool(p, "interrupt", false);
        return awaitRemote(
                CompanionNetworking.sendVoiceChunksAsync(targetUuid, decoded, format, label, interrupt, 15_000L),
                "companion.speak_audio"
        );
    }

    @FunctionalInterface
    private interface CompanionAction {
        JsonObject apply(OalgoCompanionEntity companion);
    }

    private static JsonObject withCompanion(
            CompanionManager manager,
            ServerPlayer requester,
            boolean isSingleplayer,
            boolean isOp,
            boolean isMutating,
            JsonObject p,
            CompanionAction action
    ) {
        Optional<OalgoCompanionEntity> opt = resolveCompanion(manager, requester, isOp || isSingleplayer, p);
        if (opt.isEmpty()) {
            return JsonUtil.err("NOT_FOUND", "Companion not found");
        }
        return invokeWithPermission(opt.get(), requester, isSingleplayer, isOp, isMutating, action);
    }

    private static JsonObject withCompanionOrRecover(
            MinecraftServer server,
            CompanionManager manager,
            ServerPlayer requester,
            boolean isSingleplayer,
            boolean isOp,
            boolean isMutating,
            JsonObject p,
            CompanionAction action
    ) {
        Optional<OalgoCompanionEntity> opt =
                resolveCompanionOrRecover(server, manager, requester, isOp || isSingleplayer, p);
        if (opt.isEmpty()) {
            return JsonUtil.err("NOT_FOUND", "Companion not found");
        }
        return invokeWithPermission(opt.get(), requester, isSingleplayer, isOp, isMutating, action);
    }

    private static JsonObject invokeWithPermission(
            OalgoCompanionEntity c,
            ServerPlayer requester,
            boolean isSingleplayer,
            boolean isOp,
            boolean isMutating,
            CompanionAction action
    ) {
        PermissionDecision perm = checkPermission(
                isSingleplayer,
                isOp,
                requester != null ? requester.getUUID() : null,
                c.getOwnerUuid(),
                false,
                isMutating,
                CompanionManager.isOpOnly()
        );
        if (!perm.allowed()) {
            return JsonUtil.err(perm.code(), perm.reason());
        }
        return action.apply(c);
    }

    private static Optional<OalgoCompanionEntity> resolveCompanionOrRecover(
            MinecraftServer server,
            CompanionManager manager,
            ServerPlayer requester,
            boolean allowAll,
            JsonObject p
    ) {
        Optional<OalgoCompanionEntity> activeOpt = resolveCompanion(manager, requester, allowAll, p);
        if (activeOpt.isPresent()) {
            return activeOpt;
        }
        String key = JsonUtil.getString(p, "companion_id",
                JsonUtil.getString(p, "uuid",
                        JsonUtil.getString(p, "companion",
                                JsonUtil.getString(p, "name", ""))));
        ServerPlayer targetPlayer = resolveRecoveryTargetPlayer(server, requester, p);
        ServerPlayer effectiveRequester = requester != null ? requester : targetPlayer;
        // NON-DESTRUCTIVE chunk reclaim ONLY: never respawn from background polls or read/normal RPCs.
        // Only explicit `companion.recover` (or `/ai recover`) may respawn from CompanionSavedData.
        return manager.reclaimMatchingFromSavedChunk(effectiveRequester, key);
    }

    private static boolean canAccessUtterance(
            boolean isSingleplayer,
            boolean isOp,
            UUID requesterUuid,
            VoiceUtteranceBuffer.CompletedUtterance utterance,
            CompanionManager manager
    ) {
        if (isSingleplayer || isOp) {
            return true;
        }
        if (requesterUuid == null || utterance == null) {
            return false;
        }
        if (requesterUuid.equals(utterance.speakerUuid())) {
            return true;
        }
        for (UUID compId : utterance.companionIds()) {
            Optional<OalgoCompanionEntity> c = manager.findByUuid(compId);
            if (c.isPresent() && requesterUuid.equals(c.get().getOwnerUuid())) {
                return true;
            }
        }
        return false;
    }

    private static Optional<OalgoCompanionEntity> resolveCompanion(
            CompanionManager manager,
            ServerPlayer requester,
            boolean allowAll,
            JsonObject p
    ) {
        String key = JsonUtil.getString(p, "companion_id",
                JsonUtil.getString(p, "uuid",
                        JsonUtil.getString(p, "companion",
                                JsonUtil.getString(p, "name", ""))));
        if (!key.isBlank()) {
            Optional<OalgoCompanionEntity> found = manager.find(requester, key);
            if (found.isPresent()) {
                return found;
            }
            UUID u = tryParseUuid(key);
            if (u != null) {
                return manager.findByUuid(u);
            }
            return Optional.empty();
        }
        List<OalgoCompanionEntity> visible = manager.list(requester, allowAll);
        return visible.isEmpty() ? Optional.empty() : Optional.of(visible.get(0));
    }

    private static OalgoCompanionEntity pickCompanionForDebug(
            CompanionManager manager,
            ServerPlayer requester,
            boolean allowAll,
            JsonObject p
    ) {
        return resolveCompanion(manager, requester, allowAll, p).orElse(null);
    }

    private static ServerPlayer resolveLoopbackActor(MinecraftServer server, JsonObject p) {
        String playerHint = JsonUtil.getString(p, "player", "");
        if (!playerHint.isBlank()) {
            ServerPlayer byName = server.getPlayerList().getPlayerByName(playerHint);
            if (byName != null) {
                return byName;
            }
        }
        List<ServerPlayer> players = server.getPlayerList().getPlayers();
        return players.isEmpty() ? null : players.get(0);
    }

    /**
     * Pure-Java parser for {@code companion.teleport}'s {@code toPlayer}/{@code to_player} parameter:
     * returns {@code requested=true} with optional explicit player name when caller passed a player
     * name string or {@code true}; {@code requested=false} when omitted or {@code false}.
     */
    public record ToPlayerSpec(boolean requested, String playerName) {
    }

    public static ToPlayerSpec parseToPlayerSpec(JsonObject p) {
        if (p == null) {
            return new ToPlayerSpec(false, "");
        }
        JsonElement el = p.get("toPlayer");
        if (el == null) {
            el = p.get("to_player");
        }
        if (el == null || el.isJsonNull() || !el.isJsonPrimitive()) {
            return new ToPlayerSpec(false, "");
        }
        var prim = el.getAsJsonPrimitive();
        if (prim.isBoolean()) {
            return new ToPlayerSpec(prim.getAsBoolean(), "");
        }
        String raw = prim.getAsString().trim();
        if (raw.isEmpty() || raw.equalsIgnoreCase("false") || raw.equals("0")) {
            return new ToPlayerSpec(false, "");
        }
        if (raw.equalsIgnoreCase("true") || raw.equals("1")) {
            return new ToPlayerSpec(true, "");
        }
        return new ToPlayerSpec(true, raw);
    }

    public static String extractExplicitPlayerName(JsonObject p, String... keys) {
        if (p == null || keys == null) {
            return null;
        }
        for (String key : keys) {
            JsonElement el = p.get(key);
            if (el != null && el.isJsonPrimitive() && el.getAsJsonPrimitive().isString()) {
                String s = el.getAsString().trim();
                if (!s.isEmpty() && !s.equalsIgnoreCase("true") && !s.equalsIgnoreCase("false")) {
                    return s;
                }
            }
        }
        return null;
    }

    private static ServerPlayer findOnlinePlayerCaseInsensitive(MinecraftServer server, String name) {
        if (server == null || name == null || name.isBlank()) {
            return null;
        }
        ServerPlayer exact = server.getPlayerList().getPlayerByName(name);
        if (exact != null) {
            return exact;
        }
        for (ServerPlayer sp : server.getPlayerList().getPlayers()) {
            if (sp.getName().getString().equalsIgnoreCase(name)) {
                return sp;
            }
        }
        return null;
    }

    private static ServerPlayer resolveNamedOrDefaultPlayer(
            MinecraftServer server,
            ServerPlayer requester,
            OalgoCompanionEntity companion,
            String explicitName
    ) {
        if (explicitName != null && !explicitName.isBlank()) {
            return findOnlinePlayerCaseInsensitive(server, explicitName);
        }
        if (requester != null) {
            return requester;
        }
        return companion != null ? companion.findOnlineOwner().orElse(null) : null;
    }

    private static JsonObject handleTeleport(
            MinecraftServer server,
            CompanionManager manager,
            ServerPlayer requester,
            OalgoCompanionEntity c,
            JsonObject p
    ) {
        ToPlayerSpec toPlayer = parseToPlayerSpec(p);
        if (toPlayer.requested()) {
            ServerPlayer targetPlayer = !toPlayer.playerName().isEmpty()
                    ? findOnlinePlayerCaseInsensitive(server, toPlayer.playerName())
                    : (requester != null ? requester : c.findOnlineOwner().orElse(null));
            if (targetPlayer == null || !(targetPlayer.level() instanceof ServerLevel targetLevel)) {
                String who = !toPlayer.playerName().isEmpty() ? toPlayer.playerName() : "owner";
                return JsonUtil.err("PLAYER_OFFLINE", "Target player is not online: " + who);
            }
            CompanionTaskQueue.get(c).cancelAll();
            CompanionPathNavigator.stop(c);
            c.stopWingFlying();
            boolean ok = CompanionPathNavigator.teleportNear(c, targetLevel, targetPlayer.blockPosition());
            if (!ok && c.level() == targetLevel) {
                c.teleportTo(targetPlayer.getX(), targetPlayer.getY(), targetPlayer.getZ());
                ok = true;
            }
            CompanionNetworking.markRosterDirty();
            if (!ok) {
                return JsonUtil.err("TP_FAILED", "Failed to teleport " + c.getCompanionName() + " to " + targetPlayer.getName().getString());
            }
            OalgoCompanionEntity effective = manager.findByUuid(c.getUUID()).orElse(c);
            JsonObject o = JsonUtil.ok();
            o.addProperty("name", effective.getCompanionName());
            o.addProperty("uuid", effective.getStringUUID());
            o.addProperty("toPlayer", targetPlayer.getName().getString());
            o.addProperty("dimension", targetLevel.dimension().identifier().toString());
            o.addProperty("x", effective.getX());
            o.addProperty("y", effective.getY());
            o.addProperty("z", effective.getZ());
            o.addProperty("message", "Teleported " + effective.getCompanionName() + " to " + targetPlayer.getName().getString());
            return o;
        }

        ServerLevel level = resolveLevel(server, requester, c, p);
        Vec3 pos = resolvePos(requester, c, p);
        boolean ok = manager.teleport(c, level, pos);
        CompanionNetworking.markRosterDirty();
        if (!ok) {
            return JsonUtil.err("TP_FAILED", "Teleport failed");
        }
        OalgoCompanionEntity effective = manager.findByUuid(c.getUUID()).orElse(c);
        JsonObject o = JsonUtil.ok();
        o.addProperty("name", effective.getCompanionName());
        o.addProperty("uuid", effective.getStringUUID());
        o.addProperty("dimension", level.dimension().identifier().toString());
        o.addProperty("x", effective.getX());
        o.addProperty("y", effective.getY());
        o.addProperty("z", effective.getZ());
        return o;
    }

    private static ServerLevel resolveLevel(
            MinecraftServer server,
            ServerPlayer requester,
            OalgoCompanionEntity companion,
            JsonObject p
    ) {
        String dimStr = JsonUtil.getString(p, "dimension", "");
        if (!dimStr.isBlank()) {
            for (ServerLevel lvl : server.getAllLevels()) {
                if (lvl.dimension().identifier().toString().equalsIgnoreCase(dimStr)
                        || lvl.dimension().identifier().getPath().equalsIgnoreCase(dimStr)) {
                    return lvl;
                }
            }
        }
        if (companion != null && companion.level() instanceof ServerLevel sl) {
            return sl;
        }
        if (requester != null && requester.level() instanceof ServerLevel sl) {
            return sl;
        }
        return server.overworld();
    }

    private static Vec3 resolvePos(ServerPlayer requester, OalgoCompanionEntity companion, JsonObject p) {
        double dx = companion != null ? companion.getX() : (requester != null ? requester.getX() : 0.0);
        double dy = companion != null ? companion.getY() : (requester != null ? requester.getY() : 64.0);
        double dz = companion != null ? companion.getZ() : (requester != null ? requester.getZ() : 0.0);
        return new Vec3(
                JsonUtil.getDouble(p, "x", dx),
                JsonUtil.getDouble(p, "y", dy),
                JsonUtil.getDouble(p, "z", dz)
        );
    }

    private static BlockPos readBlockPos(JsonObject p, BlockPos fallback) {
        return new BlockPos(
                JsonUtil.getInt(p, "x", fallback.getX()),
                JsonUtil.getInt(p, "y", fallback.getY()),
                JsonUtil.getInt(p, "z", fallback.getZ())
        );
    }

    private static BlockPos readOptionalBlockPos(JsonObject p) {
        if (p == null) {
            return null;
        }
        JsonElement ex = p.get("x");
        JsonElement ey = p.get("y");
        JsonElement ez = p.get("z");
        if (ex != null && !ex.isJsonNull()
                && ey != null && !ey.isJsonNull()
                && ez != null && !ez.isJsonNull()) {
            return new BlockPos(
                    JsonUtil.getInt(p, "x", 0),
                    JsonUtil.getInt(p, "y", 0),
                    JsonUtil.getInt(p, "z", 0)
            );
        }
        return null;
    }

    private static List<Integer> parseIntList(JsonObject p, String key) {
        if (p == null) {
            return List.of();
        }
        JsonElement arrEl = p.get(key);
        if (arrEl == null || !arrEl.isJsonArray()) {
            return List.of();
        }
        JsonArray arr = arrEl.getAsJsonArray();
        List<Integer> out = new ArrayList<>(arr.size());
        for (int i = 0; i < arr.size(); i++) {
            JsonElement el = arr.get(i);
            if (el != null && el.isJsonPrimitive() && el.getAsJsonPrimitive().isNumber()) {
                out.add(el.getAsInt());
            }
        }
        return out;
    }

    private static Direction parseDirection(String raw) {
        if (raw == null || raw.isBlank()) {
            return Direction.UP;
        }
        Direction d = Direction.byName(raw.trim().toLowerCase(Locale.ROOT));
        return d != null ? d : Direction.UP;
    }

    private static Entity raycastEntity(ServerPlayer player, double maxRange) {
        Vec3 eye = player.getEyePosition();
        Vec3 end = eye.add(player.getLookAngle().scale(maxRange));
        AABB box = player.getBoundingBox().expandTowards(player.getLookAngle().scale(maxRange)).inflate(1.0);
        EntityHitResult res = ProjectileUtil.getEntityHitResult(
                player, eye, end, box,
                e -> !e.isSpectator() && e.isPickable() && e != player,
                maxRange * maxRange
        );
        return res != null ? res.getEntity() : null;
    }

    private static byte[] decodeBase64Audio(JsonObject p) {
        String b64 = JsonUtil.getString(p, "audioBase64", JsonUtil.getString(p, "audio_base64", ""));
        if (b64 == null || b64.isBlank()) {
            return null;
        }
        int comma = b64.indexOf(',');
        if (comma >= 0 && b64.substring(0, comma).contains("base64")) {
            b64 = b64.substring(comma + 1);
        }
        // Fast length cap check before decoding (4 chars per 3 bytes).
        if (b64.length() > ((PcmWavCodec.MAX_AUDIO_BYTES + 2) / 3) * 4 + 16) {
            return null;
        }
        try {
            byte[] raw = Base64.getDecoder().decode(b64.trim());
            return (raw.length == 0 || raw.length > PcmWavCodec.MAX_AUDIO_BYTES) ? null : raw;
        } catch (IllegalArgumentException ignored) {
            return null;
        }
    }

    private static JsonObject executeOnServerThread(MinecraftServer server, java.util.function.Supplier<JsonObject> task) {
        if (server.isSameThread()) {
            return task.get();
        }
        try {
            return CompletableFuture.supplyAsync(task, server).get(DEFAULT_TIMEOUT_MS, TimeUnit.MILLISECONDS);
        } catch (Throwable t) {
            return JsonUtil.err("SERVER_EXEC_FAILED",
                    t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName());
        }
    }

    private static Optional<OalgoCompanionEntity> executeOnServerThreadOpt(
            MinecraftServer server,
            java.util.function.Supplier<Optional<OalgoCompanionEntity>> task
    ) {
        if (server.isSameThread()) {
            return task.get();
        }
        try {
            return CompletableFuture.supplyAsync(task, server).get(DEFAULT_TIMEOUT_MS, TimeUnit.MILLISECONDS);
        } catch (Throwable t) {
            return Optional.empty();
        }
    }

    private static JsonObject awaitRemote(CompletableFuture<JsonObject> fut, String method) {
        try {
            JsonObject res = fut.get(15_000L, TimeUnit.MILLISECONDS);
            return res != null ? res : JsonUtil.err("EMPTY_RESPONSE", "Empty response for " + method);
        } catch (Throwable t) {
            return JsonUtil.err("REMOTE_FAILED",
                    method + " failed: " + (t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName()));
        }
    }

    private static JsonObject actionWithName(String action, String name) {
        JsonObject o = new JsonObject();
        o.addProperty("action", action);
        if (name != null && !name.isBlank()) {
            o.addProperty("name", name);
        }
        return o;
    }

    // -------------------------------------------------------------------------
    // Wave 2 Schematic Studio & Next-Gen Animation RPC Handlers
    // -------------------------------------------------------------------------

    private static JsonObject handleCreateSchematic(
            MinecraftServer server,
            ServerPlayer requester,
            OalgoCompanionEntity c,
            JsonObject p
    ) {
        String schematicName = JsonUtil.getString(p, "schematicName",
                JsonUtil.getString(p, "schematic_name",
                        JsonUtil.getString(p, "schematic", ""))).trim();
        if (schematicName.isEmpty()) {
            return JsonUtil.err("MISSING_SCHEMATIC_NAME", "Missing 'schematicName'");
        }
        Integer x1 = extractOptionalInt(p, "x1", "minX", "min_x");
        Integer y1 = extractOptionalInt(p, "y1", "minY", "min_y");
        Integer z1 = extractOptionalInt(p, "z1", "minZ", "min_z");
        Integer x2 = extractOptionalInt(p, "x2", "maxX", "max_x");
        Integer y2 = extractOptionalInt(p, "y2", "maxY", "max_y");
        Integer z2 = extractOptionalInt(p, "z2", "maxZ", "max_z");
        if (x1 == null || y1 == null || z1 == null || x2 == null || y2 == null || z2 == null) {
            return JsonUtil.err("MISSING_COORDS",
                    "Missing required integer corner coordinates: x1, y1, z1, x2, y2, z2");
        }
        ServerLevel level = (p != null && p.has("dimension"))
                ? resolveLevel(server, requester, c, p)
                : (c.level() instanceof ServerLevel sl ? sl : resolveLevel(server, requester, c, p));
        JsonObject res = CompanionActionExecutor.createSchematic(
                level, schematicName, new BlockPos(x1, y1, z1), new BlockPos(x2, y2, z2));
        if (JsonUtil.getBool(res, "ok", false)) {
            res.addProperty("companionName", c.getCompanionName());
            res.addProperty("companionUuid", c.getStringUUID());
        }
        return res;
    }

    private static JsonObject handlePlayAnimation(OalgoCompanionEntity c, JsonObject p) {
        String animation = JsonUtil.getString(p, "animation",
                JsonUtil.getString(p, "animId",
                        JsonUtil.getString(p, "anim_id",
                                JsonUtil.getString(p, "anim",
                                        JsonUtil.getString(p, "clip", ""))))).trim();
        if (animation.isEmpty()) {
            return JsonUtil.err("MISSING_ANIMATION", "Missing 'animation' ID or bilingual alias");
        }
        Float speed = extractOptionalFloat(p, "speed");
        Float blendSec = extractOptionalFloat(p, "blendSec", "blend_sec", "blend");
        Boolean loop = extractOptionalBool(p, "loop");
        String layer = p != null && (p.has("layer") || p.has("mask"))
                ? JsonUtil.getString(p, "layer", JsonUtil.getString(p, "mask", ""))
                : null;
        Float durationSec = extractOptionalFloat(p, "durationSec", "duration_sec", "duration");
        CompanionNetworking.markRosterDirty();
        return CompanionAnimationController.playAnimation(c, animation, speed, blendSec, loop, layer, durationSec);
    }

    private static JsonObject handleSocialAffection(
            MinecraftServer server,
            ServerPlayer requester,
            OalgoCompanionEntity c,
            JsonObject p,
            boolean isHug
    ) {
        String targetName = extractExplicitPlayerName(p, "target", "targetPlayer", "player");
        String style = JsonUtil.getString(p, "style",
                JsonUtil.getString(p, "animation", "")).trim();
        Float durationSec = extractOptionalFloat(p, "durationSec", "duration_sec", "duration");

        // Validate target BEFORE cancelling active tasks or disengaging combat so a bad target name
        // never aborts an ongoing build/mine task.
        LivingEntity resolvedTarget = resolveSocialInteractionTarget(server, requester, c, targetName);
        if (resolvedTarget == null) {
            return JsonUtil.err("TARGET_NOT_FOUND",
                    "No online player or target found for " + (isHug ? "hug" : "caress")
                            + (targetName != null && !targetName.isBlank() ? ": " + targetName : ""));
        }

        CompanionTaskQueue.get(c).cancelAll();
        CompanionMeleeCombat.disengage(c);
        CompanionRangedCombat.resetCombatState(c);
        CompanionNetworking.markRosterDirty();

        return isHug
                ? CompanionAnimationController.performHug(c, resolvedTarget, style, durationSec)
                : CompanionAnimationController.performCaress(c, resolvedTarget, style, durationSec);
    }

    private static LivingEntity resolveSocialInteractionTarget(
            MinecraftServer server,
            ServerPlayer requester,
            OalgoCompanionEntity c,
            String targetName
    ) {
        if (targetName != null && !targetName.isBlank()) {
            String trimmed = targetName.trim();
            UUID targetUuid = tryParseUuid(trimmed);
            if (targetUuid != null) {
                ServerPlayer playerByUuid = server.getPlayerList().getPlayer(targetUuid);
                if (playerByUuid != null && playerByUuid.isAlive()) {
                    return playerByUuid;
                }
                if (c.level() instanceof ServerLevel sl) {
                    Entity byUuid = sl.getEntity(targetUuid);
                    if (byUuid instanceof LivingEntity living && living.isAlive() && living != c) {
                        return living;
                    }
                }
            }
            ServerPlayer online = findOnlinePlayerCaseInsensitive(server, trimmed);
            if (online != null && online.isAlive()) {
                return online;
            }
            return null;
        }
        if (requester != null && requester.isAlive()) {
            return requester;
        }
        Optional<ServerPlayer> owner = c.findOnlineOwner();
        if (owner.isPresent() && owner.get().isAlive()) {
            return owner.get();
        }
        if (c.level() instanceof ServerLevel sl) {
            ServerPlayer nearest = null;
            double bestDistSq = 24.0 * 24.0;
            for (ServerPlayer player : sl.players()) {
                if (!player.isAlive()) {
                    continue;
                }
                double dSq = c.distanceToSqr(player);
                if (dSq < bestDistSq) {
                    bestDistSq = dSq;
                    nearest = player;
                }
            }
            return nearest;
        }
        return null;
    }

    private static JsonObject handleDance(OalgoCompanionEntity c, JsonObject p) {
        String style = JsonUtil.getString(p, "style",
                JsonUtil.getString(p, "dance",
                        JsonUtil.getString(p, "category",
                                JsonUtil.getString(p, "animation", "")))).trim();
        Float durationSec = extractOptionalFloat(p, "durationSec", "duration_sec", "duration");

        CompanionTaskQueue.get(c).cancelAll();
        CompanionMeleeCombat.disengage(c);
        CompanionRangedCombat.resetCombatState(c);
        CompanionNetworking.markRosterDirty();
        return CompanionAnimationController.performDance(c, style, durationSec);
    }

    private static Integer extractOptionalInt(JsonObject p, String... keys) {
        if (p == null || keys == null) {
            return null;
        }
        for (String k : keys) {
            JsonElement el = p.get(k);
            if (el != null && el.isJsonPrimitive()) {
                var prim = el.getAsJsonPrimitive();
                try {
                    if (prim.isNumber()) {
                        return (int) Math.round(prim.getAsDouble());
                    }
                    return Integer.parseInt(prim.getAsString().trim());
                } catch (Throwable ignored) {
                }
            }
        }
        return null;
    }

    private static Map<String, String> extractStringMap(JsonObject p, String key) {
        if (p == null || key == null) {
            return null;
        }
        JsonElement el = p.get(key);
        if (el == null || !el.isJsonObject()) {
            return null;
        }
        JsonObject obj = el.getAsJsonObject();
        if (obj.size() == 0) {
            return null;
        }
        Map<String, String> out = new LinkedHashMap<>(obj.size());
        for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
            if (e.getKey() != null && !e.getKey().isBlank()
                    && e.getValue() != null && e.getValue().isJsonPrimitive()) {
                String val = e.getValue().getAsString().trim();
                if (!val.isEmpty()) {
                    out.put(e.getKey().trim(), val);
                }
            }
        }
        return out.isEmpty() ? null : out;
    }

    // -------------------------------------------------------------------------
    // Avatar Catalog, Outfit Sets, Batch Toggles & GoGoLoco RPC Handlers
    // -------------------------------------------------------------------------

    private static JsonObject handleResetOutfit(OalgoCompanionEntity c) {
        String effModel = effectiveModelFor(c.getFbxModel());
        c.clearFbxMenuOverrides();
        if (isClientDist() && !effModel.isEmpty()) {
            invokeClientFbxResetMenu(c.getUUID(), effModel);
        }
        CompanionNetworking.markRosterDirty();
        FbxModelCatalogReader.ModelCatalog catalog = effModel.isEmpty()
                ? FbxModelCatalogReader.ModelCatalog.empty("")
                : FbxModelCatalogReader.loadCatalog(effModel);
        String activeSet = catalog.detectActiveOutfitSet(Map.of()).orElse("");

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", c.getCompanionName());
        o.addProperty("uuid", c.getStringUUID());
        o.addProperty("model", effModel);
        o.addProperty("reset", true);
        o.addProperty("activeOutfitSet", activeSet);
        o.addProperty("fbxMenuJson", c.getFbxMenuJson());
        o.add("fbxMenu", new JsonObject());
        o.addProperty("message", c.getCompanionName() + " outfit reset to model defaults");
        return o;
    }

    private static JsonObject handleSetOutfit(OalgoCompanionEntity c, JsonObject p) {
        if (JsonUtil.getBool(p, "reset", false)) {
            return handleResetOutfit(c);
        }
        String rawPath = CompanionProfile.sanitizeMenuPath(
                JsonUtil.getString(p, "path",
                        JsonUtil.getString(p, "togglePath", "")));
        if (rawPath.isEmpty()) {
            return JsonUtil.err("MISSING_PATH", "Missing 'path' (toggle/slider/expression path)");
        }
        Float val = extractOutfitFloat(p);
        if (val == null) {
            return JsonUtil.err("INVALID_VALUE", "Provide 'value' (float or on/off) or 'enabled' (bool)");
        }

        String effModel = effectiveModelFor(c.getFbxModel());
        FbxModelCatalogReader.ModelCatalog catalog = effModel.isEmpty()
                ? FbxModelCatalogReader.ModelCatalog.empty("")
                : FbxModelCatalogReader.loadCatalog(effModel);

        if (!catalog.isEmpty()) {
            Optional<FbxModelCatalogReader.CatalogItem> matchedOpt = catalog.findMenuItem(rawPath);
            if (matchedOpt.isEmpty()) {
                JsonObject err = JsonUtil.err("ITEM_NOT_FOUND",
                        "No outfit/menu item matched '" + rawPath + "' on model '" + effModel + "'");
                err.addProperty("requestedPath", rawPath);
                err.addProperty("model", effModel);
                err.add("suggestions", suggestCatalogPaths(catalog, rawPath, 8));
                return err;
            }
            FbxModelCatalogReader.CatalogItem item = matchedOpt.get();
            if (item.isPreset()) {
                if (val <= 0.5f) {
                    return JsonUtil.err("PRESET_REQUIRES_ON",
                            "Outfit Set preset '" + item.path() + "' can only be applied (value/enabled=true); use companion.reset_outfit to restore defaults");
                }
                JsonObject presetReq = new JsonObject();
                presetReq.addProperty("preset", item.path());
                return handleApplyOutfitSet(c, presetReq);
            }
            if (item.isPose()) {
                JsonObject poseReq = new JsonObject();
                poseReq.addProperty("pose", item.pose().isEmpty() ? item.label() : item.pose());
                return handleSetPose(c, poseReq);
            }

            Map<String, Float> before = c.getFbxMenuOverrides();
            Map<String, Float> updated = catalog.applyOverrideWithGroups(before, item, val);
            float appliedVal = updated.getOrDefault(item.path(), val);
            List<String> clearedSiblings = new ArrayList<>();
            if (item.isToggle() && appliedVal > 0.5f && !item.group().isEmpty()) {
                for (String sib : catalog.exclusiveGroups().getOrDefault(item.group(), List.of())) {
                    if (!sib.equals(item.path())) {
                        clearedSiblings.add(sib);
                    }
                }
            }
            c.replaceFbxMenuOverrides(updated);
            if (isClientDist() && !effModel.isEmpty()) {
                if (!invokeClientFbxSetMenuBatch(c.getUUID(), effModel, updated)) {
                    invokeClientFbxSetMenuValue(c.getUUID(), effModel, item.path(), appliedVal);
                }
            }
            CompanionNetworking.markRosterDirty();

            JsonObject o = JsonUtil.ok();
            o.addProperty("name", c.getCompanionName());
            o.addProperty("uuid", c.getStringUUID());
            o.addProperty("model", effModel);
            o.addProperty("requestedPath", rawPath);
            o.addProperty("path", item.path());
            o.addProperty("label", item.label());
            o.addProperty("kind", item.kind());
            if (!item.group().isEmpty()) {
                o.addProperty("group", item.group());
            }
            o.addProperty("value", appliedVal);
            JsonArray clearedArr = new JsonArray();
            clearedSiblings.forEach(clearedArr::add);
            o.add("clearedSiblings", clearedArr);
            o.addProperty("activeOutfitSet", catalog.detectActiveOutfitSet(updated).orElse(""));
            o.addProperty("fbxMenuJson", c.getFbxMenuJson());
            o.add("fbxMenu", mapToJsonObject(c.getFbxMenuOverrides()));
            o.addProperty("message", c.getCompanionName() + " outfit " + item.path() + " -> " + appliedVal);
            return o;
        }

        // Fallback when model JSON is unavailable on server disk: pass raw path through.
        c.setFbxMenuValue(rawPath, val);
        if (isClientDist() && !effModel.isEmpty()) {
            invokeClientFbxSetMenuValue(c.getUUID(), effModel, rawPath, val);
        }
        CompanionNetworking.markRosterDirty();
        JsonObject o = JsonUtil.ok();
        o.addProperty("name", c.getCompanionName());
        o.addProperty("uuid", c.getStringUUID());
        o.addProperty("model", effModel);
        o.addProperty("requestedPath", rawPath);
        o.addProperty("path", rawPath);
        o.addProperty("value", val);
        o.addProperty("fbxMenuJson", c.getFbxMenuJson());
        o.add("fbxMenu", mapToJsonObject(c.getFbxMenuOverrides()));
        o.addProperty("message", c.getCompanionName() + " outfit " + rawPath + " -> " + val);
        return o;
    }

    private static JsonObject handleApplyOutfitSet(OalgoCompanionEntity c, JsonObject p) {
        String rawPreset = JsonUtil.getString(p, "preset",
                JsonUtil.getString(p, "outfitSet",
                        JsonUtil.getString(p, "outfit_set",
                                JsonUtil.getString(p, "set",
                                        JsonUtil.getString(p, "path", ""))))).trim();
        if (rawPreset.isEmpty()) {
            return JsonUtil.err("MISSING_PRESET", "Missing 'preset' (Outfit Set name or path)");
        }
        String effModel = effectiveModelFor(c.getFbxModel());
        FbxModelCatalogReader.ModelCatalog catalog = effModel.isEmpty()
                ? FbxModelCatalogReader.ModelCatalog.empty("")
                : FbxModelCatalogReader.loadCatalog(effModel);

        Optional<FbxModelCatalogReader.PresetApplyResult> resolvedOpt =
                catalog.resolvePresetOverrides(rawPreset, c.getFbxMenuOverrides());
        if (resolvedOpt.isPresent()) {
            FbxModelCatalogReader.PresetApplyResult res = resolvedOpt.get();
            c.replaceFbxMenuOverrides(res.mergedOverrides());
            if (isClientDist() && !effModel.isEmpty()) {
                if (!invokeClientFbxApplyPreset(c.getUUID(), effModel, res.preset().path())) {
                    invokeClientFbxSetMenuBatch(c.getUUID(), effModel, res.mergedOverrides());
                }
            }
            CompanionNetworking.markRosterDirty();

            JsonObject o = JsonUtil.ok();
            o.addProperty("name", c.getCompanionName());
            o.addProperty("uuid", c.getStringUUID());
            o.addProperty("model", effModel);
            o.addProperty("requestedPreset", rawPreset);
            o.addProperty("preset", res.preset().path());
            o.addProperty("label", res.preset().label());
            o.addProperty("activeOutfitSet", catalog.detectActiveOutfitSet(res.mergedOverrides()).orElse(res.preset().path()));
            o.add("applied", mapToJsonObject(res.appliedValues()));
            o.addProperty("appliedCount", res.appliedValues().size());
            o.addProperty("fbxMenuJson", c.getFbxMenuJson());
            o.add("fbxMenu", mapToJsonObject(c.getFbxMenuOverrides()));
            o.addProperty("message", c.getCompanionName() + " outfit set -> " + res.preset().label());
            return o;
        }

        // Client-only fallback (e.g. embedded .bfx model with no sidecar .json on disk).
        if (catalog.isEmpty() && isClientDist() && !effModel.isEmpty()
                && invokeClientFbxApplyPreset(c.getUUID(), effModel, rawPreset)) {
            Map<String, Float> clientState = invokeClientFbxGetMenuState(c.getUUID());
            if (!clientState.isEmpty()) {
                c.replaceFbxMenuOverrides(clientState);
            }
            CompanionNetworking.markRosterDirty();
            JsonObject o = JsonUtil.ok();
            o.addProperty("name", c.getCompanionName());
            o.addProperty("uuid", c.getStringUUID());
            o.addProperty("model", effModel);
            o.addProperty("requestedPreset", rawPreset);
            o.addProperty("preset", rawPreset);
            o.addProperty("activeOutfitSet", rawPreset);
            o.add("applied", mapToJsonObject(clientState));
            o.addProperty("appliedCount", clientState.size());
            o.addProperty("fbxMenuJson", c.getFbxMenuJson());
            o.add("fbxMenu", mapToJsonObject(c.getFbxMenuOverrides()));
            o.addProperty("message", c.getCompanionName() + " outfit set -> " + rawPreset);
            return o;
        }

        JsonObject err = JsonUtil.err("PRESET_NOT_FOUND",
                "Outfit Set '" + rawPreset + "' not found on model '" + effModel + "'");
        err.addProperty("requestedPreset", rawPreset);
        err.addProperty("model", effModel);
        JsonArray avail = new JsonArray();
        for (FbxModelCatalogReader.CatalogItem preset : catalog.outfitSets()) {
            avail.add(preset.path());
        }
        err.add("availablePresets", avail);
        return err;
    }

    private static JsonObject handleSetOutfitBatch(OalgoCompanionEntity c, JsonObject p) {
        JsonObject rawValuesObj = extractBatchJsonObject(p);
        boolean resetFirst = JsonUtil.getBool(p, "resetFirst", JsonUtil.getBool(p, "reset_first", false));
        if (rawValuesObj == null || rawValuesObj.size() == 0) {
            if (resetFirst) {
                return handleResetOutfit(c);
            }
            return JsonUtil.err("MISSING_VALUES", "Missing non-empty 'values' JSON object ({togglePath: value})");
        }

        List<String> invalidValueKeys = new ArrayList<>();
        Map<String, Float> parsedUpdates = extractOutfitBatchMap(rawValuesObj, invalidValueKeys);
        if (parsedUpdates.isEmpty()) {
            JsonObject err = JsonUtil.err("INVALID_VALUES", "No valid toggle/slider values found in 'values'");
            JsonArray invArr = new JsonArray();
            invalidValueKeys.forEach(invArr::add);
            err.add("invalidKeys", invArr);
            return err;
        }

        String effModel = effectiveModelFor(c.getFbxModel());
        FbxModelCatalogReader.ModelCatalog catalog = effModel.isEmpty()
                ? FbxModelCatalogReader.ModelCatalog.empty("")
                : FbxModelCatalogReader.loadCatalog(effModel);
        Map<String, Float> baseOverrides = resetFirst ? Map.of() : c.getFbxMenuOverrides();
        FbxModelCatalogReader.BatchApplyResult batch = catalog.applyBatchWithGroups(baseOverrides, parsedUpdates);

        List<String> allUnresolved = new ArrayList<>(batch.unresolved());
        allUnresolved.addAll(invalidValueKeys);
        if (batch.applied().isEmpty() && !resetFirst) {
            JsonObject err = JsonUtil.err("UNRESOLVED_PATHS",
                    "None of the requested outfit paths matched model '" + effModel + "'");
            JsonArray unresArr = new JsonArray();
            allUnresolved.forEach(unresArr::add);
            err.add("unresolved", unresArr);
            err.addProperty("model", effModel);
            return err;
        }

        c.replaceFbxMenuOverrides(batch.mergedOverrides());
        if (isClientDist() && !effModel.isEmpty()) {
            if (resetFirst) {
                invokeClientFbxResetMenu(c.getUUID(), effModel);
            }
            if (!batch.mergedOverrides().isEmpty()
                    && !invokeClientFbxSetMenuBatch(c.getUUID(), effModel, batch.mergedOverrides())) {
                for (Map.Entry<String, Float> entry : batch.applied().entrySet()) {
                    invokeClientFbxSetMenuValue(c.getUUID(), effModel, entry.getKey(), entry.getValue());
                }
            }
        }
        CompanionNetworking.markRosterDirty();

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", c.getCompanionName());
        o.addProperty("uuid", c.getStringUUID());
        o.addProperty("model", effModel);
        o.addProperty("resetFirst", resetFirst);
        o.add("applied", mapToJsonObject(batch.applied()));
        o.addProperty("appliedCount", batch.applied().size());
        JsonArray unresArr = new JsonArray();
        allUnresolved.forEach(unresArr::add);
        o.add("unresolved", unresArr);
        o.addProperty("activeOutfitSet", catalog.detectActiveOutfitSet(batch.mergedOverrides()).orElse(""));
        o.addProperty("fbxMenuJson", c.getFbxMenuJson());
        o.add("fbxMenu", mapToJsonObject(c.getFbxMenuOverrides()));
        o.addProperty("message", c.getCompanionName() + " updated " + batch.applied().size() + " outfit toggle(s)");
        return o;
    }

    private static JsonObject handleSetPose(OalgoCompanionEntity c, JsonObject p) {
        String rawPose = JsonUtil.getString(p, "pose", JsonUtil.getString(p, "fbxPose", ""));
        Optional<String> resolvedOpt = resolvePoseQuery(rawPose);
        if (resolvedOpt.isEmpty()) {
            JsonObject err = JsonUtil.err("UNKNOWN_POSE", "Unrecognized GoGoLoco pose: '" + rawPose + "'");
            err.addProperty("requestedPose", rawPose);
            JsonArray avail = new JsonArray();
            for (FbxModelCatalogReader.GoGoLocoPoseInfo info : FbxModelCatalogReader.allGoGoLocoPoses()) {
                avail.add(info.id());
            }
            err.add("availablePoses", avail);
            return err;
        }
        String canonical = resolvedOpt.get();
        c.setFbxGoGoLoco(canonical, null, null, null);
        CompanionAutoEmoteController.notifyManualPose(c.getUUID(), c.getFbxPose());
        if (isClientDist()) {
            invokeClientFbxSetGoGoLoco(
                    c.getUUID(),
                    c.getFbxPose(),
                    c.getFbxGoGoLocoHeightOffset(),
                    c.isFbxGoGoLocoPoseLock()
            );
        }
        CompanionNetworking.markRosterDirty();

        FbxModelCatalogReader.GoGoLocoState state = FbxModelCatalogReader.GoGoLocoState.parseJson(
                c.getFbxGoGoLocoJson(), c.getFbxPose());
        JsonObject o = JsonUtil.ok();
        o.addProperty("name", c.getCompanionName());
        o.addProperty("uuid", c.getStringUUID());
        o.addProperty("requestedPose", rawPose);
        o.addProperty("fbxPose", c.getFbxPose());
        o.addProperty("pose", canonical.isEmpty() ? "off" : canonical);
        o.addProperty("category", categoryOfPose(canonical));
        o.addProperty("heightOffset", c.getFbxGoGoLocoHeightOffset());
        o.addProperty("poseLock", c.isFbxGoGoLocoPoseLock());
        o.addProperty("autoStand", c.isFbxGoGoLocoAutoStand());
        o.addProperty("fbxGoGoLocoJson", c.getFbxGoGoLocoJson());
        o.add("gogoloco", state.toJson());
        o.addProperty("message", c.getCompanionName() + " pose -> " + (canonical.isEmpty() ? "stand" : canonical));
        return o;
    }

    private static JsonObject handleSetGoGoLoco(OalgoCompanionEntity c, JsonObject p) {
        boolean reset = JsonUtil.getBool(p, "reset", false);
        if (reset) {
            c.setFbxGoGoLoco("", 0.0f, false, true);
            CompanionAutoEmoteController.notifyManualPose(c.getUUID(), "");
            if (isClientDist()) {
                invokeClientFbxSetGoGoLoco(c.getUUID(), "", 0.0f, false);
            }
            CompanionNetworking.markRosterDirty();
            FbxModelCatalogReader.GoGoLocoState state = FbxModelCatalogReader.GoGoLocoState.DEFAULT;
            JsonObject o = JsonUtil.ok();
            o.addProperty("name", c.getCompanionName());
            o.addProperty("uuid", c.getStringUUID());
            o.addProperty("reset", true);
            o.addProperty("fbxPose", "");
            o.addProperty("pose", "off");
            o.addProperty("category", "stand");
            o.addProperty("heightOffset", 0.0f);
            o.addProperty("poseLock", false);
            o.addProperty("autoStand", true);
            o.addProperty("fbxGoGoLocoJson", c.getFbxGoGoLocoJson());
            o.add("gogoloco", state.toJson());
            o.addProperty("message", c.getCompanionName() + " GoGoLoco reset to defaults");
            return o;
        }

        String nextPose = null;
        String requestedPose = null;
        if (p.has("pose") || p.has("fbxPose")) {
            requestedPose = JsonUtil.getString(p, "pose", JsonUtil.getString(p, "fbxPose", ""));
            Optional<String> resolvedOpt = resolvePoseQuery(requestedPose);
            if (resolvedOpt.isEmpty()) {
                JsonObject err = JsonUtil.err("UNKNOWN_POSE", "Unrecognized GoGoLoco pose: '" + requestedPose + "'");
                err.addProperty("requestedPose", requestedPose);
                JsonArray avail = new JsonArray();
                for (FbxModelCatalogReader.GoGoLocoPoseInfo info : FbxModelCatalogReader.allGoGoLocoPoses()) {
                    avail.add(info.id());
                }
                err.add("availablePoses", avail);
                return err;
            }
            nextPose = resolvedOpt.get();
        }

        Float nextHeight = null;
        if (p.has("height_offset") || p.has("heightOffset") || p.has("height")) {
            nextHeight = extractOptionalFloat(p, "height_offset", "heightOffset", "height");
            if (nextHeight == null) {
                return JsonUtil.err("INVALID_HEIGHT_OFFSET", "height_offset must be a finite number in [-1.0, 1.5]");
            }
            nextHeight = CompanionProfile.clampGoGoLocoHeightOffset(nextHeight);
        }

        Boolean nextLock = extractOptionalBool(p, "pose_lock", "poseLock");
        Boolean nextAutoStand = extractOptionalBool(p, "auto_stand", "autoStand");

        c.setFbxGoGoLoco(nextPose, nextHeight, nextLock, nextAutoStand);
        if (nextPose != null) {
            CompanionAutoEmoteController.notifyManualPose(c.getUUID(), c.getFbxPose());
        }
        if (isClientDist()) {
            invokeClientFbxSetGoGoLoco(
                    c.getUUID(),
                    c.getFbxPose(),
                    c.getFbxGoGoLocoHeightOffset(),
                    c.isFbxGoGoLocoPoseLock()
            );
        }
        CompanionNetworking.markRosterDirty();

        String activePose = c.getFbxPose();
        FbxModelCatalogReader.GoGoLocoState state = FbxModelCatalogReader.GoGoLocoState.parseJson(
                c.getFbxGoGoLocoJson(), activePose);
        JsonObject o = JsonUtil.ok();
        o.addProperty("name", c.getCompanionName());
        o.addProperty("uuid", c.getStringUUID());
        if (requestedPose != null) {
            o.addProperty("requestedPose", requestedPose);
        }
        o.addProperty("fbxPose", activePose);
        o.addProperty("pose", activePose.isEmpty() ? "off" : activePose);
        o.addProperty("category", categoryOfPose(activePose));
        o.addProperty("heightOffset", c.getFbxGoGoLocoHeightOffset());
        o.addProperty("poseLock", c.isFbxGoGoLocoPoseLock());
        o.addProperty("autoStand", c.isFbxGoGoLocoAutoStand());
        o.addProperty("fbxGoGoLocoJson", c.getFbxGoGoLocoJson());
        o.add("gogoloco", state.toJson());
        StringBuilder msg = new StringBuilder(96);
        msg.append(c.getCompanionName())
                .append(" GoGoLoco -> pose=").append(activePose.isEmpty() ? "off" : activePose)
                .append(" height=");
        appendFixed2(msg, c.getFbxGoGoLocoHeightOffset());
        msg.append(" lock=").append(c.isFbxGoGoLocoPoseLock())
                .append(" autoStand=").append(c.isFbxGoGoLocoAutoStand());
        o.addProperty("message", msg.toString());
        return o;
    }

    // -------------------------------------------------------------------------
    // v3 High-Level Appearance, Expression, Auto-Emote & Favorite Outfit RPCs
    // -------------------------------------------------------------------------

    public static final int MIN_IDLE_DELAY_SEC = 3;
    public static final int MAX_IDLE_DELAY_SEC = 600;
    public static final int DEFAULT_IDLE_DELAY_SEC = 20;
    public static final int MAX_EXPRESSION_DURATION_SEC = 3600;

    /** Parsed favorite outfit snapshot persisted in {@link CompanionProfile#favoriteOutfits()}. */
    public record FavoriteOutfitSnapshot(
            String fbxModel,
            String outfitSet,
            Map<String, Float> fbxMenu,
            String fbxPose,
            float heightOffset,
            boolean poseLock,
            boolean autoStand
    ) {
        public JsonObject toJson() {
            return buildFavoriteOutfitSnapshot(fbxModel, outfitSet, fbxMenu, fbxPose, heightOffset, poseLock, autoStand);
        }
    }

    public static int clampIdleDelaySec(int raw) {
        return Math.max(MIN_IDLE_DELAY_SEC, Math.min(MAX_IDLE_DELAY_SEC, raw));
    }

    public static int clampExpressionDurationSec(double raw) {
        if (!Double.isFinite(raw) || raw <= 0.0) {
            return 0;
        }
        return (int) Math.min(MAX_EXPRESSION_DURATION_SEC, Math.round(raw));
    }

    public static boolean isClearExpressionQuery(String raw) {
        if (raw == null || raw.isBlank()) {
            return true;
        }
        String norm = raw.trim().toLowerCase(Locale.ROOT);
        return norm.equals("clear") || norm.equals("none") || norm.equals("off")
                || norm.equals("neutral") || norm.equals("reset") || norm.equals("default");
    }

    /**
     * Pure static fuzzy resolver for facial expressions in {@link FbxModelCatalogReader.ModelCatalog}.
     */
    public static Optional<FbxModelCatalogReader.CatalogItem> resolveExpressionItem(
            FbxModelCatalogReader.ModelCatalog catalog,
            String query
    ) {
        if (catalog == null || catalog.isEmpty() || query == null || query.isBlank()) {
            return Optional.empty();
        }
        String trimmed = query.trim();
        String lower = trimmed.toLowerCase(Locale.ROOT);
        String slug = normalizeLooseSlug(trimmed);
        List<FbxModelCatalogReader.CatalogItem> expressions = catalog.expressions();

        for (FbxModelCatalogReader.CatalogItem item : expressions) {
            if (item.path().equalsIgnoreCase(trimmed) || item.label().equalsIgnoreCase(trimmed)) {
                return Optional.of(item);
            }
        }
        for (FbxModelCatalogReader.CatalogItem item : expressions) {
            if (normalizeLooseSlug(item.label()).equals(slug) || normalizeLooseSlug(item.path()).equals(slug)) {
                return Optional.of(item);
            }
        }
        for (FbxModelCatalogReader.CatalogItem item : expressions) {
            String pLow = item.path().toLowerCase(Locale.ROOT);
            String lLow = item.label().toLowerCase(Locale.ROOT);
            if (lLow.contains(lower) || pLow.contains(lower)
                    || (!slug.isEmpty() && (normalizeLooseSlug(lLow).contains(slug) || normalizeLooseSlug(pLow).contains(slug)))) {
                return Optional.of(item);
            }
        }
        Optional<FbxModelCatalogReader.CatalogItem> fallback = catalog.findMenuItem(trimmed);
        if (fallback.isPresent() && fallback.get().isToggle()) {
            return fallback;
        }
        return Optional.empty();
    }

    /**
     * Pure static helper returning a new override map with all active facial expressions cleared.
     */
    public static Map<String, Float> clearExpressionOverrides(
            FbxModelCatalogReader.ModelCatalog catalog,
            Map<String, Float> currentOverrides
    ) {
        Map<String, Float> next = new LinkedHashMap<>();
        if (currentOverrides != null) {
            next.putAll(currentOverrides);
        }
        if (catalog != null && !catalog.isEmpty()) {
            for (FbxModelCatalogReader.CatalogItem expr : catalog.expressions()) {
                if (next.containsKey(expr.path()) || expr.defaultOn()) {
                    next.put(expr.path(), 0.0f);
                }
            }
        } else {
            for (String key : new ArrayList<>(next.keySet())) {
                String low = key.toLowerCase(Locale.ROOT);
                if (low.startsWith("expressions/") || low.startsWith("expression/")
                        || low.startsWith("face/") || low.startsWith("emotes/")) {
                    next.put(key, 0.0f);
                }
            }
        }
        return Collections.unmodifiableMap(next);
    }

    /**
     * Pure static detector returning the currently active facial expression path (or {@code ""}).
     */
    public static String detectActiveExpression(
            FbxModelCatalogReader.ModelCatalog catalog,
            Map<String, Float> overrides
    ) {
        if (catalog != null && !catalog.isEmpty()) {
            Map<String, Float> effective = catalog.computeEffectiveValues(overrides);
            for (FbxModelCatalogReader.CatalogItem expr : catalog.expressions()) {
                if (effective.getOrDefault(expr.path(), 0.0f) > 0.5f) {
                    return expr.path();
                }
            }
            return "";
        }
        if (overrides != null) {
            for (Map.Entry<String, Float> e : overrides.entrySet()) {
                String low = e.getKey().toLowerCase(Locale.ROOT);
                if ((low.startsWith("expressions/") || low.startsWith("expression/")
                        || low.startsWith("face/") || low.startsWith("emotes/"))
                        && e.getValue() != null && e.getValue() > 0.5f) {
                    return e.getKey();
                }
            }
        }
        return "";
    }

    /**
     * Sanitizes a favorite outfit slot name to lowercase {@code [a-z0-9_-]} (max 32 chars).
     */
    public static String sanitizeFavoriteSlotName(String raw) {
        if (raw == null || raw.isBlank()) {
            return "";
        }
        String trimmed = raw.trim().toLowerCase(Locale.ROOT).replace(' ', '_');
        StringBuilder sb = new StringBuilder(Math.min(trimmed.length(), 32));
        for (int i = 0; i < trimmed.length() && sb.length() < 32; i++) {
            char ch = trimmed.charAt(i);
            if ((ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9') || ch == '_' || ch == '-') {
                sb.append(ch);
            }
        }
        return sb.toString();
    }

    public static JsonObject buildFavoriteOutfitSnapshot(
            String fbxModel,
            String outfitSet,
            Map<String, Float> fbxMenu,
            String fbxPose,
            float heightOffset,
            boolean poseLock,
            boolean autoStand
    ) {
        JsonObject snap = new JsonObject();
        snap.addProperty("fbxModel", fbxModel != null ? CompanionProfile.normalizeFbxModel(fbxModel) : "");
        snap.addProperty("outfitSet", outfitSet != null ? outfitSet : "");
        snap.add("fbxMenu", mapToJsonObject(fbxMenu));
        snap.addProperty("fbxPose", fbxPose != null ? CompanionProfile.normalizeFbxPose(fbxPose) : "");
        snap.addProperty("heightOffset", CompanionProfile.clampGoGoLocoHeightOffset(heightOffset));
        snap.addProperty("poseLock", poseLock);
        snap.addProperty("autoStand", autoStand);
        return snap;
    }

    public static Optional<FavoriteOutfitSnapshot> parseFavoriteOutfitSnapshot(String rawJson) {
        if (rawJson == null || rawJson.isBlank()) {
            return Optional.empty();
        }
        try {
            JsonElement el = JsonParser.parseString(rawJson);
            if (!el.isJsonObject()) {
                return Optional.empty();
            }
            JsonObject obj = el.getAsJsonObject();
            String model = CompanionProfile.normalizeFbxModel(JsonUtil.getString(obj, "fbxModel", ""));
            String outfitSet = JsonUtil.getString(obj, "outfitSet", "");
            Map<String, Float> menu = obj.has("fbxMenu") && obj.get("fbxMenu").isJsonObject()
                    ? CompanionProfile.parseFbxMenuOverrides(obj.getAsJsonObject("fbxMenu"))
                    : Map.of();
            String pose = CompanionProfile.normalizeFbxPose(JsonUtil.getString(obj, "fbxPose", ""));
            float height = CompanionProfile.clampGoGoLocoHeightOffset(
                    (float) JsonUtil.getDouble(obj, "heightOffset", 0.0));
            boolean lock = JsonUtil.getBool(obj, "poseLock", false);
            boolean autoStand = JsonUtil.getBool(obj, "autoStand", true);
            return Optional.of(new FavoriteOutfitSnapshot(model, outfitSet, menu, pose, height, lock, autoStand));
        } catch (Throwable ignored) {
            return Optional.empty();
        }
    }

    private static String normalizeLooseSlug(String raw) {
        if (raw == null || raw.isEmpty()) {
            return "";
        }
        StringBuilder sb = new StringBuilder(raw.length());
        for (int i = 0; i < raw.length(); i++) {
            char ch = Character.toLowerCase(raw.charAt(i));
            if ((ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9')) {
                sb.append(ch);
            }
        }
        return sb.toString();
    }

    private static void appendFixed2(StringBuilder sb, float value) {
        if (!Float.isFinite(value)) {
            sb.append("0.00");
            return;
        }
        long scaled = Math.round((double) value * 100.0);
        if (scaled < 0L) {
            sb.append('-');
            scaled = -scaled;
        }
        long whole = scaled / 100L;
        long frac = scaled % 100L;
        sb.append(whole).append('.');
        if (frac < 10L) {
            sb.append('0');
        }
        sb.append(frac);
    }

    private static JsonObject handleCompoundAppearance(OalgoCompanionEntity c, JsonObject p) {
        String effModel = effectiveModelFor(c.getFbxModel());
        FbxModelCatalogReader.ModelCatalog catalog = effModel.isEmpty()
                ? FbxModelCatalogReader.ModelCatalog.empty("")
                : FbxModelCatalogReader.loadCatalog(effModel);

        boolean resetFirst = JsonUtil.getBool(p, "reset_first", JsonUtil.getBool(p, "resetFirst", false));
        String rawPreset = JsonUtil.getString(p, "outfit_set",
                JsonUtil.getString(p, "outfitSet",
                        JsonUtil.getString(p, "preset", ""))).trim();
        JsonObject rawToggles = extractBatchJsonObject(p);
        boolean hasExpression = p.has("expression") || p.has("emote");
        String rawExpression = hasExpression
                ? JsonUtil.getString(p, "expression", JsonUtil.getString(p, "emote", "")).trim()
                : "";
        int durationSec = clampExpressionDurationSec(
                JsonUtil.getDouble(p, "duration_sec", JsonUtil.getDouble(p, "durationSec", 0.0)));

        boolean hasPose = p.has("pose") || p.has("fbxPose");
        String nextPose = null;
        if (hasPose) {
            String requestedPose = JsonUtil.getString(p, "pose", JsonUtil.getString(p, "fbxPose", ""));
            Optional<String> resolvedPose = resolvePoseQuery(requestedPose);
            if (resolvedPose.isEmpty()) {
                JsonObject err = JsonUtil.err("UNKNOWN_POSE", "Unrecognized GoGoLoco pose: '" + requestedPose + "'");
                err.addProperty("requestedPose", requestedPose);
                return err;
            }
            nextPose = resolvedPose.get();
        }
        Float nextHeight = null;
        if (p.has("height_offset") || p.has("heightOffset") || p.has("height")) {
            nextHeight = extractOptionalFloat(p, "height_offset", "heightOffset", "height");
            if (nextHeight == null) {
                return JsonUtil.err("INVALID_HEIGHT_OFFSET", "height_offset must be a finite number in [-1.0, 1.5]");
            }
            nextHeight = CompanionProfile.clampGoGoLocoHeightOffset(nextHeight);
        }
        Boolean nextLock = extractOptionalBool(p, "pose_lock", "poseLock");
        Boolean nextAutoStand = extractOptionalBool(p, "auto_stand", "autoStand");
        boolean hasGoGoLocoChange = nextPose != null || nextHeight != null || nextLock != null || nextAutoStand != null;

        Map<String, Float> working = new LinkedHashMap<>(resetFirst ? Map.of() : c.getFbxMenuOverrides());
        Map<String, Float> appliedAll = new LinkedHashMap<>();
        List<String> unresolved = new ArrayList<>();
        boolean menuChanged = resetFirst;
        String appliedPresetPath = "";

        // 1. Optional Outfit Set
        if (!rawPreset.isEmpty()) {
            Optional<FbxModelCatalogReader.PresetApplyResult> presetOpt =
                    catalog.resolvePresetOverrides(rawPreset, working);
            if (presetOpt.isPresent()) {
                working = new LinkedHashMap<>(presetOpt.get().mergedOverrides());
                appliedAll.putAll(presetOpt.get().appliedValues());
                appliedPresetPath = presetOpt.get().preset().path();
                menuChanged = true;
            } else if (!catalog.isEmpty()) {
                JsonObject err = JsonUtil.err("PRESET_NOT_FOUND",
                        "Outfit Set '" + rawPreset + "' not found on model '" + effModel + "'");
                err.addProperty("requestedPreset", rawPreset);
                err.addProperty("model", effModel);
                JsonArray avail = new JsonArray();
                for (FbxModelCatalogReader.CatalogItem preset : catalog.outfitSets()) {
                    avail.add(preset.path());
                }
                err.add("availablePresets", avail);
                return err;
            } else {
                unresolved.add("outfit_set:" + rawPreset);
            }
        }

        // 2. Optional toggles / sliders / material swaps
        if (rawToggles != null && rawToggles.size() > 0) {
            List<String> invalidKeys = new ArrayList<>();
            Map<String, Float> parsedToggles = extractOutfitBatchMap(rawToggles, invalidKeys);
            unresolved.addAll(invalidKeys);
            if (!parsedToggles.isEmpty()) {
                FbxModelCatalogReader.BatchApplyResult batch = catalog.applyBatchWithGroups(working, parsedToggles);
                working = new LinkedHashMap<>(batch.mergedOverrides());
                appliedAll.putAll(batch.applied());
                unresolved.addAll(batch.unresolved());
                if (!batch.applied().isEmpty()) {
                    menuChanged = true;
                }
            }
        }

        // 3. Optional facial expression
        String resolvedExprPath = null;
        boolean expressionCleared = false;
        if (hasExpression) {
            if (isClearExpressionQuery(rawExpression)) {
                working = new LinkedHashMap<>(clearExpressionOverrides(catalog, working));
                expressionCleared = true;
                menuChanged = true;
            } else if (!catalog.isEmpty()) {
                Optional<FbxModelCatalogReader.CatalogItem> exprOpt = resolveExpressionItem(catalog, rawExpression);
                if (exprOpt.isPresent()) {
                    FbxModelCatalogReader.CatalogItem exprItem = exprOpt.get();
                    working = new LinkedHashMap<>(catalog.applyOverrideWithGroups(working, exprItem, 1.0f));
                    appliedAll.put(exprItem.path(), 1.0f);
                    resolvedExprPath = exprItem.path();
                    menuChanged = true;
                } else {
                    unresolved.add("expression:" + rawExpression);
                }
            } else {
                String cleanPath = CompanionProfile.sanitizeMenuPath(rawExpression);
                if (!cleanPath.isEmpty()) {
                    working.put(cleanPath, 1.0f);
                    appliedAll.put(cleanPath, 1.0f);
                    resolvedExprPath = cleanPath;
                    menuChanged = true;
                }
            }
        }

        // 4. Commit menu changes atomically
        if (menuChanged) {
            c.replaceFbxMenuOverrides(working);
            if (isClientDist() && !effModel.isEmpty()) {
                if (resetFirst) {
                    invokeClientFbxResetMenu(c.getUUID(), effModel);
                }
                if (!working.isEmpty() && !invokeClientFbxSetMenuBatch(c.getUUID(), effModel, working)) {
                    for (Map.Entry<String, Float> entry : appliedAll.entrySet()) {
                        invokeClientFbxSetMenuValue(c.getUUID(), effModel, entry.getKey(), entry.getValue());
                    }
                }
            }
        }
        if (expressionCleared) {
            CompanionAutoEmoteController.clearManualExpression(c.getUUID());
        } else if (resolvedExprPath != null) {
            CompanionAutoEmoteController.notifyManualExpression(c.getUUID(), resolvedExprPath, durationSec);
        }

        // 5. Commit GoGoLoco changes atomically
        if (hasGoGoLocoChange) {
            c.setFbxGoGoLoco(nextPose, nextHeight, nextLock, nextAutoStand);
            if (nextPose != null) {
                CompanionAutoEmoteController.notifyManualPose(c.getUUID(), c.getFbxPose());
            }
            if (isClientDist()) {
                invokeClientFbxSetGoGoLoco(
                        c.getUUID(),
                        c.getFbxPose(),
                        c.getFbxGoGoLocoHeightOffset(),
                        c.isFbxGoGoLocoPoseLock()
                );
            }
        }

        if (menuChanged || hasGoGoLocoChange) {
            CompanionNetworking.markRosterDirty();
        }

        Map<String, Float> finalOverrides = c.getFbxMenuOverrides();
        String activeSet = catalog.detectActiveOutfitSet(finalOverrides).orElse(appliedPresetPath);
        String activeExpr = detectActiveExpression(catalog, finalOverrides);
        String activePose = c.getFbxPose();
        FbxModelCatalogReader.GoGoLocoState gogoState =
                FbxModelCatalogReader.GoGoLocoState.parseJson(c.getFbxGoGoLocoJson(), activePose);

        JsonArray unresArr = new JsonArray();
        unresolved.forEach(unresArr::add);

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", c.getCompanionName());
        o.addProperty("uuid", c.getStringUUID());
        o.addProperty("model", effModel);
        o.addProperty("resetFirst", resetFirst);
        o.addProperty("activeOutfitSet", activeSet);
        o.addProperty("activeExpression", activeExpr);
        o.addProperty("durationSec", durationSec);
        o.add("applied", mapToJsonObject(appliedAll));
        o.addProperty("appliedCount", appliedAll.size());
        o.add("unresolved", unresArr);
        o.addProperty("fbxPose", activePose);
        o.addProperty("pose", activePose.isEmpty() ? "off" : activePose);
        o.addProperty("heightOffset", c.getFbxGoGoLocoHeightOffset());
        o.addProperty("poseLock", c.isFbxGoGoLocoPoseLock());
        o.addProperty("autoStand", c.isFbxGoGoLocoAutoStand());
        o.addProperty("fbxGoGoLocoJson", c.getFbxGoGoLocoJson());
        o.add("gogoloco", gogoState.toJson());
        o.addProperty("fbxMenuJson", c.getFbxMenuJson());
        o.add("fbxMenu", mapToJsonObject(finalOverrides));
        o.addProperty("message", c.getCompanionName() + " compound appearance updated ("
                + appliedAll.size() + " menu change(s), pose=" + (activePose.isEmpty() ? "off" : activePose) + ")");
        return o;
    }

    private static JsonObject handleSetExpression(OalgoCompanionEntity c, JsonObject p) {
        String rawExpr = JsonUtil.getString(p, "expression",
                JsonUtil.getString(p, "emote",
                        JsonUtil.getString(p, "path", ""))).trim();
        int durationSec = clampExpressionDurationSec(
                JsonUtil.getDouble(p, "duration_sec",
                        JsonUtil.getDouble(p, "durationSec",
                                JsonUtil.getDouble(p, "duration", 0.0))));

        String effModel = effectiveModelFor(c.getFbxModel());
        FbxModelCatalogReader.ModelCatalog catalog = effModel.isEmpty()
                ? FbxModelCatalogReader.ModelCatalog.empty("")
                : FbxModelCatalogReader.loadCatalog(effModel);

        if (isClearExpressionQuery(rawExpr)) {
            Map<String, Float> cleared = clearExpressionOverrides(catalog, c.getFbxMenuOverrides());
            c.replaceFbxMenuOverrides(cleared);
            CompanionAutoEmoteController.clearManualExpression(c.getUUID());
            if (isClientDist() && !effModel.isEmpty()) {
                invokeClientFbxSetMenuBatch(c.getUUID(), effModel, cleared);
            }
            CompanionNetworking.markRosterDirty();

            JsonObject o = JsonUtil.ok();
            o.addProperty("name", c.getCompanionName());
            o.addProperty("uuid", c.getStringUUID());
            o.addProperty("model", effModel);
            o.addProperty("requestedExpression", rawExpr);
            o.addProperty("expression", "");
            o.addProperty("activeExpression", "");
            o.addProperty("cleared", true);
            o.addProperty("durationSec", 0);
            o.addProperty("fbxMenuJson", c.getFbxMenuJson());
            o.add("fbxMenu", mapToJsonObject(c.getFbxMenuOverrides()));
            o.addProperty("message", c.getCompanionName() + " expression cleared");
            return o;
        }

        if (!catalog.isEmpty()) {
            Optional<FbxModelCatalogReader.CatalogItem> exprOpt = resolveExpressionItem(catalog, rawExpr);
            if (exprOpt.isEmpty()) {
                JsonObject err = JsonUtil.err("EXPRESSION_NOT_FOUND",
                        "No facial expression matched '" + rawExpr + "' on model '" + effModel + "'");
                err.addProperty("requestedExpression", rawExpr);
                err.addProperty("model", effModel);
                JsonArray avail = new JsonArray();
                for (FbxModelCatalogReader.CatalogItem item : catalog.expressions()) {
                    avail.add(item.path());
                }
                err.add("availableExpressions", avail);
                return err;
            }

            FbxModelCatalogReader.CatalogItem item = exprOpt.get();
            Map<String, Float> updated = catalog.applyOverrideWithGroups(c.getFbxMenuOverrides(), item, 1.0f);
            List<String> clearedSiblings = new ArrayList<>();
            if (!item.group().isEmpty()) {
                for (String sib : catalog.exclusiveGroups().getOrDefault(item.group(), List.of())) {
                    if (!sib.equals(item.path())) {
                        clearedSiblings.add(sib);
                    }
                }
            }
            c.replaceFbxMenuOverrides(updated);
            CompanionAutoEmoteController.notifyManualExpression(c.getUUID(), item.path(), durationSec);
            if (isClientDist() && !effModel.isEmpty()) {
                if (!invokeClientFbxSetMenuBatch(c.getUUID(), effModel, updated)) {
                    invokeClientFbxSetMenuValue(c.getUUID(), effModel, item.path(), 1.0f);
                }
            }
            CompanionNetworking.markRosterDirty();

            JsonArray clearedArr = new JsonArray();
            clearedSiblings.forEach(clearedArr::add);
            JsonObject o = JsonUtil.ok();
            o.addProperty("name", c.getCompanionName());
            o.addProperty("uuid", c.getStringUUID());
            o.addProperty("model", effModel);
            o.addProperty("requestedExpression", rawExpr);
            o.addProperty("path", item.path());
            o.addProperty("expression", item.label());
            o.addProperty("label", item.label());
            o.addProperty("activeExpression", item.path());
            o.addProperty("cleared", false);
            o.addProperty("durationSec", durationSec);
            o.add("clearedSiblings", clearedArr);
            o.addProperty("fbxMenuJson", c.getFbxMenuJson());
            o.add("fbxMenu", mapToJsonObject(c.getFbxMenuOverrides()));
            o.addProperty("message", c.getCompanionName() + " expression -> " + item.label()
                    + (durationSec > 0 ? " (" + durationSec + "s)" : ""));
            return o;
        }

        // Fallback when model JSON is unavailable on server disk: pass sanitized path through.
        String cleanPath = CompanionProfile.sanitizeMenuPath(rawExpr);
        c.setFbxMenuValue(cleanPath, 1.0f);
        CompanionAutoEmoteController.notifyManualExpression(c.getUUID(), cleanPath, durationSec);
        if (isClientDist() && !effModel.isEmpty()) {
            invokeClientFbxSetMenuValue(c.getUUID(), effModel, cleanPath, 1.0f);
        }
        CompanionNetworking.markRosterDirty();

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", c.getCompanionName());
        o.addProperty("uuid", c.getStringUUID());
        o.addProperty("model", effModel);
        o.addProperty("requestedExpression", rawExpr);
        o.addProperty("path", cleanPath);
        o.addProperty("expression", cleanPath);
        o.addProperty("activeExpression", cleanPath);
        o.addProperty("cleared", false);
        o.addProperty("durationSec", durationSec);
        o.addProperty("fbxMenuJson", c.getFbxMenuJson());
        o.add("fbxMenu", mapToJsonObject(c.getFbxMenuOverrides()));
        o.addProperty("message", c.getCompanionName() + " expression -> " + cleanPath);
        return o;
    }

    private static JsonObject handleSetAutoEmote(OalgoCompanionEntity c, JsonObject p) {
        Boolean nextAutoEmotes = extractOptionalBool(p, "auto_emotes", "autoEmotes");
        Boolean nextAutoIdlePose = extractOptionalBool(p, "auto_idle_pose", "autoIdlePose");
        Integer nextIdleDelay = null;
        if (p.has("idle_delay_sec") || p.has("idleDelaySec")) {
            int rawDelay = JsonUtil.getInt(p, "idle_delay_sec",
                    JsonUtil.getInt(p, "idleDelaySec", c.getIdleDelaySec()));
            nextIdleDelay = clampIdleDelaySec(rawDelay);
        }

        if (nextAutoEmotes != null) {
            c.setAutoEmotes(nextAutoEmotes);
        }
        if (nextAutoIdlePose != null) {
            c.setAutoIdlePose(nextAutoIdlePose);
        }
        if (nextIdleDelay != null) {
            c.setIdleDelaySec(nextIdleDelay);
        }
        CompanionNetworking.markRosterDirty();

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", c.getCompanionName());
        o.addProperty("uuid", c.getStringUUID());
        o.addProperty("autoEmotes", c.isAutoEmotes());
        o.addProperty("autoIdlePose", c.isAutoIdlePose());
        o.addProperty("idleDelaySec", c.getIdleDelaySec());
        StringBuilder msg = new StringBuilder(96);
        msg.append(c.getCompanionName())
                .append(" auto-emote -> autoEmotes=").append(c.isAutoEmotes())
                .append(" autoIdlePose=").append(c.isAutoIdlePose())
                .append(" idleDelaySec=").append(c.getIdleDelaySec());
        o.addProperty("message", msg.toString());
        return o;
    }

    private static JsonObject handleSaveFavoriteOutfit(OalgoCompanionEntity c, JsonObject p) {
        String rawSlot = JsonUtil.getString(p, "slot", JsonUtil.getString(p, "favorite", ""));
        String slot = sanitizeFavoriteSlotName(rawSlot);
        if (slot.isEmpty()) {
            return JsonUtil.err("INVALID_SLOT", "Missing or invalid favorite outfit 'slot' name (use letters/digits/_/-)");
        }

        String effModel = effectiveModelFor(c.getFbxModel());
        FbxModelCatalogReader.ModelCatalog catalog = effModel.isEmpty()
                ? FbxModelCatalogReader.ModelCatalog.empty("")
                : FbxModelCatalogReader.loadCatalog(effModel);
        Map<String, Float> overrides = c.getFbxMenuOverrides();
        String activeSet = catalog.detectActiveOutfitSet(overrides).orElse("");

        JsonObject snapshot = buildFavoriteOutfitSnapshot(
                c.getFbxModel(),
                activeSet,
                overrides,
                c.getFbxPose(),
                c.getFbxGoGoLocoHeightOffset(),
                c.isFbxGoGoLocoPoseLock(),
                c.isFbxGoGoLocoAutoStand()
        );
        c.putFavoriteOutfit(slot, snapshot.toString());
        CompanionNetworking.markRosterDirty();

        JsonArray slotsArr = new JsonArray();
        for (String key : c.getFavoriteOutfits().keySet()) {
            slotsArr.add(key);
        }

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", c.getCompanionName());
        o.addProperty("uuid", c.getStringUUID());
        o.addProperty("slot", slot);
        o.addProperty("saved", true);
        o.add("snapshot", snapshot);
        o.add("favoriteSlots", slotsArr);
        o.addProperty("count", slotsArr.size());
        o.addProperty("message", c.getCompanionName() + " saved favorite outfit '" + slot + "'");
        return o;
    }

    private static JsonObject handleApplyFavoriteOutfit(OalgoCompanionEntity c, JsonObject p) {
        String rawSlot = JsonUtil.getString(p, "slot", JsonUtil.getString(p, "favorite", ""));
        String slot = sanitizeFavoriteSlotName(rawSlot);
        if (slot.isEmpty()) {
            return JsonUtil.err("INVALID_SLOT", "Missing or invalid favorite outfit 'slot' name");
        }
        boolean includePose = JsonUtil.getBool(p, "include_pose", JsonUtil.getBool(p, "includePose", true));

        String rawSnap = c.getFavoriteOutfit(slot).orElse("");
        if (rawSnap == null || rawSnap.isBlank()) {
            for (Map.Entry<String, String> entry : c.getFavoriteOutfits().entrySet()) {
                if (entry.getKey().equalsIgnoreCase(slot)) {
                    slot = entry.getKey();
                    rawSnap = entry.getValue();
                    break;
                }
            }
        }
        if (rawSnap == null || rawSnap.isBlank()) {
            JsonObject err = JsonUtil.err("FAVORITE_NOT_FOUND",
                    "Favorite outfit slot '" + slot + "' not found on " + c.getCompanionName());
            err.addProperty("slot", slot);
            JsonArray avail = new JsonArray();
            for (String key : c.getFavoriteOutfits().keySet()) {
                avail.add(key);
            }
            err.add("availableSlots", avail);
            return err;
        }

        Optional<FavoriteOutfitSnapshot> parsedOpt = parseFavoriteOutfitSnapshot(rawSnap);
        if (parsedOpt.isEmpty()) {
            return JsonUtil.err("CORRUPT_FAVORITE", "Saved favorite outfit '" + slot + "' could not be parsed");
        }
        FavoriteOutfitSnapshot snap = parsedOpt.get();

        if (!snap.fbxModel().isEmpty() && !snap.fbxModel().equals(c.getFbxModel())) {
            c.setFbxModel(snap.fbxModel());
        }
        String effModel = effectiveModelFor(c.getFbxModel());
        c.replaceFbxMenuOverrides(snap.fbxMenu());
        if (isClientDist() && !effModel.isEmpty()) {
            invokeClientFbxResetMenu(c.getUUID(), effModel);
            if (!snap.fbxMenu().isEmpty()) {
                invokeClientFbxSetMenuBatch(c.getUUID(), effModel, snap.fbxMenu());
            }
        }

        if (includePose) {
            c.setFbxGoGoLoco(snap.fbxPose(), snap.heightOffset(), snap.poseLock(), snap.autoStand());
            CompanionAutoEmoteController.notifyManualPose(c.getUUID(), c.getFbxPose());
            if (isClientDist()) {
                invokeClientFbxSetGoGoLoco(
                        c.getUUID(),
                        c.getFbxPose(),
                        c.getFbxGoGoLocoHeightOffset(),
                        c.isFbxGoGoLocoPoseLock()
                );
            }
        }

        CompanionNetworking.markRosterDirty();

        FbxModelCatalogReader.ModelCatalog catalog = effModel.isEmpty()
                ? FbxModelCatalogReader.ModelCatalog.empty("")
                : FbxModelCatalogReader.loadCatalog(effModel);
        String activeSet = catalog.detectActiveOutfitSet(c.getFbxMenuOverrides()).orElse(snap.outfitSet());
        String activePose = c.getFbxPose();
        FbxModelCatalogReader.GoGoLocoState gogoState =
                FbxModelCatalogReader.GoGoLocoState.parseJson(c.getFbxGoGoLocoJson(), activePose);

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", c.getCompanionName());
        o.addProperty("uuid", c.getStringUUID());
        o.addProperty("slot", slot);
        o.addProperty("restored", true);
        o.addProperty("includePose", includePose);
        o.addProperty("model", effModel);
        o.addProperty("activeOutfitSet", activeSet);
        o.addProperty("fbxPose", activePose);
        o.addProperty("pose", activePose.isEmpty() ? "off" : activePose);
        o.addProperty("heightOffset", c.getFbxGoGoLocoHeightOffset());
        o.addProperty("poseLock", c.isFbxGoGoLocoPoseLock());
        o.addProperty("autoStand", c.isFbxGoGoLocoAutoStand());
        o.addProperty("fbxGoGoLocoJson", c.getFbxGoGoLocoJson());
        o.add("gogoloco", gogoState.toJson());
        o.addProperty("fbxMenuJson", c.getFbxMenuJson());
        o.add("fbxMenu", mapToJsonObject(c.getFbxMenuOverrides()));
        o.addProperty("message", c.getCompanionName() + " restored favorite outfit '" + slot + "'");
        return o;
    }

    /**
     * Pure static fuzzy/case-insensitive GoGoLoco pose resolver (unit-testable without a server).
     *
     * <p>Maps {@code ""}/{@code "off"}/{@code "none"}/{@code "stand"}/{@code "standing"}/{@code "reset"}/{@code "clear"}
     * to {@code Optional.of("")}, matches all canonical GoGoLoco poses (including AFK variants)
     * and bilingual Italian/English phrases, or returns {@code Optional.empty()} if unrecognized.
     */
    public static Optional<String> resolvePoseQuery(String rawPose) {
        if (rawPose == null) {
            return Optional.of("");
        }
        String trimmed = rawPose.trim();
        if (trimmed.isEmpty()) {
            return Optional.of("");
        }
        String lower = trimmed.toLowerCase(Locale.ROOT);
        String slug = lower.replace(' ', '_').replace('-', '_');
        if (slug.equals("none") || slug.equals("off") || slug.equals("stand") || slug.equals("standing")
                || slug.equals("reset") || slug.equals("clear") || slug.equals("normal")) {
            return Optional.of("");
        }
        // Accept newly added AFK poses even before client/catalog sync.
        if (slug.equals("afk_idle") || slug.equals("afk_lay") || slug.equals("afk_sit") || slug.equals("afk_float")) {
            return Optional.of(slug);
        }
        Optional<String> fromCatalog = FbxModelCatalogReader.resolveGoGoLocoPose(trimmed);
        if (fromCatalog.isPresent()) {
            return fromCatalog;
        }
        if (isClientDist()) {
            for (String clientPose : invokeClientFbxStringList("listPoses", null)) {
                if (clientPose.equalsIgnoreCase(slug) || clientPose.equalsIgnoreCase(trimmed)) {
                    return Optional.of("off".equalsIgnoreCase(clientPose) ? "" : clientPose.toLowerCase(Locale.ROOT));
                }
            }
        }
        return Optional.empty();
    }

    private static String categoryOfPose(String poseId) {
        if (poseId == null || poseId.isBlank() || "off".equalsIgnoreCase(poseId)) {
            return "stand";
        }
        String direct = POSE_CATEGORY_MAP.get(poseId);
        if (direct != null) {
            return direct;
        }
        String low = poseId.toLowerCase(Locale.ROOT);
        String byLow = POSE_CATEGORY_MAP.get(low);
        if (byLow != null) {
            return byLow;
        }
        if (low.startsWith("afk_")) return "afk";
        if (low.startsWith("sit_")) return "sit";
        if (low.startsWith("lay_") || low.startsWith("prone")) return "lay";
        if (low.startsWith("float_")) return "float";
        if (low.startsWith("dance_")) return "dance";
        if (low.startsWith("crouch_") || low.contains("kneel") || low.contains("knee")) return "crouch";
        return "stand";
    }

    private static Map<String, FbxModelCatalogReader.GoGoLocoPoseInfo> buildBaseGoGoLocoPoses() {
        Map<String, FbxModelCatalogReader.GoGoLocoPoseInfo> poseMap = new LinkedHashMap<>();
        for (FbxModelCatalogReader.GoGoLocoPoseInfo p : FbxModelCatalogReader.allGoGoLocoPoses()) {
            poseMap.put(p.id(), p);
        }
        poseMap.putIfAbsent("afk_idle", new FbxModelCatalogReader.GoGoLocoPoseInfo("afk_idle", "afk", "AFK Idle", 0.0f));
        poseMap.putIfAbsent("afk_lay", new FbxModelCatalogReader.GoGoLocoPoseInfo("afk_lay", "afk", "AFK Lay", 0.90f));
        return Collections.unmodifiableMap(poseMap);
    }

    private static Map<String, String> buildPoseCategoryMap() {
        Map<String, String> map = new LinkedHashMap<>();
        for (FbxModelCatalogReader.GoGoLocoPoseInfo info : BASE_GOGOLOCO_POSES.values()) {
            map.put(info.id(), info.category());
            map.put(info.id().toLowerCase(Locale.ROOT), info.category());
        }
        return Collections.unmodifiableMap(map);
    }

    private static JsonObject buildListGoGoLocoResult(OalgoCompanionEntity companion, String categoryFilter) {
        FbxModelCatalogReader.GoGoLocoState state = companion != null
                ? FbxModelCatalogReader.GoGoLocoState.parseJson(companion.getFbxGoGoLocoJson(), companion.getFbxPose())
                : FbxModelCatalogReader.GoGoLocoState.DEFAULT;
        JsonObject o = buildListGoGoLocoResult(state, categoryFilter);
        boolean available = isClientDist() && invokeClientFbxBoolean("isAvailable");
        o.addProperty("fbxAvailable", available);
        if (companion != null) {
            o.addProperty("name", companion.getCompanionName());
            o.addProperty("uuid", companion.getStringUUID());
            o.addProperty("fbxPose", companion.getFbxPose());
            o.addProperty("fbxGoGoLocoJson", companion.getFbxGoGoLocoJson());
        }
        return o;
    }

    /**
     * Pure static builder for {@code companion.list_gogoloco} (unit-testable without a running server).
     */
    public static JsonObject buildListGoGoLocoResult(
            FbxModelCatalogReader.GoGoLocoState currentState,
            String categoryFilter
    ) {
        FbxModelCatalogReader.GoGoLocoState safeState =
                currentState != null ? currentState : FbxModelCatalogReader.GoGoLocoState.DEFAULT;
        String catFilter = categoryFilter == null ? "" : categoryFilter.trim().toLowerCase(Locale.ROOT);

        // Merge server-safe catalog poses with full AFK variants + optional client options without duplicates.
        Map<String, FbxModelCatalogReader.GoGoLocoPoseInfo> poseMap;
        if (isClientDist()) {
            poseMap = new LinkedHashMap<>(BASE_GOGOLOCO_POSES);
            mergeClientGoGoLocoPoses(poseMap);
        } else {
            poseMap = BASE_GOGOLOCO_POSES;
        }

        JsonObject posesByCategory = new JsonObject();
        Map<String, JsonArray> catArrays = new LinkedHashMap<>();
        JsonArray flatPoses = new JsonArray();
        for (FbxModelCatalogReader.GoGoLocoPoseInfo p : poseMap.values()) {
            if (!catFilter.isEmpty() && !p.category().equalsIgnoreCase(catFilter)) {
                continue;
            }
            flatPoses.add(p.toJson());
            catArrays.computeIfAbsent(p.category(), k -> new JsonArray()).add(p.toJson());
        }
        JsonArray categoriesArr = new JsonArray();
        for (Map.Entry<String, JsonArray> e : catArrays.entrySet()) {
            categoriesArr.add(e.getKey());
            posesByCategory.add(e.getKey(), e.getValue());
        }

        JsonObject heightOpts = new JsonObject();
        heightOpts.addProperty("min", FbxModelCatalogReader.MIN_HEIGHT_OFFSET);
        heightOpts.addProperty("max", FbxModelCatalogReader.MAX_HEIGHT_OFFSET);
        heightOpts.addProperty("default", 0.0f);
        heightOpts.addProperty("step", FbxModelCatalogReader.HEIGHT_OFFSET_STEP);

        JsonObject lockOpts = new JsonObject();
        lockOpts.addProperty("default", false);

        JsonObject autoStandOpts = new JsonObject();
        autoStandOpts.addProperty("default", true);

        JsonObject options = new JsonObject();
        options.add("heightOffset", heightOpts);
        options.add("poseLock", lockOpts);
        options.add("autoStand", autoStandOpts);

        JsonObject out = JsonUtil.ok();
        out.add("current", safeState.toJson());
        out.add("categories", categoriesArr);
        out.add("posesByCategory", posesByCategory);
        out.add("poses", flatPoses);
        out.addProperty("poseCount", flatPoses.size());
        out.add("heightOffsetRange", heightOpts.deepCopy());
        out.add("options", options);
        if (!catFilter.isEmpty()) {
            out.addProperty("categoryFilter", catFilter);
        }
        return out;
    }

    private static JsonObject buildAvatarCatalogResult(
            String modelKey,
            OalgoCompanionEntity companion,
            boolean includeRaw
    ) {
        String normModel = CompanionProfile.normalizeFbxModel(modelKey);
        if (CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(normModel)) {
            normModel = "";
        }
        FbxModelCatalogReader.ModelCatalog catalog = normModel.isEmpty()
                ? FbxModelCatalogReader.ModelCatalog.empty("")
                : FbxModelCatalogReader.loadCatalog(normModel);
        if (catalog.isEmpty() && !normModel.isEmpty() && isClientDist()) {
            String clientJson = invokeClientFbxStringMethod("getMenuCatalogJson", normModel);
            if (clientJson != null && !clientJson.isBlank() && !"[]".equals(clientJson.trim())) {
                catalog = FbxModelCatalogReader.parseCatalog(normModel, "{\"menu\":" + clientJson + "}", null);
            }
        }
        Map<String, Float> overrides = companion != null ? companion.getFbxMenuOverrides() : Map.of();
        FbxModelCatalogReader.GoGoLocoState gogo = companion != null
                ? FbxModelCatalogReader.GoGoLocoState.parseJson(companion.getFbxGoGoLocoJson(), companion.getFbxPose())
                : FbxModelCatalogReader.GoGoLocoState.DEFAULT;
        JsonObject out = buildAvatarCatalogResult(catalog, overrides, gogo, includeRaw);
        boolean available = isClientDist() && invokeClientFbxBoolean("isAvailable");
        out.addProperty("fbxAvailable", available);
        if (companion != null) {
            out.addProperty("name", companion.getCompanionName());
            out.addProperty("uuid", companion.getStringUUID());
            out.addProperty("fbxMenuJson", companion.getFbxMenuJson());
            out.addProperty("fbxPose", companion.getFbxPose());
            out.addProperty("fbxGoGoLocoJson", companion.getFbxGoGoLocoJson());
        }
        return out;
    }

    /**
     * Pure static builder for {@code companion.get_avatar_catalog} (unit-testable without a server).
     */
    public static JsonObject buildAvatarCatalogResult(
            FbxModelCatalogReader.ModelCatalog catalog,
            Map<String, Float> overrides,
            FbxModelCatalogReader.GoGoLocoState gogoState,
            boolean includeRaw
    ) {
        FbxModelCatalogReader.ModelCatalog safeCat =
                catalog != null ? catalog : FbxModelCatalogReader.ModelCatalog.empty("");
        Map<String, Float> safeOverrides = overrides != null ? overrides : Map.of();
        FbxModelCatalogReader.GoGoLocoState safeGoGo =
                gogoState != null ? gogoState : FbxModelCatalogReader.GoGoLocoState.DEFAULT;

        JsonObject out = FbxModelCatalogReader.buildCatalogJson(safeCat, safeOverrides, safeGoGo);
        out.addProperty("includeRaw", includeRaw);
        if (includeRaw) {
            Map<String, Float> effective = safeCat.computeEffectiveValues(safeOverrides);
            JsonArray rawItems = new JsonArray();
            for (FbxModelCatalogReader.CatalogItem item : safeCat.items()) {
                if (item.isPreset()) {
                    rawItems.add(item.toJson(null, safeCat.isPresetActive(item, effective)));
                } else if (item.isSlider()) {
                    rawItems.add(item.toJson(effective.getOrDefault(item.path(), item.defaultEffectiveValue()), null));
                } else if (item.isPose()) {
                    rawItems.add(item.toJson(null, null));
                } else {
                    float val = effective.getOrDefault(item.path(), item.defaultEffectiveValue());
                    rawItems.add(item.toJson(val, val > 0.5f));
                }
            }
            out.add("items", rawItems);
        }
        return out;
    }

    /**
     * Pure static parser for {@code companion.set_outfit_batch} value maps (numbers, booleans,
     * and {@code "on"}/{@code "off"} strings).
     */
    public static Map<String, Float> extractOutfitBatchMap(JsonObject valuesObj, List<String> invalidKeysOut) {
        if (valuesObj == null || valuesObj.size() == 0) {
            return Map.of();
        }
        Map<String, Float> out = new LinkedHashMap<>();
        for (Map.Entry<String, JsonElement> entry : valuesObj.entrySet()) {
            String key = CompanionProfile.sanitizeMenuPath(entry.getKey());
            if (key.isEmpty()) {
                continue;
            }
            Float val = parseJsonOutfitFloat(entry.getValue());
            if (val != null) {
                out.put(key, val);
            } else if (invalidKeysOut != null) {
                invalidKeysOut.add(key);
            }
        }
        return out.isEmpty() ? Map.of() : Collections.unmodifiableMap(out);
    }

    private static JsonObject buildListAvatarsResult() {
        boolean available = isClientDist() && invokeClientFbxBoolean("isAvailable");
        Set<String> models = new LinkedHashSet<>();
        if (available) {
            models.addAll(invokeClientFbxStringList("listAvailableModels", null));
        }
        models.addAll(scanModelsOnDiskSafe());
        List<String> sortedModels = new ArrayList<>(models);
        sortedModels.sort(String.CASE_INSENSITIVE_ORDER);

        JsonArray modelsArr = new JsonArray();
        for (String m : sortedModels) {
            modelsArr.add(m);
        }
        Set<String> poseIds = new LinkedHashSet<>();
        if (available) {
            poseIds.addAll(invokeClientFbxStringList("listPoses", null));
        }
        for (FbxModelCatalogReader.GoGoLocoPoseInfo info : FbxModelCatalogReader.allGoGoLocoPoses()) {
            poseIds.add(info.id());
        }
        poseIds.add("afk_idle");
        poseIds.add("afk_lay");
        JsonArray posesArr = new JsonArray();
        for (String pose : poseIds) {
            posesArr.add(pose);
        }
        JsonObject o = JsonUtil.ok();
        o.addProperty("fbxAvailable", available);
        o.addProperty("defaultFbxModel", defaultFbxModelFromConfig());
        o.add("models", modelsArr);
        o.addProperty("count", modelsArr.size());
        o.add("poses", posesArr);
        return o;
    }

    private static JsonObject buildListOutfitsResult(String modelKey, OalgoCompanionEntity companion) {
        String normModel = CompanionProfile.normalizeFbxModel(modelKey);
        if (CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(normModel)) {
            normModel = "";
        }
        boolean available = isClientDist() && invokeClientFbxBoolean("isAvailable");
        FbxModelCatalogReader.ModelCatalog catalog = normModel.isEmpty()
                ? FbxModelCatalogReader.ModelCatalog.empty("")
                : FbxModelCatalogReader.loadCatalog(normModel);

        List<String> items = new ArrayList<>();
        if (!catalog.isEmpty()) {
            for (FbxModelCatalogReader.CatalogItem item : catalog.items()) {
                items.add(item.path());
            }
        } else if (available && !normModel.isEmpty()) {
            items.addAll(invokeClientFbxStringList("listMenuItems", normModel));
        }

        JsonArray itemsArr = new JsonArray();
        for (String item : items) {
            itemsArr.add(item);
        }
        Map<String, Float> overrides = companion != null ? companion.getFbxMenuOverrides() : Map.of();
        JsonObject active = mapToJsonObject(overrides);

        Map<String, Float> effective = catalog.computeEffectiveValues(overrides);
        JsonArray outfitSetsArr = new JsonArray();
        for (FbxModelCatalogReader.CatalogItem preset : catalog.outfitSets()) {
            JsonObject ps = new JsonObject();
            ps.addProperty("path", preset.path());
            ps.addProperty("label", preset.label());
            ps.addProperty("active", catalog.isPresetActive(preset, effective));
            ps.addProperty("targetCount", preset.setValues().size());
            outfitSetsArr.add(ps);
        }
        JsonObject summary = new JsonObject();
        summary.addProperty("outfitSets", catalog.outfitSets().size());
        summary.addProperty("toggles", catalog.toggles().size());
        summary.addProperty("sliders", catalog.sliders().size());
        summary.addProperty("expressions", catalog.expressions().size());
        summary.addProperty("materialSwaps", catalog.materialSwaps().size());
        summary.addProperty("poses", catalog.poseTriggers().size());

        JsonObject o = JsonUtil.ok();
        o.addProperty("fbxAvailable", available);
        o.addProperty("catalogFound", !catalog.isEmpty());
        o.addProperty("model", normModel);
        if (companion != null) {
            o.addProperty("name", companion.getCompanionName());
            o.addProperty("uuid", companion.getStringUUID());
            o.addProperty("fbxMenuJson", companion.getFbxMenuJson());
        }
        o.add("items", itemsArr);
        o.addProperty("count", itemsArr.size());
        o.add("outfitSets", outfitSetsArr);
        o.addProperty("activeOutfitSet", catalog.detectActiveOutfitSet(overrides).orElse(""));
        o.add("activeOverrides", active);
        o.add("summary", summary);
        return o;
    }

    private static JsonObject mapToJsonObject(Map<String, Float> map) {
        JsonObject obj = new JsonObject();
        if (map != null) {
            for (Map.Entry<String, Float> entry : map.entrySet()) {
                if (entry.getKey() != null && entry.getValue() != null && Float.isFinite(entry.getValue())) {
                    obj.addProperty(entry.getKey(), entry.getValue());
                }
            }
        }
        return obj;
    }

    private static JsonObject extractBatchJsonObject(JsonObject p) {
        if (p == null) {
            return null;
        }
        for (String key : BATCH_OBJECT_KEYS) {
            JsonElement el = p.get(key);
            if (el == null) {
                continue;
            }
            if (el.isJsonObject()) {
                return el.getAsJsonObject();
            }
            if (el.isJsonPrimitive() && el.getAsJsonPrimitive().isString()) {
                try {
                    JsonElement parsed = JsonParser.parseString(el.getAsString());
                    if (parsed.isJsonObject()) {
                        return parsed.getAsJsonObject();
                    }
                } catch (Throwable ignored) {
                }
            }
        }
        return null;
    }

    private static Float parseJsonOutfitFloat(JsonElement el) {
        if (el == null || !el.isJsonPrimitive()) {
            return null;
        }
        var prim = el.getAsJsonPrimitive();
        if (prim.isBoolean()) {
            return prim.getAsBoolean() ? 1.0f : 0.0f;
        }
        if (prim.isNumber()) {
            float v = prim.getAsFloat();
            return Float.isFinite(v) ? Math.max(0.0f, Math.min(10.0f, v)) : null;
        }
        if (prim.isString()) {
            return CompanionProfile.parseOutfitValue(prim.getAsString()).orElse(null);
        }
        return null;
    }

    private static Float extractOptionalFloat(JsonObject p, String... keys) {
        if (p == null || keys == null) {
            return null;
        }
        for (String k : keys) {
            JsonElement el = p.get(k);
            if (el != null && el.isJsonPrimitive()) {
                var prim = el.getAsJsonPrimitive();
                try {
                    float v = prim.isNumber() ? prim.getAsFloat() : Float.parseFloat(prim.getAsString().trim());
                    if (Float.isFinite(v)) {
                        return v;
                    }
                } catch (Throwable ignored) {
                }
            }
        }
        return null;
    }

    private static Boolean extractOptionalBool(JsonObject p, String... keys) {
        if (p == null || keys == null) {
            return null;
        }
        for (String k : keys) {
            JsonElement el = p.get(k);
            if (el != null && el.isJsonPrimitive()) {
                var prim = el.getAsJsonPrimitive();
                if (prim.isBoolean()) {
                    return prim.getAsBoolean();
                }
                if (prim.isNumber()) {
                    return prim.getAsDouble() != 0.0;
                }
                if (prim.isString()) {
                    String s = prim.getAsString().trim();
                    if (s.equalsIgnoreCase("true") || s.equalsIgnoreCase("on")
                            || s.equals("1") || s.equalsIgnoreCase("yes")) {
                        return Boolean.TRUE;
                    }
                    if (s.equalsIgnoreCase("false") || s.equalsIgnoreCase("off")
                            || s.equals("0") || s.equalsIgnoreCase("no")) {
                        return Boolean.FALSE;
                    }
                }
            }
        }
        return null;
    }

    private static JsonArray suggestCatalogPaths(FbxModelCatalogReader.ModelCatalog catalog, String query, int limit) {
        JsonArray arr = new JsonArray();
        if (catalog == null || catalog.isEmpty()) {
            return arr;
        }
        String low = query == null ? "" : query.trim().toLowerCase(Locale.ROOT);
        for (FbxModelCatalogReader.CatalogItem item : catalog.items()) {
            if (!low.isEmpty() && (item.path().toLowerCase(Locale.ROOT).contains(low)
                    || item.label().toLowerCase(Locale.ROOT).contains(low))) {
                arr.add(item.path());
                if (arr.size() >= limit) {
                    return arr;
                }
            }
        }
        for (FbxModelCatalogReader.CatalogItem item : catalog.items()) {
            if (arr.size() >= limit) {
                break;
            }
            arr.add(item.path());
        }
        return arr;
    }

    private static void mergeClientGoGoLocoPoses(Map<String, FbxModelCatalogReader.GoGoLocoPoseInfo> poseMap) {
        String raw = invokeClientFbxStringMethod("getGoGoLocoOptionsJson", null);
        if (raw == null || raw.isBlank()) {
            return;
        }
        try {
            JsonElement el = JsonParser.parseString(raw);
            if (!el.isJsonObject()) {
                return;
            }
            JsonObject obj = el.getAsJsonObject();
            if (!obj.has("poses") || !obj.get("poses").isJsonArray()) {
                return;
            }
            for (JsonElement pEl : obj.getAsJsonArray("poses")) {
                if (!pEl.isJsonObject()) {
                    continue;
                }
                JsonObject po = pEl.getAsJsonObject();
                String id = JsonUtil.getString(po, "id", "").trim().toLowerCase(Locale.ROOT);
                if (id.isEmpty() || poseMap.containsKey(id)) {
                    continue;
                }
                String cat = JsonUtil.getString(po, "category", categoryOfPose(id)).trim().toLowerCase(Locale.ROOT);
                String label = JsonUtil.getString(po, "label", id);
                float dropY = (float) JsonUtil.getDouble(po, "dropY", 0.0);
                poseMap.put(id, new FbxModelCatalogReader.GoGoLocoPoseInfo(id, cat, label, dropY));
            }
        } catch (Throwable ignored) {
        }
    }

    private static Float extractOutfitFloat(JsonObject p) {
        if (p == null) {
            return null;
        }
        JsonElement valEl = p.get("value");
        if (valEl != null && valEl.isJsonPrimitive()) {
            var prim = valEl.getAsJsonPrimitive();
            if (prim.isBoolean()) {
                return prim.getAsBoolean() ? 1.0f : 0.0f;
            }
            if (prim.isNumber()) {
                float v = prim.getAsFloat();
                return Float.isFinite(v) ? Math.max(0.0f, Math.min(10.0f, v)) : null;
            }
            if (prim.isString()) {
                return CompanionProfile.parseOutfitValue(prim.getAsString()).orElse(null);
            }
        }
        JsonElement enabledEl = p.get("enabled");
        if (enabledEl != null && enabledEl.isJsonPrimitive()) {
            return JsonUtil.getBool(p, "enabled", false) ? 1.0f : 0.0f;
        }
        JsonElement stateEl = p.get("state");
        if (stateEl != null && stateEl.isJsonPrimitive()) {
            return CompanionProfile.parseOutfitValue(stateEl.getAsString()).orElse(null);
        }
        return null;
    }

    private static String defaultFbxModelFromConfig() {
        return MindContext.get()
                .findService(OalgoMindConfig.class)
                .map(OalgoMindConfig::defaultFbxModel)
                .orElse("");
    }

    private static String effectiveModelFor(String entityFbxModel) {
        String normEntity = CompanionProfile.normalizeFbxModel(entityFbxModel);
        if (CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(normEntity)) {
            return "";
        }
        if (!normEntity.isEmpty()) {
            return normEntity;
        }
        String def = CompanionProfile.normalizeFbxModel(defaultFbxModelFromConfig());
        return CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(def) ? "" : def;
    }

    private static Path resolveGameDirCached() {
        Path cached = CACHED_GAME_DIR.get();
        if (cached != null) {
            return cached;
        }
        Path gameDir = Path.of(".").toAbsolutePath().normalize();
        try {
            Class<?> fmlPaths = Class.forName("net.neoforged.fml.loading.FMLPaths");
            Object gp = fmlPaths.getField("GAMEDIR").get(null);
            Method getM = gp.getClass().getMethod("get");
            Object res = getM.invoke(gp);
            if (res instanceof Path p) {
                gameDir = p;
            }
        } catch (Throwable ignored) {
        }
        CACHED_GAME_DIR.compareAndSet(null, gameDir);
        return gameDir;
    }

    private static List<String> scanModelsOnDiskSafe() {
        Path gameDir = resolveGameDirCached();
        Set<String> found = new LinkedHashSet<>();
        scanModelDir(gameDir.resolve("config").resolve("fbxskins"), found);
        scanModelDir(gameDir.resolve("fbxskins"), found);
        return new ArrayList<>(found);
    }

    private static void scanModelDir(Path dir, Set<String> out) {
        if (dir == null || !Files.isDirectory(dir)) {
            return;
        }
        try (Stream<Path> stream = Files.list(dir)) {
            stream.forEach(entry -> {
                String name = entry.getFileName().toString();
                if (Files.isDirectory(entry)) {
                    try (Stream<Path> inner = Files.list(entry)) {
                        boolean hasModel = inner.anyMatch(p -> Files.isRegularFile(p) && isFbxFile(p.getFileName().toString()));
                        if (hasModel) {
                            String clean = CompanionProfile.normalizeFbxModel(name);
                            if (!clean.isEmpty() && !CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(clean)) {
                                out.add(clean);
                            }
                        }
                    } catch (Throwable ignored) {
                    }
                } else if (Files.isRegularFile(entry) && isFbxFile(name)) {
                    int dot = name.lastIndexOf('.');
                    String stem = dot > 0 ? name.substring(0, dot) : name;
                    String clean = CompanionProfile.normalizeFbxModel(stem);
                    if (!clean.isEmpty() && !CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(clean)) {
                        out.add(clean);
                    }
                }
            });
        } catch (Throwable ignored) {
        }
    }

    private static boolean isFbxFile(String name) {
        if (name == null) {
            return false;
        }
        String lower = name.toLowerCase(Locale.ROOT);
        return lower.endsWith(".fbx") || lower.endsWith(".bfx");
    }

    private static Class<?> resolveFbxBridgeClass() {
        Object cached = FBX_BRIDGE_CLASS_CACHE.get();
        if (cached != null) {
            return cached == MISSING_REFLECT_SENTINEL ? null : (Class<?>) cached;
        }
        try {
            Class<?> cls = Class.forName(FBX_BRIDGE_CLASS);
            FBX_BRIDGE_CLASS_CACHE.compareAndSet(null, cls);
            return cls;
        } catch (Throwable ignored) {
            FBX_BRIDGE_CLASS_CACHE.compareAndSet(null, MISSING_REFLECT_SENTINEL);
            return null;
        }
    }

    private static Method resolveFbxBridgeMethod(String cacheKey, String methodName, Class<?>... paramTypes) {
        Object cached = FBX_BRIDGE_METHOD_CACHE.get(cacheKey);
        if (cached != null) {
            return cached == MISSING_REFLECT_SENTINEL ? null : (Method) cached;
        }
        Class<?> cls = resolveFbxBridgeClass();
        if (cls == null) {
            FBX_BRIDGE_METHOD_CACHE.putIfAbsent(cacheKey, MISSING_REFLECT_SENTINEL);
            return null;
        }
        try {
            Method m = cls.getMethod(methodName, paramTypes);
            FBX_BRIDGE_METHOD_CACHE.putIfAbsent(cacheKey, m);
            return m;
        } catch (Throwable ignored) {
            FBX_BRIDGE_METHOD_CACHE.putIfAbsent(cacheKey, MISSING_REFLECT_SENTINEL);
            return null;
        }
    }

    private static boolean invokeClientFbxBoolean(String methodName) {
        try {
            Method m = resolveFbxBridgeMethod(methodName + "#0", methodName);
            if (m == null) {
                return false;
            }
            Object res = m.invoke(null);
            return Boolean.TRUE.equals(res);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static List<String> invokeClientFbxStringList(String methodName, String singleArg) {
        try {
            Method m = singleArg == null
                    ? resolveFbxBridgeMethod(methodName + "#0", methodName)
                    : resolveFbxBridgeMethod(methodName + "#S", methodName, String.class);
            if (m == null) {
                return List.of();
            }
            Object res = singleArg == null ? m.invoke(null) : m.invoke(null, singleArg);
            if (res instanceof List<?> list) {
                List<String> out = new ArrayList<>(list.size());
                for (Object item : list) {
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

    private static void invokeClientFbxSetMenuValue(UUID entityId, String modelKey, String path, float value) {
        try {
            Method m = resolveFbxBridgeMethod(
                    "setEntityMenuValue#USSf",
                    "setEntityMenuValue",
                    UUID.class, String.class, String.class, float.class);
            if (m != null) {
                m.invoke(null, entityId, modelKey, path, value);
            }
        } catch (Throwable ignored) {
        }
    }

    private static String invokeClientFbxStringMethod(String methodName, String singleArg) {
        try {
            Method m = singleArg == null
                    ? resolveFbxBridgeMethod(methodName + "#0", methodName)
                    : resolveFbxBridgeMethod(methodName + "#S", methodName, String.class);
            if (m == null) {
                return null;
            }
            Object res = singleArg == null ? m.invoke(null) : m.invoke(null, singleArg);
            return res instanceof String s ? s : null;
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static boolean invokeClientFbxApplyPreset(UUID entityId, String modelKey, String presetPath) {
        try {
            Method m = resolveFbxBridgeMethod(
                    "applyEntityPreset#USS",
                    "applyEntityPreset",
                    UUID.class, String.class, String.class);
            return m != null && Boolean.TRUE.equals(m.invoke(null, entityId, modelKey, presetPath));
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean invokeClientFbxSetMenuBatch(UUID entityId, String modelKey, Map<String, Float> values) {
        try {
            Method m = resolveFbxBridgeMethod(
                    "setEntityMenuBatch#USM",
                    "setEntityMenuBatch",
                    UUID.class, String.class, Map.class);
            return m != null && Boolean.TRUE.equals(m.invoke(null, entityId, modelKey, values));
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean invokeClientFbxResetMenu(UUID entityId, String modelKey) {
        try {
            Method m = resolveFbxBridgeMethod(
                    "resetEntityMenu#US",
                    "resetEntityMenu",
                    UUID.class, String.class);
            return m != null && Boolean.TRUE.equals(m.invoke(null, entityId, modelKey));
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean invokeClientFbxSetGoGoLoco(UUID entityId, String pose, float heightOffset, boolean poseLock) {
        try {
            Method m = resolveFbxBridgeMethod(
                    "setEntityGoGoLoco#USfZ",
                    "setEntityGoGoLoco",
                    UUID.class, String.class, float.class, boolean.class);
            return m != null && Boolean.TRUE.equals(m.invoke(null, entityId, pose, heightOffset, poseLock));
        } catch (Throwable ignored) {
            return false;
        }
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Float> invokeClientFbxGetMenuState(UUID entityId) {
        try {
            Method m = resolveFbxBridgeMethod("getEntityMenuState#U", "getEntityMenuState", UUID.class);
            if (m == null) {
                return Map.of();
            }
            Object res = m.invoke(null, entityId);
            if (res instanceof Map<?, ?> raw && !raw.isEmpty()) {
                Map<String, Float> out = new LinkedHashMap<>(raw.size());
                for (Map.Entry<?, ?> e : raw.entrySet()) {
                    if (e.getKey() instanceof String k && e.getValue() instanceof Number n) {
                        float f = n.floatValue();
                        if (Float.isFinite(f)) {
                            out.put(k, f);
                        }
                    }
                }
                return Collections.unmodifiableMap(out);
            }
        } catch (Throwable ignored) {
        }
        return Map.of();
    }

    // -------------------------------------------------------------------------
    // True First-Person POV Vision ("Eyes of Azy") & POV Stream RPC Handlers
    // -------------------------------------------------------------------------

    private record PovPrepResult(
            JsonObject immediateResult,
            String requestId,
            CompletableFuture<CompanionPovFrameBus.PovFrame> pendingFuture,
            UUID companionUuid,
            String companionName,
            String dimension,
            String clientPlayerName,
            float effectiveYaw,
            float effectivePitch
    ) {
        static PovPrepResult done(JsonObject result) {
            return new PovPrepResult(result, "", null, null, "", "", "", 0.0f, 0.0f);
        }

        static PovPrepResult awaiting(
                String requestId,
                CompletableFuture<CompanionPovFrameBus.PovFrame> pendingFuture,
                UUID companionUuid,
                String companionName,
                String dimension,
                String clientPlayerName,
                float effectiveYaw,
                float effectivePitch
        ) {
            return new PovPrepResult(null, requestId, pendingFuture, companionUuid,
                    companionName, dimension, clientPlayerName, effectiveYaw, effectivePitch);
        }
    }

    /**
     * Server-side {@code companion.pov} pipeline:
     * <ol>
     *   <li>Returns a fresh cached frame from {@link CompanionPovFrameBus} when {@code allowCached}
     *       is true (default) and no explicit override angles are requested.</li>
     *   <li>When called off the server thread and an online OP/owner {@link ServerPlayer} is in
     *       the same dimension within 96 blocks, registers a pending future, sends
     *       {@link CompanionPovPayloads.PovCaptureRequestPayload} S2C, and awaits up to
     *       {@code timeoutMs} (default 1200ms) for the real Client Textured/GPU POV JPEG.</li>
     *   <li>Seamlessly falls back to Engine C {@link AzyServerPovSynthesizer#synthesizePov} when
     *       no client responds in time or no eligible player is nearby.</li>
     *   <li>Always enriches the result with {@link CompanionSceneAnalyzer#analyzePovScene} when
     *       {@code includeScene} is true (default).</li>
     * </ol>
     */
    private static JsonObject handlePovDirect(
            MinecraftServer server,
            ServerPlayer requester,
            boolean privilegedLoopback,
            JsonObject p
    ) {
        JsonObject opts = p != null ? p : new JsonObject();
        boolean hasExplicitWidth = opts.has("width") || opts.has("maxWidth") || opts.has("max_width");
        boolean hasExplicitHeight = opts.has("height") || opts.has("maxHeight") || opts.has("max_height");
        int rawWidth = JsonUtil.getInt(opts, "width",
                JsonUtil.getInt(opts, "maxWidth",
                        JsonUtil.getInt(opts, "max_width", CompanionPovPayloads.DEFAULT_WIDTH)));
        int reqWidth = CompanionPovPayloads.clampWidth(rawWidth);
        int rawHeight = hasExplicitHeight
                ? JsonUtil.getInt(opts, "height",
                        JsonUtil.getInt(opts, "maxHeight",
                                JsonUtil.getInt(opts, "max_height", CompanionPovPayloads.DEFAULT_HEIGHT)))
                : (hasExplicitWidth
                        ? (int) Math.round(reqWidth * 9.0 / 16.0)
                        : CompanionPovPayloads.DEFAULT_HEIGHT);
        int reqHeight = CompanionPovPayloads.clampHeight(rawHeight);
        int synthWidth = hasExplicitWidth ? reqWidth : AzyServerPovSynthesizer.DEFAULT_WIDTH;
        int synthHeight = hasExplicitHeight ? reqHeight : AzyServerPovSynthesizer.DEFAULT_HEIGHT;
        float quality = CompanionPovPayloads.normalizeQuality(
                (float) JsonUtil.getDouble(opts, "quality", CompanionPovPayloads.DEFAULT_QUALITY));
        boolean includeBase64 = JsonUtil.getBool(opts, "includeBase64",
                JsonUtil.getBool(opts, "include_base64", true));
        boolean includeScene = JsonUtil.getBool(opts, "includeScene",
                JsonUtil.getBool(opts, "include_scene", true));
        boolean force = JsonUtil.getBool(opts, "force", false);
        boolean allowCached = !force && JsonUtil.getBool(opts, "allowCached",
                JsonUtil.getBool(opts, "allow_cached", true));
        long maxAgeMs = Math.max(0L, Math.min(30_000L,
                JsonUtil.getLong(opts, "maxAgeMs",
                        JsonUtil.getLong(opts, "max_age_ms", POV_DEFAULT_CACHE_MAX_AGE_MS))));
        long timeoutMs = Math.max(POV_MIN_CLIENT_TIMEOUT_MS, Math.min(POV_MAX_CLIENT_TIMEOUT_MS,
                JsonUtil.getLong(opts, "timeoutMs",
                        JsonUtil.getLong(opts, "timeout_ms", POV_DEFAULT_CLIENT_TIMEOUT_MS))));
        int sceneRange = JsonUtil.getInt(opts, "range",
                JsonUtil.getInt(opts, "sceneRange",
                        JsonUtil.getInt(opts, "scene_range", CompanionSceneAnalyzer.DEFAULT_RANGE)));
        Float overrideYaw = extractOptionalFloat(opts, "yaw");
        Float overridePitch = extractOptionalFloat(opts, "pitch");
        boolean useOverrideAngles = overrideYaw != null || overridePitch != null;
        boolean canAwaitClient = !server.isSameThread();

        PovPrepResult prep = executeOnServerThreadGeneric(server, () -> {
            boolean isSingleplayer = server.isSingleplayer() || privilegedLoopback;
            boolean isOp = privilegedLoopback || (requester != null && CompanionManager.isOp(requester));
            boolean opOnlyMode = CompanionManager.isOpOnly();
            UUID reqUuid = requester != null ? requester.getUUID() : null;
            if (!isSingleplayer && opOnlyMode && !isOp) {
                PermissionDecision gate = checkPermission(
                        isSingleplayer, isOp, reqUuid, null, false, false, opOnlyMode);
                return PovPrepResult.done(JsonUtil.err(gate.code(), gate.reason()));
            }

            CompanionManager manager = CompanionManager.get(server);
            Optional<OalgoCompanionEntity> opt = resolveCompanion(manager, requester, isOp || isSingleplayer, opts);
            if (opt.isEmpty()) {
                return PovPrepResult.done(JsonUtil.err("NOT_FOUND", "Companion not found"));
            }
            OalgoCompanionEntity c = opt.get();
            PermissionDecision perm = checkPermission(
                    isSingleplayer, isOp, reqUuid, c.getOwnerUuid(), false, false, opOnlyMode);
            if (!perm.allowed()) {
                return PovPrepResult.done(JsonUtil.err(perm.code(), perm.reason()));
            }
            if (!(c.level() instanceof ServerLevel level)) {
                return PovPrepResult.done(JsonUtil.err("NO_LEVEL", "Missing server level"));
            }

            float effectiveYaw = overrideYaw != null ? overrideYaw : c.getYHeadRot();
            float effectivePitch = overridePitch != null ? overridePitch : c.getXRot();
            String compUuidStr = c.getStringUUID();
            String compName = c.getCompanionName();
            String dimId = level.dimension().identifier().toString();

            // Step 1: Fresh cached client POV frame from CompanionPovFrameBus (< 1500ms default).
            if (allowCached && !useOverrideAngles && maxAgeMs > 0L) {
                Optional<CompanionPovFrameBus.PovFrame> cachedOpt =
                        CompanionPovFrameBus.get().getLatestFrame(compUuidStr, maxAgeMs);
                if (cachedOpt.isPresent()) {
                    CompanionPovFrameBus.PovFrame cached = cachedOpt.get();
                    JsonObject out = CompanionPovFrameBus.get().frameToJson(cached, includeBase64);
                    out.addProperty("cached", true);
                    out.addProperty("name", compName);
                    out.addProperty("uuid", compUuidStr);
                    out.addProperty("dimension", dimId);
                    out.add("pose", buildCompanionPoseJson(c, level, cached.yaw(), cached.pitch()));
                    if (includeScene) {
                        out.add("scene", CompanionSceneAnalyzer.analyzePovScene(
                                level, c, sceneRange, cached.yaw(), cached.pitch()));
                    }
                    return PovPrepResult.done(out);
                }
            }

            // Step 2: Dispatch S2C PovCaptureRequestPayload to nearest eligible online OP/owner player within 96 blocks.
            String playerHint = extractExplicitPlayerName(opts, "targetPlayer", "target_player", "player");
            ServerPlayer preferred = playerHint != null
                    ? findOnlinePlayerCaseInsensitive(server, playerHint)
                    : requester;
            ServerPlayer clientPlayer = findEligiblePovClientPlayer(
                    server, level, c, preferred, POV_CLIENT_MAX_DISTANCE);
            if (clientPlayer != null && canAwaitClient) {
                String requestId = nextPovRequestId();
                CompletableFuture<CompanionPovFrameBus.PovFrame> pendingFuture =
                        CompanionPovFrameBus.get().registerPendingRequest(requestId, timeoutMs);
                CompanionPovPayloads.PovCaptureRequestPayload payload =
                        new CompanionPovPayloads.PovCaptureRequestPayload(
                                requestId,
                                compUuidStr,
                                compName,
                                reqWidth,
                                reqHeight,
                                quality,
                                effectiveYaw,
                                effectivePitch,
                                true
                        );
                CompanionNetworking.sendPovCaptureRequest(clientPlayer, payload);
                return PovPrepResult.awaiting(
                        requestId,
                        pendingFuture,
                        c.getUUID(),
                        compName,
                        dimId,
                        clientPlayer.getName().getString(),
                        effectiveYaw,
                        effectivePitch
                );
            }

            // Step 3 (immediate): Engine C server 3D perspective POV synthesizer fallback.
            String reason = clientPlayer == null ? "no_eligible_client" : "same_thread_no_wait";
            JsonObject synth = synthesizeServerPovWithScene(
                    level, c, synthWidth, synthHeight, quality,
                    effectiveYaw, effectivePitch, useOverrideAngles,
                    includeBase64, includeScene, sceneRange, reason);
            return PovPrepResult.done(synth);
        }, PovPrepResult.done(JsonUtil.err("SERVER_EXEC_FAILED", "Failed to prepare companion.pov")));

        if (prep.immediateResult() != null) {
            return prep.immediateResult();
        }

        // Phase 2 (off server thread): await real Client Textured/GPU POV JPEG up to timeoutMs.
        CompanionPovFrameBus.PovFrame received = null;
        try {
            received = prep.pendingFuture().get(timeoutMs + 100L, TimeUnit.MILLISECONDS);
        } catch (Throwable ignored) {
            received = null;
        } finally {
            CompanionPovFrameBus.get().cancelPending(prep.requestId());
        }

        if (received != null) {
            JsonObject out = CompanionPovFrameBus.get().frameToJson(received, includeBase64);
            out.addProperty("cached", false);
            out.addProperty("name", prep.companionName());
            out.addProperty("uuid", prep.companionUuid().toString());
            out.addProperty("dimension", prep.dimension());
            if (!prep.clientPlayerName().isEmpty()) {
                out.addProperty("clientPlayer", prep.clientPlayerName());
            }
            final float frameYaw = received.yaw();
            final float framePitch = received.pitch();
            if (includeScene) {
                executeOnServerThread(server, () -> {
                    attachSceneAndPoseOnServerThread(server, prep.companionUuid(), out, sceneRange, frameYaw, framePitch);
                    return out;
                });
            }
            return out;
        }

        // Step 3 (after client timeout): seamless fallback to Engine C server POV synthesizer.
        return executeOnServerThread(server, () -> {
            CompanionManager manager = CompanionManager.get(server);
            Optional<OalgoCompanionEntity> opt = manager.findByUuid(prep.companionUuid());
            if (opt.isEmpty()) {
                return JsonUtil.err("NOT_FOUND", "Companion no longer present after POV timeout");
            }
            OalgoCompanionEntity c = opt.get();
            if (!(c.level() instanceof ServerLevel level)) {
                return JsonUtil.err("NO_LEVEL", "Missing server level");
            }
            return synthesizeServerPovWithScene(
                    level, c, synthWidth, synthHeight, quality,
                    prep.effectiveYaw(), prep.effectivePitch(), useOverrideAngles,
                    includeBase64, includeScene, sceneRange, "client_timeout");
        });
    }

    private static JsonObject handlePovStream(
            MinecraftServer server,
            CompanionManager manager,
            ServerPlayer requester,
            boolean isSingleplayer,
            boolean isOp,
            JsonObject p
    ) {
        JsonObject opts = p != null ? p : new JsonObject();
        String rawAction = JsonUtil.getString(opts, "action", "").trim().toLowerCase(Locale.ROOT);
        String action;
        if (rawAction.isEmpty()) {
            if (opts.has("enabled")) {
                action = JsonUtil.getBool(opts, "enabled", false) ? "start" : "stop";
            } else {
                action = "status";
            }
        } else {
            action = switch (rawAction) {
                case "start", "on", "enable" -> "start";
                case "stop", "off", "disable" -> "stop";
                case "status", "info" -> "status";
                case "latest", "frame" -> "latest";
                default -> "";
            };
        }
        if (action.isEmpty()) {
            return JsonUtil.err("INVALID_ACTION",
                    "Unsupported pov_stream action '" + rawAction + "' (expected start|stop|status|latest)");
        }

        if ("status".equals(action)) {
            JsonObject out = JsonUtil.ok();
            out.addProperty("action", "status");
            out.add("bus", CompanionPovFrameBus.get().statusJson());
            Optional<OalgoCompanionEntity> optComp = resolveCompanion(manager, requester, isOp || isSingleplayer, opts);
            out.addProperty("companionFound", optComp.isPresent());
            if (optComp.isPresent()) {
                OalgoCompanionEntity c = optComp.get();
                String compUuid = c.getStringUUID();
                out.addProperty("name", c.getCompanionName());
                out.addProperty("uuid", compUuid);
                Optional<CompanionPovFrameBus.PovFrame> latest = CompanionPovFrameBus.get().getLatestFrame(compUuid);
                out.addProperty("hasLatestFrame", latest.isPresent());
                if (latest.isPresent()) {
                    CompanionPovFrameBus.PovFrame f = latest.get();
                    out.addProperty("latestFrameAgeMs", Math.max(0L, System.currentTimeMillis() - f.receivedAtMs()));
                    out.addProperty("latestEngine", f.engine());
                    out.addProperty("latestWidth", f.width());
                    out.addProperty("latestHeight", f.height());
                }
                if (c.level() instanceof ServerLevel level) {
                    String playerHint = extractExplicitPlayerName(opts, "targetPlayer", "target_player", "player");
                    ServerPlayer preferred = playerHint != null
                            ? findOnlinePlayerCaseInsensitive(server, playerHint)
                            : requester;
                    ServerPlayer client = findEligiblePovClientPlayer(
                            server, level, c, preferred, POV_CLIENT_MAX_DISTANCE);
                    out.addProperty("eligibleClientOnline", client != null);
                    if (client != null) {
                        out.addProperty("clientPlayer", client.getName().getString());
                        out.addProperty("clientDistance", Math.round(c.distanceTo(client) * 10.0) / 10.0);
                    }
                }
            }
            return out;
        }

        if ("latest".equals(action)) {
            return withCompanion(manager, requester, isSingleplayer, isOp, false, opts, c -> {
                long maxAgeMs = JsonUtil.getLong(opts, "maxAgeMs",
                        JsonUtil.getLong(opts, "max_age_ms", 10_000L));
                boolean includeBase64 = JsonUtil.getBool(opts, "includeBase64",
                        JsonUtil.getBool(opts, "include_base64", true));
                boolean includeScene = JsonUtil.getBool(opts, "includeScene",
                        JsonUtil.getBool(opts, "include_scene", false));
                Optional<CompanionPovFrameBus.PovFrame> frameOpt = maxAgeMs <= 0L
                        ? CompanionPovFrameBus.get().getLatestFrame(c.getStringUUID())
                        : CompanionPovFrameBus.get().getLatestFrame(c.getStringUUID(), maxAgeMs);
                if (frameOpt.isEmpty()) {
                    JsonObject err = JsonUtil.err("NO_FRAME",
                            "No recent POV frame cached for " + c.getCompanionName());
                    err.addProperty("action", "latest");
                    err.addProperty("name", c.getCompanionName());
                    err.addProperty("uuid", c.getStringUUID());
                    err.addProperty("hasFrame", false);
                    err.add("bus", CompanionPovFrameBus.get().statusJson());
                    return err;
                }
                CompanionPovFrameBus.PovFrame frame = frameOpt.get();
                JsonObject out = CompanionPovFrameBus.get().frameToJson(frame, includeBase64);
                out.addProperty("action", "latest");
                out.addProperty("cached", true);
                out.addProperty("name", c.getCompanionName());
                out.addProperty("uuid", c.getStringUUID());
                if (c.level() instanceof ServerLevel level) {
                    out.addProperty("dimension", level.dimension().identifier().toString());
                    out.add("pose", buildCompanionPoseJson(c, level, frame.yaw(), frame.pitch()));
                    if (includeScene) {
                        int range = JsonUtil.getInt(opts, "range",
                                JsonUtil.getInt(opts, "sceneRange",
                                        JsonUtil.getInt(opts, "scene_range", CompanionSceneAnalyzer.DEFAULT_RANGE)));
                        out.add("scene", CompanionSceneAnalyzer.analyzePovScene(
                                level, c, range, frame.yaw(), frame.pitch()));
                    }
                }
                return out;
            });
        }

        // action == "start" | "stop"
        return withCompanion(manager, requester, isSingleplayer, isOp, true, opts, c -> {
            boolean enabled = "start".equals(action);
            if (opts.has("enabled")) {
                enabled = JsonUtil.getBool(opts, "enabled", enabled);
            }
            float defaultFps = enabled ? 0.8f : 0.0f;
            float rawFps = (float) JsonUtil.getDouble(opts, "fps",
                    JsonUtil.getDouble(opts, "targetFps",
                            JsonUtil.getDouble(opts, "target_fps", defaultFps)));
            float fps = enabled
                    ? CompanionPovPayloads.normalizeTargetFps(rawFps <= 0.0f ? 0.8f : rawFps)
                    : 0.0f;
            int width = CompanionPovPayloads.clampWidth(
                    JsonUtil.getInt(opts, "width", CompanionPovPayloads.DEFAULT_WIDTH));
            int height = CompanionPovPayloads.clampHeight(
                    JsonUtil.getInt(opts, "height", CompanionPovPayloads.DEFAULT_HEIGHT));
            float quality = CompanionPovPayloads.normalizeQuality(
                    (float) JsonUtil.getDouble(opts, "quality", CompanionPovPayloads.DEFAULT_QUALITY));

            CompanionPovPayloads.PovStreamConfigPayload cfg = new CompanionPovPayloads.PovStreamConfigPayload(
                    c.getStringUUID(),
                    enabled,
                    fps,
                    width,
                    height,
                    quality
            );

            String playerHint = extractExplicitPlayerName(opts, "targetPlayer", "target_player", "player");
            ServerPlayer preferred = playerHint != null
                    ? findOnlinePlayerCaseInsensitive(server, playerHint)
                    : requester;
            ServerLevel level = (c.level() instanceof ServerLevel sl) ? sl : null;
            ServerPlayer target = level != null
                    ? findEligiblePovClientPlayer(server, level, c, preferred, POV_CLIENT_MAX_DISTANCE)
                    : null;

            if (enabled) {
                if (target == null) {
                    JsonObject err = JsonUtil.err("NO_CLIENT_PLAYER",
                            "No online OP/owner player within 96 blocks in same dimension to stream POV");
                    err.addProperty("action", "start");
                    err.addProperty("enabled", false);
                    err.addProperty("name", c.getCompanionName());
                    err.addProperty("uuid", c.getStringUUID());
                    err.addProperty("fallbackAvailable", true);
                    err.add("bus", CompanionPovFrameBus.get().statusJson());
                    return err;
                }
                CompanionNetworking.sendToPlayer(target, cfg);
                JsonObject out = JsonUtil.ok();
                out.addProperty("action", "start");
                out.addProperty("enabled", true);
                out.addProperty("name", c.getCompanionName());
                out.addProperty("uuid", c.getStringUUID());
                out.addProperty("companionUuid", c.getStringUUID());
                out.addProperty("targetPlayer", target.getName().getString());
                out.addProperty("distance", Math.round(c.distanceTo(target) * 10.0) / 10.0);
                out.addProperty("fps", fps);
                out.addProperty("width", width);
                out.addProperty("height", height);
                out.addProperty("quality", quality);
                out.add("bus", CompanionPovFrameBus.get().statusJson());
                return out;
            }

            // Stopping stream: notify nearest target if in range, else broadcast stop to all authorized online players.
            int sentCount = 0;
            if (target != null) {
                CompanionNetworking.sendToPlayer(target, cfg);
                sentCount = 1;
            } else {
                boolean sp = server.isSingleplayer();
                for (ServerPlayer player : server.getPlayerList().getPlayers()) {
                    if (player != null && !player.isRemoved() && player.connection != null
                            && CompanionNetworking.isAuthorizedForPovUpload(sp, CompanionManager.isOp(player))) {
                        CompanionNetworking.sendToPlayer(player, cfg);
                        sentCount++;
                    }
                }
            }
            JsonObject out = JsonUtil.ok();
            out.addProperty("action", "stop");
            out.addProperty("enabled", false);
            out.addProperty("name", c.getCompanionName());
            out.addProperty("uuid", c.getStringUUID());
            out.addProperty("companionUuid", c.getStringUUID());
            out.addProperty("sentToPlayers", sentCount);
            if (target != null) {
                out.addProperty("targetPlayer", target.getName().getString());
            }
            out.addProperty("fps", 0.0f);
            out.addProperty("width", width);
            out.addProperty("height", height);
            out.addProperty("quality", quality);
            out.add("bus", CompanionPovFrameBus.get().statusJson());
            return out;
        });
    }

    private static ServerPlayer findEligiblePovClientPlayer(
            MinecraftServer server,
            ServerLevel level,
            OalgoCompanionEntity companion,
            ServerPlayer preferredPlayer,
            double maxDistance
    ) {
        if (server == null || level == null || companion == null) {
            return null;
        }
        boolean singleplayer = server.isSingleplayer();
        double maxDistSq = maxDistance * maxDistance;
        UUID ownerUuid = companion.getOwnerUuid();

        if (ownerUuid != null) {
            ServerPlayer owner = server.getPlayerList().getPlayer(ownerUuid);
            if (isEligiblePovPlayer(owner, level, companion, singleplayer, maxDistSq)) {
                return owner;
            }
        }
        if (isEligiblePovPlayer(preferredPlayer, level, companion, singleplayer, maxDistSq)) {
            return preferredPlayer;
        }
        ServerPlayer nearest = null;
        double bestDistSq = Double.POSITIVE_INFINITY;
        for (ServerPlayer sp : level.players()) {
            if (!isEligiblePovPlayer(sp, level, companion, singleplayer, maxDistSq)) {
                continue;
            }
            double dSq = companion.distanceToSqr(sp);
            if (dSq < bestDistSq) {
                bestDistSq = dSq;
                nearest = sp;
            }
        }
        return nearest;
    }

    private static boolean isEligiblePovPlayer(
            ServerPlayer player,
            ServerLevel companionLevel,
            OalgoCompanionEntity companion,
            boolean isSingleplayer,
            double maxDistSq
    ) {
        if (player == null || player.isRemoved() || player.connection == null) {
            return false;
        }
        if (player.level() != companionLevel) {
            return false;
        }
        if (companion.distanceToSqr(player) > maxDistSq) {
            return false;
        }
        return CompanionNetworking.isAuthorizedForPovUpload(isSingleplayer, CompanionManager.isOp(player));
    }

    private static JsonObject synthesizeServerPovWithScene(
            ServerLevel level,
            OalgoCompanionEntity c,
            int width,
            int height,
            float quality,
            float effectiveYaw,
            float effectivePitch,
            boolean useOverrideAngles,
            boolean includeBase64,
            boolean includeScene,
            int sceneRange,
            String fallbackReason
    ) {
        JsonObject out = AzyServerPovSynthesizer.synthesizePov(
                level, c, width, height, quality,
                effectiveYaw, effectivePitch, useOverrideAngles, includeBase64
        );
        if (out == null) {
            out = JsonUtil.err("POV_SYNTHESIS_FAILED", "Server POV synthesizer returned null");
        }
        out.addProperty("name", c.getCompanionName());
        out.addProperty("uuid", c.getStringUUID());
        out.addProperty("companionUuid", c.getStringUUID());
        out.addProperty("dimension", level.dimension().identifier().toString());
        out.addProperty("cached", false);
        if (fallbackReason != null && !fallbackReason.isBlank()) {
            out.addProperty("fallbackReason", fallbackReason);
        }
        out.add("pose", buildCompanionPoseJson(c, level, effectiveYaw, effectivePitch));
        if (includeScene && JsonUtil.getBool(out, "ok", false)) {
            float sceneYaw = (float) JsonUtil.getDouble(out, "yaw", effectiveYaw);
            float scenePitch = (float) JsonUtil.getDouble(out, "pitch", effectivePitch);
            out.add("scene", CompanionSceneAnalyzer.analyzePovScene(level, c, sceneRange, sceneYaw, scenePitch));
        }
        return out;
    }

    private static void attachSceneAndPoseOnServerThread(
            MinecraftServer server,
            UUID companionUuid,
            JsonObject out,
            int sceneRange,
            float yaw,
            float pitch
    ) {
        if (server == null || companionUuid == null || out == null) {
            return;
        }
        CompanionManager manager = CompanionManager.get(server);
        if (manager == null) {
            return;
        }
        manager.findByUuid(companionUuid).ifPresent(c -> {
            if (c.level() instanceof ServerLevel level) {
                out.add("pose", buildCompanionPoseJson(c, level, yaw, pitch));
                out.add("scene", CompanionSceneAnalyzer.analyzePovScene(level, c, sceneRange, yaw, pitch));
            }
        });
    }

    private static void enrichClientPovWithScene(
            MinecraftServer server,
            ServerPlayer requester,
            boolean privilegedLoopback,
            JsonObject params,
            JsonObject pov
    ) {
        executeOnServerThread(server, () -> {
            CompanionManager manager = CompanionManager.get(server);
            boolean allowAll = privilegedLoopback || server.isSingleplayer()
                    || (requester != null && CompanionManager.isOp(requester));
            resolveCompanion(manager, requester, allowAll, params).ifPresent(c -> {
                if (c.level() instanceof ServerLevel level) {
                    int range = JsonUtil.getInt(params, "range",
                            JsonUtil.getInt(params, "sceneRange",
                                    JsonUtil.getInt(params, "scene_range", CompanionSceneAnalyzer.DEFAULT_RANGE)));
                    float yaw = (float) JsonUtil.getDouble(pov, "yaw", c.getYHeadRot());
                    float pitch = (float) JsonUtil.getDouble(pov, "pitch", c.getXRot());
                    pov.add("scene", CompanionSceneAnalyzer.analyzePovScene(level, c, range, yaw, pitch));
                }
            });
            return pov;
        });
    }

    private static JsonObject buildCompanionPoseJson(
            OalgoCompanionEntity c,
            ServerLevel level,
            float yaw,
            float pitch
    ) {
        JsonObject pose = new JsonObject();
        pose.addProperty("uuid", c.getStringUUID());
        pose.addProperty("name", c.getCompanionName());
        pose.addProperty("x", Math.round(c.getX() * 100.0) / 100.0);
        pose.addProperty("y", Math.round(c.getY() * 100.0) / 100.0);
        pose.addProperty("z", Math.round(c.getZ() * 100.0) / 100.0);
        pose.addProperty("yaw", Math.round(yaw * 100.0) / 100.0);
        pose.addProperty("pitch", Math.round(pitch * 100.0) / 100.0);
        pose.addProperty("dimension", level.dimension().identifier().toString());
        return pose;
    }

    private static <T> T executeOnServerThreadGeneric(
            MinecraftServer server,
            java.util.function.Supplier<T> task,
            T fallback
    ) {
        if (server.isSameThread()) {
            return task.get();
        }
        try {
            return CompletableFuture.supplyAsync(task, server).get(DEFAULT_TIMEOUT_MS, TimeUnit.MILLISECONDS);
        } catch (Throwable t) {
            return fallback;
        }
    }

    private static JsonObject invokeClientPovCapture(JsonObject params) {
        try {
            Method m = CLIENT_POV_METHOD.get();
            if (m == null) {
                Class<?> cls = Class.forName("com.oalgocraft.mind.companion.client.CompanionPovCapture");
                m = cls.getMethod("capturePov", String.class, JsonObject.class);
                CLIENT_POV_METHOD.set(m);
            }
            String nameOrUuid = JsonUtil.getString(params, "uuid", JsonUtil.getString(params, "name", ""));
            Object res = m.invoke(null, nameOrUuid, params);
            return res instanceof JsonObject jo ? jo : null;
        } catch (Throwable t) {
            LOG.debug("[oalgomind] Client POV capture fallback: {}", t.getMessage());
            return null;
        }
    }

    private static String nextPovRequestId() {
        long seq = POV_REQUEST_SEQ.incrementAndGet();
        StringBuilder sb = new StringBuilder(16);
        sb.append("pov-");
        for (int shift = 44; shift >= 0; shift -= 4) {
            int nib = (int) ((seq >>> shift) & 0xFL);
            sb.append((char) (nib < 10 ? ('0' + nib) : ('a' + (nib - 10))));
        }
        return sb.toString();
    }

    private static boolean isClientDist() {
        return IS_CLIENT_DIST;
    }

    private static boolean resolveClientDist() {
        try {
            return FMLEnvironment.getDist().isClient();
        } catch (Throwable ignored) {
            return false;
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
}
