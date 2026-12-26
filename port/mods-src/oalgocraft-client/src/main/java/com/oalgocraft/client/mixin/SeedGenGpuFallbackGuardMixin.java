package com.oalgocraft.client.mixin;

import com.oalgocraft.client.dh.SeedGenGpuFallbackGuard;
import mobius.seedrenderer.gpu.GpuSelfTest;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Short-circuits {@link GpuSelfTest#runOnce()} under Vulkan / non-OpenGL backends with a clear
 * INFO skip log, and auto-disables DistantHorizonsSeedGen client CPU fallback when the self-test
 * genuinely fails on a real OpenGL context on low-core systems (e.g. GTX 1060).
 */
@Mixin(value = GpuSelfTest.class, remap = false)
public abstract class SeedGenGpuFallbackGuardMixin {
    @Inject(method = "runOnce", at = @At("HEAD"), cancellable = true, require = 0)
    private static void oalgo$skipGpuSelfTestOnVulkan(CallbackInfoReturnable<Boolean> cir) {
        if (SeedGenGpuFallbackGuard.shouldSkipSelfTest()) {
            SeedGenGpuFallbackGuard.markSelfTestSkipped(GpuSelfTest.class);
            cir.setReturnValue(false);
        }
    }

    @Inject(method = "runOnce", at = @At("RETURN"), require = 0)
    private static void oalgo$onGpuSelfTestReturn(CallbackInfoReturnable<Boolean> cir) {
        Boolean passed = cir.getReturnValue();
        if (passed != null && !passed) {
            SeedGenGpuFallbackGuard.onGpuSelfTestResult(false);
        }
    }
}
