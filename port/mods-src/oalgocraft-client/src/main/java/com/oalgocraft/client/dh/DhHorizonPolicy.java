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
    /** Minimum DH near clip (2 chunks) whenever the player's own chunk is already loaded. */
    public static final float LOADED_CHUNK_MIN_NEAR_CLIP_BLOCKS = 32.0f;

    /** 8-ray unit step directions (4 cardinal + 4 diagonal) for loaded-chunk radius probing. */
    public static final int[] PROBE_RAY_DX = { 1, -1,  0,  0,  1,  1, -1, -1 };
    public static final int[] PROBE_RAY_DZ = { 0,  0,  1, -1,  1, -1,  1, -1 };

    private DhHorizonPolicy() {}

    /**
     * Returns the 2nd-smallest loaded radius across the probed rays so a single checkerboard
     * missing chunk on one ray cannot collapse DH's near clip plane into loaded terrain.
     */
    public static int secondSmallestRay(int[] rayRadii) {
        if (rayRadii == null || rayRadii.length == 0) {
            return 0;
        }
        if (rayRadii.length == 1) {
            return Math.max(0, rayRadii[0]);
        }
        int min1 = Integer.MAX_VALUE;
        int min2 = Integer.MAX_VALUE;
        for (int r : rayRadii) {
            int v = Math.max(0, r);
            if (v <= min1) {
                min2 = min1;
                min1 = v;
            } else if (v < min2) {
                min2 = v;
            }
        }
        return min2;
    }

    /**
     * Dynamically scales Distant Horizons' near clip plane distance when fewer than
     * {@code optionsRd} chunks are actually loaded around the player (e.g. immediately after
     * {@code /tp} or fast flight).
     *
     * <p>When {@code loadedRadius >= optionsRd}, returns {@code nativeNearClip} completely
     * unchanged so DH's native shaders-OFF overdraw protection ({@code 0.90f}) keeps LODs out
     * of translucent vanilla ocean water. When fewer chunks are loaded, scales proportionally
     * to {@code max(0, loadedRadius - 1) / optionsRd}, clamped to {@code [floor, nativeNearClip]}
     * where {@code floor} is {@value #LOADED_CHUNK_MIN_NEAR_CLIP_BLOCKS} blocks whenever the
     * player's own chunk is loaded (preventing {@code DOUBLE_PASS} X-ray holes inside loaded
     * terrain) or {@value #MIN_DYNAMIC_NEAR_CLIP_BLOCKS} block in unloaded void.
     */
    public static float computeDynamicNearClip(float nativeNearClip, int optionsRd, int loadedRadius) {
        return computeDynamicNearClip(nativeNearClip, optionsRd, loadedRadius, false);
    }

    public static float computeDynamicNearClip(
            float nativeNearClip, int optionsRd, int loadedRadius, boolean playerChunkLoaded) {
        float floor = playerChunkLoaded ? LOADED_CHUNK_MIN_NEAR_CLIP_BLOCKS : MIN_DYNAMIC_NEAR_CLIP_BLOCKS;
        float effectiveFloor = Math.min(nativeNearClip, floor);
        if (nativeNearClip <= effectiveFloor || optionsRd <= 1) {
            return nativeNearClip;
        }
        if (loadedRadius >= optionsRd) {
            return nativeNearClip;
        }
        int safeLoaded = Math.max(0, loadedRadius - 1);
        float scaled = nativeNearClip * ((float) safeLoaded / (float) optionsRd);
        if (scaled < effectiveFloor) {
            return effectiveFloor;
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
