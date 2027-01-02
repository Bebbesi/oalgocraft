package com.oalgocraft.mind.motor;

import com.mojang.blaze3d.platform.InputConstants;
import com.sun.management.ThreadMXBean;
import java.lang.management.ManagementFactory;
import net.minecraft.core.Direction;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.player.Input;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.phys.Vec2;
import net.neoforged.neoforge.client.settings.KeyModifier;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

/**
 * Unit tests and allocation proofs for Wave 15 Track 7 ({@code w15-motor-aim-opt}):
 * critically-damped jitter-free aim tracking (0 B/tick), zero-alloc virtual input pooling,
 * reliable block/machine right-click & shift-click helpers, and zero-alloc UI slot helpers.
 */
class MotorAimOptimizationTest {

    private static final ThreadMXBean THREAD_MX_BEAN = initThreadMxBean();

    private static ThreadMXBean initThreadMxBean() {
        var bean = ManagementFactory.getThreadMXBean();
        if (bean instanceof ThreadMXBean sunBean && sunBean.isThreadAllocatedMemorySupported()) {
            if (!sunBean.isThreadAllocatedMemoryEnabled()) {
                sunBean.setThreadAllocatedMemoryEnabled(true);
            }
            return sunBean;
        }
        return null;
    }

    private static long currentThreadAllocatedBytes() {
        return THREAD_MX_BEAN != null ? THREAD_MX_BEAN.getCurrentThreadAllocatedBytes() : -1L;
    }

    // ------------------------------------------------------------------
    // 1. AimController critically-damped tracking & 0 B/tick math
    // ------------------------------------------------------------------

    @Test
    void criticallyDampedYawConvergesSmoothlyWithZeroOvershootAndSpeedCap() {
        float[][] cases = {
                {0.0f, 15.0f, 18.0f},
                {0.0f, 90.0f, 18.0f},
                {0.0f, -135.0f, 18.0f},
                {170.0f, -170.0f, 18.0f},  // +20 deg across +-180 seam
                {-175.0f, 175.0f, 18.0f},  // -10 deg across +-180 seam
                {-179.0f, 0.0f, 20.0f}     // 179 deg full turn
        };

        float[] vel = new float[2];
        for (float[] c : cases) {
            float cur = c[0];
            float target = c[1];
            float maxSpeed = c[2];
            vel[0] = 0.0f;

            float initialDelta = AimController.shortestAngleDelta(cur, target);
            float initialSign = Math.signum(initialDelta);
            float prevAbsErr = Math.abs(initialDelta);

            for (int tick = 0; tick < 30; tick++) {
                float next = AimController.stepAngleCriticallyDamped(
                        cur, target, vel, 0, maxSpeed, AimController.DEFAULT_SMOOTH_TIME_TICKS, 1.0f);
                assertTrue(Float.isFinite(next) && next >= -180.0f && next < 180.0f);
                assertTrue(Float.isFinite(vel[0]));

                float step = Math.abs(AimController.shortestAngleDelta(cur, next));
                assertTrue(step <= maxSpeed + 1e-4f,
                        "Per-tick step " + step + " exceeded maxSpeed " + maxSpeed);

                float remDelta = AimController.shortestAngleDelta(next, target);
                float absErr = Math.abs(remDelta);
                assertTrue(absErr <= prevAbsErr + 1e-4f,
                        "Error must decrease monotonically: prev=" + prevAbsErr + " now=" + absErr);
                if (absErr > 1e-4f) {
                    assertEquals(initialSign, Math.signum(remDelta),
                            "Zero overshoot violated: initialSign=" + initialSign + " rem=" + remDelta);
                }

                cur = next;
                prevAbsErr = absErr;
            }

            assertTrue(Math.abs(AimController.shortestAngleDelta(cur, target)) <= AimController.JITTER_DEADBAND_DEG + 1e-4f,
                    "Expected convergence within deadband for target=" + target + ", finalErr="
                            + AimController.shortestAngleDelta(cur, target));
        }
    }

    @Test
    void criticallyDampedPitchClampsPolesAndHasZeroOvershoot() {
        float[] vel = new float[2];
        float cur = 60.0f;
        float target = -85.0f;
        float maxSpeed = 18.0f;
        float prevErr = Math.abs(target - cur);

        for (int tick = 0; tick < 25; tick++) {
            float next = AimController.stepPitchCriticallyDamped(
                    cur, target, vel, 1, maxSpeed, AimController.DEFAULT_SMOOTH_TIME_TICKS, 1.0f);
            assertTrue(next >= -90.0f && next <= 90.0f);
            assertTrue(Math.abs(next - cur) <= maxSpeed + 1e-4f);
            float err = target - next;
            assertTrue(Math.abs(err) <= prevErr + 1e-4f);
            if (Math.abs(err) > 1e-4f) {
                assertTrue(err < 0.0f, "Pitch must never overshoot target=-85, got next=" + next);
            }
            cur = next;
            prevErr = Math.abs(err);
        }
        assertTrue(Math.abs(cur - target) <= AimController.JITTER_DEADBAND_DEG + 1e-4f);

        // Pole clamping zeroes velocity pushing past +-90
        vel[1] = -25.0f;
        float pole = AimController.stepPitchCriticallyDamped(-89.5f, -120.0f, vel, 1, 18.0f, 1.0f, 1.0f);
        assertEquals(-90.0f, pole, 1e-4f);
        assertTrue(vel[1] >= 0.0f);
    }

    @Test
    void criticallyDampedTrackingRejectsMicroJitterAndHandlesEdgeInputs() {
        float[] vel = {0.0f, 0.0f};
        float yaw = 45.0f;
        float pitch = -12.0f;

        // Sub-deadband +-0.015 deg noise must produce literally 0.0 deg camera jitter.
        for (int i = 0; i < 100; i++) {
            float noise = (i % 2 == 0) ? 0.015f : -0.015f;
            float nextYaw = AimController.stepAngleCriticallyDamped(
                    yaw, 45.0f + noise, vel, 0, 18.0f, AimController.DEFAULT_SMOOTH_TIME_TICKS, 1.0f);
            float nextPitch = AimController.stepPitchCriticallyDamped(
                    pitch, -12.0f + noise, vel, 1, 18.0f, AimController.DEFAULT_SMOOTH_TIME_TICKS, 1.0f);
            assertEquals(45.0f, nextYaw, 0.0f);
            assertEquals(-12.0f, nextPitch, 0.0f);
            assertEquals(0.0f, vel[0], 0.0f);
            assertEquals(0.0f, vel[1], 0.0f);
        }

        // Instant snap when maxSpeed <= 0 or smoothTime <= 0 zeroes velocity cleanly.
        vel[0] = 12.0f;
        assertEquals(-90.0f, AimController.stepAngleCriticallyDamped(0.0f, -90.0f, vel, 0, 0.0f, 1.0f, 1.0f));
        assertEquals(0.0f, vel[0]);

        vel[1] = -9.0f;
        assertEquals(30.0f, AimController.stepPitchCriticallyDamped(0.0f, 30.0f, vel, 1, 18.0f, 0.0f, 1.0f));
        assertEquals(0.0f, vel[1]);

        // Non-finite inputs never poison state.
        vel[0] = Float.NaN;
        float safeYaw = AimController.stepAngleCriticallyDamped(Float.NaN, 25.0f, vel, 0, 18.0f, 1.0f, 1.0f);
        assertTrue(Float.isFinite(safeYaw));
        assertTrue(Float.isFinite(vel[0]));

        // Zero dt returns wrapped current angle untouched.
        assertEquals(12.5f, AimController.stepAngleCriticallyDamped(12.5f, 90.0f, vel, 0, 18.0f, 1.0f, 0.0f));

        // Existing linear stepAngle / stepPitch keep exact linear contract.
        assertEquals(18.0f, AimController.stepAngle(0.0f, 90.0f, 18.0f), 1e-5f);
        assertEquals(18.0f, AimController.stepPitch(0.0f, 90.0f, 18.0f), 1e-5f);
    }

    @Test
    void aimMathZeroAllocParityAndZeroBytesPerTick() {
        float[] ypOut = new float[2];
        double[] leadOut = new double[4];

        // Parity between zero-alloc *Into and allocating variants.
        float[] refYp = AimController.computeYawPitch(1.5, 65.62, -3.25, 19.0, 70.0, 24.5);
        AimController.computeYawPitchInto(1.5, 65.62, -3.25, 19.0, 70.0, 24.5, ypOut);
        assertEquals(refYp[0], ypOut[0], 1e-5f);
        assertEquals(refYp[1], ypOut[1], 1e-5f);
        assertEquals(refYp[0], AimController.computeYaw(19.0 - 1.5, 24.5 + 3.25), 1e-5f);
        assertEquals(refYp[1], AimController.computePitch(19.0 - 1.5, 70.0 - 65.62, 24.5 + 3.25), 1e-5f);

        // Moving target lead parity
        double[] refLead = AimController.predictLeadPosition(0, 64, 0, 12, 65, 28, 0.18, -0.02, -0.11, 3.0, 0.05);
        double tof = AimController.predictLeadPositionInto(0, 64, 0, 12, 65, 28, 0.18, -0.02, -0.11, 3.0, 0.05, leadOut);
        assertEquals(refLead[0], leadOut[0], 1e-9);
        assertEquals(refLead[1], leadOut[1], 1e-9);
        assertEquals(refLead[2], leadOut[2], 1e-9);
        assertEquals(refLead[3], tof, 1e-9);

        // Stationary target fast-path parity
        double[] statRef = AimController.predictLeadPosition(0, 0, 0, 0, 0, 30, 0, 0, 0, 3.0, 0.05);
        AimController.predictLeadPositionInto(0, 0, 0, 0, 0, 30, 0, 0, 0, 3.0, 0.05, leadOut);
        assertEquals(statRef[0], leadOut[0], 1e-9);
        assertEquals(statRef[3], leadOut[3], 1e-9);
        assertTrue(leadOut[3] > 9.5 && leadOut[3] < 11.0);

        // Wrap boundary edge cases
        assertEquals(-180.0f, AimController.wrapDegrees(180.0f));
        assertEquals(-180.0f, AimController.wrapDegrees(-180.0f));
        assertEquals(-180.0f, AimController.wrapDegrees(540.0f));
        assertEquals(0.0f, AimController.wrapDegrees(Float.NaN));
        assertEquals(0.0, AimController.wrapDegrees(Double.POSITIVE_INFINITY));
        assertEquals(-180.0, AimController.wrapDegrees(180.0));

        // Prove 0 B/tick heap allocation across 10,000 simulated tracking ticks!
        AimController ctrl = new AimController();
        float[] vel = new float[2];
        float yaw = -170.0f;
        float pitch = 10.0f;
        double sink = 0.0;

        // Warmup past HotSpot C2 threshold
        for (int i = 0; i < 20_000; i++) {
            float targetY = -170.0f + (i % 360);
            ctrl.lookDir(targetY, -15.0f, 18.0, true);
            AimController.predictLeadPositionInto(0, 64, 0, 15, 65, 25, 0.15, 0.0, -0.1, 3.0, 0.05, leadOut);
            AimController.computeYawPitchInto(0, 64, 0, leadOut[0], leadOut[1], leadOut[2], ypOut);
            double bp = AimController.computeBallisticPitch(leadOut[0], leadOut[1] - 64, leadOut[2], 3.0, 0.05);
            yaw = AimController.stepAngleCriticallyDamped(yaw, ypOut[0], vel, 0, 18.0f, 1.0f, 1.0f);
            pitch = AimController.stepPitchCriticallyDamped(pitch, (float) bp, vel, 1, 18.0f, 1.0f, 1.0f);
            sink += yaw + pitch;
        }

        if (THREAD_MX_BEAN != null) {
            long minAllocated = Long.MAX_VALUE;
            for (int w = 0; w < 5; w++) {
                long before = currentThreadAllocatedBytes();
                for (int i = 0; i < 10_000; i++) {
                    float targetY = -170.0f + (i % 360);
                    ctrl.lookDir(targetY, -15.0f, 18.0, true);
                    AimController.predictLeadPositionInto(0, 64, 0, 15, 65, 25, 0.15, 0.0, -0.1, 3.0, 0.05, leadOut);
                    AimController.computeYawPitchInto(0, 64, 0, leadOut[0], leadOut[1], leadOut[2], ypOut);
                    double bp = AimController.computeBallisticPitch(leadOut[0], leadOut[1] - 64, leadOut[2], 3.0, 0.05);
                    yaw = AimController.stepAngleCriticallyDamped(yaw, ypOut[0], vel, 0, 18.0f, 1.0f, 1.0f);
                    pitch = AimController.stepPitchCriticallyDamped(pitch, (float) bp, vel, 1, 18.0f, 1.0f, 1.0f);
                    sink += yaw + pitch;
                }
                long delta = currentThreadAllocatedBytes() - before;
                if (delta < minAllocated) {
                    minAllocated = delta;
                }
            }
            assertEquals(0L, minAllocated, "Aim tracking hot math must allocate strictly 0 B/tick");
        }
        assertTrue(Double.isFinite(sink));
        ctrl.stop();
        assertFalse(ctrl.isActive());
    }

    // ------------------------------------------------------------------
    // 2. VirtualInputController 0 B/tick pools & primitive state
    // ------------------------------------------------------------------

    @Test
    void virtualInputPoolsAreBitExactAndZeroAlloc() {
        // Verify exhaustive 128-entry Input pool returns exact flags and cached singletons.
        for (int mask = 0; mask < 128; mask++) {
            boolean f = (mask & 1) != 0;
            boolean b = (mask & 2) != 0;
            boolean l = (mask & 4) != 0;
            boolean r = (mask & 8) != 0;
            boolean j = (mask & 16) != 0;
            boolean sn = (mask & 32) != 0;
            boolean sp = (mask & 64) != 0;
            Input a = VirtualInputController.cachedInput(f, b, l, r, j, sn, sp);
            Input c = VirtualInputController.cachedInput(f, b, l, r, j, sn, sp);
            assertSame(a, c);
            assertEquals(f, a.forward());
            assertEquals(b, a.backward());
            assertEquals(l, a.left());
            assertEquals(r, a.right());
            assertEquals(j, a.jump());
            assertEquals(sn, a.shift());
            assertEquals(sp, a.sprint());
        }

        // Verify all 16 digital movement vector combinations return pooled exact Vec2 instances.
        for (int mask = 0; mask < 16; mask++) {
            boolean f = (mask & 1) != 0;
            boolean b = (mask & 2) != 0;
            boolean l = (mask & 4) != 0;
            boolean r = (mask & 8) != 0;
            Vec2 v1 = VirtualInputController.computeMoveVector(f, b, l, r);
            Vec2 v2 = VirtualInputController.computeMoveVector(f, b, l, r, Float.NaN, Float.NaN);
            assertSame(v1, v2);
            float expectedFwd = VirtualInputController.calculateImpulse(f, b);
            float expectedStrafe = VirtualInputController.calculateImpulse(l, r);
            if (expectedFwd == 0.0f && expectedStrafe == 0.0f) {
                assertSame(Vec2.ZERO, v1);
            } else {
                Vec2 ref = new Vec2(expectedStrafe, expectedFwd).normalized();
                assertEquals(ref.x, v1.x, 1e-6f);
                assertEquals(ref.y, v1.y, 1e-6f);
            }
        }

        // Analog vector clamping and unit-circle normalization.
        Vec2 subUnit = VirtualInputController.computeMoveVector(false, false, false, false, 0.4f, -0.3f);
        assertEquals(-0.3f, subUnit.x, 1e-6f);
        assertEquals(0.4f, subUnit.y, 1e-6f);
        Vec2 overUnit = VirtualInputController.computeMoveVector(false, false, false, false, 1.0f, 1.0f);
        assertEquals(1.0, Math.hypot(overUnit.x, overUnit.y), 1e-5);
        assertSame(Vec2.ZERO, VirtualInputController.computeMoveVector(false, false, false, false, 0.0f, 0.0f));

        // Prove 0 B allocation for cachedInput, computeMoveVector, and setMovement!
        VirtualInputController vic = new VirtualInputController();
        int hashSink = 0;
        for (int i = 0; i < 20_000; i++) {
            boolean f = (i & 1) != 0;
            boolean l = (i & 2) != 0;
            vic.setMovement(f, false, l, false, false, false, true, 20);
            Input inp = VirtualInputController.cachedInput(f, false, l, false, false, false, true);
            Vec2 vec = VirtualInputController.computeMoveVector(f, false, l, false);
            hashSink += (inp.forward() ? 1 : 0) + (vec.y > 0 ? 1 : 0);
        }
        if (THREAD_MX_BEAN != null) {
            long minAllocated = Long.MAX_VALUE;
            for (int w = 0; w < 5; w++) {
                long before = currentThreadAllocatedBytes();
                for (int i = 0; i < 10_000; i++) {
                    boolean f = (i & 1) != 0;
                    boolean l = (i & 2) != 0;
                    vic.setMovement(f, false, l, false, false, false, true, 20);
                    Input inp = VirtualInputController.cachedInput(f, false, l, false, false, false, true);
                    Vec2 vec = VirtualInputController.computeMoveVector(f, false, l, false);
                    hashSink += (inp.forward() ? 1 : 0) + (vec.y > 0 ? 1 : 0);
                }
                long delta = currentThreadAllocatedBytes() - before;
                if (delta < minAllocated) {
                    minAllocated = delta;
                }
            }
            assertEquals(0L, minAllocated,
                    "VirtualInputController hot movement state & pools must allocate 0 B");
        }
        assertTrue(hashSink > 0);
        assertTrue(vic.isOverrideActive());
        VirtualInputController.MovementState snap = vic.getMovementState();
        assertTrue(snap.active());
        assertEquals(20, snap.remainingTicks());
        vic.stopAll();
        assertFalse(vic.isOverrideActive());
        assertSame(VirtualInputController.MovementState.INACTIVE, vic.getMovementState());
    }

    // ------------------------------------------------------------------
    // 3. BlockInteractionEngine shift-click / placement & 0 B helpers
    // ------------------------------------------------------------------

    @Test
    void blockInteractionShiftClickAutoSneakAndZeroAllocHelpers() {
        // Explicit shiftClick enables sneak by default for machine interactions.
        assertTrue(BlockInteractionEngine.resolveInteractSneak(true, true, false, false, false, true));
        assertTrue(BlockInteractionEngine.resolveInteractSneak(true, true, true, true, false, true));
        assertFalse(BlockInteractionEngine.resolveInteractSneak(true, true, true, true, true, false));
        // Standard interact without shiftClick preserves shouldForceNoSneak semantics.
        assertFalse(BlockInteractionEngine.resolveInteractSneak(true, false, false, true, false, false));
        assertTrue(BlockInteractionEngine.resolveInteractSneak(true, false, false, true, true, true));
        assertTrue(BlockInteractionEngine.resolveInteractSneak(true, false, true, false, false, false));
        assertFalse(BlockInteractionEngine.resolveInteractSneak(false, false, true, false, false, false));

        // Auto-sneak on tile entities when placing without explicit sneak override.
        assertTrue(BlockInteractionEngine.shouldAutoSneakForPlacement(false, false, true));
        assertFalse(BlockInteractionEngine.shouldAutoSneakForPlacement(true, false, true));
        assertTrue(BlockInteractionEngine.shouldAutoSneakForPlacement(true, true, false));
        assertFalse(BlockInteractionEngine.shouldAutoSneakForPlacement(false, false, false));

        // Closest point squared distance to AABB.
        assertEquals(0.0, BlockInteractionEngine.closestPointDistSq(0.5, 0.5, 0.5, 0, 0, 0, 1, 1, 1), 1e-12);
        assertEquals(4.0, BlockInteractionEngine.closestPointDistSq(3.0, 0.5, 0.5, 0, 0, 0, 1, 1, 1), 1e-12);
        assertEquals(3.0, BlockInteractionEngine.closestPointDistSq(2.0, 2.0, 2.0, 0, 0, 0, 1, 1, 1), 1e-12);

        // Zero-alloc camera pos parity
        double[] camBuf = new double[3];
        double[] camRef = BlockInteractionEngine.computeFloorSafeCameraPos(10, 64, -5, 0, -1, 0, 1.5, 64.2);
        BlockInteractionEngine.computeFloorSafeCameraPosInto(10, 64, -5, 0, -1, 0, 1.5, 64.2, camBuf);
        assertArrayEquals(camRef, camBuf, 1e-12);
        assertTrue(camBuf[1] >= 64.2);

        // Parsing parity
        assertEquals(Direction.UP, BlockInteractionEngine.parseDirection("  TOP "));
        assertEquals(Direction.DOWN, BlockInteractionEngine.parseDirection("BOTTOM"));
        assertEquals(Direction.NORTH, BlockInteractionEngine.parseDirection("-z"));
        assertEquals(Direction.SOUTH, BlockInteractionEngine.parseDirection("South"));
        assertEquals(Direction.EAST, BlockInteractionEngine.parseDirection("e"));
        assertEquals(Direction.WEST, BlockInteractionEngine.parseDirection("-X"));
        assertNull(BlockInteractionEngine.parseDirection("   "));
        assertEquals(InteractionHand.OFF_HAND, BlockInteractionEngine.parseHand(" OFF_HAND "));
        assertEquals(InteractionHand.MAIN_HAND, BlockInteractionEngine.parseHand("main_hand"));
        assertEquals("minecraft:oak_planks", BlockInteractionEngine.normalizeItemId("minecraft:oak_planks"));
        assertSame("minecraft:oak_planks", BlockInteractionEngine.normalizeItemId("minecraft:oak_planks"));
        assertEquals("minecraft:stone", BlockInteractionEngine.normalizeItemId(" STONE "));
        assertTrue(BlockInteractionEngine.isLikelyBlockingItem("Create:WRENCH", false));
        assertFalse(BlockInteractionEngine.isLikelyBlockingItem("minecraft:cooked_beef", false));

        // Prove 0 B allocation on hot block helpers!
        int sink = 0;
        for (int i = 0; i < 20_000; i++) {
            BlockInteractionEngine.computeFloorSafeCameraPosInto(10, 64, 20, 1, 0, 0, 1.5, 64.2, camBuf);
            sink += BlockInteractionEngine.isLikelyBlockingItem("create:wrench", false) ? 1 : 0;
            sink += BlockInteractionEngine.parseDirection("NORTH") == Direction.NORTH ? 1 : 0;
            sink += BlockInteractionEngine.parseHand("off_hand") == InteractionHand.OFF_HAND ? 1 : 0;
            sink += BlockInteractionEngine.normalizeItemId("minecraft:hopper").length();
            sink += BlockInteractionEngine.closestPointDistSq(2, 65, 2, 0, 64, 0, 1, 65, 1) > 0 ? 1 : 0;
        }
        if (THREAD_MX_BEAN != null) {
            long minAllocated = Long.MAX_VALUE;
            for (int w = 0; w < 5; w++) {
                long before = currentThreadAllocatedBytes();
                for (int i = 0; i < 10_000; i++) {
                    BlockInteractionEngine.computeFloorSafeCameraPosInto(10, 64, 20, 1, 0, 0, 1.5, 64.2, camBuf);
                    sink += BlockInteractionEngine.isLikelyBlockingItem("create:wrench", false) ? 1 : 0;
                    sink += BlockInteractionEngine.parseDirection("NORTH") == Direction.NORTH ? 1 : 0;
                    sink += BlockInteractionEngine.parseHand("off_hand") == InteractionHand.OFF_HAND ? 1 : 0;
                    sink += BlockInteractionEngine.normalizeItemId("minecraft:hopper").length();
                    sink += BlockInteractionEngine.closestPointDistSq(2, 65, 2, 0, 64, 0, 1, 65, 1) > 0 ? 1 : 0;
                }
                long delta = currentThreadAllocatedBytes() - before;
                if (delta < minAllocated) {
                    minAllocated = delta;
                }
            }
            assertEquals(0L, minAllocated,
                    "BlockInteractionEngine geometry/parsing helpers must allocate 0 B");
        }
        assertTrue(sink > 0);
    }

    // ------------------------------------------------------------------
    // 4. UiController zero-alloc UI slot, mouse, key & modifier helpers
    // ------------------------------------------------------------------

    @Test
    void uiSlotHelpersGeometryAndZeroAllocCaching() {
        // Cached SlotActionSpec singletons for all standard actions & shift-click / offhand aliases.
        UiController.SlotActionSpec left1 = UiController.parseContainerInput("pickup", -1);
        UiController.SlotActionSpec left2 = UiController.parseContainerInput("  LEFT_CLICK ", 0);
        assertSame(left1, left2);
        assertEquals(ContainerInput.PICKUP, left1.input());
        assertEquals(0, left1.button());

        UiController.SlotActionSpec right1 = UiController.parseContainerInput("right_click", -1);
        UiController.SlotActionSpec right2 = UiController.parseContainerInput("HALF", 0);
        assertSame(right1, right2);
        assertEquals(ContainerInput.PICKUP, right1.input());
        assertEquals(1, right1.button());

        UiController.SlotActionSpec shiftLeft1 = UiController.parseContainerInput("shift_click", -1);
        UiController.SlotActionSpec shiftLeft2 = UiController.parseContainerInput("QUICK_MOVE", 0);
        assertSame(shiftLeft1, shiftLeft2);
        assertEquals(ContainerInput.QUICK_MOVE, shiftLeft1.input());
        assertEquals(0, shiftLeft1.button());

        UiController.SlotActionSpec shiftRight = UiController.parseContainerInput("shift_right_click", -1);
        assertEquals(ContainerInput.QUICK_MOVE, shiftRight.input());
        assertEquals(1, shiftRight.button());

        for (int hb = 0; hb <= 8; hb++) {
            UiController.SlotActionSpec s1 = UiController.parseContainerInput("swap", hb);
            UiController.SlotActionSpec s2 = UiController.cachedSlotAction(ContainerInput.SWAP, hb);
            assertSame(s1, s2);
            assertEquals(hb, s1.button());
        }
        UiController.SlotActionSpec offhand1 = UiController.parseContainerInput("offhand", -1);
        UiController.SlotActionSpec offhand2 = UiController.cachedSlotAction(ContainerInput.SWAP, 40);
        assertSame(offhand1, offhand2);
        assertEquals(40, offhand1.button());

        assertSame(UiController.cachedSlotAction(ContainerInput.CLONE, 2),
                UiController.parseContainerInput("middle", -1));
        assertSame(UiController.cachedSlotAction(ContainerInput.THROW, 0),
                UiController.parseContainerInput("drop", -1));
        assertSame(UiController.cachedSlotAction(ContainerInput.THROW, 1),
                UiController.parseContainerInput("drop_stack", -1));
        assertSame(UiController.cachedSlotAction(ContainerInput.PICKUP_ALL, 0),
                UiController.parseContainerInput("double_click", -1));
        assertNull(UiController.parseContainerInput("unknown_action", -1));

        // Slot index validation & vanilla 16x16 (+1px border) hover geometry.
        assertTrue(UiController.isValidSlotIndex(0, 36));
        assertTrue(UiController.isValidSlotIndex(35, 36));
        assertTrue(UiController.isValidSlotIndex(-999, 36));
        assertFalse(UiController.isValidSlotIndex(-1, 36));
        assertFalse(UiController.isValidSlotIndex(36, 36));
        assertFalse(UiController.isValidSlotIndex(0, 0));

        assertEquals(108.0, UiController.slotCenterX(100, 0));
        assertEquals(208.0, UiController.slotCenterY(200, 0));
        assertTrue(UiController.slotHitTest(8, 18, 100, 50, 107.0, 67.0));   // top-left 1px border inclusive
        assertTrue(UiController.slotHitTest(8, 18, 100, 50, 116.0, 76.0));   // center
        assertTrue(UiController.slotHitTest(8, 18, 100, 50, 124.9, 84.9));   // bottom-right border
        assertFalse(UiController.slotHitTest(8, 18, 100, 50, 106.9, 67.0));  // outside left
        assertFalse(UiController.slotHitTest(8, 18, 100, 50, 125.0, 76.0));  // outside right

        // Null-safe direct helpers without live client/menu.
        assertEquals(-1, UiController.findSlotAtPoint(null, 0, 0, 8, 8));
        assertEquals(-1, UiController.findSlotByItemId(null, "minecraft:stone", 0, 36));
        assertEquals(-1, UiController.findSlotByItem(null, null, 0, 36));
        assertEquals(-1, UiController.findEmptySlot(null, 0, 36));
        assertEquals(0, UiController.countItemInSlots(null, "minecraft:stone", 0, 36));
        assertEquals(0, UiController.countItemInSlots(null, (net.minecraft.world.item.Item) null, 0, 36));
        assertFalse(UiController.clickSlotDirect(null, 0, ContainerInput.PICKUP, 0));
        assertFalse(UiController.shiftClickSlotDirect(null, 0));
        assertFalse(UiController.rightClickSlotDirect(null, 0));
        assertFalse(UiController.swapSlotWithHotbarDirect(null, 0, 0));
        assertFalse(UiController.swapSlotWithHotbarDirect(null, 0, 99));

        // Zero-regex GLFW / SDL key resolution parity
        UiController.KeySpec glfwEsc = UiController.resolveKeySpec("256", "glfw");
        assertNotNull(glfwEsc);
        assertEquals(InputConstants.KEY_ESCAPE, glfwEsc.scancode());
        UiController.KeySpec sdlEsc = UiController.resolveKeySpec("escape", "sdl");
        assertSame(sdlEsc, UiController.resolveKeySpec("escape", "sdl"));

        // Prove 0 B allocation on UI slot, mouse, modifier, and key lookup hot paths!
        int sink = 0;
        for (int i = 0; i < 20_000; i++) {
            UiController.SlotActionSpec sp = UiController.parseContainerInput("shift_click", -1);
            sink += sp.button() + (UiController.slotHitTest(8, 18, 100, 50, 116.0, 76.0) ? 1 : 0);
            sink += UiController.resolveMouseButton(0, "RIGHT", "logical");
            sink += UiController.parseKeyModifier("left-alt", KeyModifier.NONE) == KeyModifier.ALT ? 1 : 0;
            sink += UiController.primaryModifierKeyFor(KeyModifier.CONTROL).getValue();
            sink += UiController.resolveKeySpec("escape", "sdl").scancode();
            sink += UiController.resolveKeySpec("256", "glfw").scancode();
        }
        if (THREAD_MX_BEAN != null) {
            long minAllocated = Long.MAX_VALUE;
            for (int w = 0; w < 5; w++) {
                long before = currentThreadAllocatedBytes();
                for (int i = 0; i < 10_000; i++) {
                    UiController.SlotActionSpec sp = UiController.parseContainerInput("shift_click", -1);
                    sink += sp.button() + (UiController.slotHitTest(8, 18, 100, 50, 116.0, 76.0) ? 1 : 0);
                    sink += UiController.resolveMouseButton(0, "RIGHT", "logical");
                    sink += UiController.parseKeyModifier("left-alt", KeyModifier.NONE) == KeyModifier.ALT ? 1 : 0;
                    sink += UiController.primaryModifierKeyFor(KeyModifier.CONTROL).getValue();
                    sink += UiController.resolveKeySpec("escape", "sdl").scancode();
                    sink += UiController.resolveKeySpec("256", "glfw").scancode();
                }
                long delta = currentThreadAllocatedBytes() - before;
                if (delta < minAllocated) {
                    minAllocated = delta;
                }
            }
            assertEquals(0L, minAllocated,
                    "UiController slot/mouse/modifier/key hot helpers must allocate 0 B");
        }
        assertTrue(sink > 0);
    }
}
