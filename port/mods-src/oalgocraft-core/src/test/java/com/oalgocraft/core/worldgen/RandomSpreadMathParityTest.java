package com.oalgocraft.core.worldgen;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.ArrayList;
import java.util.List;
import java.util.Random;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.levelgen.LegacyRandomSource;
import net.minecraft.world.level.levelgen.WorldgenRandom;
import net.minecraft.world.level.levelgen.structure.placement.AbstractSpreadingStructurePlacement;
import net.minecraft.world.level.levelgen.structure.placement.RandomSpreadStructurePlacement;
import net.minecraft.world.level.levelgen.structure.placement.RandomSpreadType;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

final class RandomSpreadMathParityTest {
    @AfterEach
    void restoreEnabledFlag() {
        RandomSpreadMath.setEnabledForTest(true);
    }

    /**
     * Exact unmodified vanilla reference for {@link RandomSpreadStructurePlacement#getPotentialStructureChunk}.
     */
    private static ChunkPos vanillaPotentialStructureChunk(
            long levelSeed,
            int chunkX,
            int chunkZ,
            int spacing,
            int separation,
            RandomSpreadType spreadType,
            int salt) {
        int regionX = Math.floorDiv(chunkX, spacing);
        int regionZ = Math.floorDiv(chunkZ, spacing);
        WorldgenRandom rng = new WorldgenRandom(new LegacyRandomSource(0L));
        rng.setLargeFeatureWithSalt(levelSeed, regionX, regionZ, salt);
        int bound = spacing - separation;
        int dx = spreadType.evaluate(rng, bound);
        int dz = spreadType.evaluate(rng, bound);
        return new ChunkPos(regionX * spacing + dx, regionZ * spacing + dz);
    }

    private static boolean vanillaProbabilityReducer(
            long levelSeed, int salt, int chunkX, int chunkZ, float frequency) {
        WorldgenRandom rng = new WorldgenRandom(new LegacyRandomSource(0L));
        rng.setLargeFeatureWithSalt(levelSeed, salt, chunkX, chunkZ);
        return rng.nextFloat() < frequency;
    }

    private static boolean vanillaLegacyArbitrarySalt(
            long levelSeed, int salt, int chunkX, int chunkZ, float frequency) {
        WorldgenRandom rng = new WorldgenRandom(new LegacyRandomSource(0L));
        rng.setLargeFeatureWithSalt(levelSeed, chunkX, chunkZ, 10387320);
        return rng.nextFloat() < frequency;
    }

    private static boolean vanillaLegacyDouble(
            long levelSeed, int salt, int chunkX, int chunkZ, float frequency) {
        WorldgenRandom rng = new WorldgenRandom(new LegacyRandomSource(0L));
        rng.setLargeFeatureSeed(levelSeed, chunkX, chunkZ);
        return rng.nextDouble() < (double) frequency;
    }

    private static boolean vanillaLegacyPillagerOutpost(
            long levelSeed, int salt, int chunkX, int chunkZ, float frequency) {
        int rx = chunkX >> 4;
        int rz = chunkZ >> 4;
        WorldgenRandom rng = new WorldgenRandom(new LegacyRandomSource(0L));
        rng.setSeed((long) (rx ^ (rz << 4)) ^ levelSeed);
        rng.nextInt();
        return rng.nextInt((int) (1.0F / frequency)) == 0;
    }

    @Test
    void bitExactParityLinearAndTriangularOver10000RandomizedSamples() {
        Random rng = new Random(0xC0FFEE2027L);
        int[] edgeSalts = {0, 1, 10387312, 14357617, Integer.MAX_VALUE, Integer.MIN_VALUE, -1, -1234567};
        long[] edgeSeeds = {0L, 1L, -1L, Long.MIN_VALUE, Long.MAX_VALUE, 0x123456789ABCDEF0L};
        // Mix of power-of-two bounds, bound=1, primes, composites, and large bounds
        int[][] spacingSeparationPairs = {
            {1, 0},       // bound = 1 (pow2)
            {2, 0},       // bound = 2 (pow2)
            {4, 0},       // bound = 4 (pow2)
            {16, 8},      // bound = 8 (pow2)
            {32, 8},      // bound = 24 (non-pow2, vanilla village!)
            {34, 8},      // bound = 26 (vanilla pillager outpost!)
            {24, 4},      // bound = 20 (vanilla ruined portal!)
            {40, 15},     // bound = 25 (non-pow2)
            {80, 20},     // bound = 60
            {17, 10},     // bound = 7 (prime)
            {37, 6},      // bound = 31 (Mersenne prime)
            {1024, 0},    // bound = 1024 (large pow2)
            {4096, 1},    // bound = 4095 (max vanilla spacing)
            {500, 497},   // bound = 3 (small prime)
        };

        int totalChecked = 0;
        for (int i = 0; i < 10_000; i++) {
            long seed = (i < edgeSeeds.length * 4) ? edgeSeeds[i % edgeSeeds.length] : rng.nextLong();
            int salt = (i < edgeSalts.length * 8) ? edgeSalts[i % edgeSalts.length] : rng.nextInt();
            int[] pair = spacingSeparationPairs[i % spacingSeparationPairs.length];
            int spacing = pair[0];
            int separation = pair[1];
            RandomSpreadType type = (i & 1) == 0 ? RandomSpreadType.LINEAR : RandomSpreadType.TRIANGULAR;

            int chunkX;
            int chunkZ;
            switch (i % 7) {
                case 0 -> {
                    chunkX = -1;
                    chunkZ = -1;
                }
                case 1 -> {
                    chunkX = -spacing;
                    chunkZ = -spacing - 1;
                }
                case 2 -> {
                    chunkX = 0;
                    chunkZ = 0;
                }
                case 3 -> {
                    chunkX = Integer.MIN_VALUE + spacing + (i & 1023);
                    chunkZ = Integer.MAX_VALUE - spacing - (i & 1023);
                }
                case 4 -> {
                    chunkX = -rng.nextInt(1_000_000);
                    chunkZ = -rng.nextInt(1_000_000);
                }
                default -> {
                    chunkX = rng.nextInt(2_000_000) - 1_000_000;
                    chunkZ = rng.nextInt(2_000_000) - 1_000_000;
                }
            }

            ChunkPos expected = vanillaPotentialStructureChunk(
                    seed, chunkX, chunkZ, spacing, separation, type, salt);
            ChunkPos actual = RandomSpreadMath.getPotentialStructureChunk(
                    seed, chunkX, chunkZ, spacing, separation, type, salt);

            assertEquals(expected, actual,
                    "Mismatch at i=" + i + " seed=" + seed + " salt=" + salt + " spacing=" + spacing
                            + " sep=" + separation + " type=" + type + " chunk=(" + chunkX + "," + chunkZ + ")");

            // Verify zero-ChunkPos isPlacementChunk agrees on BOTH the sampled chunk AND the hit chunk!
            boolean expectedAtSample = (expected.x() == chunkX && expected.z() == chunkZ);
            assertEquals(
                    expectedAtSample,
                    RandomSpreadMath.isPlacementChunk(seed, chunkX, chunkZ, spacing, separation, type, salt),
                    "isPlacementChunk mismatch at sample i=" + i);
            assertTrue(
                    RandomSpreadMath.isPlacementChunk(
                            seed, expected.x(), expected.z(), spacing, separation, type, salt),
                    "isPlacementChunk must return true at its own potential chunk i=" + i);

            // Spot-check live RandomSpreadStructurePlacement instance directly (every 20th sample)
            if (i % 20 == 0) {
                RandomSpreadStructurePlacement placement =
                        new RandomSpreadStructurePlacement(spacing, separation, type, Math.max(0, salt));
                ChunkPos liveExpected = vanillaPotentialStructureChunk(
                        seed, chunkX, chunkZ, spacing, separation, type, Math.max(0, salt));
                assertEquals(
                        liveExpected,
                        placement.getPotentialStructureChunk(seed, chunkX, chunkZ),
                        "Live RandomSpreadStructurePlacement mismatch at i=" + i);
            }
            totalChecked++;
        }
        assertEquals(10_000, totalChecked);
    }

    @Test
    void edgeCasesBoundsNegativeCoordinatesAndExceptionParity() {
        // bound == 0 and bound < 0 must throw IllegalArgumentException("Bound must be positive")
        for (RandomSpreadType type : RandomSpreadType.values()) {
            IllegalArgumentException exZero = assertThrows(
                    IllegalArgumentException.class,
                    () -> RandomSpreadMath.getPotentialStructureChunk(123L, 0, 0, 16, 16, type, 0));
            assertEquals("Bound must be positive", exZero.getMessage());

            IllegalArgumentException exNeg = assertThrows(
                    IllegalArgumentException.class,
                    () -> RandomSpreadMath.getPotentialStructureChunk(123L, -5, 10, 8, 12, type, 42));
            assertEquals("Bound must be positive", exNeg.getMessage());
        }

        // spacing == 0 throws ArithmeticException just like Math.floorDiv in vanilla
        assertThrows(
                ArithmeticException.class,
                () -> RandomSpreadMath.getPotentialStructureChunk(
                        0L, 1, 2, 0, 0, RandomSpreadType.LINEAR, 0));

        // null spreadType throws NullPointerException just like vanilla
        assertThrows(
                NullPointerException.class,
                () -> RandomSpreadMath.getPotentialStructureChunk(0L, 1, 2, 16, 8, null, 0));

        // bound == 1 always locks to region origin for both LINEAR and TRIANGULAR, incl. negative coords
        int[] coords = {-1000, -33, -32, -31, -1, 0, 1, 31, 32, 33, 1000};
        for (int cx : coords) {
            for (int cz : coords) {
                for (RandomSpreadType type : RandomSpreadType.values()) {
                    ChunkPos pos = RandomSpreadMath.getPotentialStructureChunk(
                            987654321L, cx, cz, 32, 31, type, Integer.MAX_VALUE);
                    assertEquals(Math.floorDiv(cx, 32) * 32, pos.x());
                    assertEquals(Math.floorDiv(cz, 32) * 32, pos.z());
                    assertEquals(
                            pos.x() == cx && pos.z() == cz,
                            RandomSpreadMath.isPlacementChunk(
                                    987654321L, cx, cz, 32, 31, type, Integer.MAX_VALUE));
                }
            }
        }
    }

    @Test
    void bitExactParityAllFourFrequencyReducersOver8000Samples() {
        Random rng = new Random(0x5EEDBEEF99L);
        float[] edgeFreqs = {0.0f, 0.0001f, 0.05f, 0.2f, 0.33333334f, 0.5f, 0.75f, 0.9999999f, 1.0f};
        int[] edgeSalts = {0, 1, 10387320, Integer.MAX_VALUE, Integer.MIN_VALUE, -42};

        for (int i = 0; i < 2500; i++) {
            long seed = (i == 0) ? 0L : (i == 1 ? Long.MIN_VALUE : (i == 2 ? Long.MAX_VALUE : rng.nextLong()));
            int salt = (i < edgeSalts.length * 4) ? edgeSalts[i % edgeSalts.length] : rng.nextInt();
            int chunkX = (i % 5 == 0) ? -rng.nextInt(500_000) : rng.nextInt(1_000_000) - 500_000;
            int chunkZ = (i % 5 == 1) ? -rng.nextInt(500_000) : rng.nextInt(1_000_000) - 500_000;
            float freq = (i < edgeFreqs.length * 8) ? edgeFreqs[i % edgeFreqs.length] : rng.nextFloat();

            // 1. DEFAULT -> probabilityReducer
            boolean expDefault = vanillaProbabilityReducer(seed, salt, chunkX, chunkZ, freq);
            assertEquals(
                    expDefault,
                    RandomSpreadMath.probabilityReducer(seed, salt, chunkX, chunkZ, freq),
                    "DEFAULT mismatch i=" + i);
            assertEquals(
                    expDefault,
                    AbstractSpreadingStructurePlacement.FrequencyReductionMethod.DEFAULT.shouldGenerate(
                            seed, salt, chunkX, chunkZ, freq),
                    "Live DEFAULT mismatch i=" + i);

            // 2. LEGACY_TYPE_2 -> legacyArbitrarySaltProbabilityReducer
            boolean expLeg2 = vanillaLegacyArbitrarySalt(seed, salt, chunkX, chunkZ, freq);
            assertEquals(
                    expLeg2,
                    RandomSpreadMath.legacyArbitrarySaltProbabilityReducer(seed, salt, chunkX, chunkZ, freq),
                    "LEGACY_TYPE_2 mismatch i=" + i);
            assertEquals(
                    expLeg2,
                    AbstractSpreadingStructurePlacement.FrequencyReductionMethod.LEGACY_TYPE_2.shouldGenerate(
                            seed, salt, chunkX, chunkZ, freq),
                    "Live LEGACY_TYPE_2 mismatch i=" + i);

            // 3. LEGACY_TYPE_3 -> legacyProbabilityReducerWithDouble (BitRandomSource.nextDouble l2f parity!)
            boolean expLeg3 = vanillaLegacyDouble(seed, salt, chunkX, chunkZ, freq);
            assertEquals(
                    expLeg3,
                    RandomSpreadMath.legacyProbabilityReducerWithDouble(seed, salt, chunkX, chunkZ, freq),
                    "LEGACY_TYPE_3 mismatch i=" + i);
            assertEquals(
                    expLeg3,
                    AbstractSpreadingStructurePlacement.FrequencyReductionMethod.LEGACY_TYPE_3.shouldGenerate(
                            seed, salt, chunkX, chunkZ, freq),
                    "Live LEGACY_TYPE_3 mismatch i=" + i);

            // 4. LEGACY_TYPE_1 -> legacyPillagerOutpostReducer (avoid freq=0 / NaN only where bound<=0)
            float outpostFreq = (freq == 0.0f) ? 0.0f : Math.min(freq, 1.0f);
            boolean expLeg1 = vanillaLegacyPillagerOutpost(seed, salt, chunkX, chunkZ, outpostFreq);
            assertEquals(
                    expLeg1,
                    RandomSpreadMath.legacyPillagerOutpostReducer(seed, salt, chunkX, chunkZ, outpostFreq),
                    "LEGACY_TYPE_1 mismatch i=" + i);
            assertEquals(
                    expLeg1,
                    AbstractSpreadingStructurePlacement.FrequencyReductionMethod.LEGACY_TYPE_1.shouldGenerate(
                            seed, salt, chunkX, chunkZ, outpostFreq),
                    "Live LEGACY_TYPE_1 mismatch i=" + i);
        }

        // Special float NaN frequency parity across reducers
        assertFalse(RandomSpreadMath.probabilityReducer(1L, 2, 3, 4, Float.NaN));
        assertFalse(RandomSpreadMath.legacyArbitrarySaltProbabilityReducer(1L, 2, 3, 4, Float.NaN));
        assertFalse(RandomSpreadMath.legacyProbabilityReducerWithDouble(1L, 2, 3, 4, Float.NaN));
        assertThrows(
                IllegalArgumentException.class,
                () -> RandomSpreadMath.legacyPillagerOutpostReducer(1L, 2, 3, 4, Float.NaN));
        assertThrows(
                IllegalArgumentException.class,
                () -> RandomSpreadMath.legacyPillagerOutpostReducer(1L, 2, 3, 4, 2.0f));
    }

    @Test
    void concurrentMultiThreadParityAndKillSwitch() throws Exception {
        int threads = 8;
        int samplesPerThread = 1000;
        ExecutorService pool = Executors.newFixedThreadPool(threads);
        try {
            List<Callable<Void>> tasks = new ArrayList<>();
            for (int t = 0; t < threads; t++) {
                final int tid = t;
                tasks.add(() -> {
                    Random rng = new Random(0xABCDEF00L + tid * 31L);
                    for (int i = 0; i < samplesPerThread; i++) {
                        long seed = rng.nextLong();
                        int cx = rng.nextInt(200_000) - 100_000;
                        int cz = rng.nextInt(200_000) - 100_000;
                        int spacing = 16 + (i % 48);
                        int sep = i % 15;
                        int salt = rng.nextInt();
                        RandomSpreadType type = (i & 1) == 0 ? RandomSpreadType.LINEAR : RandomSpreadType.TRIANGULAR;

                        ChunkPos expected = vanillaPotentialStructureChunk(
                                seed, cx, cz, spacing, sep, type, salt);
                        ChunkPos actual = RandomSpreadMath.getPotentialStructureChunk(
                                seed, cx, cz, spacing, sep, type, salt);
                        assertEquals(expected, actual);
                    }
                    return null;
                });
            }
            for (Future<Void> f : pool.invokeAll(tasks)) {
                f.get();
            }
        } finally {
            pool.shutdownNow();
        }

        // Verify kill-switch toggle
        RandomSpreadMath.setEnabledForTest(false);
        assertFalse(RandomSpreadMath.isEnabled());
        RandomSpreadMath.setEnabledForTest(true);
        assertTrue(RandomSpreadMath.isEnabled());
    }
}
