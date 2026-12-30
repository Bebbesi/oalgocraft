package com.oalgocraft.client.mixin;

import net.minecraft.client.resources.sounds.SoundInstance;
import net.minecraft.client.sounds.SoundEngine;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Short-circuits {@link SoundEngine#playWithoutEvent(SoundInstance)} before
 * {@link SoundInstance#resolveAndSelectSound} when the sound engine has not finished loading yet.
 * Vanilla checks {@code this.loaded} only after resolving the sound event, so any sound submitted
 * during initial resource reload logs {@code Unable to play unknown or empty soundEvent} and
 * permanently records the ID in {@code alreadyHadWarning}.
 */
@Mixin(value = SoundEngine.class, priority = 900)
public abstract class SoundEngineMixin {
    @Shadow
    private boolean loaded;

    @Inject(
            method = "playWithoutEvent(Lnet/minecraft/client/resources/sounds/SoundInstance;)"
                    + "Lnet/minecraft/client/sounds/SoundEngine$PlayResult;",
            at = @At("HEAD"),
            cancellable = true)
    private void oalgocraft$skipResolveWhileUnloaded(
            SoundInstance sound, CallbackInfoReturnable<SoundEngine.PlayResult> cir) {
        if (!this.loaded) {
            cir.setReturnValue(SoundEngine.PlayResult.NOT_STARTED);
        }
    }
}
