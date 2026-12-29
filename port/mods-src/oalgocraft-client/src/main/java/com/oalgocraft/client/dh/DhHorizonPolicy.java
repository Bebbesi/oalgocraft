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
     * Returns {@code true} when {@code DhNearRingPriorityMixin} must yield immediately to DH's
     * native comparator without touching {@code Minecraft.getInstance()} — in particular while
     * spyglass zoom is active so DH keeps its native cone/crosshair prioritization.
     */
    public static boolean shouldYieldToDhNative(
            boolean zoomActive, boolean hasPlayerPos, boolean hasA, boolean hasB) {
        return zoomActive || !hasPlayerPos || !hasA || !hasB;
    }

    /**
     * Pre-comparator for {@code LodQuadTree#lambda$loadQueuedSections$0} (legacy 13-arg overload).
     */
    public static Integer comparePreDh(
            boolean aCanRender, long aPos, byte aDetail, int aCenterX, int aCenterZ,
            boolean bCanRender, long bPos, byte bDetail, int bCenterX, int bCenterZ,
            int playerX, int playerZ, long nearRingRadiusSq) {
        return comparePreDh(
                aCanRender, false, aPos, aDetail, aCenterX, aCenterZ,
                bCanRender, false, bPos, bDetail, bCenterX, bCenterZ,
                playerX, playerZ, nearRingRadiusSq);
    }

    /** Sentinel returned by {@link #comparePreDhInt} when comparison should delegate to DH's native comparator. */
    public static final int DELEGATE_TO_DH = Integer.MIN_VALUE;

    /**
     * Pre-comparator for {@code LodQuadTree#lambda$loadQueuedSections$0}.
     *
     * <p>Partitions all sections into four strictly ordered, disjoint buckets:
     * <ol>
     *   <li>Bucket 0: Missing ({@code !canRender}) inside the near border ring
     *       ({@code distSq <= nearRingRadiusSq}) — totally ordered by {@code (distSq, detailLevel, pos)}.</li>
     *   <li>Bucket 1: Already renderable but dirty ({@code canRender && dirty}) inside the near border ring
     *       (e.g. refining coarse downsampled placeholders right outside vanilla render distance) —
     *       totally ordered by {@code (distSq, detailLevel, pos)}.</li>
     *   <li>Bucket 2: Missing ({@code !canRender}) outside the near border ring — delegates to DH's
     *       existing comparator (returns {@code null}).</li>
     *   <li>Bucket 3: Already renderable ({@code canRender}) outside near-ring dirty — delegates to DH's
     *       existing comparator (returns {@code null}).</li>
     * </ol>
     *
     * <p>Because all four buckets are strictly disjoint, Buckets 0 and 1 are total orders, and
     * Buckets 2 and 3 delegate only within-bucket to DH's comparator (within which {@code canRender}
     * is constant), the combined comparator strictly satisfies Java {@code TimSort} reflexivity,
     * antisymmetry, and transitivity.
     *
     * @return comparison result ({@code -1}, {@code 0}, {@code 1}) when decided here, or
     *         {@code null} to let DH's original comparator decide.
     */
    public static Integer comparePreDh(
            boolean aCanRender, boolean aDirty, long aPos, byte aDetail, int aCenterX, int aCenterZ,
            boolean bCanRender, boolean bDirty, long bPos, byte bDetail, int bCenterX, int bCenterZ,
            int playerX, int playerZ, long nearRingRadiusSq) {
        int cmp = comparePreDhInt(
                aCanRender, aDirty, aPos, aDetail, aCenterX, aCenterZ,
                bCanRender, bDirty, bPos, bDetail, bCenterX, bCenterZ,
                playerX, playerZ, nearRingRadiusSq);
        return cmp == DELEGATE_TO_DH ? null : cmp;
    }

    /**
     * Allocation-free primitive variant of {@link #comparePreDh} for DH's {@code O(N log N)}
     * {@code TimSort} comparator hot loop. Returns {@link #DELEGATE_TO_DH} when DH's native
     * comparator should decide.
     */
    public static int comparePreDhInt(
            boolean aCanRender, boolean aDirty, long aPos, byte aDetail, int aCenterX, int aCenterZ,
            boolean bCanRender, boolean bDirty, long bPos, byte bDetail, int bCenterX, int bCenterZ,
            int playerX, int playerZ, long nearRingRadiusSq) {
        long distSqA = distSqBlocks(playerX, playerZ, aCenterX, aCenterZ);
        long distSqB = distSqBlocks(playerX, playerZ, bCenterX, bCenterZ);
        boolean inNearA = distSqA <= nearRingRadiusSq;
        boolean inNearB = distSqB <= nearRingRadiusSq;

        int bucketA = sectionLoadBucket(aCanRender, aDirty, inNearA);
        int bucketB = sectionLoadBucket(bCanRender, bDirty, inNearB);
        if (bucketA != bucketB) {
            return Integer.compare(bucketA, bucketB);
        }
        if (bucketA <= 1) {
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
        return DELEGATE_TO_DH;
    }

    static int sectionLoadBucket(boolean canRender, boolean dirty, boolean inNearRing) {
        if (!canRender) {
            return inNearRing ? 0 : 2;
        }
        return (dirty && inNearRing) ? 1 : 3;
    }

    /**
     * Computes a non-negative priority key for {@code AbstractFullDataNetworkRequestQueue#sendNextRequest}.
     *
     * <p>DH's native {@code getChebyshevSignedBlockDistance} subtracts {@code sectionWidth / 2}, giving
     * large negative scores (e.g. {@code -1024}) to coarse {@code DL=5} sections covering the player and
     * causing them to download ahead of crisp {@code DL=0} sections right outside vanilla render distance
     * (which then flood local SQLite with {@code DOWN_SAMPLED} 32x32 cubes).
     *
     * <p>Ranking by non-negative Chebyshev distance to the section <em>center</em> (shifted left 5 bits)
     * with finest {@code detailLevel} winning ties downloads near {@code DL=0} sections first in smooth
     * concentric rings.
     */
    public static int networkRequestPriorityKey(
            int centerX, int centerZ, byte detailLevel, int playerX, int playerZ) {
        long dx = Math.abs((long) centerX - (long) playerX);
        long dz = Math.abs((long) centerZ - (long) playerZ);
        long centerChebyshev = Math.max(dx, dz);
        long maxDist = (Integer.MAX_VALUE >>> 5) - 1L;
        long clampedDist = Math.min(centerChebyshev, maxDist);
        return (int) ((clampedDist << 5) | (detailLevel & 0x1F));
    }
}
