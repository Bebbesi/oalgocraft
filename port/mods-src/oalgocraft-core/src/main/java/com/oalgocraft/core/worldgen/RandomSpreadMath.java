package com.oalgocraft.core.worldgen;

import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.levelgen.LegacyRandomSource;
import net.minecraft.world.level.levelgen.WorldgenRandom;
import net.minecraft.world.level.levelgen.structure.placement.RandomSpreadType;

/**
 * Zero-allocation 48-bit LCG arithmetic matching vanilla MC 26.4 {@link WorldgenRandom} +
 * {@link LegacyRandomSource} + {@code BitRandomSource} bit-for-bit.
 *
 * <p>Eliminates per-call allocation of {@code WorldgenRandom}, {@code LegacyRandomSource},
 * {@code AtomicLong}, and {@code MarsagliaPolarGaussian} (Wave 1 S5: ~9,295 MiB / 168s) as well as
 * {@code synchronized setSeed} and {@code AtomicLong.compareAndSet} barriers in
 * {@code RandomSpreadStructurePlacement} and {@code AbstractSpreadingStructurePlacement}.
 *
 * <p>Kill-switch: {@code -Doalgocraft.worldgen.random_spread_fast=false}.
 */
public final class RandomSpreadMath {
    public static final String PROP_ENABLED = "oalgocraft.worldgen.random_spread_fast";

    private static final long LCG_MULTIPLIER = 25214903917L;
    private static final long LCG_INCREMENT = 11L;
    private static final long LCG_MASK = 281474976710655L; // (1L << 48) - 1

    private static final long LARGE_FEATURE_X_MULT = 341873128712L;
    private static final long LARGE_FEATURE_Z_MULT = 132897987541L;
    private static final int HIGHLY_ARBITRARY_RANDOM_SALT = 10387320;

    /** Exact IEEE-754 {@code BitRandomSource.FLOAT_MULTIPLIER} ({@code 1.0f / (1 << 24)}). */
    private static final float FLOAT_MULTIPLIER = 5.9604645E-8F;

    /**
     * Exact MC 26.4 {@code BitRandomSource.nextDouble()} float multiplier ({@code 0x1.0p-53f}).
     * MC 26.4 {@code BitRandomSource.nextDouble()} performs {@code (double)((float)bits53 * 1.110223E-16F)}.
     */
    private static final float NEXT_DOUBLE_FLOAT_MULTIPLIER = 1.110223E-16F;

    private static final boolean DEFAULT_ENABLED =
            !"false".equalsIgnoreCase(System.getProperty(PROP_ENABLED, "true"));
    private static volatile boolean enabled = DEFAULT_ENABLED;

    /**
     * Lazy fallback RNG used only if an unknown/custom {@link RandomSpreadType} is ever supplied.
     * Never touched on vanilla {@link RandomSpreadType#LINEAR} or {@link RandomSpreadType#TRIANGULAR}.
     */
    private static final ThreadLocal<WorldgenRandom> FALLBACK_RANDOM =
            ThreadLocal.withInitial(() -> new WorldgenRandom(new LegacyRandomSource(0L)));

    private RandomSpreadMath() {}

    public static boolean isEnabled() {
        return enabled;
    }

    static void setEnabledForTest(boolean value) {
        enabled = value;
    }

    /**
     * Computes the exact candidate {@link ChunkPos} matching vanilla
     * {@code RandomSpreadStructurePlacement.getPotentialStructureChunk(long, int, int)}.
     */
    public static ChunkPos getPotentialStructureChunk(
            long levelSeed,
            int chunkX,
            int chunkZ,
            int spacing,
            int separation,
            RandomSpreadType spreadType,
            int salt) {
        long packed = computePlacementChunkLong(
                levelSeed, chunkX, chunkZ, spacing, separation, spreadType, salt);
        return new ChunkPos(ChunkPos.getX(packed), ChunkPos.getZ(packed));
    }

    /**
     * Zero-{@link ChunkPos} placement check matching vanilla
     * {@code RandomSpreadStructurePlacement.isPlacementChunk(ChunkGeneratorStructureState, int, int)}
     * for non-overridden {@code RandomSpreadStructurePlacement} instances.
     */
    public static boolean isPlacementChunk(
            long levelSeed,
            int chunkX,
            int chunkZ,
            int spacing,
            int separation,
            RandomSpreadType spreadType,
            int salt) {
        long packed = computePlacementChunkLong(
                levelSeed, chunkX, chunkZ, spacing, separation, spreadType, salt);
        return ChunkPos.getX(packed) == chunkX && ChunkPos.getZ(packed) == chunkZ;
    }

    /**
     * Computes the potential structure chunk coordinates packed via {@link ChunkPos#pack(int, int)}
     * with zero heap allocations for {@link RandomSpreadType#LINEAR} and
     * {@link RandomSpreadType#TRIANGULAR}.
     */
    public static long computePlacementChunkLong(
            long levelSeed,
            int chunkX,
            int chunkZ,
            int spacing,
            int separation,
            RandomSpreadType spreadType,
            int salt) {
        int regionX = Math.floorDiv(chunkX, spacing);
        int regionZ = Math.floorDiv(chunkZ, spacing);
        int bound = spacing - separation;

        int offsetX;
        int offsetZ;
        if (spreadType == RandomSpreadType.LINEAR) {
            if (bound <= 0) {
                throw new IllegalArgumentException("Bound must be positive");
            }
            long state = initLargeFeatureWithSalt(levelSeed, regionX, regionZ, salt);
            if ((bound & (bound - 1)) == 0) {
                long b = bound;
                state = nextState(state);
                offsetX = (int) ((b * (long) (int) (state >> 17)) >> 31);
                state = nextState(state);
                offsetZ = (int) ((b * (long) (int) (state >> 17)) >> 31);
            } else {
                int bits;
                int val;
                do {
                    state = nextState(state);
                    bits = (int) (state >> 17);
                    val = bits % bound;
                } while (bits - val + (bound - 1) < 0);
                offsetX = val;

                do {
                    state = nextState(state);
                    bits = (int) (state >> 17);
                    val = bits % bound;
                } while (bits - val + (bound - 1) < 0);
                offsetZ = val;
            }
        } else if (spreadType == RandomSpreadType.TRIANGULAR) {
            if (bound <= 0) {
                throw new IllegalArgumentException("Bound must be positive");
            }
            long state = initLargeFeatureWithSalt(levelSeed, regionX, regionZ, salt);
            if ((bound & (bound - 1)) == 0) {
                long b = bound;
                state = nextState(state);
                int x1 = (int) ((b * (long) (int) (state >> 17)) >> 31);
                state = nextState(state);
                int x2 = (int) ((b * (long) (int) (state >> 17)) >> 31);
                offsetX = (x1 + x2) / 2;

                state = nextState(state);
                int z1 = (int) ((b * (long) (int) (state >> 17)) >> 31);
                state = nextState(state);
                int z2 = (int) ((b * (long) (int) (state >> 17)) >> 31);
                offsetZ = (z1 + z2) / 2;
            } else {
                int bits;
                int val;
                do {
                    state = nextState(state);
                    bits = (int) (state >> 17);
                    val = bits % bound;
                } while (bits - val + (bound - 1) < 0);
                int x1 = val;

                do {
                    state = nextState(state);
                    bits = (int) (state >> 17);
                    val = bits % bound;
                } while (bits - val + (bound - 1) < 0);
                offsetX = (x1 + val) / 2;

                do {
                    state = nextState(state);
                    bits = (int) (state >> 17);
                    val = bits % bound;
                } while (bits - val + (bound - 1) < 0);
                int z1 = val;

                do {
                    state = nextState(state);
                    bits = (int) (state >> 17);
                    val = bits % bound;
                } while (bits - val + (bound - 1) < 0);
                offsetZ = (z1 + val) / 2;
            }
        } else {
            WorldgenRandom rng = FALLBACK_RANDOM.get();
            rng.setLargeFeatureWithSalt(levelSeed, regionX, regionZ, salt);
            offsetX = spreadType.evaluate(rng, bound);
            offsetZ = spreadType.evaluate(rng, bound);
        }

        return ChunkPos.pack(regionX * spacing + offsetX, regionZ * spacing + offsetZ);
    }

    /**
     * Zero-alloc match for {@code AbstractSpreadingStructurePlacement.probabilityReducer(JIIIF)Z}
     * ({@code FrequencyReductionMethod.DEFAULT}). Note vanilla passes {@code (levelSeed, salt, chunkX, chunkZ)}
     * to {@code setLargeFeatureWithSalt}.
     */
    public static boolean probabilityReducer(
            long levelSeed, int salt, int chunkX, int chunkZ, float frequency) {
        long state = initLargeFeatureWithSalt(levelSeed, salt, chunkX, chunkZ);
        state = nextState(state);
        float value = ((int) (state >> 24)) * FLOAT_MULTIPLIER;
        return value < frequency;
    }

    /**
     * Zero-alloc match for {@code AbstractSpreadingStructurePlacement.legacyArbitrarySaltProbabilityReducer(JIIIF)Z}
     * ({@code FrequencyReductionMethod.LEGACY_TYPE_2}).
     */
    public static boolean legacyArbitrarySaltProbabilityReducer(
            long levelSeed, int salt, int chunkX, int chunkZ, float frequency) {
        long state = initLargeFeatureWithSalt(levelSeed, chunkX, chunkZ, HIGHLY_ARBITRARY_RANDOM_SALT);
        state = nextState(state);
        float value = ((int) (state >> 24)) * FLOAT_MULTIPLIER;
        return value < frequency;
    }

    /**
     * Zero-alloc match for {@code AbstractSpreadingStructurePlacement.legacyProbabilityReducerWithDouble(JIIIF)Z}
     * ({@code FrequencyReductionMethod.LEGACY_TYPE_3}), preserving MC 26.4's exact
     * {@code BitRandomSource.nextDouble()} {@code (double)((float)bits53 * 1.110223E-16F)} rounding.
     */
    public static boolean legacyProbabilityReducerWithDouble(
            long levelSeed, int salt, int chunkX, int chunkZ, float frequency) {
        long state = setSeed(levelSeed);
        // WorldgenRandom.setLargeFeatureSeed(levelSeed, chunkX, chunkZ):
        // Two BitRandomSource.nextLong() calls: ((long) next(32) << 32) + (long) next(32)
        state = nextState(state);
        int aHi = (int) (state >> 16);
        state = nextState(state);
        int aLo = (int) (state >> 16);
        long a = ((long) aHi << 32) + (long) aLo;

        state = nextState(state);
        int bHi = (int) (state >> 16);
        state = nextState(state);
        int bLo = (int) (state >> 16);
        long b = ((long) bHi << 32) + (long) bLo;

        long combined = ((long) chunkX * a) ^ ((long) chunkZ * b) ^ levelSeed;
        state = setSeed(combined);

        // BitRandomSource.nextDouble():
        // d1 = next(26), d2 = next(27), bits53 = ((long) d1 << 27) + (long) d2
        // return (double) ((float) bits53 * 1.110223E-16F)
        state = nextState(state);
        int d1 = (int) (state >> 22);
        state = nextState(state);
        int d2 = (int) (state >> 21);
        long bits53 = ((long) d1 << 27) + (long) d2;
        double value = (double) ((float) bits53 * NEXT_DOUBLE_FLOAT_MULTIPLIER);
        return value < (double) frequency;
    }

    /**
     * Zero-alloc match for {@code AbstractSpreadingStructurePlacement.legacyPillagerOutpostReducer(JIIIF)Z}
     * ({@code FrequencyReductionMethod.LEGACY_TYPE_1}).
     */
    public static boolean legacyPillagerOutpostReducer(
            long levelSeed, int salt, int chunkX, int chunkZ, float frequency) {
        int rx = chunkX >> 4;
        int rz = chunkZ >> 4;
        long state = setSeed((long) (rx ^ (rz << 4)) ^ levelSeed);
        // Vanilla calls rng.nextInt() once to discard 1 LCG step.
        state = nextState(state);
        int bound = (int) (1.0F / frequency);
        return nextIntSingle(state, bound) == 0;
    }

    private static long initLargeFeatureWithSalt(long levelSeed, int x, int z, int salt) {
        long rawSeed = (long) x * LARGE_FEATURE_X_MULT
                + (long) z * LARGE_FEATURE_Z_MULT
                + levelSeed
                + (long) salt;
        return setSeed(rawSeed);
    }

    private static long setSeed(long rawSeed) {
        return (rawSeed ^ LCG_MULTIPLIER) & LCG_MASK;
    }

    private static long nextState(long state) {
        return (state * LCG_MULTIPLIER + LCG_INCREMENT) & LCG_MASK;
    }

    private static int nextIntSingle(long state, int bound) {
        if (bound <= 0) {
            throw new IllegalArgumentException("Bound must be positive");
        }
        if ((bound & (bound - 1)) == 0) {
            state = nextState(state);
            return (int) (((long) bound * (long) (int) (state >> 17)) >> 31);
        }
        int bits;
        int val;
        do {
            state = nextState(state);
            bits = (int) (state >> 17);
            val = bits % bound;
        } while (bits - val + (bound - 1) < 0);
        return val;
    }
}
