package com.oalgocraft.client.render;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

class MtsRiderPoseStackGuardTest {
    /**
     * Simulates the exact Immersive Vehicles LivingEntityRendererMixin bug: outer AvatarRenderer
     * riding a vehicle pushes 1 pose (pushed=true), then a nested LivingEntityRenderer (e.g.
     * CarryOn drawEntity or ParrotOnShoulder) overwrites static pushed=false. With StateStack
     * saving/restoring around each LivingEntityRenderer.submit, outer pops cleanly (depth 2 -> 2).
     */
    @Test
    void nestedLivingRenderDoesNotClobberOuterPlayerPushedFlag() {
        MtsRiderPoseStackGuard.StateStack stack = new MtsRiderPoseStackGuard.StateStack();
        boolean[] mtsPushed = {false};
        int[] poseDepth = {2}; // simulates EntityRenderDispatcher depth 2

        // Outer AvatarRenderer (riding an IV vehicle)
        stack.push(mtsPushed[0]); // priority 900 HEAD
        mtsPushed[0] = false; // IV priority 1000 HEAD
        poseDepth[0]++; // MtsRiderRenderState.applyTo -> pushPose (depth 2 -> 3)
        mtsPushed[0] = true;

        // Inner nested LivingEntityRenderer (carried entity, NOT riding IV vehicle)
        stack.push(mtsPushed[0]); // priority 900 HEAD saves outer=true
        mtsPushed[0] = false; // IV priority 1000 HEAD clears static flag
        // Inner RETURN:
        if (mtsPushed[0]) { // IV priority 1000 RETURN sees false -> no pop
            poseDepth[0]--;
            mtsPushed[0] = false;
        }
        mtsPushed[0] = stack.pop(); // priority 1100 RETURN restores outer=true

        assertTrue(mtsPushed[0]);
        assertEquals(3, poseDepth[0]);

        // Outer AvatarRenderer RETURN:
        if (mtsPushed[0]) { // IV priority 1000 RETURN sees true -> pops!
            poseDepth[0]--;
            mtsPushed[0] = false;
        }
        mtsPushed[0] = stack.pop(); // priority 1100 RETURN restores false

        assertFalse(mtsPushed[0]);
        assertEquals(2, poseDepth[0]); // ZERO leaked poses!
        assertEquals(0, stack.depth());
    }

    @Test
    void doubleNestedRidersBothPopCleanly() {
        MtsRiderPoseStackGuard.StateStack stack = new MtsRiderPoseStackGuard.StateStack();
        boolean[] mtsPushed = {false};
        int[] poseDepth = {2};

        // Outer pushes (depth 2 -> 3)
        stack.push(mtsPushed[0]);
        mtsPushed[0] = false;
        poseDepth[0]++;
        mtsPushed[0] = true;

        // Inner also pushes (depth 3 -> 4)
        stack.push(mtsPushed[0]);
        mtsPushed[0] = false;
        poseDepth[0]++;
        mtsPushed[0] = true;

        // Inner returns (depth 4 -> 3)
        if (mtsPushed[0]) {
            poseDepth[0]--;
            mtsPushed[0] = false;
        }
        mtsPushed[0] = stack.pop();
        assertTrue(mtsPushed[0]);
        assertEquals(3, poseDepth[0]);

        // Outer returns (depth 3 -> 2)
        if (mtsPushed[0]) {
            poseDepth[0]--;
            mtsPushed[0] = false;
        }
        mtsPushed[0] = stack.pop();
        assertFalse(mtsPushed[0]);
        assertEquals(2, poseDepth[0]);
        assertEquals(0, stack.depth());
    }

    @Test
    void unwindRestoresOuterStateAfterExceptionInsideNestedRenderer() {
        MtsRiderPoseStackGuard.StateStack stack = new MtsRiderPoseStackGuard.StateStack();
        boolean[] mtsPushed = {false};

        // Outer enters and pushes
        stack.push(mtsPushed[0]);
        mtsPushed[0] = true;
        int depthBeforeLayer = stack.depth(); // 1

        // Inner enters, clobbers mtsPushed=false, then throws before RETURN
        stack.push(mtsPushed[0]);
        mtsPushed[0] = false;
        // Suppose another deeper frame also entered before throwing
        stack.push(mtsPushed[0]);
        mtsPushed[0] = false;

        // finally block unwinds to depthBeforeLayer
        mtsPushed[0] = stack.unwindTo(depthBeforeLayer);
        assertEquals(1, stack.depth());
        assertTrue(mtsPushed[0]); // outer pushed=true preserved!

        // Outer RETURN pops cleanly
        mtsPushed[0] = stack.pop();
        assertFalse(mtsPushed[0]);
        assertEquals(0, stack.depth());
    }

    @Test
    void stackGrowsBeyondInitialCapacity() {
        MtsRiderPoseStackGuard.StateStack stack = new MtsRiderPoseStackGuard.StateStack();
        for (int i = 0; i < 40; i++) {
            stack.push((i & 1) == 1);
        }
        assertEquals(40, stack.depth());
        for (int i = 39; i >= 0; i--) {
            assertEquals((i & 1) == 1, stack.pop());
        }
        assertEquals(0, stack.depth());
    }

    @Test
    void absentImmersiveVehiclesIsSafeNoOp() {
        assertEquals(-1, MtsRiderPoseStackGuard.currentDepth());
        assertDoesNotThrow(MtsRiderPoseStackGuard::enterLivingSubmit);
        assertDoesNotThrow(MtsRiderPoseStackGuard::exitLivingSubmit);
        assertDoesNotThrow(() -> MtsRiderPoseStackGuard.unwindTo(0));
    }
}
