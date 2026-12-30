package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.client.fbx.FbxFluffMaskMath;
import com.latexcraft.client.fbx.FbxRetargeter;
import com.latexcraft.leash.LeashClientCache;
import com.latexcraft.leash.LeashPhysics;
import com.latexcraft.v2.fluid.V2LiquidBlock;
import java.util.Arrays;
import java.util.Optional;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java unit tests verifying Phase B performance & correctness invariants
 * (zero Minecraft bootstrap required).
 */
final class PhaseBHotPathOptimizationsTest {

    @AfterEach
    void cleanup() {
        LeashClientCache.clear();
        FbxRetargeter.clearPlanCache();
    }

    @Test
    void v2LiquidBlockPruneThrottleAndClockRewindExpiry() {
        assertTrue(V2LiquidBlock.shouldRunPrune(Long.MIN_VALUE, 0L, 200L));
        assertFalse(V2LiquidBlock.shouldRunPrune(100L, 299L, 200L));
        assertTrue(V2LiquidBlock.shouldRunPrune(100L, 300L, 200L));
        // Clock rewind must allow immediate prune
        assertTrue(V2LiquidBlock.shouldRunPrune(500L, 10L, 200L));

        assertFalse(V2LiquidBlock.isEntryExpired(100L, 700L, 600L));
        assertTrue(V2LiquidBlock.isEntryExpired(100L, 701L, 600L));
        // Future timestamp relative to rewound clock must be evicted
        assertTrue(V2LiquidBlock.isEntryExpired(900L, 100L, 600L));
    }

    @Test
    void leashPhysicsComputeElasticPullIntoMatchesRecordOverload() {
        double[][] cases = {
                {0, 0, 0, 3, 0, 0, 0.1, 0.0, 0.0, 6.0, 24.0},   // slack
                {0, 0, 0, 10, 0, 0, -0.5, 0.1, 0.0, 6.0, 24.0}, // stretched & retreating
                {0, 0, 0, 30, 0, 0, 0.0, 0.0, 0.0, 6.0, 24.0},  // snapped
                {0, 0, 0, 22, 0, 0, -3.0, 0.0, 0.0, 6.0, 24.0}, // clamped max speed
                {Double.NaN, 0, 0, 1, 0, 0, 0, 0, 0, 6.0, 24.0} // NaN guard
        };
        LeashPhysics.PullScratch scratch = new LeashPhysics.PullScratch();
        for (double[] c : cases) {
            LeashPhysics.PullResult expected = LeashPhysics.computeElasticPull(
                    c[0], c[1], c[2], c[3], c[4], c[5], c[6], c[7], c[8],
                    c[9], c[10], LeashPhysics.DEFAULT_SPRING_STIFFNESS, LeashPhysics.DEFAULT_RADIAL_DAMPING
            );
            LeashPhysics.computeElasticPullInto(
                    c[0], c[1], c[2], c[3], c[4], c[5], c[6], c[7], c[8],
                    c[9], c[10], LeashPhysics.DEFAULT_SPRING_STIFFNESS, LeashPhysics.DEFAULT_RADIAL_DAMPING,
                    scratch
            );
            assertEquals(expected.vx(), scratch.vx, 0.0);
            assertEquals(expected.vy(), scratch.vy, 0.0);
            assertEquals(expected.vz(), scratch.vz, 0.0);
            assertEquals(expected.pullApplied(), scratch.pullApplied);
            assertEquals(expected.shouldSnap(), scratch.shouldSnap);
            assertEquals(expected.stretch(), scratch.stretch, 0.0);
            assertEquals(Double.isNaN(expected.distance()), Double.isNaN(scratch.distance));
            if (!Double.isNaN(expected.distance())) {
                assertEquals(expected.distance(), scratch.distance, 0.0);
            }
        }
    }

    @Test
    void leashClientCacheParticipantAndEmptyChecks() {
        assertTrue(LeashClientCache.isEmpty());
        assertFalse(LeashClientCache.isParticipant(10));
        assertFalse(LeashClientCache.isParticipant(20));

        LeashClientCache.put(10, 20, Optional.empty(), 0xFF112233);
        assertFalse(LeashClientCache.isEmpty());
        assertTrue(LeashClientCache.isParticipant(10));  // leashed target
        assertTrue(LeashClientCache.isParticipant(20));  // active holder
        assertFalse(LeashClientCache.isParticipant(30)); // unrelated entity

        LeashClientCache.remove(10);
        assertTrue(LeashClientCache.isEmpty());
        assertFalse(LeashClientCache.isParticipant(20));
    }

    @Test
    void fbxRetargeterMultiRigFastCacheAndNormalizedSubBoneNames() {
        FbxRetargeter.RigDescriptor src = makeHandRig(
                new float[]{0.0f, 0.5f, 0.0f, 0.0f, 0.9f, 0.0f, 0.02f, 1.0f, 0.0f},
                new String[]{"Hips", "Left_Hand", "Index-Bone 1"}
        );
        FbxRetargeter.RigDescriptor[] targets = new FbxRetargeter.RigDescriptor[5];
        for (int i = 0; i < targets.length; i++) {
            float scale = 1.0f + i * 0.1f;
            targets[i] = makeHandRig(
                    new float[]{0.0f, 0.5f * scale, 0.0f, 0.0f, 0.9f * scale, 0.0f, 0.02f * scale, 1.0f * scale, 0.0f},
                    new String[]{"hips", "left_hand", "  INDEX_BONE_1  "}
            );
        }

        float[] identityPose = new float[3 * FbxRetargeter.FLOATS_PER_MATRIX];
        for (int b = 0; b < 3; b++) {
            FbxRetargeter.writeIdentity(identityPose, b * FbxRetargeter.FLOATS_PER_MATRIX);
        }

        float[][] baseline = new float[targets.length][3 * FbxRetargeter.FLOATS_PER_MATRIX];
        for (int i = 0; i < targets.length; i++) {
            FbxRetargeter.clearPlanCache();
            assertTrue(FbxRetargeter.retarget(src, targets[i], identityPose, baseline[i]));
        }

        // Alternate across 5 rigs (exceeds single-slot cache) and verify identical output.
        float[] out = new float[3 * FbxRetargeter.FLOATS_PER_MATRIX];
        for (int round = 0; round < 3; round++) {
            for (int i = 0; i < targets.length; i++) {
                assertTrue(FbxRetargeter.retarget(src, targets[i], identityPose, out));
                assertArrayEquals(baseline[i], out, 1.0e-6f);
            }
        }
        // Verify clearPlanCache() safely invalidates per-thread fast cache generation
        FbxRetargeter.clearPlanCache();
        assertTrue(FbxRetargeter.retarget(src, targets[0], identityPose, out));
        assertArrayEquals(baseline[0], out, 1.0e-6f);
    }

    @Test
    void fbxFluffMaskMathRejectsMixedOtherBoneWithoutDeadCounter() {
        int[] roles = new int[FbxRetargeter.BoneRole.COUNT];
        Arrays.fill(roles, -1);
        roles[FbxRetargeter.BoneRole.LEFT_LOWER_ARM.ordinal()] = 1;
        roles[FbxRetargeter.BoneRole.LEFT_LOWER_LEG.ordinal()] = 2;

        short[] boneIdx = new short[20 * 4];
        for (int v = 0; v < 20; v++) {
            boneIdx[v * 4] = (short) (v < 19 ? 1 : 9); // vertex 19 is an "other" bone
        }
        int[] quads = new int[20];
        for (int i = 0; i < 20; i++) {
            quads[i] = i;
        }
        FbxFluffMaskMath.PartFluffPlan plan = FbxFluffMaskMath.analyzePart(roles, boneIdx, 0, 20, quads);
        assertFalse(plan.isFluffPart());
        assertEquals(FbxFluffMaskMath.PartAction.PASS_THROUGH, plan.actionForMask(FbxFluffMaskMath.HIDE_BOTH));
    }

    @Test
    void modConfigDefaultsWorkWithoutLoadedSpecAndIgnoreNullEvent() {
        ModConfig.onConfigEvent(null);
        assertEquals(ModConfig.DEFAULT_TAP_DRIP_INTERVAL_TICKS, ModConfig.tapDripIntervalTicks());
        assertEquals(ModConfig.DEFAULT_TAP_DRIP_AMOUNT_MB, ModConfig.tapDripAmountMb());
        assertEquals(ModConfig.DEFAULT_VAT_CAPACITY_MB, ModConfig.vatCapacityMb());
        assertEquals(ModConfig.DEFAULT_VULCANIZER_FE_PER_TICK, ModConfig.vulcanizerFePerTick());
        assertEquals(ModConfig.DEFAULT_LEASH_SNAP_DISTANCE, ModConfig.leashSnapDistance(), 0.0);
        assertEquals(ModConfig.DEFAULT_FBX_BONE_CACHE_TIMEOUT_MS, ModConfig.fbxBoneCacheTimeoutMs());
        assertTrue(ModConfig.enableIfCompat());
        assertTrue(ModConfig.enableCuriosCompat());
        assertTrue(ModConfig.enableFbxWearables());
    }

    private static FbxRetargeter.RigDescriptor makeHandRig(float[] pivots, String[] names) {
        int[] parents = {-1, 0, 1};
        int[] roles = new int[FbxRetargeter.BoneRole.COUNT];
        Arrays.fill(roles, -1);
        roles[FbxRetargeter.BoneRole.HIPS.ordinal()] = 0;
        roles[FbxRetargeter.BoneRole.LEFT_HAND.ordinal()] = 1;
        return new FbxRetargeter.RigDescriptor(parents, pivots, roles, names, null);
    }
}
