package com.oalgocraft.core.mixin.client;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.core.client.perf.AudioStreamPolicy;
import net.minecraft.client.resources.sounds.Sound;
import net.minecraft.client.sounds.SoundBufferLibrary;
import net.minecraft.client.sounds.SoundEngine;
import net.minecraft.server.packs.resources.ResourceProvider;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Automatically streams large OGG assets ({@code >= 256 KiB} compressed) in {@link SoundEngine}
 * instead of decoding them into permanent multi-tens-of-MB uncompressed OpenAL PCM buffers inside
 * {@link SoundBufferLibrary}.
 */
@Mixin(SoundEngine.class)
public abstract class SoundEngineAutoStreamMixin {
    @Shadow
    @Final
    private SoundBufferLibrary soundBuffers;

    @WrapOperation(
            method = "playWithoutEvent",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/resources/sounds/Sound;shouldStream()Z"))
    private boolean oalgocraft$autoStreamLargeOgg(Sound sound, Operation<Boolean> original) {
        if (original.call(sound)) {
            return true;
        }
        ResourceProvider provider =
                this.soundBuffers != null ? ((SoundBufferLibraryAccessor) this.soundBuffers).oalgocraft$getResourceManager() : null;
        return AudioStreamPolicy.shouldForceStream(sound, provider);
    }

    @Inject(method = "requestPreload", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$skipPreloadForLargeOgg(Sound sound, CallbackInfo ci) {
        ResourceProvider provider =
                this.soundBuffers != null ? ((SoundBufferLibraryAccessor) this.soundBuffers).oalgocraft$getResourceManager() : null;
        if (AudioStreamPolicy.shouldForceStream(sound, provider)) {
            ci.cancel();
        }
    }

    @Inject(method = "reload", at = @At("HEAD"))
    private void oalgocraft$clearAudioStreamPolicyCache(CallbackInfo ci) {
        AudioStreamPolicy.clearCache();
    }
}
