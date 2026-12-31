package com.oalgocraft.core.mixin.client;

import com.mojang.blaze3d.audio.SoundBuffer;
import com.oalgocraft.core.client.perf.SoundBufferLruCache;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.client.resources.sounds.SoundInstance;
import net.minecraft.client.sounds.ChannelAccess;
import net.minecraft.client.sounds.SoundBufferLibrary;
import net.minecraft.client.sounds.SoundEngine;
import net.minecraft.client.sounds.SoundEngineExecutor;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Periodically sweeps {@link SoundBufferLibrary}'s decoded PCM cache when it exceeds the configured
 * MiB budget, dispatching OpenAL {@code alDeleteBuffers} cleanup exclusively onto
 * {@link SoundEngine#executor} after {@code ChannelAccess.scheduleTick()} has destroyed stopped
 * sources.
 */
@Mixin(SoundEngine.class)
public abstract class SoundEngineSoundCacheLruMixin {
    @Shadow
    private boolean loaded;

    @Shadow
    @Final
    private SoundBufferLibrary soundBuffers;

    @Shadow
    @Final
    private SoundEngineExecutor executor;

    @Shadow
    @Final
    private Map<SoundInstance, ChannelAccess.ChannelHandle> instanceToChannel;

    @Shadow
    @Final
    private Map<SoundInstance, Integer> queuedSounds;

    @Shadow
    private int tickCount;

    @Unique
    private volatile int oalgocraft$lastSoundCacheSweepTick = -1;

    @Inject(method = "tick(Z)V", at = @At("TAIL"))
    private void oalgocraft$sweepSoundBufferCache(boolean isGamePaused, CallbackInfo ci) {
        if (!this.loaded || !SoundBufferLruCache.isEnabled() || this.soundBuffers == null) {
            return;
        }
        int tick = this.tickCount;
        if (tick == this.oalgocraft$lastSoundCacheSweepTick
                || (tick % SoundBufferLruCache.EVICT_CHECK_INTERVAL_TICKS) != 0) {
            return;
        }
        this.oalgocraft$lastSoundCacheSweepTick = tick;
        Set<Identifier> activePaths = SoundBufferLruCache.collectActivePathsFromMaps(
                this.instanceToChannel,
                this.queuedSounds,
                instance -> instance instanceof AbstractSoundInstanceSoundAccessor accessor
                        ? accessor.oalgocraft$getRawSound()
                        : SoundBufferLruCache.resolveSoundOrNull(instance));
        if (activePaths == null) {
            return;
        }
        SoundBufferLruCache.EvictionPlan plan = SoundBufferLruCache.collectEvictionPlan(
                this.soundBuffers,
                ((SoundBufferLibraryCacheAccessor) this.soundBuffers).oalgocraft$getCache(),
                activePaths);
        List<SoundBuffer> evicted = plan.evicted();
        if (!evicted.isEmpty() && this.executor != null) {
            long sweepGeneration = plan.generation();
            SoundBufferLibrary buffers = this.soundBuffers;
            // Always use schedule() rather than execute() so that even when an async sound mod
            // (e.g. RSLS) runs SoundEngine.tick() on SoundEngineExecutor itself, buffer deletion
            // is strictly queued AFTER ChannelAccess.scheduleTick() and all previously enqueued
            // playback/channel tasks on SoundEngineExecutor.
            this.executor.schedule(() -> {
                if (!this.loaded
                        || !SoundBufferLruCache.isCurrentGeneration(buffers, sweepGeneration)) {
                    return;
                }
                for (int i = 0, n = evicted.size(); i < n; i++) {
                    SoundBuffer buf = evicted.get(i);
                    if (buf != null) {
                        buf.discardAlBuffer();
                    }
                }
            });
        }
    }

    @Inject(method = "emergencyShutdown()V", at = @At("TAIL"))
    private void oalgocraft$markUnloadedOnEmergencyShutdown(CallbackInfo ci) {
        this.loaded = false;
    }
}
