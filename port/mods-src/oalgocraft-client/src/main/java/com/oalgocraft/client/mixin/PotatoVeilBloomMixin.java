package com.oalgocraft.client.mixin;

import com.oalgocraft.client.util.PotatoMode;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Skips allocating Veil's full-screen {@code RGBA16_FLOAT} HDR bloom framebuffer in Extreme Potato
 * Mode ({@code -Doalgocraft.potato=true}). {@code VeilBloomRenderer.acquire()} and
 * {@code hasRendered()} already handle {@code bloom == null} cleanly as a no-op.
 */
@Pseudo
@Mixin(targets = "foundry.veil.impl.client.render.pipeline.VeilBloomRenderer", remap = false)
abstract class PotatoVeilBloomMixin {
    @Inject(method = "ensureTarget", at = @At("HEAD"), cancellable = true, remap = false)
    private static void oalgocraft$skipBloomTargetInPotatoMode(CallbackInfo ci) {
        if (PotatoMode.isEnabled()) {
            ci.cancel();
        }
    }
}
