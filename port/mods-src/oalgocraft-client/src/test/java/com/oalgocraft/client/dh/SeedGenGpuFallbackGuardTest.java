package com.oalgocraft.client.dh;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

class SeedGenGpuFallbackGuardTest {

    public static final class FakeSeedGenConfig {
        public boolean enabled = true;
        public boolean saved = false;

        public void save() {
            saved = true;
        }
    }

    @AfterEach
    void cleanup() {
        System.clearProperty("oalgocraft.seedgen.allowCpuFallback");
        SeedGenGpuFallbackGuard.resetForTest();
    }

    @Test
    void disablesEnabledConfigAndSaves() {
        FakeSeedGenConfig cfg = new FakeSeedGenConfig();
        assertTrue(SeedGenGpuFallbackGuard.disableConfigInstance(cfg));
        assertFalse(cfg.enabled);
        assertTrue(cfg.saved);

        // Idempotent when already disabled
        cfg.saved = false;
        assertFalse(SeedGenGpuFallbackGuard.disableConfigInstance(cfg));
        assertFalse(cfg.saved);
    }

    @Test
    void doesNothingWhenSelfTestPassesOrOverrideSet() {
        assertFalse(SeedGenGpuFallbackGuard.onGpuSelfTestResult(true));

        System.setProperty("oalgocraft.seedgen.allowCpuFallback", "true");
        assertTrue(SeedGenGpuFallbackGuard.isCpuFallbackAllowed());
        assertFalse(SeedGenGpuFallbackGuard.onGpuSelfTestResult(false));
    }

    @Test
    void seedGenEnabledDefaultsFalseWhenClassMissing() {
        assertFalse(SeedGenBiomeInitHelper.isSeedGenEnabled());
    }
}
