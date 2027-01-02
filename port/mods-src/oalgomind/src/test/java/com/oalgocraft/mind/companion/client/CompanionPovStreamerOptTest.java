package com.oalgocraft.mind.companion.client;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.client.AzyOffscreenGpuPovRenderer.CapturedPovImage;
import com.oalgocraft.mind.companion.client.CompanionClientBridge.CompanionRosterEntry;
import com.oalgocraft.mind.companion.client.CompanionClientPovStreamer.CaptureDecision;
import com.oalgocraft.mind.companion.client.CompanionClientPovStreamer.PovStreamStatus;
import com.oalgocraft.mind.companion.client.CompanionClientPovStreamer.StaticSceneTracker;
import com.oalgocraft.mind.companion.client.CompanionPovCapture.ClientCaptureSnapshot;
import com.oalgocraft.mind.companion.client.CompanionPovHudPreview.HudLayoutCache;
import java.lang.management.ManagementFactory;
import java.util.Base64;
import java.util.UUID;
import java.util.function.ToIntFunction;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Unit tests for Wave 14 POV streamer optimizations: adaptive static-scene skipping with periodic
 * keepalive keyframes, crisp zero-GC HUD layout caching, off-client-thread capture JSON/Base64
 * assembly, short-circuited GPU safety probes, and single-target zero-GC render guard fast paths.
 */
class CompanionPovStreamerOptTest {
    private static final UUID AZY_UUID = UUID.fromString("aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee");
    private static final UUID OTHER_UUID = UUID.fromString("11111111-2222-4333-8444-555555555555");

    @BeforeEach
    void setUp() {
        CompanionClientPovStreamer.resetClientState();
        CompanionPovHudPreview.resetState();
        CompanionPovRenderGuard.clearAll();
    }

    @AfterEach
    void tearDown() {
        CompanionClientPovStreamer.resetClientState();
        CompanionPovHudPreview.resetState();
        CompanionPovRenderGuard.clearAll();
    }

    private static byte[] makeJpeg(int len, int seed) {
        byte[] bytes = new byte[len];
        bytes[0] = (byte) 0xFF;
        bytes[1] = (byte) 0xD8;
        bytes[2] = (byte) 0xFF;
        bytes[3] = (byte) 0xE0;
        for (int i = 4; i < len - 2; i++) {
            bytes[i] = (byte) ((i * 29 + seed) & 0xFF);
        }
        bytes[len - 2] = (byte) 0xFF;
        bytes[len - 1] = (byte) 0xD9;
        return bytes;
    }

    private static final com.sun.management.ThreadMXBean SUN_THREAD_BEAN = resolveSunThreadBean();

    private static com.sun.management.ThreadMXBean resolveSunThreadBean() {
        var bean = ManagementFactory.getThreadMXBean();
        if (bean instanceof com.sun.management.ThreadMXBean sunBean && sunBean.isThreadAllocatedMemorySupported()) {
            sunBean.setThreadAllocatedMemoryEnabled(true);
            return sunBean;
        }
        return null;
    }

    private static long currentThreadAllocatedBytes() {
        return SUN_THREAD_BEAN != null ? SUN_THREAD_BEAN.getCurrentThreadAllocatedBytes() : -1L;
    }

    @Test
    void staticSceneTrackerSkipsUnchangedSceneAndEmitsPeriodicKeepaliveKeyframes() {
        StaticSceneTracker tracker = new StaticSceneTracker();
        long t0 = 100_000L;
        long keepaliveMs = 6_000L;
        int dimHash = "minecraft:overworld".hashCode();
        long sceneHash = 0x1234_5678_9ABC_DEF0L;

        // First evaluation must always capture
        assertEquals(CaptureDecision.CAPTURE_INITIAL, tracker.evaluate(
                AZY_UUID, dimHash, 10.0, 64.5, -20.0, 90.0f, -5.0f,
                640, 360, 0.78f, sceneHash, t0, keepaliveMs));

        // Commit initial capture
        tracker.commit(AZY_UUID, dimHash, 10.0, 64.5, -20.0, 90.0f, -5.0f,
                640, 360, 0.78f, sceneHash, t0);
        assertTrue(tracker.hasBaseline());

        // Identical pose & scene within keepalive window -> SKIP_STATIC
        assertEquals(CaptureDecision.SKIP_STATIC, tracker.evaluate(
                AZY_UUID, dimHash, 10.0, 64.5, -20.0, 90.0f, -5.0f,
                640, 360, 0.78f, sceneHash, t0 + 2_000L, keepaliveMs));

        // Sub-quantum micro jitter (< 0.01 blocks, < 0.1 deg) -> still SKIP_STATIC
        assertEquals(CaptureDecision.SKIP_STATIC, tracker.evaluate(
                AZY_UUID, dimHash, 10.004, 64.503, -20.002, 90.05f, -5.05f,
                640, 360, 0.78f, sceneHash, t0 + 4_000L, keepaliveMs));

        // Slight real movement (0.05 blocks) -> CAPTURE_POSE_CHANGED
        assertEquals(CaptureDecision.CAPTURE_POSE_CHANGED, tracker.evaluate(
                AZY_UUID, dimHash, 10.05, 64.5, -20.0, 90.0f, -5.0f,
                640, 360, 0.78f, sceneHash, t0 + 2_500L, keepaliveMs));

        // Slight head turn (0.5 deg) -> CAPTURE_POSE_CHANGED
        assertEquals(CaptureDecision.CAPTURE_POSE_CHANGED, tracker.evaluate(
                AZY_UUID, dimHash, 10.0, 64.5, -20.0, 90.5f, -5.0f,
                640, 360, 0.78f, sceneHash, t0 + 2_500L, keepaliveMs));

        // Scene hash change (e.g. player moved / block placed / torch lit) -> CAPTURE_SCENE_CHANGED
        assertEquals(CaptureDecision.CAPTURE_SCENE_CHANGED, tracker.evaluate(
                AZY_UUID, dimHash, 10.0, 64.5, -20.0, 90.0f, -5.0f,
                640, 360, 0.78f, sceneHash ^ 1L, t0 + 2_500L, keepaliveMs));

        // Resolution / quality / dimension / companion change -> CAPTURE_CONFIG_CHANGED
        assertEquals(CaptureDecision.CAPTURE_CONFIG_CHANGED, tracker.evaluate(
                AZY_UUID, dimHash, 10.0, 64.5, -20.0, 90.0f, -5.0f,
                320, 180, 0.78f, sceneHash, t0 + 2_500L, keepaliveMs));
        assertEquals(CaptureDecision.CAPTURE_CONFIG_CHANGED, tracker.evaluate(
                OTHER_UUID, dimHash, 10.0, 64.5, -20.0, 90.0f, -5.0f,
                640, 360, 0.78f, sceneHash, t0 + 2_500L, keepaliveMs));
        assertEquals(CaptureDecision.CAPTURE_CONFIG_CHANGED, tracker.evaluate(
                AZY_UUID, "minecraft:the_nether".hashCode(), 10.0, 64.5, -20.0, 90.0f, -5.0f,
                640, 360, 0.78f, sceneHash, t0 + 2_500L, keepaliveMs));

        // Unchanged pose & scene at keepalive boundary -> CAPTURE_KEEPALIVE_KEYFRAME
        assertEquals(CaptureDecision.CAPTURE_KEEPALIVE_KEYFRAME, tracker.evaluate(
                AZY_UUID, dimHash, 10.0, 64.5, -20.0, 90.0f, -5.0f,
                640, 360, 0.78f, sceneHash, t0 + keepaliveMs, keepaliveMs));

        // Committing the keepalive resets timer so next tick skips again
        tracker.commit(AZY_UUID, dimHash, 10.0, 64.5, -20.0, 90.0f, -5.0f,
                640, 360, 0.78f, sceneHash, t0 + keepaliveMs);
        assertEquals(CaptureDecision.SKIP_STATIC, tracker.evaluate(
                AZY_UUID, dimHash, 10.0, 64.5, -20.0, 90.0f, -5.0f,
                640, 360, 0.78f, sceneHash, t0 + keepaliveMs + 2_000L, keepaliveMs));

        // Reset restores CAPTURE_INITIAL
        tracker.reset();
        assertFalse(tracker.hasBaseline());
        assertEquals(CaptureDecision.CAPTURE_INITIAL, tracker.evaluate(
                AZY_UUID, dimHash, 10.0, 64.5, -20.0, 90.0f, -5.0f,
                640, 360, 0.78f, sceneHash, t0 + keepaliveMs + 3_000L, keepaliveMs));
    }

    @Test
    void staticSceneTrackerHandlesYawWraparoundAndZeroAllocSteadyState() {
        StaticSceneTracker tracker = new StaticSceneTracker();
        int dimHash = 42;
        long sceneHash = 0x55AA_33CC_77EE_1199L;
        tracker.commit(AZY_UUID, dimHash, 0.0, 64.0, 0.0, -180.0f, 0.0f,
                640, 360, 0.78f, sceneHash, 1_000L);

        // -180 deg and +180 deg and +540 deg are identical gaze directions
        assertEquals(CaptureDecision.SKIP_STATIC, tracker.evaluate(
                AZY_UUID, dimHash, 0.0, 64.0, 0.0, 180.0f, 0.0f,
                640, 360, 0.78f, sceneHash, 2_000L, 6_000L));
        assertEquals(CaptureDecision.SKIP_STATIC, tracker.evaluate(
                AZY_UUID, dimHash, 0.0, 64.0, 0.0, 540.0f, 0.0f,
                640, 360, 0.78f, sceneHash, 2_500L, 6_000L));

        // Warm up JIT past C2 threshold then assert 0 B allocated over 10,000 static evaluations
        for (int i = 0; i < 15_000; i++) {
            tracker.evaluate(AZY_UUID, dimHash, 0.0, 64.0, 0.0, 180.0f, 0.0f,
                    640, 360, 0.78f, sceneHash, 3_000L, 6_000L);
        }
        currentThreadAllocatedBytes();
        long before = currentThreadAllocatedBytes();
        int skipCount = 0;
        for (int i = 0; i < 10_000; i++) {
            if (tracker.evaluate(AZY_UUID, dimHash, 0.0, 64.0, 0.0, 180.0f, 0.0f,
                    640, 360, 0.78f, sceneHash, 3_000L, 6_000L) == CaptureDecision.SKIP_STATIC) {
                skipCount++;
            }
        }
        long after = currentThreadAllocatedBytes();
        assertEquals(10_000, skipCount);
        if (before >= 0L && after >= 0L) {
            assertEquals(0L, after - before, "Steady-state StaticSceneTracker.evaluate must allocate 0 bytes");
        }
    }

    @Test
    void keepaliveIntervalBoundsAndContentHashSensitivity() {
        assertEquals(6_000L, CompanionClientPovStreamer.computeKeepaliveIntervalMs(1.0f));
        assertEquals(8_000L, CompanionClientPovStreamer.computeKeepaliveIntervalMs(0.5f));
        assertEquals(15_000L, CompanionClientPovStreamer.computeKeepaliveIntervalMs(0.1f));

        byte[] frameA = makeJpeg(8_192, 1);
        byte[] frameB = makeJpeg(8_192, 2);
        assertEquals(
                CompanionClientPovStreamer.computeFastFrameContentHash(frameA),
                CompanionClientPovStreamer.computeFastFrameContentHash(frameA.clone())
        );
        assertNotEquals(
                CompanionClientPovStreamer.computeFastFrameContentHash(frameA),
                CompanionClientPovStreamer.computeFastFrameContentHash(frameB)
        );
        assertEquals(0L, CompanionClientPovStreamer.computeFastFrameContentHash(null));
        assertEquals(0L, CompanionClientPovStreamer.computeFastFrameContentHash(new byte[0]));
    }

    @Test
    void hudPreviewLabelCachingTruncationAndZeroGcSteadyState() {
        // Engine label fast paths return canonical constants
        assertSame(
                CompanionPovHudPreview.formatEngineLabel(AzyOffscreenGpuPovRenderer.ENGINE_CLIENT_TEXTURED_RAYMARCH),
                CompanionPovHudPreview.formatEngineLabel(AzyOffscreenGpuPovRenderer.ENGINE_CLIENT_TEXTURED_RAYMARCH)
        );
        assertEquals("Engine B", CompanionPovHudPreview.formatEngineLabel(AzyOffscreenGpuPovRenderer.ENGINE_CLIENT_TEXTURED_RAYMARCH));
        assertEquals("Engine A", CompanionPovHudPreview.formatEngineLabel(AzyOffscreenGpuPovRenderer.ENGINE_GPU_OFFSCREEN));
        assertEquals("Engine C", CompanionPovHudPreview.formatEngineLabel("server_dda_rgb"));
        assertEquals("Engine C", CompanionPovHudPreview.formatEngineLabel("  SERVER_DDA_RGB "));
        assertEquals("POV", CompanionPovHudPreview.formatEngineLabel("   "));

        // Pre-cached FPS & age tables return identical string references (zero String.format alloc)
        PovStreamStatus liveStatus = new PovStreamStatus(
                true, false, AZY_UUID.toString(), "Azy",
                AzyOffscreenGpuPovRenderer.ENGINE_CLIENT_TEXTURED_RAYMARCH,
                640, 360, 11, 50_000L, 0.5f, 10L, 10L
        );
        assertEquals("0.5 FPS", CompanionPovHudPreview.formatRightMeta(liveStatus, 51_000L));
        assertSame(
                CompanionPovHudPreview.formatRightMeta(liveStatus, 51_000L),
                CompanionPovHudPreview.formatRightMeta(liveStatus, 52_000L)
        );

        PovStreamStatus recentStatus = new PovStreamStatus(
                false, false, AZY_UUID.toString(), "Azy",
                AzyOffscreenGpuPovRenderer.ENGINE_CLIENT_TEXTURED_RAYMARCH,
                640, 360, 14, 50_000L, 0.0f, 1L, 1L
        );
        assertEquals("3s ago", CompanionPovHudPreview.formatRightMeta(recentStatus, 53_500L));
        assertSame(
                CompanionPovHudPreview.formatRightMeta(recentStatus, 53_100L),
                CompanionPovHudPreview.formatRightMeta(recentStatus, 53_900L)
        );
        assertEquals("Engine B \u2022 640x360 \u2022 14ms", CompanionPovHudPreview.formatTelemetryLine(recentStatus));

        // O(log N) binary-search truncation
        ToIntFunction<String> monoWidth = s -> s.length() * 6;
        assertEquals("Hello", CompanionPovHudPreview.truncateWithMeasurer("Hello", 30, monoWidth));
        assertEquals("He...", CompanionPovHudPreview.truncateWithMeasurer("HelloWorld", 30, monoWidth));
        assertEquals("...", CompanionPovHudPreview.truncateWithMeasurer("HelloWorld", 18, monoWidth));
        assertEquals("", CompanionPovHudPreview.truncateWithMeasurer("", 30, monoWidth));

        // Layout cache hit / invalidation + strict 0-byte steady-state GC assertion
        HudLayoutCache cache = new HudLayoutCache();
        Object fontIdentity = new Object();
        assertTrue(CompanionPovHudPreview.updateLayoutCache(cache, liveStatus, 51_000L, fontIdentity, 1920, monoWidth));
        assertFalse(CompanionPovHudPreview.updateLayoutCache(cache, liveStatus, 51_500L, fontIdentity, 1920, monoWidth));
        // Screen resize invalidates
        assertTrue(CompanionPovHudPreview.updateLayoutCache(cache, liveStatus, 51_600L, fontIdentity, 1280, monoWidth));
        assertFalse(CompanionPovHudPreview.updateLayoutCache(cache, liveStatus, 51_700L, fontIdentity, 1280, monoWidth));
        // One-shot recent frame invalidates only when age second ticks
        assertTrue(CompanionPovHudPreview.updateLayoutCache(cache, recentStatus, 51_100L, fontIdentity, 1280, monoWidth));
        assertEquals("1s ago", cache.rightMeta);
        assertFalse(CompanionPovHudPreview.updateLayoutCache(cache, recentStatus, 51_900L, fontIdentity, 1280, monoWidth));
        assertTrue(CompanionPovHudPreview.updateLayoutCache(cache, recentStatus, 52_050L, fontIdentity, 1280, monoWidth));
        assertEquals("2s ago", cache.rightMeta);

        // Warm up JIT (past C2 threshold) and assert 0 B allocated over 50,000 steady-state HUD frames
        for (int i = 0; i < 15_000; i++) {
            CompanionPovHudPreview.updateLayoutCache(cache, liveStatus, 55_000L + i, fontIdentity, 1280, monoWidth);
        }
        currentThreadAllocatedBytes();
        long before = currentThreadAllocatedBytes();
        int hits = 0;
        for (int i = 0; i < 50_000; i++) {
            if (!CompanionPovHudPreview.updateLayoutCache(cache, liveStatus, 60_000L + i, fontIdentity, 1280, monoWidth)) {
                hits++;
            }
        }
        long after = currentThreadAllocatedBytes();
        assertEquals(50_000, hits);
        if (before >= 0L && after >= 0L) {
            assertEquals(0L, after - before, "Steady-state CompanionPovHudPreview layout lookup must allocate 0 bytes");
        }
    }

    @Test
    void povCaptureBuildsIdenticalJsonOffClientThread() {
        byte[] jpeg = makeJpeg(512, 13);
        CapturedPovImage img = new CapturedPovImage(
                640, 360, jpeg, AzyOffscreenGpuPovRenderer.ENGINE_CLIENT_TEXTURED_RAYMARCH, 9, 45.0f, -8.5f
        );
        ClientCaptureSnapshot snap = new ClientCaptureSnapshot(
                true, true, null, img,
                AZY_UUID.toString(), "Azy",
                1.0, 64.0, 2.0,
                1.0, 65.62, 2.0,
                45.0f, -8.5f,
                "minecraft:overworld"
        );
        CompanionRosterEntry roster = new CompanionRosterEntry(
                AZY_UUID.toString(), "Azy", "companion", "antigravity", true, "hybrid",
                "idle", "idle", 200.0f, 200.0f, 20, 4.0,
                0.0, 64.0, 0.0, 0.0f, 0.0f,
                "minecraft:overworld", false, false, "", "Owner"
        );

        JsonObject withB64 = CompanionPovCapture.buildResponseJson(snap, roster, true);
        assertTrue(withB64.get("ok").getAsBoolean());
        assertEquals("client_pov", withB64.get("mode").getAsString());
        assertEquals(640, withB64.get("width").getAsInt());
        assertEquals(360, withB64.get("height").getAsInt());
        assertEquals(512, withB64.get("bytes").getAsInt());
        assertEquals(9, withB64.get("captureMs").getAsInt());
        assertTrue(withB64.has("base64"));
        assertArrayEquals(jpeg, Base64.getDecoder().decode(withB64.get("base64").getAsString()));
        assertTrue(withB64.has("diagnostics"));
        assertEquals("minecraft:overworld", withB64.getAsJsonObject("pose").get("dimension").getAsString());

        JsonObject withoutB64 = CompanionPovCapture.buildResponseJson(snap, roster, false);
        assertTrue(withoutB64.get("ok").getAsBoolean());
        assertFalse(withoutB64.has("base64"));

        JsonObject failure = CompanionPovCapture.buildResponseJson(
                ClientCaptureSnapshot.failure(false, "not loaded"), roster, true);
        assertTrue(failure.get("ok").getAsBoolean());
        assertEquals("fallback_metadata", failure.get("mode").getAsString());
        assertFalse(failure.get("foundOnClient").getAsBoolean());
        assertEquals("not loaded", failure.get("reason").getAsString());

        assertEquals(0.78f, CompanionPovCapture.normalizeQualityOption(78.0), 0.001f);
        assertEquals(AzyClientTexturedPovRenderer.DEFAULT_QUALITY,
                CompanionPovCapture.normalizeQualityOption(Double.NaN), 0.001f);
    }

    @Test
    void offscreenGpuProbeAndRenderGuardSingleTargetFastPathAreZeroGc() {
        assertEquals(
                AzyOffscreenGpuPovRenderer.ENGINE_CLIENT_TEXTURED_RAYMARCH,
                AzyOffscreenGpuPovRenderer.getRecommendedEngine()
        );
        assertTrue(AzyOffscreenGpuPovRenderer.evaluateGpuOffscreenSafe(false, false, false, false, false, false));
        assertFalse(AzyOffscreenGpuPovRenderer.evaluateGpuOffscreenSafe(false, true, false, false, false, false));
        assertFalse(AzyOffscreenGpuPovRenderer.evaluateGpuOffscreenSafe(true, false, false, false, false, false));
        assertFalse(AzyOffscreenGpuPovRenderer.evaluateGpuOffscreenSafe(false, false, true, false, false, false));

        CapturedPovImage emptyImg = new CapturedPovImage(640, 360, null, null, -5, 0f, 0f);
        assertFalse(emptyImg.isValidJpeg());
        assertEquals(0, emptyImg.jpegBytes().length);
        assertEquals(0, emptyImg.captureMs());

        // Single-target fast path in CompanionPovRenderGuard must allocate 0 bytes on hot checks
        try (CompanionPovRenderGuard.Scope ignored = CompanionPovRenderGuard.suppressEntity(AZY_UUID)) {
            assertTrue(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
            assertFalse(CompanionPovRenderGuard.shouldHideEntity(OTHER_UUID));

            for (int i = 0; i < 15_000; i++) {
                CompanionPovRenderGuard.shouldHideEntity(AZY_UUID);
                CompanionPovRenderGuard.shouldHideEntity(OTHER_UUID);
            }
            currentThreadAllocatedBytes();
            long before = currentThreadAllocatedBytes();
            int hidden = 0;
            int visible = 0;
            for (int i = 0; i < 50_000; i++) {
                if (CompanionPovRenderGuard.shouldHideEntity(AZY_UUID)) {
                    hidden++;
                }
                if (!CompanionPovRenderGuard.shouldHideEntity(OTHER_UUID)) {
                    visible++;
                }
            }
            long after = currentThreadAllocatedBytes();
            assertEquals(50_000, hidden);
            assertEquals(50_000, visible);
            if (before >= 0L && after >= 0L) {
                assertEquals(0L, after - before,
                        "Single-target CompanionPovRenderGuard.shouldHideEntity must allocate 0 bytes");
            }
        }
        assertFalse(CompanionPovRenderGuard.isAnySuppressed());
    }
}
