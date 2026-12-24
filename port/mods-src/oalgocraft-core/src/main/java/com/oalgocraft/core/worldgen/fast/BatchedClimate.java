package com.oalgocraft.core.worldgen.fast;

import net.minecraft.core.QuartPos;
import net.minecraft.world.level.biome.BiomeSource;
import net.minecraft.world.level.biome.Climate;
import net.minecraft.world.level.levelgen.densityfunction.DensityBuffer;
import net.minecraft.world.level.levelgen.densityfunction.DensitySampler;
import net.minecraft.world.level.levelgen.densityfunction.DensityVolume;
import net.minecraft.world.level.levelgen.densityfunction.SamplerContext;

/**
 * Batched climate sampling for modded {@link BiomeSource} implementations that fall back to
 * per-point {@code BiomeSource.createResolver} instead of overriding {@code createResolverForChunk}
 * (such as Lithostitched's biome injector used by Tectonic/Terralith/Worldgen-Suite).
 *
 * <p>Adapted from Farground (MIT License). Evaluates each of the 6 climate channels once over the
 * chunk's 4-block biome grid via MC 26.4 {@link DensityVolume}/{@link DensityBuffer}, returning
 * bit-exact identical values while falling back to point sampling outside the grid.
 */
public final class BatchedClimate {
    private BatchedClimate() {
    }

    /** Applies only to non-vanilla biome sources when enabled. */
    public static boolean appliesTo(BiomeSource source) {
        if (!FastWorldgenConfig.isBatchedClimateEnabled() || source == null) {
            return false;
        }
        return !source.getClass().getName().startsWith("net.minecraft.");
    }

    /** Wraps {@code s} with a lazy per-channel chunk-grid batch matching vanilla's multi-noise grid. */
    public static Climate.Sampler forChunk(
            Climate.Sampler s,
            int quartX,
            int quartY,
            int quartZ,
            int sizeX,
            int sizeY,
            int sizeZ
    ) {
        DensityVolume volume = new DensityVolume(
                sizeX, sizeY, sizeZ,
                QuartPos.toBlock(quartX), QuartPos.toBlock(quartY), QuartPos.toBlock(quartZ),
                4, 4, 4
        );
        return new Climate.Sampler(
                batched(s.temperature(), volume),
                batched(s.humidity(), volume),
                batched(s.continentalness(), volume),
                batched(s.erosion(), volume),
                batched(s.depth(), volume),
                batched(s.weirdness(), volume)
        );
    }

    private static DensitySampler.Bound batched(DensitySampler.Bound source, DensityVolume volume) {
        return new DensitySampler.Bound(new Batch(source, volume), source.context());
    }

    private static final class Batch implements DensitySampler {
        private final DensitySampler.Bound source;
        private final DensityVolume volume;
        private DensityBuffer values;

        Batch(DensitySampler.Bound source, DensityVolume volume) {
            this.source = source;
            this.volume = volume;
        }

        @Override
        public float sampleValue(SamplerContext context, int x, int y, int z) {
            int i = volume.indexOfBlock(x, y, z);
            if (i < 0) {
                return source.sampleValue(x, y, z);
            }
            DensityBuffer v = values;
            if (v == null) {
                v = DensityBuffer.createUnpooled(volume.size());
                source.sampleVolume(v, volume);
                values = v;
            }
            return v.get(i);
        }

        @Override
        public void sampleVolume(SamplerContext context, DensityBuffer out, DensityVolume v) {
            source.sampleVolume(out, v);
        }
    }
}
