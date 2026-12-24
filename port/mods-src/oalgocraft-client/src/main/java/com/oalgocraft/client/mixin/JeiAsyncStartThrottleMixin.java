package com.oalgocraft.client.mixin;

import com.oalgocraft.client.jei.JeiAsyncPacer;
import mezz.jei.library.startup.OalgoJeiAsyncStart;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Lowers the {@code JEI-AsyncStart} background worker thread priority to
 * {@link Thread#MIN_PRIORITY} so chunk meshing and the integrated server thread
 * take priority during world join on 4-core PCs.
 */
@Mixin(value = OalgoJeiAsyncStart.class, remap = false)
public abstract class JeiAsyncStartThrottleMixin {
    @Inject(method = "run", at = @At("HEAD"), require = 0)
    private void oalgo$lowerAsyncJeiPriority(CallbackInfo ci) {
        JeiAsyncPacer.lowerCurrentThreadPriorityIfAsync();
    }
}
