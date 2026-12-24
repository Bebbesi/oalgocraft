package com.oalgocraft.core.mixin;

import com.google.common.cache.LoadingCache;
import net.minecraft.util.EncoderCache;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Exposes the backing Guava {@link LoadingCache} on {@link EncoderCache} so
 * {@link com.oalgocraft.core.mem.EncoderCacheRegistry} can invalidate it on disconnect and reload.
 */
@Mixin(EncoderCache.class)
public interface EncoderCacheAccessor {
    @Accessor("cache")
    LoadingCache<?, ?> oalgocraft$getCache();
}
