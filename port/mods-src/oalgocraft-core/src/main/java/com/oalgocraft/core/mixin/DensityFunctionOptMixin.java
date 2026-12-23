package com.oalgocraft.core.mixin;

import com.oalgocraft.core.worldgen.DensityGraphOptimizer;
import net.minecraft.world.level.levelgen.NoiseRouter;
import net.minecraft.world.level.levelgen.RandomState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyVariable;

/**
 * Applies {@link DensityGraphOptimizer} to the {@link NoiseRouter} during {@link RandomState}
 * construction (once per dimension). Disabled via {@code -Doalgocraft.density_opt=false}.
 */
@Mixin(RandomState.class)
public final class DensityFunctionOptMixin {
    @ModifyVariable(method = "<init>", at = @At("HEAD"), argsOnly = true)
    private static NoiseRouter oalgocraft$optimizeNoiseRouter(NoiseRouter router) {
        return DensityGraphOptimizer.optimizeRouter(router);
    }
}
