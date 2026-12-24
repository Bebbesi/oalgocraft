package com.oalgocraft.client.mixin;

import com.oalgocraft.client.dh.SeedGenGpuFallbackGuard;
import mobius.seedrenderer.gpu.GpuSelfTest;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Auto-disables DistantHorizonsSeedGen client CPU fallback when {@link GpuSelfTest#runOnce()}
 * fails (e.g. on GTX 1060 / compute-incompatible drivers).
 */
@Mixin(value = GpuSelfTest.class, remap = false)
public abstract class SeedGenGpuFallbackGuardMixin {
    @Inject(method = "runOnce", at = @At("RETURN"), require = 0)
    private static void oalgo$onGpuSelfTestReturn(CallbackInfoReturnable<Boolean> cir) {
        Boolean passed = cir.getReturnValue();
        if (passed != null && !passed) {
            SeedGenGpuFallbackGuard.onGpuSelfTestResult(false);
        }
    }
}
