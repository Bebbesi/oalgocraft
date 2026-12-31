package com.oalgocraft.core.mixin.client;

import net.minecraft.client.resources.sounds.AbstractSoundInstance;
import net.minecraft.client.resources.sounds.Sound;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Exposes the nullable {@link AbstractSoundInstance#sound} backing field so
 * {@link com.oalgocraft.core.client.perf.SoundBufferLruCache} can inspect queued sounds before
 * {@code resolveAndSelectSound} has run without triggering {@code getSound()}'s
 * {@code Objects.requireNonNull(..., "Not resolved")}.
 */
@Mixin(AbstractSoundInstance.class)
public interface AbstractSoundInstanceSoundAccessor {
    @Accessor("sound")
    Sound oalgocraft$getRawSound();
}
