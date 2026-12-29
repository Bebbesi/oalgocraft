package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.client.fbx.FbxBoneAccessor;
import com.latexcraft.client.fbx.FbxRetargeter;
import com.latexcraft.client.fbx.FbxRetargeter.BoneRole;
import com.latexcraft.client.fbx.FbxRetargeter.RigDescriptor;
import com.latexcraft.client.fbx.FbxWearableSlot;
import java.util.Arrays;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.world.phys.Vec3;
import org.joml.Matrix4f;
import org.joml.Vector3f;
import org.junit.jupiter.api.Test;

/**
 * Unit tests for the pure-Java FBX wearable retargeting engine and live bone anchor cache:
 * exact 1:1 bone transform identity when source == Callie target, limb-scale ratio retargeting
 * on taller/shorter and non-uniform synthetic rigs, missing optional bone fallback, zero NaN/Inf
 * guarantees, non-FBX vanilla fallback, and 500 ms stale-timeout expiry on {@link FbxBoneAccessor}.
 */
class FbxRetargeterTest {

    // Canonical synthetic Callie-like 19-bone humanoid rig (rest pose, +Y up)
    private static final int B_HIPS = 0;
    private static final int B_SPINE = 1;
    private static final int B_CHEST = 2;
    private static final int B_NECK = 3;
    private static final int B_HEAD = 4;
    private static final int B_L_SHOULDER = 5;
    private static final int B_L_UPPER_ARM = 6;
    private static final int B_L_LOWER_ARM = 7;
    private static final int B_L_HAND = 8;
    private static final int B_R_SHOULDER = 9;
    private static final int B_R_UPPER_ARM = 10;
    private static final int B_R_LOWER_ARM = 11;
    private static final int B_R_HAND = 12;
    private static final int B_L_UPPER_LEG = 13;
    private static final int B_L_LOWER_LEG = 14;
    private static final int B_L_FOOT = 15;
    private static final int B_R_UPPER_LEG = 16;
    private static final int B_R_LOWER_LEG = 17;
    private static final int B_R_FOOT = 18;
    private static final int BASE_BONE_COUNT = 19;

    @Test
    void exactOneToOneBoneTransformIdentityWhenSourceMatchesCallieTarget() {
        RigDescriptor callie = createSyntheticHumanoidRig(1.0f, 1.0f, 1.0f, true);
        float[] livePose = buildPosedMatrices(callie, 0.35f, -0.22f, 0.15f, 0.12f, -0.04f, 0.08f);
        float[] out = new float[callie.boneCount() * FbxRetargeter.FLOATS_PER_MATRIX];

        assertEquals(1.0f, FbxRetargeter.computeGlobalScale(callie, callie), 1.0e-5f);
        assertTrue(FbxRetargeter.isProportionalRig(callie, callie, 1.0f));
        assertTrue(FbxRetargeter.retarget(callie, callie, livePose, out));
        assertTrue(FbxRetargeter.allFinite(out));

        // Every single matrix float must transfer 1:1 with zero drift
        for (int i = 0; i < livePose.length; i++) {
            assertEquals(livePose[i], out[i], 1.0e-6f, "Mismatch at float index " + i);
        }

        // Verify vertex attached to NECK/HEAD/HAND transforms identically
        Vector3f expected = new Vector3f();
        Vector3f actual = new Vector3f();
        for (int bone : new int[]{B_HIPS, B_CHEST, B_NECK, B_HEAD, B_L_HAND, B_R_FOOT}) {
            float vx = callie.pivots()[bone * 3] + 0.03f;
            float vy = callie.pivots()[bone * 3 + 1] + 0.02f;
            float vz = callie.pivots()[bone * 3 + 2] - 0.04f;
            FbxRetargeter.transformPoint(livePose, bone, vx, vy, vz, expected);
            FbxRetargeter.transformPoint(out, bone, vx, vy, vz, actual);
            assertEquals(expected.x, actual.x, 1.0e-6f);
            assertEquals(expected.y, actual.y, 1.0e-6f);
            assertEquals(expected.z, actual.z, 1.0e-6f);
        }

        // Verify inverse bind matrices accurately negate rest pivots
        Matrix4f[] invBinds = FbxRetargeter.computeInverseBindMatrices(callie);
        assertEquals(callie.boneCount(), invBinds.length);
        for (int b = 0; b < callie.boneCount(); b++) {
            Vector3f p = callie.pivot(b, new Vector3f());
            Vector3f origin = invBinds[b].transformPosition(p, new Vector3f());
            assertEquals(0.0f, origin.length(), 1.0e-5f);
        }
    }

    @Test
    void limbScaleRatioRetargetingOnTallerAndShorterSyntheticRigs() {
        RigDescriptor callie = createSyntheticHumanoidRig(1.0f, 1.0f, 1.0f, true);
        RigDescriptor tallRig = createSyntheticHumanoidRig(1.35f, 1.35f, 1.35f, true);
        RigDescriptor shortRig = createSyntheticHumanoidRig(0.72f, 0.72f, 0.72f, true);

        // Uniform scale recovery
        assertEquals(1.35f, FbxRetargeter.computeGlobalScale(callie, tallRig), 1.0e-4f);
        assertEquals(0.72f, FbxRetargeter.computeGlobalScale(callie, shortRig), 1.0e-4f);
        assertTrue(FbxRetargeter.isProportionalRig(callie, tallRig, 1.35f));
        assertTrue(FbxRetargeter.isProportionalRig(callie, shortRig, 0.72f));

        // Verify rest pivot of every Callie wearable bone maps cleanly onto target's posed joint
        for (RigDescriptor target : new RigDescriptor[]{tallRig, shortRig}) {
            float[] tgtPose = buildPosedMatrices(target, 0.25f, 0.40f, -0.15f, 0.0f, 0.05f, 0.0f);
            float[] out = FbxRetargeter.retarget(callie, target, tgtPose);
            assertNotNull(out);
            assertTrue(FbxRetargeter.allFinite(out));

            for (BoneRole role : new BoneRole[]{
                    BoneRole.HIPS, BoneRole.CHEST, BoneRole.NECK, BoneRole.HEAD,
                    BoneRole.LEFT_HAND, BoneRole.RIGHT_HAND, BoneRole.LEFT_FOOT, BoneRole.RIGHT_FOOT
            }) {
                int sb = callie.bone(role);
                int tb = target.bone(role);
                Vector3f sp = callie.pivot(sb, new Vector3f());
                Vector3f tp = target.pivot(tb, new Vector3f());
                Vector3f mappedSourcePivot = FbxRetargeter.transformPoint(out, sb, sp.x, sp.y, sp.z, new Vector3f());
                Vector3f targetPosedPivot = FbxRetargeter.transformPoint(tgtPose, tb, tp.x, tp.y, tp.z, new Vector3f());
                assertEquals(targetPosedPivot.x, mappedSourcePivot.x, 1.0e-4f, "X drift on role " + role);
                assertEquals(targetPosedPivot.y, mappedSourcePivot.y, 1.0e-4f, "Y drift on role " + role);
                assertEquals(targetPosedPivot.z, mappedSourcePivot.z, 1.0e-4f, "Z drift on role " + role);
            }
        }

        // Non-uniform avatar (longer legs 1.4x, wider/longer arms 1.25x, shorter torso 0.85x)
        RigDescriptor customProportions = createSyntheticHumanoidRig(0.85f, 1.25f, 1.40f, true);
        float globalScale = FbxRetargeter.computeGlobalScale(callie, customProportions);
        assertFalse(FbxRetargeter.isProportionalRig(callie, customProportions, globalScale));

        float[] customPose = buildPosedMatrices(customProportions, -0.18f, 0.30f, 0.10f, 0.0f, 0.0f, 0.0f);
        float[] customOut = FbxRetargeter.retarget(callie, customProportions, customPose);
        assertNotNull(customOut);
        assertTrue(FbxRetargeter.allFinite(customOut));

        // Verify leg bone matrix carries larger scale (~1.4x) than torso bone matrix (~0.85x..1.0x)
        Matrix4f legMat = new Matrix4f();
        Matrix4f torsoMat = new Matrix4f();
        assertTrue(FbxRetargeter.readMatrix4f(customOut, B_L_UPPER_LEG * FbxRetargeter.FLOATS_PER_MATRIX, legMat));
        assertTrue(FbxRetargeter.readMatrix4f(customOut, B_SPINE * FbxRetargeter.FLOATS_PER_MATRIX, torsoMat));
        float legScale = legMat.getScale(new Vector3f()).x;
        float torsoScale = torsoMat.getScale(new Vector3f()).x;
        assertTrue(legScale > torsoScale,
                "Longer-legged avatar must produce larger upper-leg scale (" + legScale + ") than torso (" + torsoScale + ")");

        // Extreme petite/onHead scale ratio (0.125x) & cached RetargetPlan consistency across clearPlanCache()
        RigDescriptor onHeadScaledSource = createSyntheticHumanoidRig(4.0f, 4.0f, 4.0f, true);
        RigDescriptor petiteTarget = createSyntheticHumanoidRig(0.50f, 0.50f, 0.50f, true);
        assertEquals(0.125f, FbxRetargeter.computeGlobalScale(onHeadScaledSource, petiteTarget), 1.0e-4f);
        float[] petitePose = buildPosedMatrices(petiteTarget, 0.15f, -0.25f, 0.05f, 0.0f, 0.0f, 0.0f);
        float[] firstPass = FbxRetargeter.retarget(onHeadScaledSource, petiteTarget, petitePose);
        float[] cachedPass = FbxRetargeter.retarget(onHeadScaledSource, petiteTarget, petitePose);
        FbxRetargeter.clearPlanCache();
        float[] afterClearPass = FbxRetargeter.retarget(onHeadScaledSource, petiteTarget, petitePose);
        assertNotNull(firstPass);
        assertNotNull(cachedPass);
        assertNotNull(afterClearPass);
        assertTrue(FbxRetargeter.allFinite(firstPass));
        for (int i = 0; i < firstPass.length; i++) {
            assertEquals(firstPass[i], cachedPass[i], 1.0e-6f);
            assertEquals(firstPass[i], afterClearPass[i], 1.0e-6f);
        }
    }

    @Test
    void missingOptionalBonesFallBackGracefullyWithoutNaN() {
        RigDescriptor fullWearable = createSyntheticHumanoidRig(1.0f, 1.0f, 1.0f, true);
        // Minimal target rig missing CHEST, NECK, LEFT_SHOULDER, RIGHT_SHOULDER
        RigDescriptor minimalTarget = createSyntheticHumanoidRig(1.10f, 1.10f, 1.10f, false);
        assertFalse(minimalTarget.has(BoneRole.CHEST));
        assertFalse(minimalTarget.has(BoneRole.NECK));
        assertFalse(minimalTarget.has(BoneRole.LEFT_SHOULDER));
        assertFalse(minimalTarget.has(BoneRole.RIGHT_SHOULDER));

        float[] tgtPose = buildPosedMatrices(minimalTarget, 0.20f, -0.30f, 0.10f, 0.0f, 0.0f, 0.0f);
        float[] out = FbxRetargeter.retarget(fullWearable, minimalTarget, tgtPose);
        assertNotNull(out);
        assertTrue(FbxRetargeter.allFinite(out));

        // Every bone matrix (including missing optional roles) must have finite non-zero determinant/scale
        Matrix4f mat = new Matrix4f();
        for (int b = 0; b < fullWearable.boneCount(); b++) {
            assertTrue(FbxRetargeter.readMatrix4f(out, b * FbxRetargeter.FLOATS_PER_MATRIX, mat));
            Vector3f s = mat.getScale(new Vector3f());
            assertTrue(Float.isFinite(s.x) && s.x > 0.1f, "Degenerate scale on bone " + b);
        }

        // Verify missing CHEST stays anatomically offset above SPINE rather than collapsing onto SPINE
        Vector3f spineRest = fullWearable.pivot(B_SPINE, new Vector3f());
        Vector3f chestRest = fullWearable.pivot(B_CHEST, new Vector3f());
        Vector3f spinePosed = FbxRetargeter.transformPoint(out, B_SPINE, spineRest.x, spineRest.y, spineRest.z, new Vector3f());
        Vector3f chestPosed = FbxRetargeter.transformPoint(out, B_CHEST, chestRest.x, chestRest.y, chestRest.z, new Vector3f());
        assertTrue(spinePosed.distance(chestPosed) > 0.10f,
                "Fallback CHEST bone must retain offset from SPINE instead of collapsing");
    }

    @Test
    void corruptNanInfMatricesAreSanitizedAndVanillaTargetReturnsFalse() {
        RigDescriptor callie = createSyntheticHumanoidRig(1.0f, 1.0f, 1.0f, true);
        float[] out = new float[callie.boneCount() * FbxRetargeter.FLOATS_PER_MATRIX];

        // Non-FBX vanilla player fallback must cleanly return false
        assertFalse(FbxRetargeter.retarget(callie, null, null, out));
        assertFalse(FbxRetargeter.retarget(callie, callie, null, out));
        assertNull(FbxRetargeter.retarget(callie, null, null));

        // Inject NaN and +/-Infinity into target pose matrices
        float[] corruptedPose = buildPosedMatrices(callie, 0.1f, 0.2f, 0.0f, 0.0f, 0.0f, 0.0f);
        corruptedPose[B_HEAD * FbxRetargeter.FLOATS_PER_MATRIX] = Float.NaN;
        corruptedPose[B_L_HAND * FbxRetargeter.FLOATS_PER_MATRIX + 10] = Float.POSITIVE_INFINITY;
        corruptedPose[B_R_FOOT * FbxRetargeter.FLOATS_PER_MATRIX + 4] = Float.NEGATIVE_INFINITY;

        assertTrue(FbxRetargeter.retarget(callie, callie, corruptedPose, out));
        assertTrue(FbxRetargeter.allFinite(out), "Sanitized output must contain ZERO NaN or Infinity floats");

        // Corrupted bones specifically fall back to exact 3x4 identity
        for (int badBone : new int[]{B_HEAD, B_L_HAND, B_R_FOOT}) {
            int o = badBone * FbxRetargeter.FLOATS_PER_MATRIX;
            assertEquals(1.0f, out[o], 1.0e-6f);
            assertEquals(1.0f, out[o + 4], 1.0e-6f);
            assertEquals(1.0f, out[o + 8], 1.0e-6f);
            assertEquals(0.0f, out[o + 9], 1.0e-6f);
            assertEquals(0.0f, out[o + 10], 1.0e-6f);
            assertEquals(0.0f, out[o + 11], 1.0e-6f);
        }
    }

    @Test
    void fbxBoneAccessorEnforces500msStaleTimeoutAndRejectsNonFiniteAnchors() {
        assertEquals(500L, FbxBoneAccessor.DEFAULT_STALE_TIMEOUT_MS);

        AtomicLong fakeClockMs = new AtomicLong(10_000L);
        FbxBoneAccessor accessor = FbxBoneAccessor.createForTesting(
                fakeClockMs::get, FbxBoneAccessor.DEFAULT_STALE_TIMEOUT_MS);

        Vec3 collar = new Vec3(1.0, 65.2, -3.5);
        Vec3 leftHand = new Vec3(0.6, 64.9, -3.4);
        Vec3 rightHand = new Vec3(1.4, 64.9, -3.4);

        accessor.putAnchors(77, collar, leftHand, rightHand);
        assertEquals(collar, accessor.collarAnchor(77));
        assertEquals(rightHand, accessor.handAnchor(77, true));
        assertEquals(leftHand, accessor.handAnchor(77, false));

        // 499 ms later -> still fresh
        fakeClockMs.set(10_499L);
        assertEquals(collar, accessor.collarAnchor(77));
        assertEquals(rightHand, accessor.handAnchor(77, true));
        assertNotNull(accessor.freshSnapshot(77));

        // At exact 500 ms boundary -> expired & evicted
        fakeClockMs.set(10_500L);
        assertNull(accessor.collarAnchor(77));
        assertNull(accessor.handAnchor(77, true));
        assertNull(accessor.handAnchor(77, false));
        assertNull(accessor.freshSnapshot(77));
        assertEquals(0, accessor.cachedCount());

        // Partial update preserves existing fresh anchors and rejects NaN/Infinity vectors
        fakeClockMs.set(20_000L);
        accessor.putCollarAnchor(88, collar);
        accessor.putHandAnchors(88, new Vec3(Double.NaN, 1.0, 2.0), rightHand);
        assertEquals(collar, accessor.collarAnchor(88));
        assertEquals(rightHand, accessor.handAnchor(88, true));
        // Left hand fallback returns rightHand when leftHand was rejected as NaN
        assertEquals(rightHand, accessor.handAnchor(88, false));

        // evictExpired removes stale entries while keeping refreshed entries
        fakeClockMs.set(20_400L);
        accessor.putCollarAnchor(99, new Vec3(5.0, 70.0, 5.0));
        fakeClockMs.set(20_600L); // 88 is 600 ms old (stale), 99 is 200 ms old (fresh)
        accessor.evictExpired();
        assertNull(accessor.freshSnapshot(88));
        assertNotNull(accessor.freshSnapshot(99));
        assertEquals(1, accessor.cachedCount());
    }

    @Test
    void wearableSlotsMapAllThirteenPiecesAndFirstPersonHeadHiding() {
        assertEquals(13, FbxWearableSlot.values().length);
        assertEquals(FbxWearableSlot.GAS_MASK, FbxWearableSlot.fromItemId("gas_mask"));
        assertEquals(FbxWearableSlot.TACTICAL_GAS_MASK, FbxWearableSlot.fromItemId("latexcraft:tactical_gas_mask"));
        assertEquals(FbxWearableSlot.CATSUIT, FbxWearableSlot.fromItemId("latex_catsuit_chest"));
        assertEquals(FbxWearableSlot.CATSUIT, FbxWearableSlot.fromItemId("latex_catsuit_leggings"));
        assertEquals(FbxWearableSlot.HARNESS, FbxWearableSlot.fromItemId("latex_harness"));
        assertEquals(FbxWearableSlot.GLOVES, FbxWearableSlot.fromItemId("latex_gloves"));
        assertEquals(FbxWearableSlot.BOOTS, FbxWearableSlot.fromItemId("latex_boots"));
        assertEquals(FbxWearableSlot.HEELS, FbxWearableSlot.fromItemId("latex_heels"));
        assertEquals(FbxWearableSlot.COLLAR, FbxWearableSlot.fromItemId("latex_collar"));
        assertEquals(FbxWearableSlot.REINFORCED_COLLAR, FbxWearableSlot.fromItemId("reinforced_collar"));
        assertEquals(FbxWearableSlot.RUBBER_STEEL_HELMET, FbxWearableSlot.fromItemId("rubber_steel_helmet"));
        assertEquals(FbxWearableSlot.RUBBER_STEEL_CHESTPLATE, FbxWearableSlot.fromItemId("latexcraft:rubber_steel_chestplate"));
        assertEquals(FbxWearableSlot.RUBBER_STEEL_LEGGINGS, FbxWearableSlot.fromItemId("rubber_steel_leggings"));
        assertEquals(FbxWearableSlot.RUBBER_STEEL_BOOTS, FbxWearableSlot.fromItemId("latexcraft:rubber_steel_boots"));
        assertNull(FbxWearableSlot.fromItemId("latex_leash"));
        assertNull(FbxWearableSlot.fromItemId("minecraft:diamond_chestplate"));
        assertNull(FbxWearableSlot.fromItemId("other:gas_mask"));

        // Verify Identifier overload mirrors String mapping across all 13 slots (14 wearable items)
        for (FbxWearableSlot slot : FbxWearableSlot.values()) {
            assertFalse(slot.itemIds().isEmpty(), "Slot must own at least one item ID: " + slot);
            for (String itemPath : slot.itemIds()) {
                assertEquals(slot, FbxWearableSlot.fromItemId(itemPath));
                assertEquals(slot, FbxWearableSlot.fromItemId(ModIds.id(itemPath)));
            }
            boolean expectedHeadHide = slot == FbxWearableSlot.GAS_MASK
                    || slot == FbxWearableSlot.TACTICAL_GAS_MASK
                    || slot == FbxWearableSlot.RUBBER_STEEL_HELMET;
            assertEquals(expectedHeadHide, slot.hideInLocalFirstPerson(), "First-person hide mismatch for " + slot);
            assertEquals(expectedHeadHide, slot.isHeadSlot(), "isHeadSlot mismatch for " + slot);
            assertTrue(slot.modelPath().getPath().startsWith("models/fbx/"));
            assertTrue(slot.modelPath().getPath().endsWith(".fbx"));
            assertTrue(slot.baseTexturePath().getPath().endsWith("_base.png"));
            assertTrue(slot.normalTexturePath().getPath().endsWith("_n.png"));
            assertTrue(slot.specularTexturePath().getPath().endsWith("_s.png"));
        }

        // Verify renderOrderedValues() preserves all 13 slots in ascending renderOrder
        FbxWearableSlot[] ordered = FbxWearableSlot.renderOrderedValues();
        assertEquals(13, ordered.length);
        for (int i = 1; i < ordered.length; i++) {
            assertTrue(ordered[i - 1].renderOrder() <= ordered[i].renderOrder(),
                    "renderOrderedValues must be non-decreasing at index " + i);
        }
    }

    // -------------------------------------------------------------------------
    // Synthetic rig & pose helpers
    // -------------------------------------------------------------------------

    private static RigDescriptor createSyntheticHumanoidRig(
            float torsoScale,
            float armScale,
            float legScale,
            boolean includeOptionalRoles
    ) {
        int[] parents = {
                -1,            // 0 HIPS
                B_HIPS,        // 1 SPINE
                B_SPINE,       // 2 CHEST
                B_CHEST,       // 3 NECK
                B_NECK,        // 4 HEAD
                B_CHEST,       // 5 L_SHOULDER
                B_L_SHOULDER,  // 6 L_UPPER_ARM
                B_L_UPPER_ARM, // 7 L_LOWER_ARM
                B_L_LOWER_ARM, // 8 L_HAND
                B_CHEST,       // 9 R_SHOULDER
                B_R_SHOULDER,  // 10 R_UPPER_ARM
                B_R_UPPER_ARM, // 11 R_LOWER_ARM
                B_R_LOWER_ARM, // 12 R_HAND
                B_HIPS,        // 13 L_UPPER_LEG
                B_L_UPPER_LEG, // 14 L_LOWER_LEG
                B_L_LOWER_LEG, // 15 L_FOOT
                B_HIPS,        // 16 R_UPPER_LEG
                B_R_UPPER_LEG, // 17 R_LOWER_LEG
                B_R_LOWER_LEG  // 18 R_FOOT
        };

        float hipY = 0.85f * legScale;
        float spineY = hipY + 0.16f * torsoScale;
        float chestY = spineY + 0.18f * torsoScale;
        float neckY = chestY + 0.16f * torsoScale;
        float headY = neckY + 0.10f * torsoScale;

        float shoulderX = 0.08f * armScale;
        float upperArmX = 0.18f * armScale;
        float lowerArmX = upperArmX + 0.26f * armScale;
        float handX = lowerArmX + 0.24f * armScale;
        float armY = chestY + 0.08f * torsoScale;

        float hipX = 0.10f * legScale;
        float kneeY = hipY - 0.42f * legScale;
        float footY = kneeY - 0.40f * legScale;

        float[] pivots = new float[BASE_BONE_COUNT * 3];
        setPivot(pivots, B_HIPS, 0.0f, hipY, 0.0f);
        setPivot(pivots, B_SPINE, 0.0f, spineY, 0.0f);
        setPivot(pivots, B_CHEST, 0.0f, chestY, 0.0f);
        setPivot(pivots, B_NECK, 0.0f, neckY, 0.0f);
        setPivot(pivots, B_HEAD, 0.0f, headY, 0.0f);
        setPivot(pivots, B_L_SHOULDER, shoulderX, armY, 0.0f);
        setPivot(pivots, B_L_UPPER_ARM, upperArmX, armY, 0.0f);
        setPivot(pivots, B_L_LOWER_ARM, lowerArmX, armY - 0.05f * armScale, 0.0f);
        setPivot(pivots, B_L_HAND, handX, armY - 0.10f * armScale, 0.0f);
        setPivot(pivots, B_R_SHOULDER, -shoulderX, armY, 0.0f);
        setPivot(pivots, B_R_UPPER_ARM, -upperArmX, armY, 0.0f);
        setPivot(pivots, B_R_LOWER_ARM, -lowerArmX, armY - 0.05f * armScale, 0.0f);
        setPivot(pivots, B_R_HAND, -handX, armY - 0.10f * armScale, 0.0f);
        setPivot(pivots, B_L_UPPER_LEG, hipX, hipY - 0.02f * legScale, 0.0f);
        setPivot(pivots, B_L_LOWER_LEG, hipX, kneeY, 0.02f * legScale);
        setPivot(pivots, B_L_FOOT, hipX, footY, -0.02f * legScale);
        setPivot(pivots, B_R_UPPER_LEG, -hipX, hipY - 0.02f * legScale, 0.0f);
        setPivot(pivots, B_R_LOWER_LEG, -hipX, kneeY, 0.02f * legScale);
        setPivot(pivots, B_R_FOOT, -hipX, footY, -0.02f * legScale);

        int[] roles = new int[BoneRole.COUNT];
        Arrays.fill(roles, -1);
        roles[BoneRole.HIPS.ordinal()] = B_HIPS;
        roles[BoneRole.SPINE.ordinal()] = B_SPINE;
        roles[BoneRole.HEAD.ordinal()] = B_HEAD;
        roles[BoneRole.LEFT_UPPER_ARM.ordinal()] = B_L_UPPER_ARM;
        roles[BoneRole.LEFT_LOWER_ARM.ordinal()] = B_L_LOWER_ARM;
        roles[BoneRole.LEFT_HAND.ordinal()] = B_L_HAND;
        roles[BoneRole.RIGHT_UPPER_ARM.ordinal()] = B_R_UPPER_ARM;
        roles[BoneRole.RIGHT_LOWER_ARM.ordinal()] = B_R_LOWER_ARM;
        roles[BoneRole.RIGHT_HAND.ordinal()] = B_R_HAND;
        roles[BoneRole.LEFT_UPPER_LEG.ordinal()] = B_L_UPPER_LEG;
        roles[BoneRole.LEFT_LOWER_LEG.ordinal()] = B_L_LOWER_LEG;
        roles[BoneRole.LEFT_FOOT.ordinal()] = B_L_FOOT;
        roles[BoneRole.RIGHT_UPPER_LEG.ordinal()] = B_R_UPPER_LEG;
        roles[BoneRole.RIGHT_LOWER_LEG.ordinal()] = B_R_LOWER_LEG;
        roles[BoneRole.RIGHT_FOOT.ordinal()] = B_R_FOOT;
        if (includeOptionalRoles) {
            roles[BoneRole.CHEST.ordinal()] = B_CHEST;
            roles[BoneRole.NECK.ordinal()] = B_NECK;
            roles[BoneRole.LEFT_SHOULDER.ordinal()] = B_L_SHOULDER;
            roles[BoneRole.RIGHT_SHOULDER.ordinal()] = B_R_SHOULDER;
        }
        return RigDescriptor.of(parents, pivots, roles);
    }

    private static void setPivot(float[] pivots, int idx, float x, float y, float z) {
        pivots[idx * 3] = x;
        pivots[idx * 3 + 1] = y;
        pivots[idx * 3 + 2] = z;
    }

    /**
     * Constructs valid 3x4 delta skinning matrices {@code D[b] = T(p_b + offset) * R_b * T(-p_b)}
     * matching {@code SkinPose.matrices} layout.
     */
    private static float[] buildPosedMatrices(
            RigDescriptor rig,
            float rotX,
            float rotY,
            float rotZ,
            float tx,
            float ty,
            float tz
    ) {
        float[] mats = new float[rig.boneCount() * FbxRetargeter.FLOATS_PER_MATRIX];
        Matrix4f m = new Matrix4f();
        Vector3f p = new Vector3f();
        for (int b = 0; b < rig.boneCount(); b++) {
            rig.pivot(b, p);
            float factor = 1.0f + (b % 4) * 0.15f;
            m.identity()
                    .translate(p.x + tx, p.y + ty, p.z + tz)
                    .rotateXYZ(rotX * factor, rotY * factor, rotZ * factor)
                    .translate(-p.x, -p.y, -p.z);
            FbxRetargeter.writeSanitizedMatrix4f(m, mats, b * FbxRetargeter.FLOATS_PER_MATRIX);
        }
        return mats;
    }
}
