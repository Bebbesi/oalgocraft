package com.oalgocraft.client.dh;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.BooleanSupplier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Guards DistantHorizonsSeedGen's GPU compute self-test on Vulkan / non-OpenGL backends
 * and auto-disables SeedGen's client CPU fallback when its GPU compute self-test genuinely
 * fails on a real OpenGL context on low-core ({@code <= 8} logical CPU) systems (e.g. on
 * GTX 1060 / drivers without working compute shader execution).
 *
 * <p>Skips the GL compute self-test (with a clear INFO message instead of a misleading
 * failure log) when running on RenderPearl Vulkan or without a usable OpenGL context,
 * and skips auto-disable on systems with {@code > 8} logical CPUs.
 */
public final class SeedGenGpuFallbackGuard {
    private static final Logger LOGGER = LoggerFactory.getLogger(SeedGenGpuFallbackGuard.class);
    private static final String ALLOW_CPU_PROP = "oalgocraft.seedgen.allowCpuFallback";
    static final int LOW_CORE_GUARD_MAX_PROCESSORS = 8;
    private static final AtomicBoolean HANDLED = new AtomicBoolean(false);
    private static final AtomicBoolean SKIP_LOGGED = new AtomicBoolean(false);

    private SeedGenGpuFallbackGuard() {}

    public static boolean isCpuFallbackAllowed() {
        return Boolean.getBoolean(ALLOW_CPU_PROP);
    }

    /**
     * Returns {@code true} when SeedGen's OpenGL compute self-test should be short-circuited
     * because Vulkan or a non-OpenGL renderer is active (avoiding the misleading GL compute
     * self-test failure log).
     */
    public static boolean shouldSkipSelfTest() {
        return shouldSkipSelfTest(
                SeedGenGpuFallbackGuard::isVulkanBackendActive,
                SeedGenGpuFallbackGuard::hasMissingOrZeroedUnknownGlCapabilities);
    }

    static boolean shouldSkipSelfTest(
            BooleanSupplier vulkanBackendActive,
            BooleanSupplier missingOrZeroedUnknownGlCaps) {
        if (vulkanBackendActive.getAsBoolean()) {
            return true;
        }
        return missingOrZeroedUnknownGlCaps.getAsBoolean();
    }

    static boolean isVulkanBackendActive() {
        try {
            com.mojang.renderpearl.api.device.GpuDevice device =
                    com.mojang.blaze3d.systems.RenderSystem.tryGetDevice();
            if (device == null) {
                return false;
            }
            com.mojang.renderpearl.api.device.DeviceInfo info = device.getDeviceInfo();
            return info != null && isVulkanBackendName(info.backendName());
        } catch (LinkageError | RuntimeException ignored) {
            return false;
        }
    }

    static boolean isVulkanBackendName(String backendName) {
        return backendName != null && backendName.toLowerCase(Locale.ROOT).contains("vulkan");
    }

    static boolean hasMissingOrZeroedUnknownGlCapabilities() {
        try {
            Class<?> glCapsClass = Class.forName("mobius.seedrenderer.gpu.GlCapabilities");
            return isMissingOrZeroedUnknownGlCapabilities(glCapsClass);
        } catch (ClassNotFoundException ignored) {
            return false;
        } catch (Throwable t) {
            LOGGER.debug("[OalgoCraft] Could not inspect SeedGen GlCapabilities for Vulkan skip: {}", t.toString());
            return false;
        }
    }

    static boolean isMissingOrZeroedUnknownGlCapabilities(Class<?> glCapsClass) {
        if (glCapsClass == null) {
            return false;
        }
        if (!isOpenGlReportedUsable(glCapsClass)) {
            return true;
        }
        Object caps = readGlCapabilitiesInstance(glCapsClass);
        if (caps == null) {
            // Do not skip before GlCapabilities is initialized on non-Vulkan backends.
            return false;
        }
        try {
            int maxInvocations = readIntField(caps, "maxWorkGroupInvocations");
            if (maxInvocations > 0) {
                return false;
            }
            return hasAllUnknownStrings(caps);
        } catch (Throwable ignored) {
            return false;
        }
    }

    /**
     * Records a skipped self-test ({@code passed = Boolean.FALSE}) on {@code GpuSelfTest}
     * and logs an informational Vulkan skip message at most once.
     */
    public static boolean markSelfTestSkipped(Class<?> gpuSelfTestClass) {
        if (gpuSelfTestClass != null) {
            try {
                Field passedField = gpuSelfTestClass.getDeclaredField("passed");
                passedField.setAccessible(true);
                if (passedField.get(null) == null) {
                    passedField.set(null, Boolean.FALSE);
                }
            } catch (Throwable t) {
                LOGGER.debug("[OalgoCraft] Could not cache skipped state on GpuSelfTest: {}", t.toString());
            }
        }
        if (!SKIP_LOGGED.compareAndSet(false, true)) {
            return false;
        }
        LOGGER.info(
                "[OalgoCraft] SeedGen GPU: Vulkan / non-OpenGL backend active — skipping OpenGL compute self-test (staying on Distant Horizons' CPU mesher)");
        return true;
    }

    public static boolean onGpuSelfTestResult(boolean passed) {
        return onGpuSelfTestResult(
                passed,
                Runtime.getRuntime().availableProcessors(),
                SeedGenGpuFallbackGuard::hasUsableOpenGlContext,
                SeedGenGpuFallbackGuard::disableSeedGenConfig);
    }

    static boolean onGpuSelfTestResult(
            boolean passed,
            int availableProcessors,
            BooleanSupplier usableOpenGlContext,
            BooleanSupplier disableAction) {
        if (passed || isCpuFallbackAllowed()) {
            return false;
        }
        if (availableProcessors > LOW_CORE_GUARD_MAX_PROCESSORS) {
            LOGGER.debug(
                    "[OalgoCraft] SeedGen GPU self-test returned false on {}-thread CPU (> {}); keeping SeedGen config unchanged",
                    availableProcessors,
                    LOW_CORE_GUARD_MAX_PROCESSORS);
            return false;
        }
        if (!usableOpenGlContext.getAsBoolean()) {
            LOGGER.debug(
                    "[OalgoCraft] SeedGen GPU self-test returned false without usable OpenGL compute limits (Vulkan / missing GL context); keeping SeedGen config unchanged");
            return false;
        }
        if (!HANDLED.compareAndSet(false, true)) {
            return false;
        }
        return disableAction.getAsBoolean();
    }

    static boolean hasUsableOpenGlContext() {
        try {
            Class<?> glCapsClass = Class.forName("mobius.seedrenderer.gpu.GlCapabilities");
            return isUsableOpenGlContext(glCapsClass);
        } catch (ClassNotFoundException ignored) {
            return false;
        } catch (Throwable t) {
            LOGGER.debug("[OalgoCraft] Could not inspect SeedGen GlCapabilities: {}", t.toString());
            return false;
        }
    }

    static boolean isUsableOpenGlContext(Class<?> glCapsClass) {
        if (glCapsClass == null) {
            return false;
        }
        if (!isOpenGlReportedUsable(glCapsClass)) {
            return false;
        }

        Object caps = readGlCapabilitiesInstance(glCapsClass);
        if (caps == null) {
            return false;
        }
        try {
            int maxInvocations = readIntField(caps, "maxWorkGroupInvocations");
            if (maxInvocations <= 0) {
                return false;
            }
            if (hasAllUnknownStrings(caps)) {
                return false;
            }
            return true;
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean isOpenGlReportedUsable(Class<?> glCapsClass) {
        try {
            Method openGlUsable = glCapsClass.getMethod("openGlUsable");
            Object usable = openGlUsable.invoke(null);
            return usable instanceof Boolean b && b;
        } catch (NoSuchMethodException ignored) {
            // Fall through and inspect the capability snapshot directly.
            return true;
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean hasAllUnknownStrings(Object caps) {
        String vendor = readStringField(caps, "vendor");
        String renderer = readStringField(caps, "renderer");
        String version = readStringField(caps, "version");
        return isUnknownString(vendor) && isUnknownString(renderer) && isUnknownString(version);
    }

    private static Object readGlCapabilitiesInstance(Class<?> glCapsClass) {
        try {
            Field instanceField = glCapsClass.getDeclaredField("instance");
            instanceField.setAccessible(true);
            Object instance = instanceField.get(null);
            if (instance != null) {
                return instance;
            }
        } catch (Throwable ignored) {
        }
        try {
            Method getMethod = glCapsClass.getMethod("get");
            return getMethod.invoke(null);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static int readIntField(Object target, String name) throws ReflectiveOperationException {
        return target.getClass().getField(name).getInt(target);
    }

    private static String readStringField(Object target, String name) {
        try {
            Object val = target.getClass().getField(name).get(target);
            return val instanceof String s ? s : null;
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static boolean isUnknownString(String s) {
        return s == null || s.isEmpty() || "unknown".equalsIgnoreCase(s);
    }

    static boolean disableSeedGenConfig() {
        try {
            Class<?> cfgCls = Class.forName("mobius.seedrenderer.config.SeedGenConfig");
            Method getMethod = cfgCls.getMethod("get");
            Object cfg = getMethod.invoke(null);
            if (cfg == null) {
                return false;
            }
            return disableConfigInstance(cfg);
        } catch (ClassNotFoundException ignored) {
            return false;
        } catch (Throwable t) {
            LOGGER.debug("[OalgoCraft] Could not auto-disable SeedGen CPU fallback: {}", t.toString());
            return false;
        }
    }

    static boolean disableConfigInstance(Object cfg) {
        if (cfg == null) {
            return false;
        }
        try {
            Field enabledField = cfg.getClass().getField("enabled");
            boolean wasEnabled = enabledField.getBoolean(cfg);
            if (!wasEnabled) {
                return false;
            }
            enabledField.setBoolean(cfg, false);
            try {
                Method saveMethod = cfg.getClass().getMethod("save");
                saveMethod.invoke(cfg);
            } catch (Throwable ignored) {
            }
            LOGGER.info(
                    "[OalgoCraft] SeedGen GPU compute self-test failed; auto-disabled SeedGen client CPU fallback (set -D{}=true to override)",
                    ALLOW_CPU_PROP);
            return true;
        } catch (Throwable t) {
            LOGGER.debug("[OalgoCraft] Failed updating SeedGenConfig.enabled: {}", t.toString());
            return false;
        }
    }

    static void resetForTest() {
        HANDLED.set(false);
        SKIP_LOGGED.set(false);
    }
}
