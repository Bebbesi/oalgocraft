package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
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
import java.util.List;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.common.Mod;
import net.neoforged.fml.loading.FMLEnvironment;
import net.neoforged.fml.loading.FMLPaths;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.lifecycle.ClientStartedEvent;
import net.neoforged.neoforge.client.event.lifecycle.ClientStoppingEvent;
import net.neoforged.neoforge.common.NeoForge;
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

    private final OalgoMindConfig config;
    private final MindMainThreadExecutor mainThreadExecutor;
    private final SessionDiscovery sessionDiscovery;
    private final MindContext context;
    private final long startedAtMs = System.currentTimeMillis();

    private final AtomicBoolean clientInitialized = new AtomicBoolean(false);
    private final AtomicBoolean subsystemsStarted = new AtomicBoolean(false);
    private final AtomicBoolean stopped = new AtomicBoolean(false);

    private volatile ClientLifecycleHook clientLifecycleHook;
    private volatile Object eventBusInstance;
    private volatile Object sseHandlerInstance;
    private volatile Object tcpServerInstance;
    private volatile Object httpServerInstance;
    private volatile Object logAppenderInstance;
    private volatile Object taskManagerInstance;
    private volatile MethodHandle taskManagerTickHandle;
    private volatile boolean taskManagerTickLookupDone;

    public OalgoMindMod(IEventBus modEventBus) {
        this.config = OalgoMindConfig.loadFromSystemProperties();
        if (!config.enabled()) {
            this.mainThreadExecutor = null;
            this.sessionDiscovery = null;
            this.context = MindContext.get();
            LOG.info("[oalgomind] Disabled via -D{}=false", OalgoMindConfig.PROP_ENABLED);
            return;
        }

        if (!FMLEnvironment.getDist().isClient()) {
            this.mainThreadExecutor = null;
            this.sessionDiscovery = null;
            this.context = MindContext.get();
            LOG.info("[oalgomind] Dedicated server detected; skipping client control bridge");
            return;
        }

        this.mainThreadExecutor = new MindMainThreadExecutor(config.mainThreadTimeoutMs());
        this.sessionDiscovery = new SessionDiscovery(resolveGameDir(), config);
        this.context = MindContext.get();

        context.registerService(OalgoMindMod.class, this);
        context.registerService(OalgoMindConfig.class, config);
        context.registerService(MindMainThreadExecutor.class, mainThreadExecutor);
        context.registerService(SessionDiscovery.class, sessionDiscovery);
        registerCoreRpcs();

        this.clientLifecycleHook = ClientLifecycleHook.register(this);
        LOG.info("[oalgomind] Loaded v{} for MC {} (http={}:{}, tcp={}:{}, autoStart={})",
                MOD_VERSION, MC_VERSION, config.bindHost(), config.httpPort(),
                config.bindHost(), config.tcpPort(), config.autoStart());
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
            o.add("config", config.toJson());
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
     */
    public void shutdown() {
        if (!stopped.compareAndSet(false, true)) {
            return;
        }
        LOG.info("[oalgomind] Shutting down...");

        ClientLifecycleHook hook = this.clientLifecycleHook;
        this.clientLifecycleHook = null;
        if (hook != null) {
            hook.unregister();
        }

        invokeNoArg(httpServerInstance, "stop");
        invokeNoArg(tcpServerInstance, "stop");
        invokeNoArg(sseHandlerInstance, "close");

        Object tm = resolveTaskManager();
        invokeNoArg(tm, "cancelAll");

        shutdownOptionalSubsystems();
        invokeNoArg(logAppenderInstance, "uninstall");
        invokeNoArg(logAppenderInstance, "clear");
        invokeNoArg(eventBusInstance, "close");
        invokeNoArg(eventBusInstance, "clear");

        if (mainThreadExecutor != null) {
            mainThreadExecutor.shutdown();
        }
        if (sessionDiscovery != null) {
            sessionDiscovery.cleanup();
        }

        httpServerInstance = null;
        tcpServerInstance = null;
        sseHandlerInstance = null;
        logAppenderInstance = null;
        eventBusInstance = null;
        taskManagerInstance = null;
        taskManagerTickHandle = null;
        LOG.info("[oalgomind] Shutdown complete");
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
        Class<?> cls = tryLoadClass(CLS_TASK_MANAGER);
        if (cls == null) {
            return null;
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
                if (hasPublicNoArgMethod(target.getClass(), "unregister")) {
                    invokeNoArg(target, "unregister");
                } else if (hasPublicNoArgMethod(target.getClass(), "shutdown")) {
                    invokeNoArg(target, "shutdown");
                } else if (hasPublicNoArgMethod(target.getClass(), "stop")) {
                    invokeNoArg(target, "stop");
                }
            }
            Method shutdownStatic = findPublicStaticNoArg(cls, "shutdown");
            if (shutdownStatic != null) {
                try {
                    shutdownStatic.invoke(null);
                } catch (Throwable t) {
                    LOG.warn("[oalgomind] {}.shutdown() failed: {}", cls.getSimpleName(), unwrap(t).getMessage());
                }
            }
            Method uninstall = findPublicStaticNoArg(cls, "uninstall");
            if (uninstall != null) {
                try {
                    uninstall.invoke(null);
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
        try {
            Method m = cls.getMethod("install", int.class);
            if (Modifier.isStatic(m.getModifiers())) {
                Object result = m.invoke(null, capacity);
                if (result != null && cls.isInstance(result)) {
                    registerIfAbsent(cls, result);
                }
                LOG.debug("[oalgomind] Initialized {} via install({})", cls.getSimpleName(), capacity);
                return result;
            }
        } catch (NoSuchMethodException ignored) {
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Subsystem {} failed sized install({}): {}", className, capacity, unwrap(t).getMessage());
            return null;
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
            for (String methodName : STATIC_INIT_METHODS) {
                Method m = findPublicStaticNoArg(cls, methodName);
                if (m != null) {
                    Object result = m.invoke(null);
                    if (result != null && cls.isInstance(result)) {
                        registerIfAbsent(cls, result);
                    }
                    LOG.debug("[oalgomind] Initialized {} via {}()", cls.getSimpleName(), methodName);
                    return result;
                }
                Method ctxMethod = findPublicStaticContextArg(cls, methodName);
                if (ctxMethod != null) {
                    Object result = ctxMethod.invoke(null, context);
                    if (result != null && cls.isInstance(result)) {
                        registerIfAbsent(cls, result);
                    }
                    LOG.debug("[oalgomind] Initialized {} via {}(MindContext)", cls.getSimpleName(), methodName);
                    return result;
                }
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
        try {
            Method m = server.getClass().getMethod("port");
            Object val = m.invoke(server);
            if (val instanceof Number n && n.intValue() > 0) {
                return n.intValue();
            }
        } catch (Throwable ignored) {
        }
        return fallback;
    }

    private Class<?> tryLoadClass(String className) {
        try {
            return Class.forName(className, false, OalgoMindMod.class.getClassLoader());
        } catch (ClassNotFoundException e) {
            LOG.debug("[oalgomind] Optional class not present: {}", className);
            return null;
        } catch (LinkageError e) {
            LOG.warn("[oalgomind] Failed to link {}: {}", className, e.getMessage());
            return null;
        }
    }

    private static Method findPublicStaticNoArg(Class<?> cls, String name) {
        try {
            Method m = cls.getMethod(name);
            return Modifier.isStatic(m.getModifiers()) ? m : null;
        } catch (NoSuchMethodException e) {
            return null;
        }
    }

    private static Method findPublicStaticContextArg(Class<?> cls, String name) {
        try {
            Method m = cls.getMethod(name, MindContext.class);
            return Modifier.isStatic(m.getModifiers()) ? m : null;
        } catch (NoSuchMethodException e) {
            return null;
        }
    }

    private static boolean hasPublicNoArgMethod(Class<?> cls, String name) {
        try {
            Method m = cls.getMethod(name);
            return !Modifier.isStatic(m.getModifiers());
        } catch (NoSuchMethodException e) {
            return false;
        }
    }

    private static Constructor<?> findPublicNoArgCtor(Class<?> cls) {
        try {
            return cls.getConstructor();
        } catch (NoSuchMethodException e) {
            return null;
        }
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
        try {
            Method m = target.getClass().getMethod(methodName);
            m.invoke(target);
        } catch (NoSuchMethodException ignored) {
        } catch (Throwable t) {
            LOG.warn("[oalgomind] {}.{}() failed: {}",
                    target.getClass().getSimpleName(), methodName, unwrap(t).getMessage());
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
     * Client-only event bus wiring isolated in a nested class so dedicated server startup
     * never loads {@code net.minecraft.client.*} or {@code net.neoforged.neoforge.client.*}.
     */
    private static final class ClientLifecycleHook {
        private final IEventBus gameBus;
        private final java.util.function.Consumer<ClientStartedEvent> startedListener;
        private final java.util.function.Consumer<ClientStoppingEvent> stoppingListener;
        private final java.util.function.Consumer<ClientTickEvent.Post> tickListener;

        private ClientLifecycleHook(OalgoMindMod mod) {
            this.gameBus = NeoForge.EVENT_BUS;
            this.startedListener = event -> mod.onClientStarted();
            this.stoppingListener = event -> mod.shutdown();
            this.tickListener = event -> {
                if (!mod.stopped.get()) {
                    mod.tickTaskManager(Minecraft.getInstance());
                }
            };
            gameBus.addListener(ClientStartedEvent.class, startedListener);
            gameBus.addListener(ClientStoppingEvent.class, stoppingListener);
            gameBus.addListener(ClientTickEvent.Post.class, tickListener);
        }

        static ClientLifecycleHook register(OalgoMindMod mod) {
            return new ClientLifecycleHook(mod);
        }

        public void unregister() {
            try {
                gameBus.unregister(startedListener);
                gameBus.unregister(stoppingListener);
                gameBus.unregister(tickListener);
            } catch (Throwable ignored) {
            }
        }
    }
}
