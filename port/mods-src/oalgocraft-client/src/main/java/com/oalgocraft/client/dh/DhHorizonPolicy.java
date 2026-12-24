package com.oalgocraft.client.dh;

/**
 * Pure policy helpers for Distant Horizons seamless-horizon mixins.
 * Kept free of MC/DH runtime references so JUnit 5 tests can exhaustively verify
 * overdraw clamping and TimSort strict weak ordering invariants.
 */
public final class DhHorizonPolicy {
    public static final int NEAR_RING_EXTRA_BLOCKS = 384; // +24 chunks beyond vanilla render distance
    public static final int NEAR_RING_MIN_BLOCKS = 640;   // minimum 40-chunk near ring
    public static final float MIN_DYNAMIC_NEAR_CLIP_BLOCKS = 1.0f;

    /** 8-ray unit step directions (4 cardinal + 4 diagonal) for loaded-chunk radius probing. */
    public static final int[] PROBE_RAY_DX = { 1, -1,  0,  0,  1,  1, -1, -1 };
    public static final int[] PROBE_RAY_DZ = { 0,  0,  1, -1,  1, -1,  1, -1 };

    private DhHorizonPolicy() {}

    /**
     * Dynamically scales Distant Horizons' near clip plane distance when fewer than
     * {@code optionsRd} chunks are actually loaded around the player (e.g. immediately after
     * {@code /tp} or fast flight).
     *
     * <p>When {@code minLoadedRadius >= optionsRd}, returns {@code nativeNearClip} completely
     * unchanged so DH's native shaders-OFF overdraw protection ({@code 0.90f}) keeps LODs out
     * of translucent vanilla ocean water. When fewer chunks are loaded, scales proportionally
     * to {@code max(0, minLoadedRadius - 1) / optionsRd}, clamped to {@code [1.0f, nativeNearClip]},
     * sealing the void moat right up to the loaded chunk frontier.
     */
    public static float computeDynamicNearClip(float nativeNearClip, int optionsRd, int minLoadedRadius) {
        if (nativeNearClip <= MIN_DYNAMIC_NEAR_CLIP_BLOCKS || optionsRd <= 1) {
            return nativeNearClip;
        }
        if (minLoadedRadius >= optionsRd) {
            return nativeNearClip;
        }
        int safeLoaded = Math.max(0, minLoadedRadius - 1);
        float scaled = nativeNearClip * ((float) safeLoaded / (float) optionsRd);
        if (scaled < MIN_DYNAMIC_NEAR_CLIP_BLOCKS) {
            return MIN_DYNAMIC_NEAR_CLIP_BLOCKS;
        }
        return Math.min(nativeNearClip, scaled);
    }

    /**
     * Radius (in blocks) of the near border ring around the player whose missing DH sections
     * are prioritized ahead of far-away coarsest tree-root sections.
     */
    public static int nearRingRadiusBlocks(int renderDistanceChunks) {
        int clampedRd = Math.max(0, renderDistanceChunks);
        return Math.max(clampedRd * 16 + NEAR_RING_EXTRA_BLOCKS, NEAR_RING_MIN_BLOCKS);
    }

    /**
     * Computes squared 2D Euclidean distance from the player to a section center in blocks
     * using 64-bit arithmetic to avoid overflow at large world coordinates.
     */
    public static long distSqBlocks(int playerX, int playerZ, int sectionCenterX, int sectionCenterZ) {
        long dx = (long) sectionCenterX - (long) playerX;
        long dz = (long) sectionCenterZ - (long) playerZ;
        return dx * dx + dz * dz;
    }

    /**
     * Pre-comparator for {@code LodQuadTree#lambda$loadQueuedSections$0}.
     *
     * <p>Partitions all sections into three strictly ordered buckets:
     * <ol>
     *   <li>Missing ({@code !canRender}) inside the near border ring ({@code distSq <= radiusSq}):
     *       totally ordered by {@code (distSq, detailLevel, pos)}.</li>
     *   <li>Missing ({@code !canRender}) outside the near border ring: delegates to DH's existing
     *       comparator (returns {@code null}).</li>
     *   <li>Already renderable ({@code canRender}): delegates to DH's existing comparator
     *       (returns {@code null}).</li>
     * </ol>
     *
     * <p>Because buckets are disjoint and Bucket 0 is a strict total order while Buckets 1 and 2
     * delegate only within-bucket to DH's comparator, the combined comparator strictly satisfies
     * Java {@code TimSort} reflexivity, antisymmetry, and transitivity.
     *
     * @return comparison result ({@code -1}, {@code 0}, {@code 1}) when decided here, or
     *         {@code null} to let DH's original comparator decide.
     */
    public static Integer comparePreDh(
            boolean aCanRender, long aPos, byte aDetail, int aCenterX, int aCenterZ,
            boolean bCanRender, long bPos, byte bDetail, int bCenterX, int bCenterZ,
            int playerX, int playerZ, long nearRingRadiusSq) {
        if (aCanRender != bCanRender) {
            return aCanRender ? 1 : -1;
        }
        if (aCanRender) {
            return null;
        }

        long distSqA = distSqBlocks(playerX, playerZ, aCenterX, aCenterZ);
        long distSqB = distSqBlocks(playerX, playerZ, bCenterX, bCenterZ);
        boolean inNearA = distSqA <= nearRingRadiusSq;
        boolean inNearB = distSqB <= nearRingRadiusSq;

        if (inNearA != inNearB) {
            return inNearA ? -1 : 1;
        }
        if (inNearA) {
            int cmp = Long.compare(distSqA, distSqB);
            if (cmp != 0) {
                return cmp;
            }
            cmp = Byte.compare(aDetail, bDetail);
            if (cmp != 0) {
                return cmp;
            }
            return Long.compare(aPos, bPos);
        }
        return null;
    }
}
