package com.oalgocraft.core.spawn;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class SplitMix64Test {

    @Test
    void deterministicForSameChunkGameTimeAndSalt() {
        SplitMix64 a = SplitMix64.forChunkCategory(0x0000_0005_FFFF_FFFAL, 123456L, 2);
        SplitMix64 b = SplitMix64.forChunkCategory(0x0000_0005_FFFF_FFFAL, 123456L, 2);
        SplitMix64 reused = new SplitMix64(0xDEADBEEFL);
        reused.nextGaussian(); // dirty gaussian state must be cleared by setSeed
        reused.setSeed(SplitMix64.seedForChunkCategory(0x0000_0005_FFFF_FFFAL, 123456L, 2));
        for (int i = 0; i < 100; i++) {
            long expected = a.nextLong();
            assertEquals(expected, b.nextLong());
            assertEquals(expected, reused.nextLong());
        }
    }

    @Test
    void distinctAcrossChunksTicksAndCategories() {
        long base = SplitMix64.forChunkCategory(10L, 100L, 0).nextLong();
        long diffChunk = SplitMix64.forChunkCategory(11L, 100L, 0).nextLong();
        long diffTick = SplitMix64.forChunkCategory(10L, 101L, 0).nextLong();
        long diffCat = SplitMix64.forChunkCategory(10L, 100L, 1).nextLong();

        assertNotEquals(base, diffChunk);
        assertNotEquals(base, diffTick);
        assertNotEquals(base, diffCat);
        assertNotEquals(diffChunk, diffTick);
    }

    @Test
    void capturedStateResumesExactSequence() {
        SplitMix64 original = SplitMix64.forChunkCategory(42L, 999L, 3);
        for (int i = 0; i < 17; i++) {
            original.nextInt(16);
        }
        long savedState = original.getState();
        SplitMix64 resumed = SplitMix64.fromState(savedState);
        for (int i = 0; i < 50; i++) {
            assertEquals(original.nextInt(6), resumed.nextInt(6));
            assertEquals(original.nextFloat(), resumed.nextFloat());
        }
    }

    @Test
    void nextIntBoundsAndInclusiveRange() {
        SplitMix64 rng = new SplitMix64(0xCAFEBABEL);
        int[] buckets = new int[6];
        for (int i = 0; i < 6000; i++) {
            int v = rng.nextInt(6);
            assertTrue(v >= 0 && v < 6);
            buckets[v]++;

            int p2 = rng.nextInt(16);
            assertTrue(p2 >= 0 && p2 < 16);

            int y = rng.nextIntBetweenInclusive(-64, 320);
            assertTrue(y >= -64 && y <= 320);

            float f = rng.nextFloat();
            assertTrue(f >= 0.0f && f < 1.0f);

            double d = rng.nextDouble();
            assertTrue(d >= 0.0 && d < 1.0);
        }
        // Sanity check uniformity across 6 buckets (expected 1000 +/- 250).
        for (int count : buckets) {
            assertTrue(count > 750 && count < 1250, "Unbalanced bucket: " + count);
        }
        assertEquals(7, rng.nextIntBetweenInclusive(7, 7));
        assertThrows(IllegalArgumentException.class, () -> rng.nextInt(0));
        assertThrows(IllegalArgumentException.class, () -> rng.nextIntBetweenInclusive(10, 5));
    }
}
