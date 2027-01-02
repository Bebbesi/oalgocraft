package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.companion.ai.CompanionActionExecutor;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter;
import com.oalgocraft.mind.companion.ai.CompanionCraftingHelper;
import com.oalgocraft.mind.companion.ai.CompanionGoals;
import com.oalgocraft.mind.companion.ai.CompanionMeleeCombat;
import com.oalgocraft.mind.companion.ai.CompanionPathNavigator;
import com.oalgocraft.mind.companion.ai.CompanionPovFrameBus;
import com.oalgocraft.mind.companion.ai.CompanionRangedCombat;
import com.oalgocraft.mind.companion.ai.CompanionTaskQueue;
import com.oalgocraft.mind.companion.ai.TaczCompanionBridge;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler;
import com.oalgocraft.mind.companion.bridge.ServerBridgeBootstrap;
import com.oalgocraft.mind.companion.command.CompanionCommands;
import com.oalgocraft.mind.companion.debug.CompanionDebugEngine;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.CompanionRegistry;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.companion.net.CompanionNetworking;
import com.oalgocraft.mind.companion.voice.CompanionVoiceManager;
import com.oalgocraft.mind.core.MindMainThreadExecutor;
import com.oalgocraft.mind.core.OalgoMindConfig;
import com.oalgocraft.mind.core.SessionDiscovery;
import java.io.IOException;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Constructor;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Consumer;
import java.util.function.Supplier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.common.Mod;
import net.neoforged.fml.loading.FMLEnvironment;
import net.neoforged.fml.loading.FMLPaths;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.entity.EntityJoinLevelEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.server.ServerStartedEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.server.ServerStoppingEvent;
import net.neoforged.neoforge.event.tick.ServerTickEvent;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Entry point for OalgoMind AI Control &amp; Autonomous QA mod (MC 26.4 / NeoForge 26.4.0.32-beta).
 * <p>
 * Safe on both physical client and dedicated server: all client-only classes are isolated inside
 * {@link ClientLifecycleHook} and only loaded when {@code FMLEnvironment.getDist().isClient()}.
 */
@Mod(OalgoMindMod.MOD_ID)
public final class OalgoMindMod {
    public static final String MOD_ID = OalgoMindConfig.MOD_ID;
    public static final String MC_VERSION = OalgoMindConfig.MC_VERSION;
    public static final String MOD_VERSION = OalgoMindConfig.MOD_VERSION;
    public static final Logger LOG = LoggerFactory.getLogger(MOD_ID);

    private static final String CLS_EVENT_BUS = "com.oalgocraft.mind.bridge.EventBusStream";
    private static final String CLS_JSON_RPC = "com.oalgocraft.mind.bridge.JsonRpcDispatcher";
    private static final String CLS_COMMAND_REGISTRY = "com.oalgocraft.mind.bridge.CommandRegistry";
    private static final String CLS_SSE_HANDLER = "com.oalgocraft.mind.bridge.SseStreamHandler";
    private static final String CLS_TCP_SERVER = "com.oalgocraft.mind.bridge.TcpNdjsonServer";
    private static final String CLS_HTTP_SERVER = "com.oalgocraft.mind.bridge.HttpApiServer";
    private static final String CLS_TASK_MANAGER = "com.oalgocraft.mind.core.TaskManager";
    private static final String CLS_MACRO_RUNNER = "com.oalgocraft.mind.core.MacroScriptRunner";
    private static final String CLS_LOG_APPENDER = "com.oalgocraft.mind.perception.OalgoMindLogAppender";
    private static final String CLS_CRASH_SHIELD = "com.oalgocraft.mind.guard.CrashShieldState";
    private static final String CLS_VIRTUAL_INPUT = "com.oalgocraft.mind.motor.VirtualInputController";
    private static final String CLS_AIM_CONTROLLER = "com.oalgocraft.mind.motor.AimController";
    private static final String CLS_REGISTRY_KNOWLEDGE = "com.oalgocraft.mind.knowledge.RegistryKnowledgeIndex";

    private static final List<String> OPTIONAL_SUBSYSTEMS = List.of(
            "com.oalgocraft.mind.core.WorldSessionController",
            "com.oalgocraft.mind.perception.ChatToastListener",
            "com.oalgocraft.mind.perception.VisionCaptureService",
            "com.oalgocraft.mind.perception.SpatialGridScanner",
            "com.oalgocraft.mind.perception.HazardAnalyzer",
            "com.oalgocraft.mind.perception.EntityRadar",
            "com.oalgocraft.mind.perception.PlayerTelemetryCollector",
            "com.oalgocraft.mind.perception.AudioSenseEngine",
            "com.oalgocraft.mind.perception.ModUiAdapters",
            "com.oalgocraft.mind.perception.UiIntrospector",
            "com.oalgocraft.mind.perception.RaycastInspector",
            "com.oalgocraft.mind.motor.UiController",
            "com.oalgocraft.mind.motor.BlockInteractionEngine",
            "com.oalgocraft.mind.autonomy.Pathfinder3D",
            "com.oalgocraft.mind.autonomy.NavigationTask",
            "com.oalgocraft.mind.autonomy.SafeMinerTask",
            "com.oalgocraft.mind.autonomy.SurvivalReflexEngine",
            "com.oalgocraft.mind.autonomy.CombatWeaponController",
            "com.oalgocraft.mind.autonomy.CraftingEngine",
            "com.oalgocraft.mind.schematic.SchematicData",
            "com.oalgocraft.mind.schematic.SchematicBuilderTask",
            "com.oalgocraft.mind.schematic.FactoryVerifier",
            "com.oalgocraft.mind.knowledge.RecipeKnowledgeIndex",
            "com.oalgocraft.mind.knowledge.PackKnowledgeReader",
            "com.oalgocraft.mind.knowledge.MinecraftPlaybook"
    );

    private static final List<String> INSTANCE_REGISTER_SUBSYSTEMS = List.of(
            CLS_VIRTUAL_INPUT,
            CLS_AIM_CONTROLLER,
            CLS_REGISTRY_KNOWLEDGE
    );

    private static final List<String> STATIC_INIT_METHODS = List.of(
            "install", "init", "register", "registerAll", "registerAllSafe", "registerRpc", "registerRpcs", "getInstance"
    );

    private static final List<String> SHUTDOWN_TARGET_CLASSES = List.of(
            "com.oalgocraft.mind.core.WorldSessionController",
            "com.oalgocraft.mind.autonomy.SurvivalReflexEngine",
            "com.oalgocraft.mind.perception.AudioSenseEngine",
            "com.oalgocraft.mind.perception.VisionCaptureService",
            "com.oalgocraft.mind.perception.PanoramaScanner",
            "com.oalgocraft.mind.motor.UiController",
            "com.oalgocraft.mind.motor.BlockInteractionEngine",
            CLS_VIRTUAL_INPUT,
            CLS_AIM_CONTROLLER,
            CLS_REGISTRY_KNOWLEDGE,
            "com.oalgocraft.mind.perception.ChatToastListener",
            "com.oalgocraft.mind.knowledge.RecipeKnowledgeIndex"
    );

    private static final long PARALLEL_SERVER_STOP_TIMEOUT_MS = 2_500L;

    private volatile OalgoMindConfig config;
    private final MindMainThreadExecutor mainThreadExecutor;
    private final SessionDiscovery sessionDiscovery;
    private final MindContext context;
    private final long startedAtMs = System.currentTimeMillis();
    private final Consumer<OalgoMindConfig> configReloadListener = this::applyLiveConfig;
    private final Map<String, Class<?>> loadedSubsystemClasses = new ConcurrentHashMap<>();

    private final AtomicBoolean clientInitialized = new AtomicBoolean(false);
    private final AtomicBoolean subsystemsStarted = new AtomicBoolean(false);
    private final AtomicBoolean stopped = new AtomicBoolean(false);
    private final AtomicInteger serverTickCounter = new AtomicInteger(0);

    private volatile ClientLifecycleHook clientLifecycleHook;
    private volatile ServerBridgeBootstrap serverBridge;
    private volatile Object eventBusInstance;
    private volatile Object sseHandlerInstance;
    private volatile Object tcpServerInstance;
    private volatile Object httpServerInstance;
    private volatile Object logAppenderInstance;
    private volatile Object taskManagerInstance;
    private volatile Class<?> cachedTaskManagerClass;
    private volatile boolean taskManagerClassLookupDone;
    private volatile MethodHandle taskManagerTickHandle;
    private volatile boolean taskManagerTickLookupDone;

    public OalgoMindMod(IEventBus modEventBus) {
        this.config = OalgoMindConfig.reload();
        if (!config.enabled()) {
            this.mainThreadExecutor = null;
            this.sessionDiscovery = null;
            this.context = MindContext.get();
            LOG.info("[oalgomind] Disabled via -D{}=false", OalgoMindConfig.PROP_ENABLED);
            return;
        }

        this.context = MindContext.get();
        context.registerService(OalgoMindMod.class, this);
        context.registerService(OalgoMindConfig.class, config);
        OalgoMindConfig.addReloadListener(configReloadListener);

        registerCommonCompanionSystems(modEventBus);

        if (!FMLEnvironment.getDist().isClient()) {
            this.mainThreadExecutor = null;
            this.sessionDiscovery = null;
            LOG.info("[oalgomind] Dedicated server initialized (companions+voice+debug ready, serverBridge={}:{})",
                    config.serverBridge(), config.serverHttpPort());
            return;
        }

        initClientCompanionSetup(modEventBus);
        CompanionNetworking.installClientBridgeHooks();

        if (!config.autoStart()) {
            this.mainThreadExecutor = null;
            this.sessionDiscovery = null;
            LOG.info("[oalgomind] Loaded v{} for MC {} (companion-only client mode; QA automation bridge disabled, opt-in via -D{}=true)",
                    MOD_VERSION, MC_VERSION, OalgoMindConfig.PROP_AUTO_START);
            return;
        }

        this.mainThreadExecutor = new MindMainThreadExecutor(config.mainThreadTimeoutMs());
        this.sessionDiscovery = new SessionDiscovery(resolveGameDir(), config);

        context.registerService(MindMainThreadExecutor.class, mainThreadExecutor);
        context.registerService(SessionDiscovery.class, sessionDiscovery);
        registerCoreRpcs();
        CompanionRpcHandler.registerAll(context);

        this.clientLifecycleHook = ClientLifecycleHook.register(this);
        LOG.info("[oalgomind] Loaded v{} for MC {} (QA automation bridge enabled: http={}:{}, tcp={}:{}, crashShield={})",
                MOD_VERSION, MC_VERSION, config.bindHost(), config.httpPort(),
                config.bindHost(), config.tcpPort(), config.crashShield());
    }

    private void registerCommonCompanionSystems(IEventBus modEventBus) {
        CompanionRegistry.register(modEventBus);
        modEventBus.addListener(CompanionNetworking::registerPayloads);

        applyCompanionConfig(config);
        CompanionGoals.installHooks();
        CompanionCommands.register();

        CompanionChatRouter.setDebugCommandHandler(CompanionDebugEngine.getInstance()::handleChatDebugCommand);
        CompanionChatRouter.register();

        CompanionVoiceManager vm = CompanionVoiceManager.getInstance();

        java.util.function.BiConsumer<String, JsonObject> publisher = (topic, payload) -> {
            JsonObject safePayload = payload != null ? payload : new JsonObject();
            context.publish(topic, "INFO", safePayload);
            MinecraftServer srv = CompanionRpcHandler.getServer();
            if (srv != null && topic != null && topic.startsWith("companion.")) {
                UUID ownerUuid = tryParseUuid(JsonUtil.getString(safePayload, "ownerUuid", ""));
                CompanionNetworking.pushEventToOwners(srv, ownerUuid, topic, safePayload);
            }
        };
        CompanionManager.setEventPublisher(publisher);
        CompanionChatRouter.setEventSink(publisher);

        vm.setUtteranceListener(utterance -> {
            if (utterance == null) {
                return;
            }
            JsonObject meta = CompanionVoiceManager.utteranceToMetaJson(utterance);
            context.publish("companion.voice_heard", "INFO", meta);
            MinecraftServer srv = CompanionRpcHandler.getServer();
            if (srv != null) {
                CompanionNetworking.pushUtteranceToOwners(srv, utterance);
                CompanionNetworking.pushVoiceHeardMetaToOwners(srv, utterance, meta);
            }
        });

        NeoForge.EVENT_BUS.addListener(ServerStartedEvent.class, this::onServerStarted);
        NeoForge.EVENT_BUS.addListener(ServerTickEvent.Post.class, this::onServerTickPost);
        NeoForge.EVENT_BUS.addListener(ServerStoppingEvent.class, this::onServerStopping);
        NeoForge.EVENT_BUS.addListener(ServerStoppedEvent.class, this::onServerStopped);
        NeoForge.EVENT_BUS.addListener(PlayerEvent.PlayerLoggedInEvent.class, this::onPlayerLoggedIn);
        NeoForge.EVENT_BUS.addListener(PlayerEvent.PlayerLoggedOutEvent.class, this::onPlayerLoggedOut);
        NeoForge.EVENT_BUS.addListener(PlayerEvent.PlayerChangedDimensionEvent.class, this::onPlayerChangedDimension);
        NeoForge.EVENT_BUS.addListener(EntityJoinLevelEvent.class, this::onEntityJoinLevel);
    }

    private void applyLiveConfig(OalgoMindConfig updated) {
        if (updated == null || stopped.get()) {
            return;
        }
        this.config = updated;
        context.registerService(OalgoMindConfig.class, updated);
        applyCompanionConfig(updated);
    }

    private static void applyCompanionConfig(OalgoMindConfig cfg) {
        CompanionManager.setMaxPerOwner(cfg.maxCompanionsPerPlayer());
        CompanionManager.setOpOnly(cfg.companionOpOnly());
        CompanionChatRouter.setExternalReplyGraceMs(cfg.companionExternalReplyGraceMs());
        CompanionVoiceManager vm = CompanionVoiceManager.getInstance();
        vm.setHearingEnabled(cfg.companionVoiceEnabled());
        vm.setHearingRadius(cfg.companionVoiceHearingRadius());
        vm.setVoiceDistance(cfg.companionVoiceDistance());
    }

    private void onEntityJoinLevel(EntityJoinLevelEvent event) {
        if (event.getEntity() instanceof OalgoCompanionEntity companion
                && event.getLevel() instanceof net.minecraft.server.level.ServerLevel serverLevel) {
            if (!CompanionManager.checkAndDeduplicateOnJoin(serverLevel, companion)) {
                event.setCanceled(true);
            }
        }
    }

    private void onPlayerLoggedIn(PlayerEvent.PlayerLoggedInEvent event) {
        if (event.getEntity() instanceof ServerPlayer player) {
            CompanionNetworking.pushRosterToPlayer(player);
        }
    }

    private void onPlayerLoggedOut(PlayerEvent.PlayerLoggedOutEvent event) {
        if (event.getEntity() instanceof ServerPlayer player && player.level() instanceof net.minecraft.server.level.ServerLevel sl) {
            CompanionManager.onPlayerLoggedOut(sl.getServer(), player.getUUID());
        }
    }

    private void onPlayerChangedDimension(PlayerEvent.PlayerChangedDimensionEvent event) {
        if (event.getEntity() instanceof ServerPlayer player) {
            CompanionManager.handlePlayerChangedDimension(player);
            CompanionNetworking.pushRosterToPlayer(player);
        }
    }

    private void onServerStarted(ServerStartedEvent event) {
        MinecraftServer server = event.getServer();
        CompanionRpcHandler.setServer(server);
        CompanionRpcHandler.registerAll(context);
        CompanionDebugEngine.getInstance().installDiagnostics();
        serverTickCounter.set(0);

        if (!FMLEnvironment.getDist().isClient() && config.serverBridge()) {
            try {
                ServerBridgeBootstrap bridge = new ServerBridgeBootstrap(resolveGameDir(), config, context, SessionDiscovery.generateToken());
                bridge.start();
                this.serverBridge = bridge;
            } catch (Throwable t) {
                LOG.warn("[oalgomind] Failed to start optional dedicated server bridge: {}", t.getMessage());
            }
        }
    }

    private void onServerTickPost(ServerTickEvent.Post event) {
        CompanionDebugEngine.getInstance().onServerTick(event);
        CompanionChatRouter.tickPendingFallbacks(System.currentTimeMillis());
        int tick = serverTickCounter.incrementAndGet();
        if ((tick & 0x7FFFFFFF) % 20 == 0 || CompanionNetworking.consumeRosterDirty()) {
            CompanionNetworking.pushRosterToAllOwners(event.getServer());
        }
    }

    private void onServerStopping(ServerStoppingEvent event) {
        MinecraftServer server = event.getServer();
        ServerBridgeBootstrap bridge = this.serverBridge;
        this.serverBridge = null;
        if (bridge != null) {
            bridge.stop();
        }
        CompanionDebugEngine.getInstance().uninstallDiagnostics();
        CompanionVoiceManager.getInstance().clearSessionState();
        CompanionChatRouter.clearPending();
        CompanionManager.cleanupServer(server);
        CompanionNetworking.cleanupServer();
        if (CompanionRpcHandler.getServer() == server) {
            CompanionRpcHandler.setServer(null);
        }
    }

    private void onServerStopped(ServerStoppedEvent event) {
        clearCompanionServerState(event != null ? event.getServer() : null);
    }

    /**
     * Releases all server-scoped static companion AI/navigation/combat/task/chat/POV state maps
     * when a server stops (preventing cross-world state retention in singleplayer).
     */
    static void clearCompanionServerState(MinecraftServer server) {
        CompanionActionExecutor.clearAllBehaviors();
        CompanionAutoEmoteController.clearAllStates();
        CompanionChatRouter.clearPending();
        CompanionPathNavigator.clearAllStates();
        CompanionTaskQueue.clearAll();
        TaczCompanionBridge.clearAllStates();
        CompanionPovFrameBus.get().clearAll();
        CompanionMeleeCombat.clearAllStates();
        CompanionRangedCombat.clearAllStates();
        CompanionAnimationController.clearAllStates();
        CompanionCraftingHelper.clearServerSessionState();
        if (server != null) {
            CompanionManager.cleanupServer(server);
            if (CompanionRpcHandler.getServer() == server) {
                CompanionRpcHandler.setServer(null);
            }
        }
        CompanionNetworking.cleanupServer();
    }

    private static void initClientCompanionSetup(IEventBus modEventBus) {
        try {
            Class<?> cls = Class.forName("com.oalgocraft.mind.companion.client.CompanionClientSetup");
            Method m = cls.getMethod("initClient", IEventBus.class);
            m.invoke(null, modEventBus);
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Failed to initialize CompanionClientSetup: {}", unwrap(t).getMessage());
        }
    }

    private static UUID tryParseUuid(String raw) {
        if (raw == null || raw.length() < 32) {
            return null;
        }
        String trimmed = raw.trim();
        if (trimmed.length() < 32 || trimmed.length() > 36) {
            return null;
        }
        try {
            return UUID.fromString(trimmed);
        } catch (IllegalArgumentException ignored) {
            return null;
        }
    }

    public OalgoMindConfig config() {
        return config;
    }

    public MindMainThreadExecutor mainThreadExecutor() {
        return mainThreadExecutor;
    }

    public SessionDiscovery sessionDiscovery() {
        return sessionDiscovery;
    }

    public boolean isClientInitialized() {
        return clientInitialized.get();
    }

    public boolean isStopped() {
        return stopped.get();
    }

    private void registerCoreRpcs() {
        context.registerRpc("ping", params -> {
            JsonObject o = JsonUtil.ok();
            o.addProperty("mod", MOD_ID);
            o.addProperty("version", MOD_VERSION);
            o.addProperty("mcVersion", MC_VERSION);
            o.addProperty("pid", sessionDiscovery.pid());
            o.addProperty("uptimeMs", Math.max(0L, System.currentTimeMillis() - startedAtMs));
            return o;
        });

        context.registerRpc("session.info", params -> {
            JsonObject o = sessionDiscovery.toPublicJson();
            o.addProperty("ok", true);
            o.addProperty("rpcCount", context.listRpcMethods().size());
            return o;
        });

        context.registerRpc("config.get", params -> {
            JsonObject o = JsonUtil.ok();
            OalgoMindConfig active = config;
            o.add("config", active.toJson());
            o.addProperty("reloadGeneration", OalgoMindConfig.reloadGeneration());
            return o;
        });

        context.registerRpc("config.reload", params -> {
            OalgoMindConfig reloaded = OalgoMindConfig.reload();
            JsonObject o = JsonUtil.ok();
            o.add("config", reloaded.toJson());
            o.addProperty("reloadGeneration", OalgoMindConfig.reloadGeneration());
            return o;
        });
    }

    private void onClientStarted() {
        if (stopped.get() || !clientInitialized.compareAndSet(false, true)) {
            return;
        }
        if (!config.autoStart()) {
            LOG.info("[oalgomind] autoStart=false; deferring subsystem listeners, appender, and servers until activated");
            context.registerRpc("bridge.start", params -> {
                startSubsystemsAndServers();
                JsonObject o = JsonUtil.ok();
                o.addProperty("started", subsystemsStarted.get());
                o.addProperty("rpcCount", context.listRpcMethods().size());
                return o;
            });
            return;
        }
        LOG.info("[oalgomind] ClientStartedEvent received; initializing subsystems...");
        startSubsystemsAndServers();
    }

    private void startSubsystemsAndServers() {
        if (stopped.get() || !subsystemsStarted.compareAndSet(false, true)) {
            return;
        }

        this.eventBusInstance = initEventBus();
        this.logAppenderInstance = initSizedSubsystem(CLS_LOG_APPENDER, config.logRingSize());

        Object dispatcher = initJsonRpcDispatcher();
        initCommandRegistry(dispatcher);
        this.sseHandlerInstance = initSseHandler(eventBusInstance);

        this.taskManagerInstance = initTaskManager();
        initMacroRunner();
        if (config.crashShield()) {
            initCrashShield();
        }

        for (String className : INSTANCE_REGISTER_SUBSYSTEMS) {
            initInstanceAndRegister(className, "register");
        }

        for (String className : OPTIONAL_SUBSYSTEMS) {
            if ("com.oalgocraft.mind.perception.ChatToastListener".equals(className)) {
                initSizedSubsystem(className, config.chatRingSize());
            } else if ("com.oalgocraft.mind.perception.AudioSenseEngine".equals(className)) {
                initSizedSubsystem(className, config.audioRingSize());
            } else {
                initOptionalSubsystem(className);
            }
        }

        int actualHttpPort = config.httpPort();
        int actualTcpPort = config.tcpPort();

        this.tcpServerInstance = startTcpServer(eventBusInstance);
        actualTcpPort = readBoundPort(tcpServerInstance, actualTcpPort);

        this.httpServerInstance = startHttpServer();
        actualHttpPort = readBoundPort(httpServerInstance, actualHttpPort);

        try {
            sessionDiscovery.write(actualHttpPort, actualTcpPort);
            sessionDiscovery.installShutdownHook();
        } catch (IOException e) {
            LOG.warn("[oalgomind] Failed to write session discovery file: {}", e.getMessage());
        }

        JsonObject startedPayload = new JsonObject();
        startedPayload.addProperty("event", "started");
        startedPayload.addProperty("mcVersion", MC_VERSION);
        startedPayload.addProperty("modVersion", MOD_VERSION);
        startedPayload.addProperty("httpPort", actualHttpPort);
        startedPayload.addProperty("tcpPort", actualTcpPort);
        startedPayload.addProperty("autoStart", config.autoStart());
        startedPayload.addProperty("rpcCount", context.listRpcMethods().size());
        context.publish("session", "INFO", startedPayload);

        LOG.info("[oalgomind] Ready ({} RPC methods registered, http={}:{}, tcp={}:{})",
                context.listRpcMethods().size(), config.bindHost(), actualHttpPort,
                config.bindHost(), actualTcpPort);
    }

    /**
     * Gracefully shuts down network servers, tasks, event/log streams, main-thread executor,
     * and removes {@code .oalgomind-session.json}. Idempotent.
     * <p>
     * Ordering is deliberately deadlock-free: session discovery is removed and main-thread
     * executor + SSE streams + tasks + optional subsystems are unblocked FIRST so in-flight
     * HTTP/TCP worker threads exit immediately rather than stalling server teardown.
     */
    public void shutdown() {
        if (!stopped.compareAndSet(false, true)) {
            return;
        }
        LOG.info("[oalgomind] Shutting down...");
        OalgoMindConfig.removeReloadListener(configReloadListener);

        ClientLifecycleHook hook = this.clientLifecycleHook;
        this.clientLifecycleHook = null;
        if (hook != null) {
            hook.unregister();
        }

        // 1. Stop advertising session and immediately unblock pending RPCs & SSE streams.
        if (sessionDiscovery != null) {
            sessionDiscovery.cleanup();
        }
        if (mainThreadExecutor != null) {
            mainThreadExecutor.shutdown();
        }
        Object sse = this.sseHandlerInstance;
        this.sseHandlerInstance = null;
        invokeNoArg(sse, "close");

        Object tm = resolveTaskManager();
        invokeNoArg(tm, "cancelAll");

        if (subsystemsStarted.get()) {
            shutdownOptionalSubsystems();
        }

        // 2. Stop network servers cleanly (in parallel bounded daemon threads if multiple active).
        Object http = this.httpServerInstance;
        Object tcp = this.tcpServerInstance;
        ServerBridgeBootstrap bridge = this.serverBridge;
        this.httpServerInstance = null;
        this.tcpServerInstance = null;
        this.serverBridge = null;
        stopNetworkServersBounded(http, tcp, bridge);

        // 3. Release companion, logging, and event bus state.
        CompanionVoiceManager.getInstance().clearSessionState();
        CompanionNetworking.cleanupClient();

        Object logApp = this.logAppenderInstance;
        this.logAppenderInstance = null;
        invokeNoArg(logApp, "uninstall");
        invokeNoArg(logApp, "clear");

        Object bus = this.eventBusInstance;
        this.eventBusInstance = null;
        invokeNoArg(bus, "close");
        invokeNoArg(bus, "clear");

        taskManagerInstance = null;
        cachedTaskManagerClass = null;
        taskManagerClassLookupDone = false;
        taskManagerTickHandle = null;
        taskManagerTickLookupDone = false;
        loadedSubsystemClasses.clear();
        LOG.info("[oalgomind] Shutdown complete");
    }

    static void stopNetworkServersBounded(Object httpServer, Object tcpServer, ServerBridgeBootstrap bridge) {
        List<Runnable> stopActions = new ArrayList<>(3);
        if (httpServer != null) {
            stopActions.add(() -> invokeNoArg(httpServer, "stop"));
        }
        if (tcpServer != null) {
            stopActions.add(() -> invokeNoArg(tcpServer, "stop"));
        }
        if (bridge != null) {
            stopActions.add(() -> {
                try {
                    bridge.stop();
                } catch (Throwable t) {
                    LOG.warn("[oalgomind] ServerBridgeBootstrap.stop() failed: {}", unwrap(t).getMessage());
                }
            });
        }
        runBoundedParallelShutdown(stopActions, PARALLEL_SERVER_STOP_TIMEOUT_MS);
    }

    /**
     * Runs independent teardown tasks with bounded latency using short-lived daemon threads
     * (never spawning threads for 0 or 1 task, and never blocking JVM exit).
     */
    static boolean runBoundedParallelShutdown(List<Runnable> actions, long timeoutMs) {
        if (actions == null || actions.isEmpty()) {
            return true;
        }
        if (actions.size() == 1) {
            try {
                actions.get(0).run();
            } catch (Throwable t) {
                LOG.warn("[oalgomind] Shutdown action failed: {}", unwrap(t).getMessage());
            }
            return true;
        }
        int n = actions.size();
        CountDownLatch latch = new CountDownLatch(n);
        List<Thread> workers = new ArrayList<>(n);
        for (int i = 0; i < n; i++) {
            Runnable action = actions.get(i);
            Thread t = new Thread(() -> {
                try {
                    action.run();
                } catch (Throwable ex) {
                    LOG.warn("[oalgomind] Parallel shutdown action failed: {}", unwrap(ex).getMessage());
                } finally {
                    latch.countDown();
                }
            }, "oalgomind-shutdown-" + i);
            t.setDaemon(true);
            workers.add(t);
            t.start();
        }
        long waitMs = Math.max(50L, timeoutMs);
        try {
            boolean finished = latch.await(waitMs, TimeUnit.MILLISECONDS);
            if (!finished) {
                LOG.warn("[oalgomind] Bounded parallel shutdown exceeded {} ms; interrupting remaining tasks", waitMs);
                for (Thread t : workers) {
                    if (t.isAlive()) {
                        t.interrupt();
                    }
                }
            }
            return finished;
        } catch (InterruptedException ie) {
            Thread.currentThread().interrupt();
            for (Thread t : workers) {
                if (t.isAlive()) {
                    t.interrupt();
                }
            }
            return false;
        }
    }

    private void tickTaskManager(Object minecraftClient) {
        if (stopped.get() || minecraftClient == null) {
            return;
        }
        Object tm = resolveTaskManager();
        if (tm == null) {
            return;
        }
        MethodHandle tickHandle = resolveTickHandle(tm);
        if (tickHandle == null) {
            return;
        }
        try {
            tickHandle.invokeExact(tm, minecraftClient);
        } catch (Throwable t) {
            Throwable cause = unwrap(t);
            LOG.warn("[oalgomind] TaskManager.tick failed: {}", cause.getMessage());
        }
    }

    private Object resolveTaskManager() {
        Object cached = this.taskManagerInstance;
        if (cached != null) {
            return cached;
        }
        Class<?> cls = this.cachedTaskManagerClass;
        if (cls == null) {
            if (taskManagerClassLookupDone) {
                return null;
            }
            cls = tryLoadClass(CLS_TASK_MANAGER);
            this.cachedTaskManagerClass = cls;
            this.taskManagerClassLookupDone = true;
            if (cls == null) {
                return null;
            }
        }
        Optional<?> found = context.findService(cls);
        if (found.isPresent()) {
            this.taskManagerInstance = found.get();
            return this.taskManagerInstance;
        }
        return null;
    }

    private MethodHandle resolveTickHandle(Object taskManager) {
        if (taskManagerTickLookupDone) {
            return taskManagerTickHandle;
        }
        synchronized (this) {
            if (taskManagerTickLookupDone) {
                return taskManagerTickHandle;
            }
            for (Method m : taskManager.getClass().getMethods()) {
                if ("tick".equals(m.getName()) && m.getParameterCount() == 1) {
                    try {
                        taskManagerTickHandle = MethodHandles.publicLookup()
                                .unreflect(m)
                                .asType(MethodType.methodType(void.class, Object.class, Object.class));
                    } catch (IllegalAccessException e) {
                        LOG.warn("[oalgomind] Failed to bind TaskManager.tick MethodHandle: {}", e.getMessage());
                    }
                    break;
                }
            }
            taskManagerTickLookupDone = true;
            return taskManagerTickHandle;
        }
    }

    private Object initEventBus() {
        Class<?> cls = tryLoadClass(CLS_EVENT_BUS);
        if (cls == null) {
            return null;
        }
        Optional<?> existing = context.findService(cls);
        if (existing.isPresent()) {
            return existing.get();
        }
        try {
            Constructor<?> ctor = cls.getConstructor(int.class);
            Object instance = ctor.newInstance(config.eventRingSize());
            registerIfAbsent(cls, instance);
            return instance;
        } catch (NoSuchMethodException e) {
            return initOptionalSubsystem(CLS_EVENT_BUS);
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Failed to initialize {}: {}", CLS_EVENT_BUS, unwrap(t).getMessage());
            return null;
        }
    }

    private Object initJsonRpcDispatcher() {
        Class<?> cls = tryLoadClass(CLS_JSON_RPC);
        if (cls == null) {
            return null;
        }
        Optional<?> existing = context.findService(cls);
        if (existing.isPresent()) {
            return existing.get();
        }
        try {
            Constructor<?> ctor = cls.getConstructor(MindContext.class);
            Object instance = ctor.newInstance(context);
            registerIfAbsent(cls, instance);
            return instance;
        } catch (NoSuchMethodException e) {
            return initOptionalSubsystem(CLS_JSON_RPC);
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Failed to initialize {}: {}", CLS_JSON_RPC, unwrap(t).getMessage());
            return null;
        }
    }

    private Object initCommandRegistry(Object dispatcher) {
        Class<?> cls = tryLoadClass(CLS_COMMAND_REGISTRY);
        if (cls == null) {
            return null;
        }
        Optional<?> existing = context.findService(cls);
        if (existing.isPresent()) {
            return existing.get();
        }
        try {
            Object instance;
            if (dispatcher != null) {
                Constructor<?> ctor = cls.getConstructor(MindContext.class, dispatcher.getClass());
                instance = ctor.newInstance(context, dispatcher);
            } else {
                Constructor<?> ctor = cls.getConstructor(MindContext.class);
                instance = ctor.newInstance(context);
            }
            registerIfAbsent(cls, instance);
            return instance;
        } catch (NoSuchMethodException e) {
            return initOptionalSubsystem(CLS_COMMAND_REGISTRY);
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Failed to initialize {}: {}", CLS_COMMAND_REGISTRY, unwrap(t).getMessage());
            return null;
        }
    }

    private Object initSseHandler(Object eventBus) {
        if (eventBus == null) {
            return null;
        }
        Class<?> cls = tryLoadClass(CLS_SSE_HANDLER);
        if (cls == null) {
            return null;
        }
        Optional<?> existing = context.findService(cls);
        if (existing.isPresent()) {
            return existing.get();
        }
        Supplier<String> tokenSupplier = sessionDiscovery::token;
        try {
            Constructor<?> ctor = cls.getConstructor(
                    eventBus.getClass(), long.class, int.class, Supplier.class, boolean.class);
            Object instance = ctor.newInstance(eventBus, 15_000L, 512, tokenSupplier, true);
            registerIfAbsent(cls, instance);
            return instance;
        } catch (NoSuchMethodException e) {
            try {
                Constructor<?> ctor = cls.getConstructor(eventBus.getClass());
                Object instance = ctor.newInstance(eventBus);
                registerIfAbsent(cls, instance);
                return instance;
            } catch (Throwable t) {
                LOG.warn("[oalgomind] Failed to initialize {}: {}", CLS_SSE_HANDLER, unwrap(t).getMessage());
                return null;
            }
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Failed to initialize {}: {}", CLS_SSE_HANDLER, unwrap(t).getMessage());
            return null;
        }
    }

    private Object initTaskManager() {
        Class<?> cls = tryLoadClass(CLS_TASK_MANAGER);
        if (cls == null) {
            return null;
        }
        Optional<?> existing = context.findService(cls);
        if (existing.isPresent()) {
            return existing.get();
        }
        try {
            Constructor<?> ctor = cls.getConstructor(MindContext.class, int.class, boolean.class);
            Object instance = ctor.newInstance(context, 200, true);
            registerIfAbsent(cls, instance);
            return instance;
        } catch (NoSuchMethodException e) {
            return initOptionalSubsystem(CLS_TASK_MANAGER);
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Failed to initialize {}: {}", CLS_TASK_MANAGER, unwrap(t).getMessage());
            return null;
        }
    }

    private Object initMacroRunner() {
        Class<?> cls = tryLoadClass(CLS_MACRO_RUNNER);
        if (cls == null) {
            return null;
        }
        Optional<?> existing = context.findService(cls);
        if (existing.isPresent()) {
            return existing.get();
        }
        try {
            Constructor<?> ctor = cls.getConstructor(MindContext.class, boolean.class);
            Object instance = ctor.newInstance(context, true);
            registerIfAbsent(cls, instance);
            return instance;
        } catch (NoSuchMethodException e) {
            return initOptionalSubsystem(CLS_MACRO_RUNNER);
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Failed to initialize {}: {}", CLS_MACRO_RUNNER, unwrap(t).getMessage());
            return null;
        }
    }

    private Object startTcpServer(Object eventBus) {
        if (eventBus == null) {
            LOG.warn("[oalgomind] EventBusStream unavailable; skipping TcpNdjsonServer startup");
            return null;
        }
        Class<?> cls = tryLoadClass(CLS_TCP_SERVER);
        if (cls == null) {
            return null;
        }
        try {
            Supplier<String> tokenSupplier = sessionDiscovery::token;
            Constructor<?> ctor = cls.getConstructor(int.class, Supplier.class, eventBus.getClass());
            Object server = ctor.newInstance(config.tcpPort(), tokenSupplier, eventBus);
            invokeNoArgOrThrow(server, "start");
            registerIfAbsent(cls, server);
            return server;
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Failed to start TcpNdjsonServer on {}:{}: {}",
                    config.bindHost(), config.tcpPort(), unwrap(t).getMessage());
            return null;
        }
    }

    private Object startHttpServer() {
        Class<?> cls = tryLoadClass(CLS_HTTP_SERVER);
        if (cls == null) {
            return null;
        }
        try {
            Constructor<?> ctor = cls.getConstructor(int.class, String.class, String.class, String.class);
            Object server = ctor.newInstance(config.httpPort(), sessionDiscovery.token(), MOD_ID, MOD_VERSION);
            invokeNoArgOrThrow(server, "start");
            registerIfAbsent(cls, server);
            return server;
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Failed to start HttpApiServer on {}:{}: {}",
                    config.bindHost(), config.httpPort(), unwrap(t).getMessage());
            return null;
        }
    }

    private Object initCrashShield() {
        Class<?> cls = tryLoadClass(CLS_CRASH_SHIELD);
        if (cls == null) {
            return null;
        }
        try {
            Method getter = findPublicStaticNoArg(cls, "get");
            if (getter == null) {
                return null;
            }
            Object instance = getter.invoke(null);
            if (instance != null) {
                if (System.getProperty("oalgomind.crashShield.maxEntries") == null) {
                    try {
                        Method setMax = cls.getMethod("setMaxEntries", int.class);
                        setMax.invoke(instance, config.errorRingSize());
                    } catch (Throwable ignored) {
                    }
                }
                invokeNoArg(instance, "registerRpcs");
                registerIfAbsent(cls, instance);
                LOG.debug("[oalgomind] Initialized CrashShieldState via get().registerRpcs()");
            }
            return instance;
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Failed to initialize {}: {}", CLS_CRASH_SHIELD, unwrap(t).getMessage());
            return null;
        }
    }

    private Object initInstanceAndRegister(String className, String registerMethodName) {
        Class<?> cls = tryLoadClass(className);
        if (cls == null || cls.isInterface() || Modifier.isAbstract(cls.getModifiers())) {
            return null;
        }
        Optional<?> existing = context.findService(cls);
        if (existing.isPresent()) {
            return existing.get();
        }
        try {
            Constructor<?> ctor = findPublicNoArgCtor(cls);
            if (ctor == null) {
                LOG.warn("[oalgomind] No public no-arg constructor for {}", className);
                return null;
            }
            Object instance = ctor.newInstance();
            registerIfAbsent(cls, instance);
            invokeNoArgOrThrow(instance, registerMethodName);
            LOG.debug("[oalgomind] Initialized {} via new().{}()", cls.getSimpleName(), registerMethodName);
            return instance;
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Subsystem {} failed to initialize/register: {}", className, unwrap(t).getMessage());
            return null;
        }
    }

    private void shutdownOptionalSubsystems() {
        for (String className : SHUTDOWN_TARGET_CLASSES) {
            Class<?> cls = tryLoadClass(className);
            if (cls == null) {
                continue;
            }
            Optional<?> service = context.findService(cls);
            if (service.isPresent()) {
                Object target = service.get();
                Method instStop = findPreferredInstanceNoArg(target.getClass(), "unregister", "shutdown", "stop");
                if (instStop != null) {
                    invokeMethodQuietly(target, instStop);
                }
            }
            Method[] methods = cls.getMethods();
            Method shutdownStatic = null;
            Method uninstallStatic = null;
            for (Method m : methods) {
                if (m.getParameterCount() != 0 || !Modifier.isStatic(m.getModifiers())) {
                    continue;
                }
                String name = m.getName();
                if ("shutdown".equals(name)) {
                    shutdownStatic = m;
                } else if ("uninstall".equals(name)) {
                    uninstallStatic = m;
                }
            }
            if (shutdownStatic != null) {
                try {
                    shutdownStatic.invoke(null);
                } catch (Throwable t) {
                    LOG.warn("[oalgomind] {}.shutdown() failed: {}", cls.getSimpleName(), unwrap(t).getMessage());
                }
            }
            if (uninstallStatic != null) {
                try {
                    uninstallStatic.invoke(null);
                } catch (Throwable t) {
                    LOG.warn("[oalgomind] {}.uninstall() failed: {}", cls.getSimpleName(), unwrap(t).getMessage());
                }
            }
        }
    }

    private Object initSizedSubsystem(String className, int capacity) {
        Class<?> cls = tryLoadClass(className);
        if (cls == null || cls.isInterface() || Modifier.isAbstract(cls.getModifiers())) {
            return null;
        }
        Optional<?> existing = context.findService(cls);
        if (existing.isPresent()) {
            return existing.get();
        }
        Method installInt = findPublicStaticSingleArg(cls, "install", int.class);
        if (installInt != null) {
            try {
                Object result = installInt.invoke(null, capacity);
                if (result != null && cls.isInstance(result)) {
                    registerIfAbsent(cls, result);
                }
                LOG.debug("[oalgomind] Initialized {} via install({})", cls.getSimpleName(), capacity);
                return result;
            } catch (Throwable t) {
                LOG.warn("[oalgomind] Subsystem {} failed sized install({}): {}",
                        className, capacity, unwrap(t).getMessage());
                return null;
            }
        }
        return initOptionalSubsystem(className);
    }

    private Object initOptionalSubsystem(String className) {
        Class<?> cls = tryLoadClass(className);
        if (cls == null || cls.isInterface() || Modifier.isAbstract(cls.getModifiers())) {
            return null;
        }
        Optional<?> existing = context.findService(cls);
        if (existing.isPresent()) {
            return existing.get();
        }
        try {
            Method bestInit = findBestStaticInitMethod(cls);
            if (bestInit != null) {
                boolean takesContext = bestInit.getParameterCount() == 1;
                Object result = takesContext ? bestInit.invoke(null, context) : bestInit.invoke(null);
                if (result != null && cls.isInstance(result)) {
                    registerIfAbsent(cls, result);
                }
                LOG.debug("[oalgomind] Initialized {} via {}({})",
                        cls.getSimpleName(), bestInit.getName(), takesContext ? "MindContext" : "");
                return result;
            }
            Constructor<?> ctor = findPublicNoArgCtor(cls);
            if (ctor != null) {
                Object instance = ctor.newInstance();
                registerIfAbsent(cls, instance);
                LOG.debug("[oalgomind] Initialized {} via no-arg constructor", cls.getSimpleName());
                return instance;
            }
            LOG.debug("[oalgomind] No zero-arg initializer found for {}", className);
            return null;
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Subsystem {} failed to initialize: {}", className, unwrap(t).getMessage());
            return null;
        }
    }

    private int readBoundPort(Object server, int fallback) {
        if (server == null) {
            return fallback;
        }
        Method m = findPublicInstanceNoArg(server.getClass(), "port");
        if (m == null) {
            return fallback;
        }
        try {
            Object val = m.invoke(server);
            if (val instanceof Number n && n.intValue() > 0) {
                return n.intValue();
            }
        } catch (Throwable ignored) {
        }
        return fallback;
    }

    private Class<?> tryLoadClass(String className) {
        Class<?> cached = loadedSubsystemClasses.get(className);
        if (cached != null) {
            return cached;
        }
        try {
            Class<?> cls = Class.forName(className, false, OalgoMindMod.class.getClassLoader());
            loadedSubsystemClasses.putIfAbsent(className, cls);
            return cls;
        } catch (ClassNotFoundException e) {
            LOG.debug("[oalgomind] Optional class not present: {}", className);
            return null;
        } catch (LinkageError e) {
            LOG.warn("[oalgomind] Failed to link {}: {}", className, e.getMessage());
            return null;
        }
    }

    /**
     * Scans {@code cls.getMethods()} once (zero {@link NoSuchMethodException} throws) to select the
     * highest-priority static initializer matching {@link #STATIC_INIT_METHODS}, preferring 0-arg
     * over {@code (MindContext)} for the same method name.
     */
    static Method findBestStaticInitMethod(Class<?> cls) {
        Method best = null;
        int bestRank = Integer.MAX_VALUE;
        for (Method m : cls.getMethods()) {
            if (!Modifier.isStatic(m.getModifiers())) {
                continue;
            }
            int paramCount = m.getParameterCount();
            if (paramCount > 1) {
                continue;
            }
            if (paramCount == 1 && m.getParameterTypes()[0] != MindContext.class) {
                continue;
            }
            int nameIdx = STATIC_INIT_METHODS.indexOf(m.getName());
            if (nameIdx < 0) {
                continue;
            }
            int rank = nameIdx * 2 + paramCount;
            if (rank < bestRank) {
                bestRank = rank;
                best = m;
                if (rank == 0) {
                    return best;
                }
            }
        }
        return best;
    }

    private static Method findPublicStaticNoArg(Class<?> cls, String name) {
        for (Method m : cls.getMethods()) {
            if (m.getParameterCount() == 0 && Modifier.isStatic(m.getModifiers()) && name.equals(m.getName())) {
                return m;
            }
        }
        return null;
    }

    private static Method findPublicStaticSingleArg(Class<?> cls, String name, Class<?> argType) {
        for (Method m : cls.getMethods()) {
            if (m.getParameterCount() == 1
                    && Modifier.isStatic(m.getModifiers())
                    && name.equals(m.getName())
                    && m.getParameterTypes()[0] == argType) {
                return m;
            }
        }
        return null;
    }

    private static Method findPublicInstanceNoArg(Class<?> cls, String name) {
        for (Method m : cls.getMethods()) {
            if (m.getParameterCount() == 0 && !Modifier.isStatic(m.getModifiers()) && name.equals(m.getName())) {
                return m;
            }
        }
        return null;
    }

    private static Method findPreferredInstanceNoArg(Class<?> cls, String first, String second, String third) {
        Method m2 = null;
        Method m3 = null;
        for (Method m : cls.getMethods()) {
            if (m.getParameterCount() != 0 || Modifier.isStatic(m.getModifiers())) {
                continue;
            }
            String name = m.getName();
            if (first.equals(name)) {
                return m;
            }
            if (second.equals(name)) {
                m2 = m;
            } else if (third.equals(name)) {
                m3 = m;
            }
        }
        return m2 != null ? m2 : m3;
    }

    private static Constructor<?> findPublicNoArgCtor(Class<?> cls) {
        for (Constructor<?> c : cls.getConstructors()) {
            if (c.getParameterCount() == 0) {
                return c;
            }
        }
        return null;
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    private void registerIfAbsent(Class<?> type, Object instance) {
        if (type == null || instance == null || !type.isInstance(instance)) {
            return;
        }
        if (context.findService(type).isEmpty()) {
            context.registerService((Class) type, instance);
        }
    }

    private static void invokeNoArgOrThrow(Object target, String methodName) throws Throwable {
        Method m = target.getClass().getMethod(methodName);
        try {
            m.invoke(target);
        } catch (InvocationTargetException e) {
            throw unwrap(e);
        }
    }

    private static void invokeNoArg(Object target, String methodName) {
        if (target == null) {
            return;
        }
        Method m = findPublicInstanceNoArg(target.getClass(), methodName);
        if (m != null) {
            invokeMethodQuietly(target, m);
        }
    }

    private static void invokeMethodQuietly(Object target, Method method) {
        try {
            method.invoke(target);
        } catch (Throwable t) {
            LOG.warn("[oalgomind] {}.{}() failed: {}",
                    target.getClass().getSimpleName(), method.getName(), unwrap(t).getMessage());
        }
    }

    private static Throwable unwrap(Throwable t) {
        return (t instanceof InvocationTargetException ite && ite.getCause() != null)
                ? ite.getCause()
                : t;
    }

    private static Path resolveGameDir() {
        try {
            Path p = FMLPaths.GAMEDIR.get();
            if (p != null) {
                return p.toAbsolutePath().normalize();
            }
        } catch (Throwable ignored) {
            // Headless tests / non-FML environments
        }
        return Path.of(".").toAbsolutePath().normalize();
    }

    /**
     * Client-only event bus wiring isolated via reflection so dedicated server startup and
     * common bytecode scanning never reference {@code net.minecraft.client.*} or
     * {@code net.neoforged.neoforge.client.*}.
     */
    private static final class ClientLifecycleHook {
        private final IEventBus gameBus;
        private final Consumer<Object> startedListener;
        private final Consumer<Object> stoppingListener;
        private final Consumer<Object> tickListener;
        private volatile Object cachedMinecraft;

        @SuppressWarnings({"unchecked", "rawtypes"})
        private ClientLifecycleHook(OalgoMindMod mod) throws ReflectiveOperationException {
            this.gameBus = NeoForge.EVENT_BUS;
            Class<?> startedCls = Class.forName("net.neoforged.neoforge.client.event.lifecycle.ClientStartedEvent");
            Class<?> stoppingCls = Class.forName("net.neoforged.neoforge.client.event.lifecycle.ClientStoppingEvent");
            Class<?> tickCls = Class.forName("net.neoforged.neoforge.client.event.ClientTickEvent$Post");
            Class<?> mcCls = Class.forName("net.minecraft.client.Minecraft");
            MethodHandle mcGetInstance = MethodHandles.publicLookup()
                    .unreflect(mcCls.getMethod("getInstance"))
                    .asType(MethodType.methodType(Object.class));

            this.startedListener = event -> mod.onClientStarted();
            this.stoppingListener = event -> mod.shutdown();
            this.tickListener = event -> {
                if (mod.stopped.get() || !mod.subsystemsStarted.get()) {
                    return;
                }
                try {
                    Object mc = this.cachedMinecraft;
                    if (mc == null) {
                        mc = mcGetInstance.invokeExact();
                        if (mc != null) {
                            this.cachedMinecraft = mc;
                        }
                    }
                    if (mc != null) {
                        mod.tickTaskManager(mc);
                    }
                } catch (Throwable ignored) {
                }
            };
            gameBus.addListener((Class) startedCls, (Consumer) startedListener);
            gameBus.addListener((Class) stoppingCls, (Consumer) stoppingListener);
            gameBus.addListener((Class) tickCls, (Consumer) tickListener);
        }

        static ClientLifecycleHook register(OalgoMindMod mod) {
            try {
                return new ClientLifecycleHook(mod);
            } catch (Throwable t) {
                LOG.warn("[oalgomind] Failed to register client lifecycle hooks: {}", t.getMessage());
                return null;
            }
        }

        public void unregister() {
            cachedMinecraft = null;
            try {
                gameBus.unregister(startedListener);
                gameBus.unregister(stoppingListener);
                gameBus.unregister(tickListener);
            } catch (Throwable ignored) {
            }
        }
    }
}
