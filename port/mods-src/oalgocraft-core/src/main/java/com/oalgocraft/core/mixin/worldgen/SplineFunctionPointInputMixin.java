package com.oalgocraft.core.mixin.worldgen;

import com.oalgocraft.core.worldgen.SplinePointInputAccess;
import com.oalgocraft.core.worldgen.SplineScratchPool;
import java.util.Arrays;
import net.minecraft.world.level.levelgen.densityfunction.SamplerContext;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Mutable;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Enables zero-allocation thread-local reuse of package-private
 * {@code SplineFunction$PointSplineInput} instances without reflection or Access Transformers.
 */
@Mixin(targets = "net.minecraft.world.level.levelgen.densityfunction.op.SplineFunction$PointSplineInput")
public abstract class SplineFunctionPointInputMixin implements SplinePointInputAccess {
    @Shadow
    @Final
    @Mutable
    private SamplerContext context;

    @Shadow
    @Final
    @Mutable
    private int blockX;

    @Shadow
    @Final
    @Mutable
    private int blockY;

    @Shadow
    @Final
    @Mutable
    private int blockZ;

    @Shadow
    @Final
    @Mutable
    private float[] cachedValues;

    @Inject(
            method = "<init>(Lnet/minecraft/world/level/levelgen/densityfunction/SamplerContext;IIII)V",
            at = @At("RETURN"))
    private void oalgo$capturePooledInstance(
            SamplerContext context,
            int blockX,
            int blockY,
            int blockZ,
            int coordinateCount,
            CallbackInfo ci) {
        SplineScratchPool.onConstructed(this);
    }

    @Override
    public void oalgo$reset(
            SamplerContext context, int blockX, int blockY, int blockZ, int coordinateCount) {
        this.context = context;
        this.blockX = blockX;
        this.blockY = blockY;
        this.blockZ = blockZ;
        float[] cache = this.cachedValues;
        if (cache.length < coordinateCount) {
            cache = new float[Math.max(coordinateCount, 8)];
            this.cachedValues = cache;
        }
        switch (coordinateCount) {
            case 0 -> {}
            case 1 -> cache[0] = Float.NaN;
            case 2 -> {
                cache[0] = Float.NaN;
                cache[1] = Float.NaN;
            }
            case 3 -> {
                cache[0] = Float.NaN;
                cache[1] = Float.NaN;
                cache[2] = Float.NaN;
            }
            case 4 -> {
                cache[0] = Float.NaN;
                cache[1] = Float.NaN;
                cache[2] = Float.NaN;
                cache[3] = Float.NaN;
            }
            default -> {
                if (coordinateCount > 0) {
                    Arrays.fill(cache, 0, coordinateCount, Float.NaN);
                }
            }
        }
    }

    @Override
    public void oalgo$clearContext() {
        this.context = null;
    }
}
