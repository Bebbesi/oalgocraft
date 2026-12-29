package com.oalgocraft.client.dh;

import static org.junit.jupiter.api.Assertions.*;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Random;
import org.junit.jupiter.api.Test;

final class DhHorizonPolicyTest {

    @Test
    void nearRingRadiusFormula() {
        assertEquals(640, DhHorizonPolicy.nearRingRadiusBlocks(8));
        assertEquals(640, DhHorizonPolicy.nearRingRadiusBlocks(12));
        assertEquals(640, DhHorizonPolicy.nearRingRadiusBlocks(16));
        assertEquals(768, DhHorizonPolicy.nearRingRadiusBlocks(24));
        assertEquals(896, DhHorizonPolicy.nearRingRadiusBlocks(32));
    }

    @Test
    void dynamicNearClipSealsPostTpVoidMoatAndRestoresNativeClipWhenLoaded() {
        float nativeClip = 172.8f; // RD=12 * 16 * 0.90f
        // Fully loaded -> exact native DH clip (zero black ocean slabs!)
        assertEquals(nativeClip, DhHorizonPolicy.computeDynamicNearClip(nativeClip, 12, 12));
        assertEquals(nativeClip, DhHorizonPolicy.computeDynamicNearClip(nativeClip, 12, 16));

        // Fresh /tp with 0 or 1 loaded chunk -> clamps to 1.0f
        assertEquals(1.0f, DhHorizonPolicy.computeDynamicNearClip(nativeClip, 12, 0));
        assertEquals(1.0f, DhHorizonPolicy.computeDynamicNearClip(nativeClip, 12, 1));

        // Fresh /tp with 2x2 loaded chunks -> seals right up to loaded frontier (~14.4 blocks)
        assertEquals(14.4f, DhHorizonPolicy.computeDynamicNearClip(nativeClip, 12, 2), 0.01f);

        // Strictly monotonic non-decreasing expansion as chunks load in
        float prev = 0.0f;
        for (int r = 0; r <= 12; r++) {
            float c = DhHorizonPolicy.computeDynamicNearClip(nativeClip, 12, r);
            assertTrue(c >= prev, "Near clip decreased at r=" + r);
            assertTrue(c <= nativeClip, "Near clip exceeded native at r=" + r);
            prev = c;
        }
        assertEquals(nativeClip, prev);
    }

    @Test
    void secondSmallestRayIgnoresSingleCheckerboardGap() {
        // Single missing chunk on 1 of 8 rays must NOT collapse near clip to 0
        assertEquals(12, DhHorizonPolicy.secondSmallestRay(new int[]{12, 12, 12, 12, 12, 12, 12, 0}));
        assertEquals(8, DhHorizonPolicy.secondSmallestRay(new int[]{12, 8, 10, 12, 12, 0, 12, 9}));
        // Two rays at 0 -> legitimately returns 0
        assertEquals(0, DhHorizonPolicy.secondSmallestRay(new int[]{12, 0, 12, 12, 12, 0, 12, 12}));
        // All rays at 0 -> returns 0
        assertEquals(0, DhHorizonPolicy.secondSmallestRay(new int[]{0, 0, 0, 0, 0, 0, 0, 0}));
        // Edge cases
        assertEquals(0, DhHorizonPolicy.secondSmallestRay(new int[]{}));
        assertEquals(5, DhHorizonPolicy.secondSmallestRay(new int[]{5}));
        assertEquals(3, DhHorizonPolicy.secondSmallestRay(new int[]{-2, 3, 7}));
    }

    @Test
    void dynamicNearClipClampsTo32BlocksWhenPlayerChunkLoaded() {
        float nativeClip = 172.8f; // RD=12 * 16 * 0.90f
        // When player's own chunk is loaded, nearClip NEVER drops below 32.0f (2 chunks)
        assertEquals(32.0f, DhHorizonPolicy.computeDynamicNearClip(nativeClip, 12, 0, true), 0.001f);
        assertEquals(32.0f, DhHorizonPolicy.computeDynamicNearClip(nativeClip, 12, 1, true), 0.001f);
        assertEquals(32.0f, DhHorizonPolicy.computeDynamicNearClip(nativeClip, 12, 2, true), 0.001f);
        assertEquals(32.0f, DhHorizonPolicy.computeDynamicNearClip(nativeClip, 12, 3, true), 0.001f);
        // Above 32.0f scales normally up to nativeClip
        assertEquals(43.2f, DhHorizonPolicy.computeDynamicNearClip(nativeClip, 12, 4, true), 0.01f);
        assertEquals(nativeClip, DhHorizonPolicy.computeDynamicNearClip(nativeClip, 12, 12, true), 0.001f);

        // If nativeClip itself is smaller than 32.0f (e.g. tiny RD=2 with shaders), never exceed nativeClip
        assertEquals(20.0f, DhHorizonPolicy.computeDynamicNearClip(20.0f, 4, 0, true), 0.001f);
    }

    private record FakeSection(boolean canRender, boolean dirty, long pos, byte detail, int cx, int cz) {}

    private static Comparator<FakeSection> combinedComparator(int playerX, int playerZ, int rd, byte rootDetail) {
        long nearR = DhHorizonPolicy.nearRingRadiusBlocks(rd);
        long nearRSq = nearR * nearR;
        return (a, b) -> {
            Integer pre = DhHorizonPolicy.comparePreDh(
                    a.canRender, a.dirty, a.pos, a.detail, a.cx, a.cz,
                    b.canRender, b.dirty, b.pos, b.detail, b.cx, b.cz,
                    playerX, playerZ, nearRSq
            );
            if (pre != null) {
                return pre;
            }
            // Simulate DH's fallback comparator: coarsest root first, then distance from player
            boolean aRoot = a.detail >= rootDetail - 1;
            boolean bRoot = b.detail >= rootDetail - 1;
            if (aRoot != bRoot) {
                return aRoot ? -1 : 1;
            }
            long da = DhHorizonPolicy.distSqBlocks(playerX, playerZ, a.cx, a.cz);
            long db = DhHorizonPolicy.distSqBlocks(playerX, playerZ, b.cx, b.cz);
            int cmp = Long.compare(da, db);
            if (cmp != 0) {
                return cmp;
            }
            return Long.compare(a.pos, b.pos);
        };
    }

    @Test
    void yieldsToDhNativeWhenZoomActiveOrAnyArgumentNull() {
        assertFalse(DhHorizonPolicy.shouldYieldToDhNative(false, true, true, true));
        assertTrue(DhHorizonPolicy.shouldYieldToDhNative(true, true, true, true));
        assertTrue(DhHorizonPolicy.shouldYieldToDhNative(false, false, true, true));
        assertTrue(DhHorizonPolicy.shouldYieldToDhNative(false, true, false, true));
        assertTrue(DhHorizonPolicy.shouldYieldToDhNative(false, true, true, false));
    }

    @Test
    void missingNearRingAndDirtyNearRingSortBeforeFarUnloadedAndCleanRendered() {
        int px = 581, pz = 531;
        Comparator<FakeSection> cmp = combinedComparator(px, pz, 12, (byte) 9);

        FakeSection nearMissingDetail0 = new FakeSection(false, false, 1L, (byte) 0, px + 220, pz + 40);
        FakeSection nearMissingFurther = new FakeSection(false, false, 2L, (byte) 1, px + 500, pz);
        FakeSection nearDirtyPlaceholder = new FakeSection(true, true, 5L, (byte) 0, px + 240, pz + 20);
        FakeSection farMissingCoarseRoot = new FakeSection(false, false, 3L, (byte) 9, px + 4000, pz + 3000);
        FakeSection nearAlreadyRenderedClean = new FakeSection(true, false, 4L, (byte) 0, px + 64, pz);
        FakeSection farDirty = new FakeSection(true, true, 6L, (byte) 2, px + 3000, pz + 2000);

        List<FakeSection> list = new ArrayList<>(List.of(
                farDirty, nearAlreadyRenderedClean, farMissingCoarseRoot,
                nearDirtyPlaceholder, nearMissingFurther, nearMissingDetail0
        ));
        list.sort(cmp);

        assertEquals(nearMissingDetail0, list.get(0));
        assertEquals(nearMissingFurther, list.get(1));
        assertEquals(nearDirtyPlaceholder, list.get(2));
        assertEquals(farMissingCoarseRoot, list.get(3));
        // Bucket 3 contains nearAlreadyRenderedClean & farDirty
        assertTrue(list.subList(4, 6).contains(nearAlreadyRenderedClean));
        assertTrue(list.subList(4, 6).contains(farDirty));
    }

    @Test
    void randomized12000SectionsTimSortAndStrictWeakOrdering() {
        Random rng = new Random(0x0A160C4AF7L);
        int px = 581, pz = 531;
        int rd = 12;
        long nearR = DhHorizonPolicy.nearRingRadiusBlocks(rd);
        long nearRSq = nearR * nearR;
        Comparator<FakeSection> cmp = combinedComparator(px, pz, rd, (byte) 10);

        List<FakeSection> sections = new ArrayList<>(12_000);
        for (int i = 0; i < 12_000; i++) {
            boolean canRender = rng.nextInt(3) == 0;
            boolean dirty = rng.nextBoolean();
            byte detail = (byte) rng.nextInt(11);
            int range = rng.nextBoolean() ? 900 : 12_000;
            int cx = px + rng.nextInt(range * 2 + 1) - range;
            int cz = pz + rng.nextInt(range * 2 + 1) - range;
            // Include intentional duplicate coords & pos collisions to stress tie-breakers
            long pos = (i % 50 == 0 && i > 0) ? sections.get(i - 1).pos : ((long) i << 8) | detail;
            sections.add(new FakeSection(canRender, dirty, pos, detail, cx, cz));
        }

        // Must never throw IllegalArgumentException ("Comparison method violates its general contract!")
        assertDoesNotThrow(() -> sections.sort(cmp));

        // Verify 4-bucket monotonicity across all 12,000 sorted sections
        int maxBucketSeen = 0;
        long prevBucket0DistSq = -1L;
        long prevBucket1DistSq = -1L;
        for (FakeSection s : sections) {
            long dSq = DhHorizonPolicy.distSqBlocks(px, pz, s.cx, s.cz);
            int bucket = DhHorizonPolicy.sectionLoadBucket(s.canRender, s.dirty, dSq <= nearRSq);
            assertTrue(bucket >= maxBucketSeen, "Bucket out of order: " + bucket + " after " + maxBucketSeen);
            maxBucketSeen = bucket;
            if (bucket == 0) {
                assertTrue(dSq >= prevBucket0DistSq, "Near-ring missing distance decreased: " + dSq + " < " + prevBucket0DistSq);
                prevBucket0DistSq = dSq;
            } else if (bucket == 1) {
                assertTrue(dSq >= prevBucket1DistSq, "Near-ring dirty distance decreased: " + dSq + " < " + prevBucket1DistSq);
                prevBucket1DistSq = dSq;
            }
        }

        // Explicit reflexivity, antisymmetry, and transitivity check on 80-element sample
        int n = 80;
        List<FakeSection> sample = new ArrayList<>(n);
        for (int i = 0; i < n; i++) {
            sample.add(sections.get(i * (sections.size() / n)));
        }
        for (int i = 0; i < n; i++) {
            FakeSection a = sample.get(i);
            assertEquals(0, cmp.compare(a, a), "Reflexivity violated");
            for (int j = i + 1; j < n; j++) {
                FakeSection b = sample.get(j);
                int ab = Integer.signum(cmp.compare(a, b));
                int ba = Integer.signum(cmp.compare(b, a));
                assertEquals(-ab, ba, "Antisymmetry violated");
                for (int k = j + 1; k < n; k++) {
                    FakeSection c = sample.get(k);
                    int bc = Integer.signum(cmp.compare(b, c));
                    int ac = Integer.signum(cmp.compare(a, c));
                    if (ab <= 0 && bc <= 0) {
                        assertTrue(ac <= 0, "Transitivity violated");
                    }
                    if (ab >= 0 && bc >= 0) {
                        assertTrue(ac >= 0, "Transitivity violated");
                    }
                }
            }
        }
    }

    @Test
    void networkRequestPriorityPrefersNearFineOverCoarseCoveringPlayer() {
        int px = 0, pz = 0;
        // DL=0 right outside 12-chunk vanilla RD (center at 288, 32)
        int keyNearDl0 = DhHorizonPolicy.networkRequestPriorityKey(288, 32, (byte) 6, px, pz);
        // DL=1 further out (center at 576, 64)
        int keyMidDl1 = DhHorizonPolicy.networkRequestPriorityKey(576, 64, (byte) 7, px, pz);
        // DL=5 covering player (2048x2048, center at 1024, 1024) — previously scored -1024!
        int keyCoarseDl5 = DhHorizonPolicy.networkRequestPriorityKey(1024, 1024, (byte) 11, px, pz);

        assertTrue(keyNearDl0 >= 0);
        assertTrue(keyNearDl0 < keyMidDl1, "Near DL=0 must beat mid DL=1");
        assertTrue(keyMidDl1 < keyCoarseDl5, "Near/mid DL=0/1 must beat coarse DL=5 covering player");

        // Tie on center distance -> finer detail level wins
        int keyFineTie = DhHorizonPolicy.networkRequestPriorityKey(512, 512, (byte) 6, px, pz);
        int keyCoarseTie = DhHorizonPolicy.networkRequestPriorityKey(512, 512, (byte) 11, px, pz);
        assertTrue(keyFineTie < keyCoarseTie, "Finer detail level must win center-distance tie");

        // World border +/-30,000,000 must not overflow negative
        int keyFar = DhHorizonPolicy.networkRequestPriorityKey(30_000_000, -30_000_000, (byte) 11, -30_000_000, 30_000_000);
        assertTrue(keyFar >= 0, "Large world coordinates must remain non-negative");
    }

    @Test
    void primitivePreComparatorMatchesBoxedComparatorAcrossAllBuckets() {
        int px = 100, pz = -200;
        long nearR = DhHorizonPolicy.nearRingRadiusBlocks(12);
        long nearRSq = nearR * nearR;
        List<FakeSection> cases = List.of(
                new FakeSection(false, false, 1L, (byte) 0, px + 100, pz),
                new FakeSection(false, false, 2L, (byte) 1, px + 300, pz),
                new FakeSection(true, true, 3L, (byte) 0, px + 150, pz),
                new FakeSection(false, false, 4L, (byte) 8, px + 4000, pz),
                new FakeSection(true, false, 5L, (byte) 0, px + 50, pz),
                new FakeSection(true, true, 6L, (byte) 2, px + 3000, pz));

        for (FakeSection a : cases) {
            for (FakeSection b : cases) {
                Integer boxed = DhHorizonPolicy.comparePreDh(
                        a.canRender, a.dirty, a.pos, a.detail, a.cx, a.cz,
                        b.canRender, b.dirty, b.pos, b.detail, b.cx, b.cz,
                        px, pz, nearRSq);
                int prim = DhHorizonPolicy.comparePreDhInt(
                        a.canRender, a.dirty, a.pos, a.detail, a.cx, a.cz,
                        b.canRender, b.dirty, b.pos, b.detail, b.cx, b.cz,
                        px, pz, nearRSq);
                if (boxed == null) {
                    assertEquals(DhHorizonPolicy.DELEGATE_TO_DH, prim);
                } else {
                    assertEquals(boxed.intValue(), prim);
                }
            }
        }
    }
}
