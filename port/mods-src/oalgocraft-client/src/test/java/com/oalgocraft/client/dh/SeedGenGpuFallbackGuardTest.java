package com.oalgocraft.client.dh;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.concurrent.atomic.AtomicInteger;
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

    public static final class FakeGlCapabilities {
        static boolean usable = true;
        static FakeGlCapabilities instance = null;

        public final int maxWorkGroupInvocations;
        public final String vendor;
        public final String renderer;
        public final String version;

        FakeGlCapabilities(int maxWorkGroupInvocations, String vendor, String renderer, String version) {
            this.maxWorkGroupInvocations = maxWorkGroupInvocations;
            this.vendor = vendor;
            this.renderer = renderer;
            this.version = version;
        }

        public static boolean openGlUsable() {
            return usable;
        }

        public static FakeGlCapabilities get() {
            return instance;
        }
    }

    @AfterEach
    void cleanup() {
        System.clearProperty("oalgocraft.seedgen.allowCpuFallback");
        FakeGlCapabilities.usable = true;
        FakeGlCapabilities.instance = null;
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
    void skipsAutoDisableOnVulkanZeroedLimitsAndMissingOpenGlContext() {
        // Missing / null instance
        FakeGlCapabilities.usable = true;
        FakeGlCapabilities.instance = null;
        assertFalse(SeedGenGpuFallbackGuard.isUsableOpenGlContext(FakeGlCapabilities.class));

        // Vulkan / no OpenGL context reported by openGlUsable()
        FakeGlCapabilities.usable = false;
        FakeGlCapabilities.instance = new FakeGlCapabilities(1024, "NVIDIA", "RTX 5090", "4.6");
        assertFalse(SeedGenGpuFallbackGuard.isUsableOpenGlContext(FakeGlCapabilities.class));

        // Vulkan misdetected as OpenGL 4.3 with zeroed compute limits (as seen on Blaze3D Vulkan)
        FakeGlCapabilities.usable = true;
        FakeGlCapabilities.instance = new FakeGlCapabilities(0, "unknown", "unknown", "unknown");
        assertFalse(SeedGenGpuFallbackGuard.isUsableOpenGlContext(FakeGlCapabilities.class));

        // Zero maxWorkGroupInvocations even with strings present
        FakeGlCapabilities.instance = new FakeGlCapabilities(0, "Intel", "UHD 630", "4.3");
        assertFalse(SeedGenGpuFallbackGuard.isUsableOpenGlContext(FakeGlCapabilities.class));

        // All-unknown strings even with non-zero invocations
        FakeGlCapabilities.instance = new FakeGlCapabilities(1024, "unknown", "unknown", "unknown");
        assertFalse(SeedGenGpuFallbackGuard.isUsableOpenGlContext(FakeGlCapabilities.class));

        // Genuine OpenGL context with real compute limits
        FakeGlCapabilities.instance = new FakeGlCapabilities(1024, "NVIDIA", "GTX 1060", "4.6.0");
        assertTrue(SeedGenGpuFallbackGuard.isUsableOpenGlContext(FakeGlCapabilities.class));
    }

    @Test
    void guardsOnlyGenuineOpenGlFailureOnEightOrFewerLogicalCpus() {
        AtomicInteger disables = new AtomicInteger();

        // > 8 logical CPUs: never auto-disable even with genuine OpenGL compute failure
        assertFalse(SeedGenGpuFallbackGuard.onGpuSelfTestResult(
                false, 12, () -> true, () -> { disables.incrementAndGet(); return true; }));
        assertFalse(SeedGenGpuFallbackGuard.onGpuSelfTestResult(
                false, 32, () -> true, () -> { disables.incrementAndGet(); return true; }));
        assertEquals(0, disables.get());

        // <= 8 logical CPUs on Vulkan / missing GL context: never auto-disable
        assertFalse(SeedGenGpuFallbackGuard.onGpuSelfTestResult(
                false, 4, () -> false, () -> { disables.incrementAndGet(); return true; }));
        assertFalse(SeedGenGpuFallbackGuard.onGpuSelfTestResult(
                false, 8, () -> false, () -> { disables.incrementAndGet(); return true; }));
        assertEquals(0, disables.get());

        // <= 8 logical CPUs with genuine OpenGL failure: disables once, then idempotent
        assertTrue(SeedGenGpuFallbackGuard.onGpuSelfTestResult(
                false, 8, () -> true, () -> { disables.incrementAndGet(); return true; }));
        assertFalse(SeedGenGpuFallbackGuard.onGpuSelfTestResult(
                false, 4, () -> true, () -> { disables.incrementAndGet(); return true; }));
        assertEquals(1, disables.get());
    }

    @Test
    void doesNothingWhenSelfTestPassesOrOverrideSet() {
        AtomicInteger disables = new AtomicInteger();
        assertFalse(SeedGenGpuFallbackGuard.onGpuSelfTestResult(true));
        assertFalse(SeedGenGpuFallbackGuard.onGpuSelfTestResult(
                true, 4, () -> true, () -> { disables.incrementAndGet(); return true; }));

        System.setProperty("oalgocraft.seedgen.allowCpuFallback", "true");
        assertTrue(SeedGenGpuFallbackGuard.isCpuFallbackAllowed());
        assertFalse(SeedGenGpuFallbackGuard.onGpuSelfTestResult(false));
        assertFalse(SeedGenGpuFallbackGuard.onGpuSelfTestResult(
                false, 4, () -> true, () -> { disables.incrementAndGet(); return true; }));
        assertEquals(0, disables.get());
    }

    public static final class FakeGpuSelfTest {
        private static volatile Boolean passed = null;

        static void reset() {
            passed = null;
        }

        static Boolean result() {
            return passed;
        }
    }

    @Test
    void seedGenEnabledDefaultsFalseWhenClassMissing() {
        assertFalse(SeedGenBiomeInitHelper.isSeedGenEnabled());
    }

    @Test
    void identifiesVulkanBackendNamesCaseInsensitively() {
        assertTrue(SeedGenGpuFallbackGuard.isVulkanBackendName("Vulkan"));
        assertTrue(SeedGenGpuFallbackGuard.isVulkanBackendName("vulkan"));
        assertTrue(SeedGenGpuFallbackGuard.isVulkanBackendName("RenderPearl Vulkan"));
        assertFalse(SeedGenGpuFallbackGuard.isVulkanBackendName("OpenGL"));
        assertFalse(SeedGenGpuFallbackGuard.isVulkanBackendName(""));
        assertFalse(SeedGenGpuFallbackGuard.isVulkanBackendName(null));
    }

    @Test
    void skipsSelfTestOnVulkanOrMissingOrZeroedUnknownGlCapsOnly() {
        // Explicit Vulkan backend skips even before GlCapabilities is initialized
        assertTrue(SeedGenGpuFallbackGuard.shouldSkipSelfTest(() -> true, () -> false));

        // Non-Vulkan with missing/unusable GL context skips
        FakeGlCapabilities.usable = false;
        FakeGlCapabilities.instance = null;
        assertTrue(SeedGenGpuFallbackGuard.isMissingOrZeroedUnknownGlCapabilities(FakeGlCapabilities.class));
        assertTrue(SeedGenGpuFallbackGuard.shouldSkipSelfTest(
                () -> false, () -> SeedGenGpuFallbackGuard.isMissingOrZeroedUnknownGlCapabilities(FakeGlCapabilities.class)));

        // Non-Vulkan before GlCapabilities.instance is populated must NOT skip
        FakeGlCapabilities.usable = true;
        FakeGlCapabilities.instance = null;
        assertFalse(SeedGenGpuFallbackGuard.isMissingOrZeroedUnknownGlCapabilities(FakeGlCapabilities.class));

        // Blaze3D Vulkan zeroed all-unknown GlCapabilities snapshot skips
        FakeGlCapabilities.instance = new FakeGlCapabilities(0, "unknown", "unknown", "unknown");
        assertTrue(SeedGenGpuFallbackGuard.isMissingOrZeroedUnknownGlCapabilities(FakeGlCapabilities.class));

        // Genuine old OpenGL GPU without compute shaders must NOT be skipped as Vulkan
        FakeGlCapabilities.instance = new FakeGlCapabilities(0, "Intel", "Intel UHD Graphics 630", "3.3.0");
        assertFalse(SeedGenGpuFallbackGuard.isMissingOrZeroedUnknownGlCapabilities(FakeGlCapabilities.class));

        // Genuine OpenGL GPU with compute support must NOT be skipped
        FakeGlCapabilities.instance = new FakeGlCapabilities(1024, "NVIDIA", "GTX 1060", "4.6.0");
        assertFalse(SeedGenGpuFallbackGuard.isMissingOrZeroedUnknownGlCapabilities(FakeGlCapabilities.class));

        // Null class safety
        assertFalse(SeedGenGpuFallbackGuard.isMissingOrZeroedUnknownGlCapabilities(null));
    }

    @Test
    void markSelfTestSkippedCachesFalseAndLogsOnce() {
        FakeGpuSelfTest.reset();
        try {
            assertTrue(SeedGenGpuFallbackGuard.markSelfTestSkipped(FakeGpuSelfTest.class));
            assertEquals(Boolean.FALSE, FakeGpuSelfTest.result());

            // Second call is idempotent (no duplicate log)
            assertFalse(SeedGenGpuFallbackGuard.markSelfTestSkipped(FakeGpuSelfTest.class));
            assertEquals(Boolean.FALSE, FakeGpuSelfTest.result());

            // Null class is tolerated safely
            assertFalse(SeedGenGpuFallbackGuard.markSelfTestSkipped(null));
        } finally {
            FakeGpuSelfTest.reset();
        }
    }
}
