package com.oalgocraft.core.mixin;

import com.oalgocraft.core.mem.EncoderCacheRegistry;
import net.minecraft.util.EncoderCache;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Registers every constructed {@link EncoderCache} weakly in {@link EncoderCacheRegistry} so all
 * vanilla and modded encoder caches are flushed on world disconnect, configuration finish, and
 * datapack reload.
 */
@Mixin(EncoderCache.class)
public abstract class EncoderCacheMixin {
    @Inject(method = "<init>(I)V", at = @At("RETURN"))
    private void oalgocraft$registerEncoderCache(int maximumSize, CallbackInfo ci) {
        EncoderCacheRegistry.register((EncoderCache) (Object) this);
    }
}
