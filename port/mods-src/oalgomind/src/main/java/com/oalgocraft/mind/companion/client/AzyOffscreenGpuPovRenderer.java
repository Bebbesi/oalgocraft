package com.oalgocraft.mind.companion.client;

import com.google.gson.JsonObject;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.renderpearl.api.device.DeviceInfo;
import com.mojang.renderpearl.api.device.GpuDevice;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.client.Minecraft;
import net.minecraft.world.entity.Entity;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Engine A: Iris/Sodium-guarded off-screen GPU POV renderer entry point and safety probe.
 *
 * <p>Per the MC 26.4 RenderPearl + Iris 1.12.5 + Sodium 0.9.4 bytecode audit:
 * <ul>
 *   <li>Off-screen {@code LevelRenderer.render(...)} is strictly forbidden whenever Iris shaders
 *       are active (e.g. {@code OalgoCraft-Bliss-Vulkan}) because redirecting
 *       {@code mainRenderTarget()} triggers full G-buffer/SSBO reallocations, bypassing Iris causes
 *       extended-vs-COMPACT vertex-stride Vulkan crashes, and extra passes corrupt Bliss temporal
 *       and Vulkan command-encoder state (black sky / flicker / device lost).</li>
 *   <li>Sodium 0.9.4 replaces {@code LevelRenderer.viewArea} with {@code IgnoringViewArea} (0
 *       sections), reads {@code sodium$getProjectionMatrix()}, and enforces single-frame
 *       {@code UniformBufferManager} lifecycles, so off-screen vanilla rendering draws 0 terrain
 *       chunks or thrashes the player's chunk graph.</li>
 *   <li>Calling {@code Minecraft#setCameraEntity(Entity)} hijacks the player's swapchain and causes
 *       flicker and temporal blowout, and is permanently retired.</li>
 * </ul>
 *
 * <p>All Iris and Sodium probes use cached zero-hard-dependency reflection with strict fail-closed
 * semantics (unexpected reflection errors while Iris is present report shaders as active so capture
 * routes safely to Engine B {@code AzyClientTexturedPovRenderer}). Contains zero raw OpenGL/Vulkan
 * calls, zero {@code setCameraEntity} calls, and zero {@code Iris.reload()} calls.
 */
public final class AzyOffscreenGpuPovRenderer {
    public static final String ENGINE_GPU_OFFSCREEN = "client_gpu_offscreen";
    public static final String ENGINE_CLIENT_TEXTURED_RAYMARCH = "client_textured_raymarch";

    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.pov.gpu");

    private static final String IRIS_API_CLASS = "net.irisshaders.iris.api.v0.IrisApi";
    private static final String IRIS_API_CONFIG_CLASS = "net.irisshaders.iris.api.v0.IrisApiConfig";
    private static final String IRIS_MAIN_CLASS = "net.irisshaders.iris.Iris";
    private static final String IRIS_IMMEDIATE_STATE_CLASS = "net.irisshaders.iris.vertices.ImmediateState";
    private static final String IRIS_GRAPHICS_BACKEND_CLASS = "net.irisshaders.iris.pipeline.GraphicsBackend";
    private static final String SODIUM_WORLD_RENDERER_CLASS =
            "net.caffeinemc.mods.sodium.client.render.SodiumWorldRenderer";

    private static final Object PROBE_LOCK = new Object();
    private static volatile IrisProbe irisProbeCache;
    private static volatile Boolean sodiumLoadedCache;

    private static final AtomicBoolean IN_POV_CAPTURE = new AtomicBoolean(false);
    private static final AtomicBoolean LOGGED_IRIS_PROBE_ERROR = new AtomicBoolean(false);
    private static final AtomicLong SKIPPED_UNSAFE_COUNT = new AtomicLong(0L);
    private static final AtomicLong DELEGATED_ENGINE_B_COUNT = new AtomicLong(0L);
    private static volatile String lastSkipReason = "";

    private AzyOffscreenGpuPovRenderer() {
    }

    /**
     * Reusable immutable POV frame result shared by Engine A, Engine B
     * ({@code AzyClientTexturedPovRenderer}), and {@code CompanionClientPovStreamer}.
     */
    public record CapturedPovImage(
            int width,
            int height,
            byte[] jpegBytes,
            String engine,
            int captureMs,
            float yaw,
            float pitch
    ) {
        public CapturedPovImage {
            jpegBytes = jpegBytes != null ? jpegBytes : new byte[0];
            engine = engine != null ? engine : "unknown";
            captureMs = Math.max(0, captureMs);
        }

        /** Returns {@code true} if dimensions are positive and payload starts with a JPEG SOI marker. */
        public boolean isValidJpeg() {
            return width > 0
                    && height > 0
                    && jpegBytes.length >= 2
                    && (jpegBytes[0] & 0xFF) == 0xFF
                    && (jpegBytes[1] & 0xFF) == 0xD8;
        }
    }

    /**
     * Returns {@code true} if the Iris public API class ({@code net.irisshaders.iris.api.v0.IrisApi})
     * is present on the classpath.
     */
    public static boolean isIrisLoaded() {
        return getOrInitIrisProbe().present;
    }

    /**
     * Cached zero-hard-dependency Iris shader-active check.
     *
     * <p>Evaluates {@code isShaderPackInUse() || (areShadersEnabled() && !isFallback())} to cover
     * early-frame and post-dimension-change states before {@code preparePipeline} initializes the
     * active pipeline. Fails <strong>CLOSED</strong> ({@code true}) on any unexpected reflection
     * error while Iris is present, returning {@code false} only when Iris is genuinely absent
     * ({@code ClassNotFoundException}) or definitively reports shaders disabled/fallback.
     */
    public static boolean isIrisShadersActive() {
        IrisProbe probe = getOrInitIrisProbe();
        if (!probe.present) {
            return false;
        }
        if (probe.probeBroken) {
            return true;
        }
        try {
            Object api = resolveIrisApiInstance(probe);
            if (api == null) {
                return true;
            }
            if (Boolean.TRUE.equals(probe.isShaderPackInUse.invoke(api))) {
                return true;
            }
            Object cfg = resolveIrisConfigInstance(probe, api);
            if (cfg == null) {
                return true;
            }
            Method enabledMethod = probe.areShadersEnabled;
            if (enabledMethod == null) {
                enabledMethod = cfg.getClass().getMethod("areShadersEnabled");
            }
            boolean shadersEnabled = Boolean.TRUE.equals(enabledMethod.invoke(cfg));
            if (!shadersEnabled) {
                return false;
            }
            if (probe.isFallback == null) {
                // Shaders enabled in config, but fallback status cannot be verified -> fail closed.
                return true;
            }
            boolean fallback = Boolean.TRUE.equals(probe.isFallback.invoke(null));
            return !fallback;
        } catch (Throwable t) {
            logIrisProbeErrorOnce("Unexpected error probing Iris shader state; failing closed", t);
            return true;
        }
    }

    /**
     * Cached zero-hard-dependency Sodium presence probe checking
     * {@code net.caffeinemc.mods.sodium.client.render.SodiumWorldRenderer}.
     * Fails closed ({@code true}) on non-{@link ClassNotFoundException} errors.
     */
    public static boolean isSodiumLoaded() {
        Boolean cached = sodiumLoadedCache;
        if (cached != null) {
            return cached;
        }
        synchronized (PROBE_LOCK) {
            if (sodiumLoadedCache != null) {
                return sodiumLoadedCache;
            }
            boolean loaded;
            try {
                loadClassOptional(SODIUM_WORLD_RENDERER_CLASS);
                loaded = true;
            } catch (ClassNotFoundException e) {
                loaded = false;
            } catch (Throwable t) {
                LOG.warn("Unexpected error probing Sodium presence; failing closed as loaded", t);
                loaded = true;
            }
            sodiumLoadedCache = loaded;
            return loaded;
        }
    }

    /**
     * Returns {@code true} only when off-screen GPU level rendering would not violate Iris, Sodium,
     * or RenderPearl re-entrancy invariants:
     * {@code !isIrisShadersActive() && !isSodiumLoaded() && !RenderSystem.isRenderingLevel}
     * (plus Iris shadow-pass, Iris {@code ImmediateState.isRenderingLevel}, and local re-entrancy guards).
     */
    public static boolean isGpuOffscreenSafe() {
        return evaluateGpuOffscreenSafe(
                isIrisShadersActive(),
                isSodiumLoaded(),
                isRenderSystemRenderingLevel(),
                isIrisRenderingShadowPass(),
                isIrisImmediateRenderingLevel(),
                IN_POV_CAPTURE.get()
        );
    }

    /**
     * Attempts an off-screen GPU POV capture for {@code companion}.
     *
     * <p>Immediately returns {@link Optional#empty()} whenever {@link #isGpuOffscreenSafe()} is
     * {@code false} (which is always true on OalgoCraft clients where Sodium 0.9.4 + Iris 1.12.5
     * Bliss Vulkan are loaded), routing 100% cleanly to Engine B ({@code AzyClientTexturedPovRenderer})
     * with zero flicker, zero GPU/Vulkan hazard, and never calling {@code mc.setCameraEntity(...)}.
     *
     * <p>Even on vanilla clients without Iris or Sodium, MC 26.4 RenderPearl's
     * {@code LevelRenderer.render(...)} hardcodes {@code gameRenderer.mainRenderTarget()} and uses
     * async GPU-fenced {@code Screenshot.takeScreenshot} readback, so without a dedicated off-screen
     * render-target redirect hook this method also delegates cleanly to Engine B by returning
     * {@link Optional#empty()} rather than touching the player's swapchain or camera.
     */
    public static Optional<CapturedPovImage> tryCaptureOffscreenGpu(
            Minecraft mc,
            Entity companion,
            int width,
            int height,
            float quality,
            float yaw,
            float pitch
    ) {
        if (mc == null || companion == null || mc.level == null || width <= 0 || height <= 0) {
            lastSkipReason = "invalid_arguments";
            return Optional.empty();
        }
        if (!isGpuOffscreenSafe()) {
            SKIPPED_UNSAFE_COUNT.incrementAndGet();
            lastSkipReason = describeGateReason(
                    isIrisShadersActive(),
                    isSodiumLoaded(),
                    isRenderSystemRenderingLevel() || isIrisImmediateRenderingLevel(),
                    isIrisRenderingShadowPass(),
                    false
            );
            return Optional.empty();
        }
        if (!IN_POV_CAPTURE.compareAndSet(false, true)) {
            SKIPPED_UNSAFE_COUNT.incrementAndGet();
            lastSkipReason = "reentrant_pov_capture";
            return Optional.empty();
        }
        try {
            // No off-screen mainRenderTarget redirect mixin is active, and mc.setCameraEntity is
            // permanently forbidden to guarantee zero swapchain flicker. Route cleanly to Engine B.
            DELEGATED_ENGINE_B_COUNT.incrementAndGet();
            lastSkipReason = "engine_b_primary_no_offscreen_target_redirect";
            return Optional.empty();
        } finally {
            IN_POV_CAPTURE.set(false);
        }
    }

    /**
     * Returns diagnostic status JSON describing off-screen GPU POV availability, Iris/Sodium probe
     * results, active RenderPearl graphics backend, and the recommended POV engine.
     */
    public static JsonObject getDiagnosticStatus() {
        boolean irisLoaded = isIrisLoaded();
        boolean irisShadersActive = isIrisShadersActive();
        boolean sodiumLoaded = isSodiumLoaded();
        boolean renderingLevel = isRenderSystemRenderingLevel() || isIrisImmediateRenderingLevel();
        boolean renderingShadowPass = isIrisRenderingShadowPass();
        boolean gpuOffscreenSafe = evaluateGpuOffscreenSafe(
                irisShadersActive,
                sodiumLoaded,
                isRenderSystemRenderingLevel(),
                renderingShadowPass,
                isIrisImmediateRenderingLevel(),
                IN_POV_CAPTURE.get()
        );
        // Currently always delegates to Engine B (AzyClientTexturedPovRenderer) for zero-flicker safety.
        boolean gpuOffscreenAvailable = false;
        String graphicsBackend = detectGraphicsBackend();
        String recommendedEngine = gpuOffscreenAvailable
                ? ENGINE_GPU_OFFSCREEN
                : ENGINE_CLIENT_TEXTURED_RAYMARCH;

        JsonObject out = new JsonObject();
        out.addProperty("gpuOffscreenAvailable", gpuOffscreenAvailable);
        out.addProperty("gpuOffscreenSafe", gpuOffscreenSafe);
        out.addProperty("irisLoaded", irisLoaded);
        out.addProperty("irisShadersActive", irisShadersActive);
        out.addProperty("sodiumLoaded", sodiumLoaded);
        out.addProperty("renderingLevel", renderingLevel);
        out.addProperty("renderingShadowPass", renderingShadowPass);
        out.addProperty("graphicsBackend", graphicsBackend);
        out.addProperty("recommendedEngine", recommendedEngine);
        String packName = getIrisShaderPackName();
        if (!packName.isEmpty()) {
            out.addProperty("irisShaderPack", packName);
        }
        out.addProperty("skippedUnsafeCount", SKIPPED_UNSAFE_COUNT.get());
        out.addProperty("delegatedToEngineBCount", DELEGATED_ENGINE_B_COUNT.get());
        out.addProperty("reason", describeGateReason(
                irisShadersActive, sodiumLoaded, renderingLevel, renderingShadowPass, gpuOffscreenAvailable));
        String lastReason = lastSkipReason;
        if (lastReason != null && !lastReason.isEmpty()) {
            out.addProperty("lastSkipReason", lastReason);
        }
        return out;
    }

    /**
     * Detects the active MC 26.4 RenderPearl graphics backend (e.g. {@code "Vulkan"},
     * {@code "OpenGL"}, or {@code "unknown"}) using {@link RenderSystem#tryGetDevice()} with a
     * reflective Iris {@code GraphicsBackend} fallback. Never issues raw GL/Vulkan calls.
     */
    public static String detectGraphicsBackend() {
        try {
            GpuDevice device = RenderSystem.tryGetDevice();
            if (device != null) {
                DeviceInfo info = device.getDeviceInfo();
                if (info != null && info.backendName() != null && !info.backendName().isBlank()) {
                    return info.backendName();
                }
            }
        } catch (Throwable ignored) {
            // Fall through to optional Iris GraphicsBackend probe.
        }

        IrisProbe probe = getOrInitIrisProbe();
        if (probe.present) {
            try {
                if (probe.isVulkan != null && Boolean.TRUE.equals(probe.isVulkan.invoke(null))) {
                    return "Vulkan";
                }
                if (probe.isOpenGL != null && Boolean.TRUE.equals(probe.isOpenGL.invoke(null))) {
                    return "OpenGL";
                }
            } catch (Throwable ignored) {
                // Diagnostic only.
            }
        }
        return "unknown";
    }

    /** Returns the recommended client POV engine identifier for the current environment. */
    public static String getRecommendedEngine() {
        return ENGINE_CLIENT_TEXTURED_RAYMARCH;
    }

    /** Returns the currently loaded Iris shader pack name, or {@code ""} if unavailable. */
    public static String getIrisShaderPackName() {
        IrisProbe probe = getOrInitIrisProbe();
        if (!probe.present || probe.getCurrentPackName == null) {
            return "";
        }
        try {
            Object value = probe.getCurrentPackName.invoke(null);
            return value != null ? value.toString() : "";
        } catch (Throwable ignored) {
            return "";
        }
    }

    static boolean evaluateGpuOffscreenSafe(
            boolean irisShadersActive,
            boolean sodiumLoaded,
            boolean renderSystemRenderingLevel,
            boolean irisRenderingShadowPass,
            boolean irisImmediateRenderingLevel,
            boolean inPovCapture
    ) {
        return !inPovCapture
                && !irisShadersActive
                && !sodiumLoaded
                && !renderSystemRenderingLevel
                && !irisRenderingShadowPass
                && !irisImmediateRenderingLevel;
    }

    private static boolean isRenderSystemRenderingLevel() {
        try {
            return RenderSystem.isRenderingLevel;
        } catch (Throwable t) {
            return true;
        }
    }

    private static boolean isIrisRenderingShadowPass() {
        IrisProbe probe = getOrInitIrisProbe();
        if (!probe.present || probe.isRenderingShadowPass == null) {
            return false;
        }
        try {
            Object api = resolveIrisApiInstance(probe);
            if (api == null) {
                return true;
            }
            return Boolean.TRUE.equals(probe.isRenderingShadowPass.invoke(api));
        } catch (Throwable t) {
            logIrisProbeErrorOnce("Unexpected error probing Iris shadow pass; failing closed", t);
            return true;
        }
    }

    private static boolean isIrisImmediateRenderingLevel() {
        IrisProbe probe = getOrInitIrisProbe();
        if (!probe.present || probe.immediateRenderingLevel == null) {
            return false;
        }
        try {
            return probe.immediateRenderingLevel.getBoolean(null);
        } catch (Throwable t) {
            logIrisProbeErrorOnce("Unexpected error probing Iris ImmediateState.isRenderingLevel; failing closed", t);
            return true;
        }
    }

    private static Object resolveIrisApiInstance(IrisProbe probe) throws ReflectiveOperationException {
        Object cached = probe.cachedApiInstance;
        if (cached != null) {
            return cached;
        }
        Object instance = probe.getInstance.invoke(null);
        if (instance != null) {
            probe.cachedApiInstance = instance;
        }
        return instance;
    }

    private static Object resolveIrisConfigInstance(IrisProbe probe, Object api) throws ReflectiveOperationException {
        Object cached = probe.cachedConfigInstance;
        if (cached != null) {
            return cached;
        }
        Object cfg = probe.getConfig.invoke(api);
        if (cfg != null) {
            probe.cachedConfigInstance = cfg;
        }
        return cfg;
    }

    private static IrisProbe getOrInitIrisProbe() {
        IrisProbe cached = irisProbeCache;
        if (cached != null) {
            return cached;
        }
        synchronized (PROBE_LOCK) {
            if (irisProbeCache != null) {
                return irisProbeCache;
            }
            IrisProbe initialized = initIrisProbe();
            irisProbeCache = initialized;
            return initialized;
        }
    }

    private static IrisProbe initIrisProbe() {
        Class<?> apiClass;
        try {
            apiClass = loadClassOptional(IRIS_API_CLASS);
        } catch (ClassNotFoundException e) {
            return IrisProbe.absent();
        } catch (Throwable t) {
            logIrisProbeErrorOnce("Unexpected error loading IrisApi class; failing closed", t);
            return IrisProbe.broken();
        }

        try {
            Method getInstance = apiClass.getMethod("getInstance");
            Method isShaderPackInUse = apiClass.getMethod("isShaderPackInUse");
            Method getConfig = apiClass.getMethod("getConfig");
            Method isRenderingShadowPass = findOptionalMethod(apiClass, "isRenderingShadowPass");

            Method areShadersEnabled = null;
            try {
                Class<?> cfgClass = loadClassOptional(IRIS_API_CONFIG_CLASS);
                areShadersEnabled = cfgClass.getMethod("areShadersEnabled");
            } catch (Throwable ignored) {
                // Will be resolved lazily from cfg.getClass() on first invocation.
            }

            Method isFallback = null;
            Method getCurrentPackName = null;
            try {
                Class<?> irisClass = loadClassOptional(IRIS_MAIN_CLASS);
                isFallback = findOptionalMethod(irisClass, "isFallback");
                getCurrentPackName = findOptionalMethod(irisClass, "getCurrentPackName");
            } catch (Throwable ignored) {
                // If shaders are enabled in config and isFallback is missing, probe fails closed.
            }

            Field immediateRenderingLevel = null;
            try {
                Class<?> immClass = loadClassOptional(IRIS_IMMEDIATE_STATE_CLASS);
                immediateRenderingLevel = immClass.getField("isRenderingLevel");
            } catch (Throwable ignored) {
                // Optional internal re-entrancy guard.
            }

            Method isVulkan = null;
            Method isOpenGL = null;
            try {
                Class<?> backendClass = loadClassOptional(IRIS_GRAPHICS_BACKEND_CLASS);
                isVulkan = findOptionalMethod(backendClass, "isVulkan");
                isOpenGL = findOptionalMethod(backendClass, "isOpenGL");
            } catch (Throwable ignored) {
                // Optional diagnostic fallback.
            }

            return new IrisProbe(
                    true,
                    false,
                    getInstance,
                    isShaderPackInUse,
                    isRenderingShadowPass,
                    getConfig,
                    areShadersEnabled,
                    isFallback,
                    getCurrentPackName,
                    immediateRenderingLevel,
                    isVulkan,
                    isOpenGL
            );
        } catch (Throwable t) {
            logIrisProbeErrorOnce("Failed to bind IrisApi reflection handles; failing closed", t);
            return IrisProbe.broken();
        }
    }

    private static Class<?> loadClassOptional(String className) throws ClassNotFoundException {
        ClassLoader cl = AzyOffscreenGpuPovRenderer.class.getClassLoader();
        try {
            return Class.forName(className, false, cl);
        } catch (ClassNotFoundException firstMiss) {
            ClassLoader tccl = Thread.currentThread().getContextClassLoader();
            if (tccl != null && tccl != cl) {
                return Class.forName(className, false, tccl);
            }
            throw firstMiss;
        }
    }

    private static Method findOptionalMethod(Class<?> owner, String name) {
        try {
            return owner.getMethod(name);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static String describeGateReason(
            boolean irisShadersActive,
            boolean sodiumLoaded,
            boolean renderingLevel,
            boolean renderingShadowPass,
            boolean gpuOffscreenAvailable
    ) {
        if (irisShadersActive && sodiumLoaded) {
            return "iris_shaders_active_and_sodium_loaded_routing_to_engine_b";
        }
        if (irisShadersActive) {
            return "iris_shaders_active_routing_to_engine_b";
        }
        if (sodiumLoaded) {
            return "sodium_loaded_routing_to_engine_b";
        }
        if (renderingShadowPass) {
            return "iris_shadow_pass_active_routing_to_engine_b";
        }
        if (renderingLevel) {
            return "render_level_reentrancy_blocked_routing_to_engine_b";
        }
        if (!gpuOffscreenAvailable) {
            return "engine_b_primary_no_offscreen_target_redirect";
        }
        return "gpu_offscreen_ready";
    }

    private static void logIrisProbeErrorOnce(String message, Throwable t) {
        if (LOGGED_IRIS_PROBE_ERROR.compareAndSet(false, true)) {
            LOG.warn("{}: {}", message, t.toString());
        }
    }

    private static final class IrisProbe {
        final boolean present;
        final boolean probeBroken;
        final Method getInstance;
        final Method isShaderPackInUse;
        final Method isRenderingShadowPass;
        final Method getConfig;
        final Method areShadersEnabled;
        final Method isFallback;
        final Method getCurrentPackName;
        final Field immediateRenderingLevel;
        final Method isVulkan;
        final Method isOpenGL;
        volatile Object cachedApiInstance;
        volatile Object cachedConfigInstance;

        IrisProbe(
                boolean present,
                boolean probeBroken,
                Method getInstance,
                Method isShaderPackInUse,
                Method isRenderingShadowPass,
                Method getConfig,
                Method areShadersEnabled,
                Method isFallback,
                Method getCurrentPackName,
                Field immediateRenderingLevel,
                Method isVulkan,
                Method isOpenGL
        ) {
            this.present = present;
            this.probeBroken = probeBroken;
            this.getInstance = getInstance;
            this.isShaderPackInUse = isShaderPackInUse;
            this.isRenderingShadowPass = isRenderingShadowPass;
            this.getConfig = getConfig;
            this.areShadersEnabled = areShadersEnabled;
            this.isFallback = isFallback;
            this.getCurrentPackName = getCurrentPackName;
            this.immediateRenderingLevel = immediateRenderingLevel;
            this.isVulkan = isVulkan;
            this.isOpenGL = isOpenGL;
        }

        static IrisProbe absent() {
            return new IrisProbe(false, false, null, null, null, null, null, null, null, null, null, null);
        }

        static IrisProbe broken() {
            return new IrisProbe(true, true, null, null, null, null, null, null, null, null, null, null);
        }
    }
}
