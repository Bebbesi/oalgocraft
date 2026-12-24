package com.oalgocraft.core.mixin;

import com.oalgocraft.core.worldgen.fast.BatchedClimate;
import net.minecraft.world.level.biome.BiomeSource;
import net.minecraft.world.level.biome.Climate;
import net.minecraft.world.level.biome.NoiseBiomeResolver;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Batches climate sampling for modded {@link BiomeSource} subclasses that inherit the default
 * {@code BiomeSource.createResolverForChunk} per-point fallback.
 */
@Mixin(BiomeSource.class)
public abstract class BiomeSourceBatchedClimateMixin {
    @Shadow
    public abstract NoiseBiomeResolver createResolver(Climate.Sampler sampler);

    @Inject(method = "createResolverForChunk", at = @At("HEAD"), cancellable = true)
    private void oalgo$batchModdedClimate(
            Climate.Sampler sampler,
            int quartX,
            int quartY,
            int quartZ,
            int sizeX,
            int sizeY,
            int sizeZ,
            CallbackInfoReturnable<NoiseBiomeResolver> cir
    ) {
        BiomeSource self = (BiomeSource) (Object) this;
        if (BatchedClimate.appliesTo(self)) {
            cir.setReturnValue(this.createResolver(
                    BatchedClimate.forChunk(sampler, quartX, quartY, quartZ, sizeX, sizeY, sizeZ)
            ));
        }
    }
}
