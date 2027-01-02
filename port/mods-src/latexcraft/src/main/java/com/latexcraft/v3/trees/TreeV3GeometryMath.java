package com.latexcraft.v3.trees;

import net.minecraft.core.Direction;

/**
 * Pure deterministic geometry and anti-floating safety math shared by all LatexCraft V3 custom
 * MC 26.4 tree placers ({@link ButtressHollowTrunkPlacer}, {@link CascadingCanopyFoliagePlacer},
 * {@link StiltArchRootPlacer}, {@link V3CanopyVineAndSapDecorator}).
 *
 * <p>Guarantees zero far-chunk warnings (strict Chebyshev horizontal reach {@code <= 7}),
 * walkable 3x3 hollow-ring doorways on {@code hollow_root_giant} trunks, strictly grounded
 * buttress/stilt root columns, and non-flooding hanging vine lengths.
 */
public final class TreeV3GeometryMath {

    /** Strict horizontal Chebyshev reach cap from feature origin (zero far-chunk writes). */
    public static final int MAX_SAFE_TREE_REACH = 7;

    /** Maximum downward ground-search depth for buttress and stilt roots. */
    public static final int MAX_ROOT_GROUND_DEPTH = 8;

    /** Golden angle (~137.508 deg) for natural phyllotaxis bough/root distribution. */
    public static final double GOLDEN_ANGLE_RAD = 2.399963229728653;

    private TreeV3GeometryMath() {}

    /** Returns {@code true} iff {@code (tx, tz)} stays within the safe 7-block worldgen write fence. */
    public static boolean isWithinSafeReach(int originX, int originZ, int targetX, int targetZ) {
        return Math.abs(targetX - originX) <= MAX_SAFE_TREE_REACH
                && Math.abs(targetZ - originZ) <= MAX_SAFE_TREE_REACH;
    }

    /**
     * Returns {@code true} if {@code (dx, dz)} in {@code [-1, 1] x [-1, 1]} lies on the perimeter
     * ring of a walkable 3x3 hollow ancient trunk (center {@code (0, 0)} remains open walkable air!).
     */
    public static boolean isHollowRingPerimeter(int dx, int dz) {
        return Math.abs(dx) <= 1 && Math.abs(dz) <= 1 && !(dx == 0 && dz == 0);
    }

    /**
     * Returns {@code true} if a perimeter cell on a 3x3 hollow ancient trunk should remain open as
     * a walkable arched entranceway (height {@code 0..2} on selected cardinal faces so a 2-block-tall
     * player can walk cleanly right inside the hollow trunk!).
     */
    public static boolean isHollowTrunkDoorway(int dx, int dz, int localY, int doorwayMask) {
        if (localY < 0 || localY > 2) {
            return false;
        }
        // Only cardinal midpoints (never corners) form arched doorways
        if (dx == 0 && dz == -1) {
            return (doorwayMask & 1) != 0; // north
        }
        if (dx == 0 && dz == 1) {
            return (doorwayMask & 2) != 0; // south
        }
        if (dx == -1 && dz == 0) {
            return (doorwayMask & 4) != 0; // west
        }
        if (dx == 1 && dz == 0) {
            return (doorwayMask & 8) != 0; // east
        }
        return false;
    }

    /**
     * Computes buttress root ridge height at radial step {@code step} ({@code 1..reach}) tapering
     * gracefully outward from {@code peakHeight}.
     */
    public static int computeButtressRidgeHeight(int peakHeight, int step, int reach) {
        if (peakHeight <= 0 || reach <= 0 || step <= 0) {
            return Math.max(0, peakHeight);
        }
        double frac = Math.min(1.0, (double) step / (reach + 0.30));
        return Math.max(0, (int) Math.floor(peakHeight * (1.0 - frac * 0.88)));
    }

    /**
     * Computes the horizontal radius of a conifer pagoda whorl at vertical offset {@code dyFromTop}
     * ({@code 0 = apex}, increasing downward toward base).
     */
    public static int computeConiferLayerRadius(int dyFromTop, int foliageHeight, int maxRadius) {
        if (dyFromTop <= 0) {
            return 0;
        }
        int clampedMax = Math.max(1, Math.min(4, maxRadius));
        if (dyFromTop == 1) {
            return 1;
        }
        if (foliageHeight <= 2) {
            return clampedMax;
        }
        double progress = Math.min(1.0, (double) dyFromTop / Math.max(1, foliageHeight - 1));
        int base = Math.max(1, (int) Math.round(1.0 + progress * (clampedMax - 1.0)));
        // Subtle tiered sawtooth stepping for authentic volcanic highland conifer silhouette
        if (dyFromTop >= 3 && dyFromTop % 3 == 0 && base > 1) {
            return base - 1;
        }
        return Math.min(clampedMax, base);
    }

    /**
     * Pure grounding depth solver: given boolean flags {@code solidBelow[d]} scanning downward from
     * {@code d = 0..maxDepth-1}, returns the number of extension blocks needed to meet solid ground,
     * or {@code -1} if no solid anchor exists (anti-floating safeguard!).
     */
    public static int solveGroundExtensionDepth(boolean[] solidBelow, int maxDepth) {
        if (solidBelow == null || maxDepth <= 0) {
            return -1;
        }
        int cap = Math.min(solidBelow.length, Math.min(MAX_ROOT_GROUND_DEPTH, maxDepth));
        for (int d = 0; d < cap; d++) {
            if (solidBelow[d]) {
                return d;
            }
        }
        return -1;
    }

    /**
     * Pure safe hanging-vine length solver: clamps {@code desiredLength} against available dry air
     * below a canopy leaf, keeping 1 block clearance above floors/liquids when longer than 1 block.
     */
    public static int computeSafeHangingVineLength(int availableDryAir, boolean hitObstacleBelow, int desiredLength) {
        if (availableDryAir <= 0 || desiredLength <= 0) {
            return 0;
        }
        int cap = Math.max(1, Math.min(8, desiredLength));
        if (availableDryAir > cap) {
            return cap;
        }
        if (hitObstacleBelow && availableDryAir > 1) {
            return availableDryAir - 1;
        }
        return Math.min(cap, availableDryAir);
    }

    /** Picks dominant block axis for an oriented branch/root vector. */
    public static Direction.Axis dominantAxis(int dx, int dy, int dz) {
        int ax = Math.abs(dx);
        int ay = Math.abs(dy);
        int az = Math.abs(dz);
        if (ay >= ax && ay >= az) {
            return Direction.Axis.Y;
        }
        return (ax >= az) ? Direction.Axis.X : Direction.Axis.Z;
    }
}
