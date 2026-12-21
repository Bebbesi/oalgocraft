package com.oalgocraft.core.mixin.client;

import net.neoforged.fml.event.lifecycle.FMLClientSetupEvent;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Cancels VoiceSpells' eager Vosk speech-model preload during {@code FMLClientSetupEvent}.
 * {@code VoiceController.syncCapture()} still triggers {@code preloadAsync()} transparently the
 * first time voice capture is allowed by {@link com.oalgocraft.core.client.VoiceSpellsLazyGate}.
 */
@Pseudo
@Mixin(targets = "com.niko.voicespells.client.ClientEvents", remap = false)
public abstract class VoiceSpellsClientEventsMixin {
    @Inject(
            method = "onClientSetup(Lnet/neoforged/fml/event/lifecycle/FMLClientSetupEvent;)V",
            at = @At("HEAD"),
            cancellable = true,
            require = 0
    )
    private static void oalgocraft$deferEagerVoskPreload(FMLClientSetupEvent event, CallbackInfo ci) {
        ci.cancel();
    }
}
