package com.oalgocraft.core.mixin.client;

import com.mojang.blaze3d.audio.SoundBuffer;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import net.minecraft.client.sounds.SoundBufferLibrary;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Exposes {@link SoundBufferLibrary#cache} for bounded OpenAL PCM LRU eviction without modifying
 * {@link SoundBufferLibraryAccessor}.
 */
@Mixin(SoundBufferLibrary.class)
public interface SoundBufferLibraryCacheAccessor {
    @Accessor("cache")
    Map<Identifier, CompletableFuture<SoundBuffer>> oalgocraft$getCache();
}
