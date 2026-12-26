package com.oalgocraft.client.dh;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.BooleanSupplier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Auto-disables DistantHorizonsSeedGen's client CPU fallback when its GPU compute
 * self-test genuinely fails on a real OpenGL context on low-core ({@code <= 8} logical CPU)
 * systems (e.g. on GTX 1060 / drivers without working compute shader execution).
 *
 * <p>Skips auto-disable on Vulkan / missing OpenGL contexts (zeroed {@code GlCapabilities}
 * limits or {@code openGlUsable() == false}) and on systems with {@code > 8} logical CPUs.
 */
public final class SeedGenGpuFallbackGuard {
    private static final Logger LOGGER = LoggerFactory.getLogger(SeedGenGpuFallbackGuard.class);
    private static final String ALLOW_CPU_PROP = "oalgocraft.seedgen.allowCpuFallback";
    static final int LOW_CORE_GUARD_MAX_PROCESSORS = 8;
    private static final AtomicBoolean HANDLED = new AtomicBoolean(false);

    private SeedGenGpuFallbackGuard() {}

    public static boolean isCpuFallbackAllowed() {
        return Boolean.getBoolean(ALLOW_CPU_PROP);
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
        try {
            Method openGlUsable = glCapsClass.getMethod("openGlUsable");
            Object usable = openGlUsable.invoke(null);
            if (!(usable instanceof Boolean b) || !b) {
                return false;
            }
        } catch (NoSuchMethodException ignored) {
            // Fall through and inspect the capability snapshot directly.
        } catch (Throwable ignored) {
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
            String vendor = readStringField(caps, "vendor");
            String renderer = readStringField(caps, "renderer");
            String version = readStringField(caps, "version");
            if (isUnknownString(vendor) && isUnknownString(renderer) && isUnknownString(version)) {
                return false;
            }
            return true;
        } catch (Throwable ignored) {
            return false;
        }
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
    }
}
