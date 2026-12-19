package com.oalgocraft.core.mixin;

import java.util.Set;
import net.minecraft.server.level.ChunkHolder;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.util.profiling.ProfilerFiller;
import net.minecraft.world.level.chunk.LevelChunk;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Snapshots and clears {@link #chunkHoldersToBroadcast} before calling
 * {@link ChunkHolder#broadcastChanges(LevelChunk)} so any re-entrant {@code blockChanged} or light
 * update queued while broadcasting a chunk remains scheduled for the next tick instead of being
 * discarded by the trailing {@code clear()} (or throwing {@code ConcurrentModificationException}).
 *
 * <p>Paired with {@link ChunkHolderMixin}.
 */
@Mixin(ServerChunkCache.class)
public abstract class ServerChunkCacheMixin {
    @Shadow
    @Final
    private Set<ChunkHolder> chunkHoldersToBroadcast;

    @Inject(
            method = "broadcastChangedChunks(Lnet/minecraft/util/profiling/ProfilerFiller;)V",
            at = @At("HEAD"),
            cancellable = true
    )
    private void oalgocraft$snapshotAndBroadcastChangedChunks(ProfilerFiller profiler, CallbackInfo ci) {
        profiler.push("broadcast");
        if (!this.chunkHoldersToBroadcast.isEmpty()) {
            ChunkHolder[] snapshot = this.chunkHoldersToBroadcast.toArray(ChunkHolder[]::new);
            this.chunkHoldersToBroadcast.clear();
            for (ChunkHolder chunkHolder : snapshot) {
                LevelChunk chunk = chunkHolder.getTickingChunk();
                if (chunk != null) {
                    chunkHolder.broadcastChanges(chunk);
                }
            }
        }
        profiler.pop();
        ci.cancel();
    }
}
