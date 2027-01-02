package com.oalgocraft.mind.companion.ai;

import com.oalgocraft.mind.companion.ai.CompanionGazeTracker.GazeInput;
import com.oalgocraft.mind.companion.ai.CompanionGazeTracker.GazePriority;
import com.oalgocraft.mind.companion.ai.CompanionGazeTracker.GazeResult;
import com.oalgocraft.mind.companion.ai.CompanionGazeTracker.PartnerAlignmentStep;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.world.phys.Vec3;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Pure-Java JUnit 5 verification suite for {@link CompanionGazeTracker}:
 * <ul>
 *   <li>Strict angle clamping to {@code [-75, +75]} yaw and {@code [-45, +45]} pitch.</li>
 *   <li>5-tier priority ordering (hug/caress partner &gt; combat hostile &gt; active block &gt;
 *       speaking owner/looking player &gt; organic idle glance).</li>
 *   <li>Organic idle glance liveness (non-zero varied shifts, smooth transitions, seed diversity).</li>
 *   <li>Frame-rate-independent smoothing, slew limiting, and suppression decay.</li>
 *   <li>Critically damped {@code 0.72m} hug and {@code 0.95m} caress partner alignment with zero
 *       overshoot, gentle too-close backoff, and smooth shortest-arc facing across {@code ±180°}.</li>
 *   <li>Strict zero client/FBX/TaCZ bytecode isolation on server classes.</li>
 * </ul>
 */
class CompanionGazeTrackerTest {

    private static final float EPS = 1e-3F;

    @Test
    void yawAndPitchClampingEnforcesStrictBoundsAndSanitizesNonFiniteValues() {
        assertEquals(75.0F, CompanionGazeTracker.clampYawDeg(120.0F), EPS);
        assertEquals(-75.0F, CompanionGazeTracker.clampYawDeg(-120.0F), EPS);
        assertEquals(0.0F, CompanionGazeTracker.clampYawDeg(Float.NaN), EPS);
        assertEquals(0.0F, CompanionGazeTracker.clampYawDeg(Float.POSITIVE_INFINITY), EPS);
        assertEquals(0.0F, CompanionGazeTracker.clampYawDeg(-0.0F), EPS);
        assertEquals(30.0F, CompanionGazeTracker.clampYawDeg(390.0F), EPS);

        assertEquals(45.0F, CompanionGazeTracker.clampPitchDeg(89.0F), EPS);
        assertEquals(-45.0F, CompanionGazeTracker.clampPitchDeg(-89.0F), EPS);
        assertEquals(0.0F, CompanionGazeTracker.clampPitchDeg(Float.NaN), EPS);
        assertEquals(0.0F, CompanionGazeTracker.clampPitchDeg(Float.NEGATIVE_INFINITY), EPS);

        // GazeResult compact constructor enforces strict clamping too
        GazeResult clamped = new GazeResult(160.0F, -85.0F, GazePriority.COMBAT_HOSTILE, true);
        assertEquals(75.0F, clamped.relYawDeg(), EPS);
        assertEquals(-45.0F, clamped.relPitchDeg(), EPS);
        assertEquals(GazePriority.COMBAT_HOSTILE, clamped.priority());
        assertTrue(clamped.active());

        // Steeply elevated target right beside companion still stays strictly inside [-75, +75] / [-45, +45]
        Vec3 eye = new Vec3(0.0, 65.62, 0.0);
        GazeResult extremeCombat = CompanionGazeTracker.evaluateRaw(
                CompanionGazeTracker.input(eye, 0.0F)
                        .combatTargetEyePos(new Vec3(-4.0, 85.0, 0.2))
                        .build()
        );
        assertTrue(extremeCombat.active());
        assertTrue(extremeCombat.relYawDeg() >= -75.0F && extremeCombat.relYawDeg() <= 75.0F);
        assertTrue(extremeCombat.relPitchDeg() >= -45.0F && extremeCombat.relPitchDeg() <= 45.0F);
        assertEquals(-45.0F, extremeCombat.relPitchDeg(), EPS);
    }

    @Test
    void fiveTierPriorityOrderStrictlyResolvesHighestPresentTarget() {
        Vec3 eye = new Vec3(0.0, 65.62, 0.0);
        // Companion faces South (+Z, bodyYaw = 0°). Place each tier at a distinct yaw angle.
        Vec3 partnerPos = new Vec3(-2.0, 65.8, 3.0);    // right (+yaw)
        Vec3 combatPos = new Vec3(3.0, 65.62, 3.0);     // left (-45°)
        BlockPos blockPos = new BlockPos(0, 64, 3);     // straight ahead, looking down (+pitch)
        Vec3 playerPos = new Vec3(-4.0, 66.5, 4.0);     // right-up (+45°, negative pitch)

        // All 4 active -> Priority 1 (HUG_CARESS_PARTNER) wins!
        GazeResult p1 = CompanionGazeTracker.evaluateRaw(
                CompanionGazeTracker.input(eye, 0.0F)
                        .tickCount(40L)
                        .partnerEyePos(partnerPos)
                        .combatTargetEyePos(combatPos)
                        .activeBlock(blockPos)
                        .speakingOwnerOrPlayerEyePos(playerPos)
                        .playerSpeakingOrLooking(true)
                        .build()
        );
        assertEquals(GazePriority.HUG_CARESS_PARTNER, p1.priority());
        assertTrue(p1.active());
        assertTrue(p1.relYawDeg() > 20.0F, "Partner is to companion's right (+yaw), got " + p1.relYawDeg());

        // No partner -> Priority 2 (COMBAT_HOSTILE) wins!
        GazeResult p2 = CompanionGazeTracker.evaluateRaw(
                CompanionGazeTracker.input(eye, 0.0F)
                        .tickCount(40L)
                        .combatTargetEyePos(combatPos)
                        .activeBlock(blockPos)
                        .speakingOwnerOrPlayerEyePos(playerPos)
                        .playerSpeakingOrLooking(true)
                        .build()
        );
        assertEquals(GazePriority.COMBAT_HOSTILE, p2.priority());
        assertEquals(-45.0F, p2.relYawDeg(), 0.5F);

        // No partner or combat -> Priority 3 (ACTIVE_BLOCK) wins!
        GazeResult p3 = CompanionGazeTracker.evaluateRaw(
                CompanionGazeTracker.input(eye, 0.0F)
                        .tickCount(40L)
                        .activeBlock(blockPos)
                        .speakingOwnerOrPlayerEyePos(playerPos)
                        .playerSpeakingOrLooking(true)
                        .build()
        );
        assertEquals(GazePriority.ACTIVE_BLOCK, p3.priority());
        assertTrue(p3.relPitchDeg() > 10.0F, "Block below eye level should pitch downward (+pitch), got " + p3.relPitchDeg());

        // Only speaking owner / looking player -> Priority 4 (SPEAKING_OWNER_OR_PLAYER) wins!
        GazeResult p4 = CompanionGazeTracker.evaluateRaw(
                CompanionGazeTracker.input(eye, 0.0F)
                        .tickCount(40L)
                        .speakingOwnerOrPlayerEyePos(playerPos)
                        .playerSpeakingOrLooking(true)
                        .build()
        );
        assertEquals(GazePriority.SPEAKING_OWNER_OR_PLAYER, p4.priority());
        assertEquals(45.0F, p4.relYawDeg(), 0.5F);
        assertTrue(p4.relPitchDeg() < 0.0F, "Elevated player should pitch upward (-pitch)");

        // No explicit targets -> Priority 5 (IDLE_GLANCE) takes over smoothly!
        GazeResult p5 = CompanionGazeTracker.evaluateRaw(
                CompanionGazeTracker.input(eye, 0.0F)
                        .tickCount(40L)
                        .seedHash(12345L)
                        .build()
        );
        assertEquals(GazePriority.IDLE_GLANCE, p5.priority());
        assertTrue(p5.active());

        // Priority ID encoding round-trip
        for (GazePriority prio : GazePriority.values()) {
            assertEquals(prio, GazePriority.fromId(prio.id()));
        }
    }

    @Test
    void organicIdleGlanceNeverHasDeadStraightStareAndShiftsSmoothly() {
        long seedA = CompanionGazeTracker.seedHashFor(UUID.fromString("11111111-2222-3333-4444-555555555555"));
        long seedB = CompanionGazeTracker.seedHashFor(UUID.fromString("99999999-8888-7777-6666-555555555555"));

        float minYaw = Float.POSITIVE_INFINITY;
        float maxYaw = Float.NEGATIVE_INFINITY;
        float minPitch = Float.POSITIVE_INFINITY;
        float maxPitch = Float.NEGATIVE_INFINITY;
        float maxSingleTickJump = 0.0F;
        int nonZeroTicks = 0;

        GazeResult prev = null;
        for (int tick = 0; tick < 400; tick++) {
            GazeResult g = CompanionGazeTracker.computeIdleGlance(tick, seedA);
            assertEquals(GazePriority.IDLE_GLANCE, g.priority());
            assertTrue(g.active());
            assertTrue(Math.abs(g.relYawDeg()) <= CompanionGazeTracker.IDLE_GLANCE_MAX_YAW_DEG + EPS);
            assertTrue(Math.abs(g.relPitchDeg()) <= CompanionGazeTracker.IDLE_GLANCE_MAX_PITCH_DEG + EPS);

            minYaw = Math.min(minYaw, g.relYawDeg());
            maxYaw = Math.max(maxYaw, g.relYawDeg());
            minPitch = Math.min(minPitch, g.relPitchDeg());
            maxPitch = Math.max(maxPitch, g.relPitchDeg());
            if (Math.hypot(g.relYawDeg(), g.relPitchDeg()) > 1.5) {
                nonZeroTicks++;
            }
            if (prev != null) {
                maxSingleTickJump = Math.max(maxSingleTickJump, Math.abs(g.relYawDeg() - prev.relYawDeg()));
            }
            prev = g;
        }

        assertTrue(maxYaw - minYaw > 10.0F,
                "Idle glance must shift horizontally across dwell cycles, span=" + (maxYaw - minYaw));
        assertTrue(maxPitch - minPitch > 2.0F,
                "Idle glance must include gentle vertical shifts, span=" + (maxPitch - minPitch));
        assertTrue(nonZeroTicks > 300,
                "Idle companion should never remain stuck in a dead straight-ahead stare");
        assertTrue(maxSingleTickJump < 3.5F,
                "Idle glance transitions must be smooth without sudden snaps, maxJump=" + maxSingleTickJump);

        // Distinct seeds produce distinct glance trajectories
        GazeResult a = CompanionGazeTracker.computeIdleGlance(100, seedA);
        GazeResult b = CompanionGazeTracker.computeIdleGlance(100, seedB);
        assertNotEquals(a.relYawDeg(), b.relYawDeg(), 1e-4F);
    }

    @Test
    void smoothTrackerRespectsSlewLimitsMonotonicAgeTicksAndSuppressionDecay() {
        CompanionGazeTracker tracker = new CompanionGazeTracker();
        Vec3 eye = new Vec3(0.0, 65.62, 0.0);

        // Acquire a sharp +60° right player target -> must ramp smoothly without 1-tick snapping
        GazeInput rightPlayer = CompanionGazeTracker.input(eye, 0.0F)
                .ageTicks(10.0)
                .speakingOwnerOrPlayerEyePos(new Vec3(-Math.sqrt(3.0) * 3.0, 65.62, 3.0))
                .playerSpeakingOrLooking(true)
                .build();

        GazeResult step1 = tracker.updateAtAge(rightPlayer, 10.0);
        assertTrue(step1.active());
        assertEquals(GazePriority.SPEAKING_OWNER_OR_PLAYER, step1.priority());
        assertTrue(step1.relYawDeg() > 0.0F && step1.relYawDeg() <= 10.0F,
                "First tick should ramp smoothly via slew cap, got " + step1.relYawDeg());

        // Non-advancing timestamp (e.g. tick repeating after sub-tick render pass) must not jump or regress
        GazeResult repeatSameAge = tracker.updateAtAge(rightPlayer, 10.0);
        assertEquals(step1.relYawDeg(), repeatSameAge.relYawDeg(), EPS);

        // Over 1.5 seconds of sub-tick frames (120 FPS = 6 frames per tick), converges smoothly to ~60°
        GazeResult settled = step1;
        for (int f = 1; f <= 180; f++) {
            double age = 10.0 + (f / 6.0);
            GazeInput frameInput = CompanionGazeTracker.input(eye, 0.0F)
                    .ageTicks(age)
                    .speakingOwnerOrPlayerEyePos(new Vec3(-Math.sqrt(3.0) * 3.0, 65.62, 3.0))
                    .playerSpeakingOrLooking(true)
                    .build();
            settled = tracker.updateAtAge(frameInput, age);
            assertTrue(settled.relYawDeg() >= -75.0F && settled.relYawDeg() <= 75.0F);
        }
        assertEquals(60.0F, settled.relYawDeg(), 1.0F);

        // Suppressing gaze (e.g. sleeping / dancing) smoothly relaxes back to neutral (0, 0)
        GazeInput suppressed = CompanionGazeTracker.input(eye, 0.0F)
                .ageTicks(50.0)
                .gazeSuppressed(true)
                .build();
        GazeResult decaying = tracker.updateAtAge(suppressed, 50.0);
        assertTrue(Math.abs(decaying.relYawDeg()) < settled.relYawDeg());
        for (int t = 1; t <= 40; t++) {
            decaying = tracker.updateAtAge(suppressed, 50.0 + t);
        }
        assertFalse(decaying.active());
        assertEquals(0.0F, decaying.relYawDeg(), EPS);
        assertEquals(0.0F, decaying.relPitchDeg(), EPS);

        // Suppression predicates: sleep/lay/dance suppress, combat/work/hug/idle do not
        assertTrue(CompanionGazeTracker.shouldSuppressGaze("dance_pop_bounce", "", false));
        assertTrue(CompanionGazeTracker.shouldSuppressGaze("", "lay_back", false));
        assertTrue(CompanionGazeTracker.shouldSuppressGaze("", "", true));
        assertFalse(CompanionGazeTracker.shouldSuppressGaze("hug_warm", "", false));
        assertFalse(CompanionGazeTracker.shouldSuppressGaze("combat_sword_slash_1", "", false));
        assertFalse(CompanionGazeTracker.shouldSuppressGaze("", "", false));
    }

    @Test
    void playerLookingAtCompanionDetectionChecksConeAndDistance() {
        Vec3 compEye = new Vec3(0.0, 65.62, 0.0);
        Vec3 playerEye = new Vec3(0.0, 65.62, 5.0);

        // Looking straight at companion (-Z) -> true
        assertTrue(CompanionGazeTracker.isPlayerLookingAtCompanion(
                playerEye, new Vec3(0.0, 0.0, -1.0), compEye, 12.0));
        // Looking 20° off axis -> still within cone -> true
        assertTrue(CompanionGazeTracker.isPlayerLookingAtCompanion(
                playerEye, new Vec3(Math.sin(Math.toRadians(20)), 0.0, -Math.cos(Math.toRadians(20))),
                compEye, 12.0));
        // Looking 90° away (+X) -> false
        assertFalse(CompanionGazeTracker.isPlayerLookingAtCompanion(
                playerEye, new Vec3(1.0, 0.0, 0.0), compEye, 12.0));
        // Looking opposite (+Z) -> false
        assertFalse(CompanionGazeTracker.isPlayerLookingAtCompanion(
                playerEye, new Vec3(0.0, 0.0, 1.0), compEye, 12.0));
        // Out of range -> false
        assertFalse(CompanionGazeTracker.isPlayerLookingAtCompanion(
                new Vec3(0.0, 65.62, 20.0), new Vec3(0.0, 0.0, -1.0), compEye, 12.0));
    }

    @Test
    void hugAndCaressPartnerAlignmentConvergesSmoothlyWithZeroOvershootAndNoYawSnap() {
        // 1. Hug (0.72m) approach from 2.2m in front of a South-facing (+Z, yaw=0°) partner
        verifyPartnerApproachConvergence(CompanionGazeTracker.HUG_DISTANCE_BLOCKS, false, 2.2);

        // 2. Caress (0.95m) approach from 2.3m in front of partner
        verifyPartnerApproachConvergence(CompanionGazeTracker.CARESS_DISTANCE_BLOCKS, false, 2.3);

        // 3. Hug from behind (0.72m behind partner)
        verifyPartnerApproachConvergence(CompanionGazeTracker.HUG_DISTANCE_BLOCKS, true, 2.0);

        // 4. Too close (0.35m for hug) -> gently backs off without overshooting or clipping
        double cx = 10.0;
        double cz = 20.35; // partner at (10, 64, 20) facing +Z -> ideal stand at z=20.72
        double vx = 0.0;
        double vz = 0.0;
        float yaw = 175.0F;
        float pitch = 0.0F;
        PartnerAlignmentStep firstBackoff = CompanionGazeTracker.computePartnerAlignmentStep(
                cx, 64.0, cz, vx, vz, yaw, pitch, 1.62,
                10.0, 64.0, 20.0, 0.0F, 1.62,
                CompanionGazeTracker.HUG_DISTANCE_BLOCKS, false, 0.05F);
        assertTrue(firstBackoff.tooClose(), "0.35m must trigger gentle too-close backoff for 0.72m hug");
        assertTrue(firstBackoff.nextVelZ() > 0.0 && firstBackoff.nextVelZ() <= CompanionGazeTracker.PARTNER_MAX_BACKOFF_PER_TICK + 1e-6);

        // Simulate backoff + settle -> reaches ~0.72m smoothly!
        for (int tick = 0; tick < 35; tick++) {
            PartnerAlignmentStep step = CompanionGazeTracker.computePartnerAlignmentStep(
                    cx, 64.0, cz, vx, vz, yaw, pitch, 1.62,
                    10.0, 64.0, 20.0, 0.0F, 1.62,
                    CompanionGazeTracker.HUG_DISTANCE_BLOCKS, false, 0.05F);
            vx = step.nextVelX();
            vz = step.nextVelZ();
            cx += vx;
            cz += vz;
            yaw = step.nextBodyYawDeg();
            pitch = step.nextHeadPitchDeg();
        }
        double finalDist = Math.hypot(cx - 10.0, cz - 20.0);
        assertEquals(CompanionGazeTracker.HUG_DISTANCE_BLOCKS, finalDist, 0.10);

        // 5. Shortest-arc facing across ±180° seam never snaps or takes the long way
        PartnerAlignmentStep seamStep = CompanionGazeTracker.computePartnerAlignmentStep(
                10.0, 64.0, 20.72, 0.0, 0.0,
                174.0F, 0.0F, 1.62,
                10.0, 64.0, 20.0, 0.0F, 1.62,
                CompanionGazeTracker.HUG_DISTANCE_BLOCKS, false, 0.05F);
        // Target yaw looking from z=20.72 toward z=20.0 is -180° (equiv to +180°); shortest arc is +6°
        float delta = Math.abs(CompanionGazeTracker.wrapDegrees(seamStep.nextBodyYawDeg() - 174.0F));
        assertTrue(delta > 0.5F && delta <= CompanionGazeTracker.MAX_PARTNER_TURN_DEG_PER_TICK + EPS,
                "Yaw step across ±180° seam must be smooth and bounded, got delta=" + delta);
        assertTrue(Math.abs(CompanionGazeTracker.wrapDegrees(seamStep.nextBodyYawDeg() - 180.0F)) < 6.0F);
    }

    private static void verifyPartnerApproachConvergence(
            double desiredDist,
            boolean behindPartner,
            double startOffsetBlocks
    ) {
        double px = 10.0;
        double py = 64.0;
        double pz = 20.0;
        float partnerYaw = 0.0F; // facing +Z
        double sign = behindPartner ? -1.0 : 1.0;

        double cx = px + 0.15; // slight lateral offset too
        double cz = pz + sign * startOffsetBlocks;
        double vx = 0.0;
        double vz = 0.0;
        float yaw = behindPartner ? 90.0F : 45.0F; // start misaligned to verify smooth exponential facing
        float pitch = 12.0F;

        double prevStandDist = Double.POSITIVE_INFINITY;
        boolean arrived = false;
        for (int tick = 0; tick < 50; tick++) {
            PartnerAlignmentStep step = CompanionGazeTracker.computePartnerAlignmentStep(
                    cx, py, cz, vx, vz, yaw, pitch, 1.62,
                    px, py, pz, partnerYaw, 1.62,
                    desiredDist, behindPartner, 0.05F);

            float turnDelta = Math.abs(CompanionGazeTracker.wrapDegrees(step.nextBodyYawDeg() - yaw));
            assertTrue(turnDelta <= CompanionGazeTracker.MAX_PARTNER_TURN_DEG_PER_TICK + EPS,
                    "Turn step must never snap: delta=" + turnDelta);

            vx = step.nextVelX();
            vz = step.nextVelZ();
            cx += vx;
            cz += vz;
            yaw = step.nextBodyYawDeg();
            pitch = step.nextHeadPitchDeg();

            double curPartnerDist = Math.hypot(cx - px, cz - pz);
            // Zero overshoot invariant: approaching from outside must NEVER cross closer than desiredDist - 0.02
            assertTrue(curPartnerDist >= desiredDist - 0.02,
                    "Approach overshot desiredDist=" + desiredDist + " down to " + curPartnerDist + " at tick " + tick);

            double curStandDist = Math.hypot(cx - step.standX(), cz - step.standZ());
            assertTrue(curStandDist <= prevStandDist + 1e-4,
                    "Distance to stand point must decrease monotonically (no oscillation): prev="
                            + prevStandDist + " cur=" + curStandDist);
            prevStandDist = curStandDist;

            if (step.arrived()) {
                arrived = true;
            }
        }

        assertTrue(arrived, "Companion must settle cleanly into arrived state within 50 ticks for dist=" + desiredDist);
        double finalDist = Math.hypot(cx - px, cz - pz);
        assertEquals(desiredDist, finalDist, 0.08,
                "Final spacing must accurately match desiredDist=" + desiredDist);
        assertTrue(Math.hypot(vx, vz) < 0.01, "Residual arrival velocity must damp to zero");
    }

    @Test
    void affectionClipClassificationAndServerBytecodeIsolationHold() throws Exception {
        assertTrue(CompanionGazeTracker.isAffectionClipId("hug_warm"));
        assertTrue(CompanionGazeTracker.isAffectionClipId("hug_from_behind"));
        assertTrue(CompanionGazeTracker.isAffectionClipId("caress_cheek"));
        assertTrue(CompanionGazeTracker.isAffectionClipId("headpat_soft"));
        assertFalse(CompanionGazeTracker.isAffectionClipId("dance_pop_bounce"));
        assertFalse(CompanionGazeTracker.isAffectionClipId("combat_sword_slash_1"));

        assertEquals(0.72, CompanionGazeTracker.desiredAffectionDistance("hug_warm"), 1e-6);
        assertEquals(0.95, CompanionGazeTracker.desiredAffectionDistance("caress_cheek"), 1e-6);
        assertEquals(0.95, CompanionGazeTracker.desiredAffectionDistance("headpat_soft"), 1e-6);
        assertTrue(CompanionGazeTracker.isBehindPartnerClipId("hug_from_behind"));
        assertFalse(CompanionGazeTracker.isBehindPartnerClipId("hug_warm"));

        // Verify ZERO client/FBX/TaCZ bytecode references in CompanionGazeTracker and OalgoCompanionEntity
        Class<?>[] serverClasses = {CompanionGazeTracker.class, OalgoCompanionEntity.class};
        for (Class<?> cls : serverClasses) {
            String resource = cls.getName().replace('.', '/') + ".class";
            try (InputStream in = cls.getClassLoader().getResourceAsStream(resource)) {
                assertNotNull(in, "Missing class bytes for " + resource);
                String raw = new String(in.readAllBytes(), StandardCharsets.ISO_8859_1);
                assertFalse(raw.contains("net/minecraft/client"),
                        "Client ref leaked into server class " + cls.getName());
                assertFalse(raw.contains("dev/fbxskins"),
                        "FBXSkins ref leaked into server class " + cls.getName());
                assertFalse(raw.contains("com/tacz"),
                        "TaCZ ref leaked into server class " + cls.getName());
            }
        }
    }
}
