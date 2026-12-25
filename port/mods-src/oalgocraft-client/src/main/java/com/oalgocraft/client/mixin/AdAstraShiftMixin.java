package com.oalgocraft.client.mixin;

import net.minecraft.client.Minecraft;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** Item tooltips of Ad Astra say "Hold Shift", but this method always answered no. */
@Pseudo
@Mixin(targets = "earth.terrarium.adastra.compat264.Pass38CommonCompat", remap = false)
abstract class AdAstraShiftMixin {
    @Inject(method = "hasShiftDown", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$readShift(CallbackInfoReturnable<Boolean> result) {
        result.setReturnValue(Minecraft.getInstance().hasShiftDown());
    }
}
