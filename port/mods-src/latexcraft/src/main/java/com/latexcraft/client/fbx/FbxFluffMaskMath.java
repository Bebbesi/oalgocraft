package com.latexcraft.client.fbx;

import java.util.Arrays;
import org.jetbrains.annotations.Nullable;

/**
 * Pure-Java outfit-driven elbow &amp; leg/calf fluff hiding logic for {@code fbxskins} avatars
 * (e.g. Callie's {@code Body_ExtraFluff} part and compatible avatars).
 *
 * <p>Contains ZERO {@code dev.fbxskins.*} or {@code net.minecraft.*} imports so it is 100%
 * dedicated-server safe and directly unit-testable in standalone JUnit 5.
 *
 * <p>Detection relies purely on humanoid bone-role primary vertex weights (no fragile FBX material
 * name matching required), so it works identically on local avatars and remote multiplayer players
 * whose baked {@code SkinModel} does not retain original material names.
 */
public final class FbxFluffMaskMath {
    /** Bitmask: hide no fluff. */
    public static final int HIDE_NONE = 0;
    /** Bitmask: hide elbow/forearm fluff (triggered by catsuit chest or gloves). */
    public static final int HIDE_ELBOW_FLUFF = 1;
    /** Bitmask: hide calf/lower-leg fluff (triggered by catsuit legs, boots, or rubber-steel legs/boots). */
    public static final int HIDE_LEG_FLUFF = 2;
    /** Bitmask: hide both elbow and leg fluff. */
    public static final int HIDE_BOTH = HIDE_ELBOW_FLUFF | HIDE_LEG_FLUFF;

    public static final int MIN_FLUFF_VERTS = 16;
    public static final int MAX_FLUFF_VERTS = 8000;

    private static final int INFLUENCES = 4;
    private static final int[] EMPTY_QUADS = new int[0];

    private FbxFluffMaskMath() {}

    /**
     * Action to apply to a single {@code SkinModel.Part} under the active outfit hide mask.
     */
    public enum PartAction {
        /** Draw the part normally using the fast indexed GPU path. */
        PASS_THROUGH,
        /** Skip drawing the entire part (both fill and outline). */
        HIDE_ALL,
        /** Draw only the cached filtered quad subset returned by {@link PartFluffPlan#quadsForMask(int)}. */
        FILTERED_QUADS
    }

    /**
     * Precomputed per-part fluff classification and cached quad slices (zero per-frame allocations).
     */
    public static final class PartFluffPlan {
        public static final PartFluffPlan PASS_THROUGH_PLAN =
                new PartFluffPlan(false, false, EMPTY_QUADS, EMPTY_QUADS);

        private final boolean hasElbow;
        private final boolean hasLeg;
        private final int[] quadsWithoutElbow;
        private final int[] quadsWithoutLeg;

        private PartFluffPlan(
                boolean hasElbow,
                boolean hasLeg,
                int[] quadsWithoutElbow,
                int[] quadsWithoutLeg
        ) {
            this.hasElbow = hasElbow;
            this.hasLeg = hasLeg;
            this.quadsWithoutElbow = quadsWithoutElbow;
            this.quadsWithoutLeg = quadsWithoutLeg;
        }

        public boolean isFluffPart() {
            return hasElbow || hasLeg;
        }

        public boolean hasElbow() {
            return hasElbow;
        }

        public boolean hasLeg() {
            return hasLeg;
        }

        public int[] quadsWithoutElbow() {
            return quadsWithoutElbow;
        }

        public int[] quadsWithoutLeg() {
            return quadsWithoutLeg;
        }

        public PartAction actionForMask(int hideMask) {
            if (!isFluffPart() || hideMask == HIDE_NONE) {
                return PartAction.PASS_THROUGH;
            }
            boolean stripElbow = hasElbow && (hideMask & HIDE_ELBOW_FLUFF) != 0;
            boolean stripLeg = hasLeg && (hideMask & HIDE_LEG_FLUFF) != 0;
            if (!stripElbow && !stripLeg) {
                return PartAction.PASS_THROUGH;
            }
            if (stripElbow && stripLeg) {
                return PartAction.HIDE_ALL;
            }
            if (stripElbow) {
                return hasLeg && quadsWithoutElbow.length > 0
                        ? PartAction.FILTERED_QUADS
                        : PartAction.HIDE_ALL;
            }
            return hasElbow && quadsWithoutLeg.length > 0
                    ? PartAction.FILTERED_QUADS
                    : PartAction.HIDE_ALL;
        }

        /**
         * Returns the cached filtered quad array for {@link PartAction#FILTERED_QUADS}, or
         * {@code null} when {@link #actionForMask(int)} is not {@code FILTERED_QUADS}.
         */
        public @Nullable int[] quadsForMask(int hideMask) {
            if (actionForMask(hideMask) != PartAction.FILTERED_QUADS) {
                return null;
            }
            return (hideMask & HIDE_ELBOW_FLUFF) != 0 ? quadsWithoutElbow : quadsWithoutLeg;
        }
    }

    /**
     * Computes which avatar fluff regions should be hidden based on the currently worn (and
     * client-visible) outfit pieces.
     *
     * <p>Heels, gas masks, collars, harness, rubber-steel helmet, and short-sleeve rubber-steel
     * chestplate intentionally leave uncovered elbow/leg fluff visible.
     */
    public static int computeHideMask(
            boolean catsuitChest,
            boolean catsuitLegs,
            boolean gloves,
            boolean boots,
            boolean rsLegs,
            boolean rsBoots
    ) {
        int mask = HIDE_NONE;
        if (catsuitChest || gloves) {
            mask |= HIDE_ELBOW_FLUFF;
        }
        if (catsuitLegs || boots || rsLegs || rsBoots) {
            mask |= HIDE_LEG_FLUFF;
        }
        return mask;
    }

    /**
     * Computes the fluff hide mask from a {@link FbxWearableRenderData} snapshot respecting
     * optional per-slot visibility overrides (so hiding a piece via {@code /latexcraft fbx toggle}
     * makes the underlying fluff reappear immediately).
     */
    public static int computeHideMaskFromRenderData(
            @Nullable FbxWearableRenderData data,
            boolean catsuitVisible,
            boolean glovesVisible,
            boolean bootsVisible,
            boolean rsLegsVisible,
            boolean rsBootsVisible
    ) {
        if (data == null || !data.hasAnyEquipped()) {
            return HIDE_NONE;
        }
        return computeHideMask(
                catsuitVisible && data.isCatsuitChestEquipped(),
                catsuitVisible && data.isCatsuitLeggingsEquipped(),
                glovesVisible && data.isEquipped(FbxWearableSlot.GLOVES),
                bootsVisible && data.isEquipped(FbxWearableSlot.BOOTS),
                rsLegsVisible && data.isEquipped(FbxWearableSlot.RUBBER_STEEL_LEGGINGS),
                rsBootsVisible && data.isEquipped(FbxWearableSlot.RUBBER_STEEL_BOOTS)
        );
    }

    /**
     * Classifies a single {@code SkinModel.Part} by checking primary vertex bone roles.
     *
     * <p>Requires {@code otherCount == 0} and {@code lowerArmCount > 0} for elbow fluff (so
     * upper-arm accessories like {@code Acc_ArmBangles} with 100% {@code UPPER_ARM} are never
     * matched), and {@code lowerLegCount > 0} for leg/calf fluff.
     *
     * @param roleToBone array mapping {@link FbxRetargeter.BoneRole#ordinal()} -&gt; bone index
     * @param boneIndices flat model bone-index array ({@code 4} shorts per vertex)
     * @param firstVertex first vertex index belonging to this part
     * @param vertexCount number of vertices in this part
     * @param quads quad index array ({@code 4} vertex indices per quad)
     */
    public static PartFluffPlan analyzePart(
            int[] roleToBone,
            short[] boneIndices,
            int firstVertex,
            int vertexCount,
            int[] quads
    ) {
        if (roleToBone == null || boneIndices == null || quads == null
                || vertexCount < MIN_FLUFF_VERTS || vertexCount > MAX_FLUFF_VERTS
                || firstVertex < 0 || quads.length < 4 || (quads.length & 3) != 0) {
            return PartFluffPlan.PASS_THROUGH_PLAN;
        }
        int endVertex = firstVertex + vertexCount;
        if (endVertex * INFLUENCES > boneIndices.length) {
            return PartFluffPlan.PASS_THROUGH_PLAN;
        }

        int lUpperArm = roleBone(roleToBone, FbxRetargeter.BoneRole.LEFT_UPPER_ARM);
        int rUpperArm = roleBone(roleToBone, FbxRetargeter.BoneRole.RIGHT_UPPER_ARM);
        int lLowerArm = roleBone(roleToBone, FbxRetargeter.BoneRole.LEFT_LOWER_ARM);
        int rLowerArm = roleBone(roleToBone, FbxRetargeter.BoneRole.RIGHT_LOWER_ARM);
        int lLowerLeg = roleBone(roleToBone, FbxRetargeter.BoneRole.LEFT_LOWER_LEG);
        int rLowerLeg = roleBone(roleToBone, FbxRetargeter.BoneRole.RIGHT_LOWER_LEG);

        if (lLowerArm < 0 && rLowerArm < 0 && lLowerLeg < 0 && rLowerLeg < 0) {
            return PartFluffPlan.PASS_THROUGH_PLAN;
        }

        int upperArmCount = 0;
        int lowerArmCount = 0;
        int lowerLegCount = 0;
        int otherCount = 0;

        for (int v = firstVertex; v < endVertex; v++) {
            int b = boneIndices[v * INFLUENCES] & 0xFFFF;
            if ((lLowerArm >= 0 && b == lLowerArm) || (rLowerArm >= 0 && b == rLowerArm)) {
                lowerArmCount++;
            } else if ((lUpperArm >= 0 && b == lUpperArm) || (rUpperArm >= 0 && b == rUpperArm)) {
                upperArmCount++;
            } else if ((lLowerLeg >= 0 && b == lLowerLeg) || (rLowerLeg >= 0 && b == rLowerLeg)) {
                lowerLegCount++;
            } else {
                otherCount++;
                return PartFluffPlan.PASS_THROUGH_PLAN;
            }
        }

        if (otherCount != 0) {
            return PartFluffPlan.PASS_THROUGH_PLAN;
        }
        boolean hasElbow = lowerArmCount > 0 && upperArmCount <= lowerArmCount;
        boolean hasLeg = lowerLegCount > 0;
        if (!hasElbow && !hasLeg) {
            return PartFluffPlan.PASS_THROUGH_PLAN;
        }
        if (upperArmCount > 0 && !hasElbow) {
            return PartFluffPlan.PASS_THROUGH_PLAN;
        }

        if (hasElbow && !hasLeg) {
            return new PartFluffPlan(true, false, EMPTY_QUADS, quads);
        }
        if (!hasElbow) {
            return new PartFluffPlan(false, true, quads, EMPTY_QUADS);
        }

        int[] withoutElbow = new int[quads.length];
        int[] withoutLeg = new int[quads.length];
        int nNoElbow = 0;
        int nNoLeg = 0;

        for (int i = 0; i < quads.length; i += 4) {
            int armCorners = 0;
            int legCorners = 0;
            for (int c = 0; c < 4; c++) {
                int vi = quads[i + c];
                if (vi < 0 || vi * INFLUENCES >= boneIndices.length) {
                    continue;
                }
                int b = boneIndices[vi * INFLUENCES] & 0xFFFF;
                if ((lLowerArm >= 0 && b == lLowerArm)
                        || (rLowerArm >= 0 && b == rLowerArm)
                        || (lUpperArm >= 0 && b == lUpperArm)
                        || (rUpperArm >= 0 && b == rUpperArm)) {
                    armCorners++;
                } else if ((lLowerLeg >= 0 && b == lLowerLeg)
                        || (rLowerLeg >= 0 && b == rLowerLeg)) {
                    legCorners++;
                }
            }
            if (armCorners >= legCorners && armCorners > 0) {
                withoutLeg[nNoLeg++] = quads[i];
                withoutLeg[nNoLeg++] = quads[i + 1];
                withoutLeg[nNoLeg++] = quads[i + 2];
                withoutLeg[nNoLeg++] = quads[i + 3];
            } else {
                withoutElbow[nNoElbow++] = quads[i];
                withoutElbow[nNoElbow++] = quads[i + 1];
                withoutElbow[nNoElbow++] = quads[i + 2];
                withoutElbow[nNoElbow++] = quads[i + 3];
            }
        }

        int[] finalNoElbow = nNoElbow == 0 ? EMPTY_QUADS : Arrays.copyOf(withoutElbow, nNoElbow);
        int[] finalNoLeg = nNoLeg == 0 ? EMPTY_QUADS : Arrays.copyOf(withoutLeg, nNoLeg);
        return new PartFluffPlan(hasElbow, hasLeg, finalNoElbow, finalNoLeg);
    }

    private static int roleBone(int[] roleToBone, FbxRetargeter.BoneRole role) {
        int ord = role.ordinal();
        return ord < roleToBone.length ? roleToBone[ord] : -1;
    }
}
