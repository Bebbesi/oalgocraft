package com.oalgocraft.core.spawn;

import net.minecraft.util.RandomSource;
import net.minecraft.world.level.levelgen.PositionalRandomFactory;

/**
 * Clean-room, thread-confined SplitMix64 {@link RandomSource} seeded deterministically from
 * {@code (chunkPos, gameTime, salt)} for contention-free parallel spawn proposal evaluation.
 *
 * <p>Instances are intentionally NOT thread-safe and must only be used by a single worker or
 * carried sequentially into the Server-thread commit phase.
 */
public final class SplitMix64 implements RandomSource {
    private static final long GOLDEN_GAMMA = 0x9E3779B97F4A7C15L;
    private static final long MIX_1 = 0xBF58476D1CE4E5B9L;
    private static final long MIX_2 = 0x94D049BB133111EBL;
    private static final float FLOAT_UNIT = 1.0f / (1 << 24);
    private static final double DOUBLE_UNIT = 1.0 / (1L << 53);

    private long state;
    private boolean haveNextGaussian;
    private double nextGaussian;

    public SplitMix64(long seed) {
        this.state = seed;
    }

    /**
     * Computes a deterministic seed from a packed chunk position, world game time, and salt
     * (e.g. {@code MobCategory.ordinal()}) without allocating a {@link SplitMix64} instance.
     */
    public static long seedForChunkCategory(long packedChunkPos, long gameTime, int salt) {
        long h = mix64(packedChunkPos ^ GOLDEN_GAMMA);
        h = mix64(h ^ (gameTime * MIX_1));
        return mix64(h ^ ((long) salt * MIX_2));
    }

    /**
     * Derives a deterministic seed from a packed chunk position, world game time, and salt
     * (e.g. {@code MobCategory.ordinal()}).
     */
    public static SplitMix64 forChunkCategory(long packedChunkPos, long gameTime, int salt) {
        return new SplitMix64(seedForChunkCategory(packedChunkPos, gameTime, salt));
    }

    /**
     * Restores a {@link SplitMix64} directly from a captured internal state value.
     */
    public static SplitMix64 fromState(long capturedState) {
        return new SplitMix64(capturedState);
    }

    public static long mix64(long z) {
        z = (z ^ (z >>> 30)) * MIX_1;
        z = (z ^ (z >>> 27)) * MIX_2;
        return z ^ (z >>> 31);
    }

    public long getState() {
        return this.state;
    }

    @Override
    public RandomSource fork() {
        return new SplitMix64(nextLong());
    }

    @Override
    public PositionalRandomFactory forkPositional() {
        final long baseSeed = nextLong();
        return new PositionalRandomFactory() {
            @Override
            public RandomSource at(int x, int y, int z) {
                long h = mix64(baseSeed ^ ((long) x * GOLDEN_GAMMA));
                h = mix64(h ^ ((long) y * MIX_1));
                h = mix64(h ^ ((long) z * MIX_2));
                return new SplitMix64(h);
            }

            @Override
            public RandomSource fromHashOf(String name) {
                return new SplitMix64(mix64(baseSeed ^ name.hashCode()));
            }

            @Override
            public RandomSource fromSeed(long seed) {
                return new SplitMix64(mix64(baseSeed ^ seed));
            }

            @Override
            public void parityConfigString(StringBuilder builder) {
                builder.append("SplitMix64Positional{").append(baseSeed).append('}');
            }
        };
    }

    @Override
    public void setSeed(long seed) {
        this.state = seed;
        this.haveNextGaussian = false;
        this.nextGaussian = 0.0;
    }

    @Override
    public long nextLong() {
        long z = (this.state += GOLDEN_GAMMA);
        return mix64(z);
    }

    @Override
    public int nextInt() {
        return (int) (nextLong() >>> 32);
    }

    @Override
    public int nextInt(int bound) {
        if (bound <= 0) {
            throw new IllegalArgumentException("bound must be positive: " + bound);
        }
        int r = nextInt() >>> 1;
        int m = bound - 1;
        if ((bound & m) == 0) {
            return (int) ((bound * (long) r) >> 31);
        }
        int u = r;
        while (u - (r = u % bound) + m < 0) {
            u = nextInt() >>> 1;
        }
        return r;
    }

    @Override
    public int nextIntBetweenInclusive(int min, int max) {
        if (min > max) {
            throw new IllegalArgumentException("min (" + min + ") > max (" + max + ")");
        }
        if (min == max) {
            return min;
        }
        long span = (long) max - (long) min + 1L;
        if (span <= Integer.MAX_VALUE) {
            return min + nextInt((int) span);
        }
        return (int) (min + Long.remainderUnsigned(nextLong(), span));
    }

    @Override
    public boolean nextBoolean() {
        return nextLong() < 0L;
    }

    @Override
    public float nextFloat() {
        return (int) (nextLong() >>> 40) * FLOAT_UNIT;
    }

    @Override
    public double nextDouble() {
        return (nextLong() >>> 11) * DOUBLE_UNIT;
    }

    @Override
    public double nextGaussian() {
        if (this.haveNextGaussian) {
            this.haveNextGaussian = false;
            return this.nextGaussian;
        }
        double v1;
        double v2;
        double s;
        do {
            v1 = 2.0 * nextDouble() - 1.0;
            v2 = 2.0 * nextDouble() - 1.0;
            s = v1 * v1 + v2 * v2;
        } while (s >= 1.0 || s == 0.0);
        double multiplier = Math.sqrt(-2.0 * Math.log(s) / s);
        this.nextGaussian = v2 * multiplier;
        this.haveNextGaussian = true;
        return v1 * multiplier;
    }
}
