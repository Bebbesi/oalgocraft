package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.client.perf.SoundBufferLruCache;
import java.util.concurrent.CompletableFuture;
import net.minecraft.client.sounds.SoundBufferLibrary;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Records LRU access timestamps and resets tracking on reload for {@link SoundBufferLibrary}.
 */
@Mixin(SoundBufferLibrary.class)
public abstract class SoundBufferLibraryLruMixin {
    @Inject(
            method = "getCompleteBuffer(Lnet/minecraft/resources/Identifier;)Ljava/util/concurrent/CompletableFuture;",
            at = @At("HEAD"))
    private void oalgocraft$recordSoundBufferAccess(
            Identifier location, CallbackInfoReturnable<CompletableFuture<?>> cir) {
        SoundBufferLruCache.recordAccess((SoundBufferLibrary) (Object) this, location);
    }

    @Inject(method = "clear()V", at = @At("HEAD"))
    private void oalgocraft$clearSoundBufferLru(CallbackInfo ci) {
        SoundBufferLruCache.onClear((SoundBufferLibrary) (Object) this);
    }
}
