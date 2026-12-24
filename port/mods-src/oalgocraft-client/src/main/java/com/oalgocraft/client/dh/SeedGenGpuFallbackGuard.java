package com.oalgocraft.client.dh;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.concurrent.atomic.AtomicBoolean;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Auto-disables DistantHorizonsSeedGen's client CPU fallback when its GPU compute
 * self-test fails (e.g. on GTX 1060 / drivers without compute shader support),
 * preventing runaway CPU terrain generation on 4-core clients.
 */
public final class SeedGenGpuFallbackGuard {
    private static final Logger LOGGER = LoggerFactory.getLogger(SeedGenGpuFallbackGuard.class);
    private static final String ALLOW_CPU_PROP = "oalgocraft.seedgen.allowCpuFallback";
    private static final AtomicBoolean HANDLED = new AtomicBoolean(false);

    private SeedGenGpuFallbackGuard() {}

    public static boolean isCpuFallbackAllowed() {
        return Boolean.getBoolean(ALLOW_CPU_PROP);
    }

    public static boolean onGpuSelfTestResult(boolean passed) {
        if (passed || isCpuFallbackAllowed()) {
            return false;
        }
        if (!HANDLED.compareAndSet(false, true)) {
            return false;
        }
        return disableSeedGenConfig();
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
