package com.oalgocraft.client.skills;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.client.skills.anim.EnergyPulseSystem;
import com.oalgocraft.client.skills.anim.EnergyPulseSystem.BurstTier;
import com.oalgocraft.client.skills.anim.EnergyPulseSystem.EdgeFlowKind;
import com.oalgocraft.client.skills.anim.NodeGlowClock;
import com.oalgocraft.client.skills.anim.SpringCamera;
import com.oalgocraft.client.skills.anim.SpringCamera.Point2D;
import com.oalgocraft.client.skills.anim.StarfieldParallax;
import java.util.HashSet;
import java.util.Set;
import org.junit.jupiter.api.Test;

final class SkillsAnimTest {

    // -------------------------------------------------------------------------
    // SpringCamera
    // -------------------------------------------------------------------------

    @Test
    void springCameraConvergesSmoothlyWithoutOvershoot() {
        SpringCamera cam = new SpringCamera(0.0, 0.0, 0.65);
        cam.focusWorld(240.0, -180.0, 1.5);
        assertFalse(cam.isSettled());

        double prevDist = Double.POSITIVE_INFINITY;
        for (int i = 0; i < 240; i++) {
            cam.step(1.0 / 60.0);
            assertTrue(cam.getX() >= -1e-6 && cam.getX() <= 240.0 + 1e-6,
                    "Critically-damped pan X must not overshoot target, got " + cam.getX());
            assertTrue(cam.getY() <= 1e-6 && cam.getY() >= -180.0 - 1e-6,
                    "Critically-damped pan Y must not overshoot target, got " + cam.getY());
            double dist = Math.hypot(cam.getX() - 240.0, cam.getY() + 180.0);
            assertTrue(dist <= prevDist + 1e-6, "Distance to target must decrease monotonically");
            prevDist = dist;
        }

        assertTrue(cam.isSettled(), "SpringCamera should settle well within 4 seconds");
        assertEquals(240.0, cam.getX(), 1e-3);
        assertEquals(-180.0, cam.getY(), 1e-3);
        assertEquals(1.5, cam.getZoom(), 1e-3);
    }

    @Test
    void springCameraCursorAnchoredZoomPinsWorldPointAcrossEveryFrame() {
        int vw = 1280;
        int vh = 720;
        SpringCamera cam = new SpringCamera(35.0, -40.0, 0.80);
        double cursorX = 940.0;
        double cursorY = 215.0;

        Point2D anchoredBefore = cam.screenToWorld(cursorX, cursorY, vw, vh);
        cam.zoomAt(cursorX, cursorY, 3.0, vw, vh);

        // Verify the world point stays locked directly beneath the cursor on every intermediate step.
        for (int i = 0; i < 120; i++) {
            cam.step(1.0 / 60.0);
            Point2D anchoredNow = cam.screenToWorld(cursorX, cursorY, vw, vh);
            assertEquals(anchoredBefore.x(), anchoredNow.x(), 1e-4,
                    "Zoom-in frame " + i + " drifted in world X");
            assertEquals(anchoredBefore.y(), anchoredNow.y(), 1e-4,
                    "Zoom-in frame " + i + " drifted in world Y");
        }
        assertTrue(cam.getZoom() > 0.80);
        assertTrue(cam.isSettled());

        // Now zoom back out at a different cursor position and verify zero drift again.
        double cursor2X = 310.0;
        double cursor2Y = 540.0;
        Point2D anchoredOutBefore = cam.screenToWorld(cursor2X, cursor2Y, vw, vh);
        cam.zoomAt(cursor2X, cursor2Y, -4.0, vw, vh);

        for (int i = 0; i < 120; i++) {
            cam.step(1.0 / 60.0);
            Point2D anchoredNow = cam.screenToWorld(cursor2X, cursor2Y, vw, vh);
            assertEquals(anchoredOutBefore.x(), anchoredNow.x(), 1e-4,
                    "Zoom-out frame " + i + " drifted in world X");
            assertEquals(anchoredOutBefore.y(), anchoredNow.y(), 1e-4,
                    "Zoom-out frame " + i + " drifted in world Y");
        }
        assertTrue(cam.getZoom() < 1.2);
    }

    @Test
    void springCameraClampsWorldBoundsAndZoomLimits() {
        SpringCamera cam = new SpringCamera();
        cam.setWorldBounds(-480.0, -473.0, 476.0, 470.0, 120.0);
        cam.setZoomLimits(0.35, 2.6);

        cam.focusWorld(99_999.0, -99_999.0, 50.0);
        cam.snapToTarget();
        assertEquals(596.0, cam.getX(), 1e-6);
        assertEquals(-593.0, cam.getY(), 1e-6);
        assertEquals(2.6, cam.getZoom(), 1e-6);

        cam.focusWorld(-99_999.0, 99_999.0, 0.01);
        cam.snapToTarget();
        assertEquals(-600.0, cam.getX(), 1e-6);
        assertEquals(590.0, cam.getY(), 1e-6);
        assertEquals(0.35, cam.getZoom(), 1e-6);

        // Extreme drag must also respect bounds and never produce NaN.
        cam.beginDrag();
        cam.dragByScreen(1_000_000.0, -1_000_000.0, 1.0 / 60.0);
        cam.endDrag();
        for (int i = 0; i < 60; i++) {
            cam.step(1.0 / 60.0);
            assertTrue(cam.getX() >= cam.getMinBoundX() && cam.getX() <= cam.getMaxBoundX());
            assertTrue(cam.getY() >= cam.getMinBoundY() && cam.getY() <= cam.getMaxBoundY());
            assertTrue(Double.isFinite(cam.getX()) && Double.isFinite(cam.getY()));
        }
    }

    @Test
    void springCameraClampsLargeDtAndIgnoresInvalidDt() {
        SpringCamera spiked = new SpringCamera(0.0, 0.0, 0.65);
        SpringCamera exact = new SpringCamera(0.0, 0.0, 0.65);

        spiked.focusWorld(400.0, -300.0, 2.0);
        exact.focusWorld(400.0, -300.0, 2.0);

        // Simulate a 30-second alt-tab / GC pause vs exactly MAX_DT (0.05s).
        spiked.step(30.0);
        exact.step(SpringCamera.MAX_DT);

        assertEquals(exact.getX(), spiked.getX(), 1e-9, "dt > MAX_DT must clamp to MAX_DT");
        assertEquals(exact.getY(), spiked.getY(), 1e-9);
        assertEquals(exact.getZoom(), spiked.getZoom(), 1e-9);
        assertFalse(spiked.isSettled(), "A single clamped pause frame must never teleport straight to target");

        // Zero, negative, NaN, and Infinity dt must be safely ignored.
        double xBefore = spiked.getX();
        double yBefore = spiked.getY();
        double zBefore = spiked.getZoom();
        spiked.step(0.0);
        spiked.step(-0.2);
        spiked.step(Double.NaN);
        spiked.step(Double.POSITIVE_INFINITY);
        assertEquals(xBefore, spiked.getX(), 1e-12);
        assertEquals(yBefore, spiked.getY(), 1e-12);
        assertEquals(zBefore, spiked.getZoom(), 1e-12);
    }

    @Test
    void springCameraTransformRoundTripFitBoundsAndFrustumVisibility() {
        SpringCamera cam = new SpringCamera();
        cam.fitBounds(-480.0, -473.0, 476.0, 470.0, 1280, 720, 48.0);
        cam.snapToTarget();

        assertEquals(-2.0, cam.getX(), 1e-6);
        assertEquals(-1.5, cam.getY(), 1e-6);
        assertTrue(cam.getZoom() >= cam.getMinZoom() && cam.getZoom() <= cam.getMaxZoom());

        Point2D screen = cam.worldToScreen(123.5, -245.25, 1280, 720);
        Point2D back = cam.screenToWorld(screen.x(), screen.y(), 1280, 720);
        assertEquals(123.5, back.x(), 1e-6);
        assertEquals(-245.25, back.y(), 1e-6);

        assertTrue(cam.isWorldRectVisible(0.0, 0.0, 20.0, 1280, 720));
        assertFalse(cam.isWorldRectVisible(10_000.0, 10_000.0, 10.0, 1280, 720));

        // Drag inertia disabled under reducedMotion.
        cam.setReducedMotion(true);
        cam.beginDrag();
        cam.dragByScreen(-40.0, 20.0, 1.0 / 60.0);
        double releaseX = cam.getX();
        double releaseY = cam.getY();
        cam.endDrag();
        assertEquals(releaseX, cam.getTargetX(), 1e-6);
        assertEquals(releaseY, cam.getTargetY(), 1e-6);
    }

    // -------------------------------------------------------------------------
    // StarfieldParallax
    // -------------------------------------------------------------------------

    @Test
    void starfieldParallaxIsDeterministicAndProducesZeroNaNs() {
        StarfieldParallax a = new StarfieldParallax(0x123456789ABCDEFL, 192);
        StarfieldParallax b = new StarfieldParallax(0x123456789ABCDEFL, 192);
        StarfieldParallax otherSeed = new StarfieldParallax(0xFEDCBA987654321L, 192);

        assertEquals(192, a.getStarCount());
        assertEquals(4, a.getRingCount());
        assertEquals(10, a.getNebulaCount());

        Set<Integer> seenLayers = new HashSet<>();
        boolean anyDiffFromOtherSeed = false;

        for (int step = 0; step < 30; step++) {
            a.update(0.033);
            b.update(0.033);
            otherSeed.update(0.033);
        }

        for (int i = 0; i < a.getStarCount(); i++) {
            assertEquals(a.getStarLayer(i), b.getStarLayer(i));
            assertEquals(a.getStarNormX(i), b.getStarNormX(i));
            assertEquals(a.getStarNormY(i), b.getStarNormY(i));
            assertEquals(a.getStarRgb(i), b.getStarRgb(i));
            assertEquals(a.getStarAlpha(i), b.getStarAlpha(i));
            seenLayers.add(a.getStarLayer(i));
            if (a.getStarNormX(i) != otherSeed.getStarNormX(i)) {
                anyDiffFromOtherSeed = true;
            }
        }
        assertEquals(Set.of(0, 1, 2), seenLayers, "Starfield must populate all 3 parallax depth layers");
        assertTrue(anyDiffFromOtherSeed, "Different seeds must produce different star positions");

        // Stress-test extreme/non-finite camera values and viewports: zero NaN/Inf, strictly bounded.
        double[] extremeCameras = {0.0, -480.0, 476.0, -1e9, 1e9, Double.NaN, Double.POSITIVE_INFINITY, Double.NEGATIVE_INFINITY};
        int[] viewports = {854, 1280, 1920};
        for (double camCoord : extremeCameras) {
            for (int vp : viewports) {
                for (int i = 0; i < a.getStarCount(); i++) {
                    float sx = a.getStarScreenX(i, camCoord, vp);
                    float sy = a.getStarScreenY(i, camCoord, vp);
                    float alpha = a.getStarAlpha(i);
                    assertTrue(Float.isFinite(sx) && sx >= 0.0f && sx < vp,
                            "Star screen X out of bounds or non-finite: " + sx);
                    assertTrue(Float.isFinite(sy) && sy >= 0.0f && sy < vp,
                            "Star screen Y out of bounds or non-finite: " + sy);
                    assertTrue(Float.isFinite(alpha) && alpha >= 0.0f && alpha <= 1.0f,
                            "Star alpha out of [0,1]: " + alpha);
                }
            }
        }

        // Zero viewport and non-finite dt must stay finite.
        assertEquals(0.0f, a.getStarScreenX(0, 100.0, 0));
        assertEquals(0.0f, a.getStarScreenY(0, 100.0, -10));
        a.update(Double.NaN);
        a.update(Double.POSITIVE_INFINITY);
        for (int i = 0; i < a.getRingCount(); i++) {
            assertTrue(Float.isFinite(a.getRingAngle(i)));
            assertTrue(Float.isFinite(a.getRingRadius(i)) && a.getRingRadius(i) > 0.0f);
        }
        for (int i = 0; i < a.getNebulaCount(); i++) {
            assertTrue(Float.isFinite(a.getNebulaWorldX(i)));
            assertTrue(Float.isFinite(a.getNebulaWorldY(i)));
            float na = a.getNebulaAlpha(i);
            assertTrue(Float.isFinite(na) && na >= 0.0f && na <= 1.0f);
        }

        // Reduced motion freezes ring angle and time cleanly.
        double frozenTime = a.getTime();
        float frozenRing0 = a.getRingAngle(0);
        a.setReducedMotion(true);
        a.update(0.05);
        a.update(0.05);
        assertEquals(frozenTime, a.getTime(), 1e-12);
        assertEquals(frozenRing0, a.getRingAngle(0), 1e-6f);
    }

    // -------------------------------------------------------------------------
    // EnergyPulseSystem
    // -------------------------------------------------------------------------

    @Test
    void energyPulseSystemCapsCircularPoolsUnderBurstSpam() {
        EnergyPulseSystem sys = new EnergyPulseSystem(32, 4, 8, 42L);
        assertEquals(32, sys.getParticleCapacity());
        assertEquals(4, sys.getShockwaveCapacity());
        assertEquals(8, sys.getEdgeSurgeCapacity());

        // Trigger far more bursts & surges than every pool's capacity.
        for (int i = 0; i < 20; i++) {
            sys.triggerUnlockBurst(i * 10.0f, -i * 5.0f, 0xE85D5D, BurstTier.KEYSTONE);
            sys.spawnEdgeSurge(0.0f, 0.0f, 120.0f, 60.0f, 0xFFE8A3, (i & 1) == 0);
            assertTrue(sys.getActiveParticleCount() <= 32,
                    "Particle count exceeded cap: " + sys.getActiveParticleCount());
            assertTrue(sys.getActiveShockwaveCount() <= 4,
                    "Shockwave count exceeded cap: " + sys.getActiveShockwaveCount());
            assertTrue(sys.getActiveEdgeSurgeCount() <= 8,
                    "Edge surge count exceeded cap: " + sys.getActiveEdgeSurgeCount());
        }
        assertEquals(32, sys.getActiveParticleCount());
        assertEquals(4, sys.getActiveShockwaveCount());
        assertEquals(8, sys.getActiveEdgeSurgeCount());
        assertTrue(sys.hasActiveEffects());

        // Default constructor uses the documented 256-particle cap.
        EnergyPulseSystem defaultSys = new EnergyPulseSystem();
        assertEquals(EnergyPulseSystem.DEFAULT_MAX_PARTICLES, defaultSys.getParticleCapacity());
        for (int i = 0; i < 30; i++) {
            defaultSys.triggerUnlockBurst(0.0f, 0.0f, 0xA77BF3, BurstTier.NEXUS);
        }
        assertEquals(256, defaultSys.getActiveParticleCount());
    }

    @Test
    void energyPulseSystemShockwaveLifecycleAndEdgeFlowMath() {
        EnergyPulseSystem sys = new EnergyPulseSystem(64, 4, 8, 99L);
        sys.spawnShockwave(100.0f, -50.0f, 0x4CD495, 12.0f, 72.0f, 0.50f);

        assertEquals(1, sys.getActiveShockwaveCount());
        assertTrue(sys.isShockwaveActive(0));
        assertEquals(12.0f, sys.getShockwaveRadius(0), 1e-4f);
        assertEquals(1.0f, sys.getShockwaveAlpha(0), 1e-4f);
        assertEquals(0x4CD495, sys.getShockwaveRgb(0));

        // Step incrementally: radius must expand monotonically while alpha decays monotonically.
        float prevRadius = sys.getShockwaveRadius(0);
        float prevAlpha = sys.getShockwaveAlpha(0);
        for (int i = 0; i < 9; i++) {
            sys.update(0.05); // 9 * 0.05 = 0.45s < 0.50s
            assertTrue(sys.isShockwaveActive(0), "Shockwave should remain active before duration ends");
            float radius = sys.getShockwaveRadius(0);
            float alpha = sys.getShockwaveAlpha(0);
            assertTrue(radius > prevRadius, "Shockwave radius must expand");
            assertTrue(alpha < prevAlpha, "Shockwave alpha must decay");
            assertTrue(radius <= 72.0f + 1e-4f);
            assertTrue(alpha >= 0.0f && alpha <= 1.0f);
            prevRadius = radius;
            prevAlpha = alpha;
        }

        // Next 0.05s step reaches 0.50s -> expires cleanly.
        sys.update(0.05);
        assertFalse(sys.isShockwaveActive(0), "Shockwave must deactivate once age >= duration");
        assertEquals(0, sys.getActiveShockwaveCount());
        assertFalse(sys.hasActiveEffects());

        // Direction awareness and straight vs bridge-arc geometry.
        assertTrue(EnergyPulseSystem.isOutwardDirection(0.0f, 0.0f, 108.0f, 0.0f));
        assertFalse(EnergyPulseSystem.isOutwardDirection(392.0f, 0.0f, 108.0f, 0.0f));

        assertEquals(50.0f, EnergyPulseSystem.evaluateEdgeX(0.0f, 0.0f, 100.0f, 0.0f, 0.5f, false), 1e-4f);
        // Bridge arc between two points on radius 392 should bulge outward slightly beyond chord midpoint.
        float bx = EnergyPulseSystem.evaluateEdgeX(392.0f, 0.0f, 317.13f, 230.41f, 0.5f, true);
        float by = EnergyPulseSystem.evaluateEdgeY(392.0f, 0.0f, 317.13f, 230.41f, 0.5f, true);
        double midRadius = Math.hypot(bx, by);
        assertTrue(midRadius > 392.0, "Bridge ring arc should bulge slightly outward, got r=" + midRadius);

        // Pulse sampling stays within [0, 1] and obeys reducedMotion.
        for (EdgeFlowKind kind : EdgeFlowKind.values()) {
            float t = sys.sampleEdgePulseT(7, kind);
            float alpha = sys.sampleEdgePulseAlpha(t, kind);
            assertTrue(t >= 0.0f && t < 1.0f);
            assertTrue(alpha >= 0.0f && alpha <= 1.0f);
        }
        sys.setReducedMotion(true);
        assertEquals(0.5f, sys.sampleEdgePulseT(7, EdgeFlowKind.UNLOCKED));
        assertEquals(-1.0f, sys.sampleEdgePulseSecondaryT(7, EdgeFlowKind.UNLOCKED));
    }

    // -------------------------------------------------------------------------
    // NodeGlowClock
    // -------------------------------------------------------------------------

    @Test
    void nodeGlowClockEasingOpenFadeHoverTooltipAndReducedMotion() {
        NodeGlowClock clock = new NodeGlowClock();
        assertEquals(0.0f, clock.getOpenFade(), 1e-6f);
        assertFalse(clock.isOpenFadeComplete());

        // Single huge dt spike must be clamped to MAX_DT (0.05s < 0.28s).
        clock.update(5.0);
        float afterSpike = clock.getOpenFade();
        assertTrue(afterSpike > 0.0f && afterSpike < 1.0f,
                "Open fade must clamp huge dt instead of snapping instantly, got " + afterSpike);
        assertFalse(clock.isOpenFadeComplete());

        // Advance smoothly past OPEN_FADE_DURATION (0.28s).
        float prevFade = afterSpike;
        for (int i = 0; i < 20; i++) {
            clock.update(0.02);
            float f = clock.getOpenFade();
            assertTrue(f >= prevFade - 1e-6f && f <= 1.0f);
            prevFade = f;
        }
        assertTrue(clock.isOpenFadeComplete());
        assertEquals(1.0f, clock.getOpenFade(), 1e-6f);

        // Hover halo ease-out + smooth fade-out of previous hovered node.
        clock.setHoveredNode("vanguard_t1_pommel");
        clock.update(0.04);
        float midHover = clock.getHoverHaloFor("vanguard_t1_pommel");
        assertTrue(midHover > 0.0f && midHover < 1.0f);
        for (int i = 0; i < 10; i++) {
            clock.update(0.02);
        }
        assertEquals(1.0f, clock.getHoverHaloFor("vanguard_t1_pommel"), 1e-5f);

        clock.setHoveredNode("engineer_t1_drive_axle");
        clock.update(0.04);
        assertTrue(clock.getHoverHaloFor("vanguard_t1_pommel") > 0.0f
                && clock.getHoverHaloFor("vanguard_t1_pommel") < 1.0f,
                "Previous hovered node should fade out smoothly");
        assertTrue(clock.getHoverHaloFor("engineer_t1_drive_axle") > 0.0f);

        // Tooltip fade/scale/offset & XP lerp.
        clock.setTooltipVisible(true);
        clock.setTargetXpProgress(0.20f);
        assertEquals(0.20f, clock.getDisplayXpProgress(), 1e-5f, "First XP value initializes immediately");
        clock.setTargetXpProgress(0.80f);
        clock.update(0.04);
        assertTrue(clock.getTooltipAlpha() > 0.0f && clock.getTooltipAlpha() < 1.0f);
        assertTrue(clock.getTooltipScale() > NodeGlowClock.TOOLTIP_MIN_SCALE && clock.getTooltipScale() < 1.0f);
        assertTrue(clock.getTooltipOffsetY() > 0.0f && clock.getTooltipOffsetY() < NodeGlowClock.TOOLTIP_MAX_OFFSET_Y);
        assertTrue(clock.getDisplayXpProgress() > 0.20f && clock.getDisplayXpProgress() < 0.80f);

        // Breathing phases strictly in [0, 1].
        for (int i = 0; i < 50; i++) {
            clock.update(0.05);
            assertInUnitRange(clock.getAffordableBreath());
            assertInUnitRange(clock.getKeystoneBreath());
            assertInUnitRange(clock.getNexusBreath());
            assertInUnitRange(clock.getSearchBeaconPulse());
            assertInUnitRange(clock.getNodeBreath(1.2f, 0.5f));
            assertInUnitRange(clock.getShimmerPhase());
        }

        // Reduced motion snaps everything deterministically and freezes breathing oscillation.
        clock.resetOpenFade();
        clock.setReducedMotion(true);
        assertTrue(clock.isReducedMotion());
        assertEquals(1.0f, clock.getOpenFade(), 1e-6f);
        assertTrue(clock.isOpenFadeComplete());
        assertEquals(1.0f, clock.getTooltipScale(), 1e-6f);
        assertEquals(0.0f, clock.getTooltipOffsetY(), 1e-6f);
        assertTrue(clock.isCaretVisible());

        clock.setTargetXpProgress(0.95f);
        assertEquals(0.95f, clock.getDisplayXpProgress(), 1e-6f);

        float breath0 = clock.getAffordableBreath();
        float keystone0 = clock.getKeystoneBreath();
        float nexus0 = clock.getNexusBreath();
        clock.update(0.05);
        clock.update(0.05);
        assertEquals(breath0, clock.getAffordableBreath(), 1e-6f);
        assertEquals(keystone0, clock.getKeystoneBreath(), 1e-6f);
        assertEquals(nexus0, clock.getNexusBreath(), 1e-6f);
        assertNotEquals(0.0f, breath0);
    }

    private static void assertInUnitRange(float v) {
        assertTrue(Float.isFinite(v) && v >= 0.0f && v <= 1.0f, "Expected value in [0, 1], got " + v);
    }
}
