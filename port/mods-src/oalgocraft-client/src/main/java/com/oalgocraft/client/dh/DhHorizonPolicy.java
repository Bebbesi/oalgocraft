package com.oalgocraft.client.dh;

/**
 * Pure policy helpers for Distant Horizons seamless-horizon mixins.
 * Kept free of MC/DH runtime references so JUnit 5 tests can exhaustively verify
 * overdraw clamping and TimSort strict weak ordering invariants.
 */
public final class DhHorizonPolicy {
    public static final float AUTO_OVERDRAW_MAX = 0.30f;
    public static final int NEAR_RING_EXTRA_BLOCKS = 384; // +24 chunks beyond vanilla render distance
    public static final int NEAR_RING_MIN_BLOCKS = 640;   // minimum 40-chunk near ring

    private DhHorizonPolicy() {}

    /**
     * In DH AUTO overdraw mode ({@code configuredOverdraw < 0}), caps {@code overdrawFactor}
     * at {@link #AUTO_OVERDRAW_MAX} (0.30f) so non-shader mode doesn't clip near LODs at 0.90f
     * and open a void gap behind vanilla chunks. Preserves manual positive values, Iris shader
     * mode (0.20f), and fast-movement dynamic reduction (&lt; 0.30f).
     */
    public static float clampAutoOverdrawFactor(float overdrawFactor, float configuredOverdraw) {
        if (configuredOverdraw < 0.0f && overdrawFactor > AUTO_OVERDRAW_MAX) {
            return AUTO_OVERDRAW_MAX;
        }
        return overdrawFactor;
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
