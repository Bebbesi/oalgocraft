package com.oalgocraft.client.dh;

import static org.junit.jupiter.api.Assertions.*;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Random;
import org.junit.jupiter.api.Test;

final class DhHorizonPolicyTest {

    @Test
    void clampsAutoOverdrawAbove030() {
        assertEquals(0.30f, DhHorizonPolicy.clampAutoOverdrawFactor(0.90f, -1.0f), 1e-6f);
        assertEquals(0.30f, DhHorizonPolicy.clampAutoOverdrawFactor(0.80f, -1.0f), 1e-6f);
        assertEquals(0.30f, DhHorizonPolicy.clampAutoOverdrawFactor(0.60f, -1.0f), 1e-6f);
        assertEquals(0.30f, DhHorizonPolicy.clampAutoOverdrawFactor(0.31f, -0.01f), 1e-6f);
    }

    @Test
    void preservesIrisShaderModeAndFastMovementInAutoMode() {
        assertEquals(0.20f, DhHorizonPolicy.clampAutoOverdrawFactor(0.20f, -1.0f), 1e-6f);
        assertEquals(0.18f, DhHorizonPolicy.clampAutoOverdrawFactor(0.18f, -1.0f), 1e-6f);
        assertEquals(0.30f, DhHorizonPolicy.clampAutoOverdrawFactor(0.30f, -1.0f), 1e-6f);
        assertEquals(0.05f, DhHorizonPolicy.clampAutoOverdrawFactor(0.05f, -1.0f), 1e-6f);
    }

    @Test
    void preservesManualPositiveOverdrawConfig() {
        assertEquals(0.90f, DhHorizonPolicy.clampAutoOverdrawFactor(0.90f, 0.90f), 1e-6f);
        assertEquals(0.60f, DhHorizonPolicy.clampAutoOverdrawFactor(0.60f, 0.60f), 1e-6f);
        assertEquals(0.45f, DhHorizonPolicy.clampAutoOverdrawFactor(0.45f, 0.0f), 1e-6f);
        assertEquals(0.20f, DhHorizonPolicy.clampAutoOverdrawFactor(0.20f, 0.20f), 1e-6f);
    }

    @Test
    void nearRingRadiusFormula() {
        assertEquals(640, DhHorizonPolicy.nearRingRadiusBlocks(8));
        assertEquals(640, DhHorizonPolicy.nearRingRadiusBlocks(12));
        assertEquals(640, DhHorizonPolicy.nearRingRadiusBlocks(16));
        assertEquals(768, DhHorizonPolicy.nearRingRadiusBlocks(24));
        assertEquals(896, DhHorizonPolicy.nearRingRadiusBlocks(32));
    }

    private record FakeSection(boolean canRender, long pos, byte detail, int cx, int cz) {}

    private static Comparator<FakeSection> combinedComparator(int playerX, int playerZ, int rd, byte rootDetail) {
        long nearR = DhHorizonPolicy.nearRingRadiusBlocks(rd);
        long nearRSq = nearR * nearR;
        return (a, b) -> {
            Integer pre = DhHorizonPolicy.comparePreDh(
                    a.canRender, a.pos, a.detail, a.cx, a.cz,
                    b.canRender, b.pos, b.detail, b.cx, b.cz,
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
    void missingNearRingAlwaysSortsBeforeFarCoarsestRootAndAlreadyRendered() {
        int px = 581, pz = 531;
        Comparator<FakeSection> cmp = combinedComparator(px, pz, 12, (byte) 9);

        FakeSection nearMissingDetail0 = new FakeSection(false, 1L, (byte) 0, px + 220, pz + 40);
        FakeSection nearMissingFurther = new FakeSection(false, 2L, (byte) 1, px + 500, pz);
        FakeSection farMissingCoarseRoot = new FakeSection(false, 3L, (byte) 9, px + 4000, pz + 3000);
        FakeSection nearAlreadyRendered = new FakeSection(true, 4L, (byte) 0, px + 64, pz);

        List<FakeSection> list = new ArrayList<>(List.of(
                nearAlreadyRendered, farMissingCoarseRoot, nearMissingFurther, nearMissingDetail0
        ));
        list.sort(cmp);

        assertEquals(nearMissingDetail0, list.get(0));
        assertEquals(nearMissingFurther, list.get(1));
        assertEquals(farMissingCoarseRoot, list.get(2));
        assertEquals(nearAlreadyRendered, list.get(3));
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
            boolean canRender = rng.nextInt(4) == 0;
            byte detail = (byte) rng.nextInt(11);
            int range = rng.nextBoolean() ? 900 : 12_000;
            int cx = px + rng.nextInt(range * 2 + 1) - range;
            int cz = pz + rng.nextInt(range * 2 + 1) - range;
            // Include intentional duplicate coords & pos collisions to stress tie-breakers
            long pos = (i % 50 == 0 && i > 0) ? sections.get(i - 1).pos : ((long) i << 8) | detail;
            sections.add(new FakeSection(canRender, pos, detail, cx, cz));
        }

        // Must never throw IllegalArgumentException ("Comparison method violates its general contract!")
        assertDoesNotThrow(() -> sections.sort(cmp));

        // Verify bucket monotonicity across all 12,000 sorted sections
        int maxBucketSeen = 0;
        long prevNearDistSq = -1L;
        for (FakeSection s : sections) {
            long dSq = DhHorizonPolicy.distSqBlocks(px, pz, s.cx, s.cz);
            int bucket = s.canRender ? 2 : (dSq <= nearRSq ? 0 : 1);
            assertTrue(bucket >= maxBucketSeen, "Bucket out of order: " + bucket + " after " + maxBucketSeen);
            maxBucketSeen = bucket;
            if (bucket == 0) {
                assertTrue(dSq >= prevNearDistSq, "Near-ring distance decreased: " + dSq + " < " + prevNearDistSq);
                prevNearDistSq = dSq;
            }
        }

        // Explicit reflexivity, antisymmetry, and transitivity sample check on 200 elements (8M triples? 80 -> 512k triples)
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
}
