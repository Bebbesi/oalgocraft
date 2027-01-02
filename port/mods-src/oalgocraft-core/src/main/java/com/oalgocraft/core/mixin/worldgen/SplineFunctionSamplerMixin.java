package com.oalgocraft.core.mixin.worldgen;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.core.worldgen.SplinePointInputAccess;
import com.oalgocraft.core.worldgen.SplineScratchPool;
import net.minecraft.util.CubicSpline;
import net.minecraft.world.level.levelgen.densityfunction.SamplerContext;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;

/**
 * Eliminates per-sample {@code PointSplineInput} and {@code float[]} heap allocations in
 * {@code SplineFunction$Sampler.sampleValue} via a re-entrant per-thread scratch stack
 * ({@link SplineScratchPool}) while delegating to unmodified {@link CubicSpline.Multipoint#sample}
 * for 100% IEEE-754 bit-exact parity.
 */
@Mixin(targets = "net.minecraft.world.level.levelgen.densityfunction.op.SplineFunction$Sampler")
public abstract class SplineFunctionSamplerMixin {
    @Shadow
    @Final
    private CubicSpline.Multipoint<?> spline;

    @Shadow
    @Final
    private int coordinateCount;

    @WrapMethod(method = "sampleValue(Lnet/minecraft/world/level/levelgen/densityfunction/SamplerContext;III)F")
    private float oalgo$sampleValuePooled(
            SamplerContext context,
            int blockX,
            int blockY,
            int blockZ,
            Operation<Float> original) {
        if (!SplineScratchPool.isEnabled()) {
            return original.call(context, blockX, blockY, blockZ);
        }
        SplineScratchPool.Stack stack = SplineScratchPool.threadStack();
        int depth = stack.enter();
        SplinePointInputAccess pooled = stack.get(depth);
        if (pooled != null) {
            pooled.oalgo$reset(context, blockX, blockY, blockZ, this.coordinateCount);
            try {
                return SplineScratchPool.sampleUntyped(this.spline, pooled);
            } finally {
                pooled.oalgo$clearContext();
                stack.exit(depth);
            }
        }
        return oalgo$sampleValueCold(stack, depth, context, blockX, blockY, blockZ, original);
    }

    @Unique
    private float oalgo$sampleValueCold(
            SplineScratchPool.Stack stack,
            int depth,
            SamplerContext context,
            int blockX,
            int blockY,
            int blockZ,
            Operation<Float> original) {
        boolean armed = stack.armCapture(depth);
        try {
            return original.call(context, blockX, blockY, blockZ);
        } finally {
            stack.disarmAndExit(depth, armed);
        }
    }
}
