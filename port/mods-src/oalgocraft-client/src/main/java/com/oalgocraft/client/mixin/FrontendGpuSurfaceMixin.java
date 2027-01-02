package com.oalgocraft.client.mixin;

import com.mojang.renderpearl.backend.api.GpuSurfaceBackend;
import com.oalgocraft.client.render.RenderPearlSurfaceGuard;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Guards {@code FrontendGpuSurface.close()} against mid-frame shutdown when a swapchain image is
 * still acquired (preventing {@code IllegalStateException: Cannot close a surface while it is
 * acquired}) and prevents duplicate native teardown if {@code close()} is called more than once.
 */
@Mixin(targets = "com.mojang.renderpearl.frontend.FrontendGpuSurface", remap = false)
public abstract class FrontendGpuSurfaceMixin {
    @Shadow
    @Final
    private GpuSurfaceBackend backend;

    @Shadow
    private boolean hasImageAcquired;

    @Shadow
    private boolean hasBlittedTexture;

    @Unique
    private boolean oalgocraft$closed;

    @Inject(method = "close()V", at = @At("HEAD"), cancellable = true, remap = false)
    private void oalgocraft$guardCloseWhileAcquired(CallbackInfo ci) {
        if (RenderPearlSurfaceGuard.shouldCancelClose(this.oalgocraft$closed)) {
            ci.cancel();
            return;
        }
        this.oalgocraft$closed = true;
        if (this.hasImageAcquired) {
            RenderPearlSurfaceGuard.onClosingAcquiredSurface(
                    this.backend != null ? this.backend.getClass().getSimpleName() : "unknown");
            this.hasImageAcquired = false;
            this.hasBlittedTexture = false;
        }
    }
}
