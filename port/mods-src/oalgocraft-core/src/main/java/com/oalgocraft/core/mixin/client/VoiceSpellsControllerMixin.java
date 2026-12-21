package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.client.VoiceSpellsLazyGate;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Gates VoiceSpells mic capture and lazy Vosk model initialization on the configured gating mode
 * so players who are not actively holding a spell focus or pressing push-to-talk do not pay the
 * ~508 MB native Vosk commit cost on world join.
 */
@Pseudo
@Mixin(targets = "com.niko.voicespells.client.VoiceController", remap = false)
public abstract class VoiceSpellsControllerMixin {
    @Inject(
            method = "captureAllowedNow()Z",
            at = @At("RETURN"),
            cancellable = true,
            require = 0
    )
    private static void oalgocraft$gateLazyVoskCapture(CallbackInfoReturnable<Boolean> cir) {
        if (!cir.getReturnValueZ()) {
            return;
        }
        if (!VoiceSpellsLazyGate.shouldAllowCaptureNow()) {
            cir.setReturnValue(false);
        }
    }
}
