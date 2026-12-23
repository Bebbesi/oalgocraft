package com.oalgocraft.core.mixin;

import com.oalgocraft.core.net.ChunkSendCache;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Invalidates {@link ChunkSendCache} on block/block-entity updates, chunk unloads, and purges the
 * entire level cache on {@link ServerLevel#close()} to prevent old-world retention.
 */
@Mixin(ServerLevel.class)
public abstract class ChunkSendCacheLevelMixin {
    @Inject(
            method = "sendBlockUpdated(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;I)V",
            at = @At("HEAD"))
    private void oalgo$onSendBlockUpdated(
            BlockPos pos, BlockState oldState, BlockState newState, int flags, CallbackInfo ci) {
        ChunkSendCache.markDirty(this, ChunkPos.pack(pos));
    }

    @Inject(method = "unload(Lnet/minecraft/world/level/chunk/LevelChunk;)V", at = @At("HEAD"))
    private void oalgo$onChunkUnload(LevelChunk chunk, CallbackInfo ci) {
        ChunkSendCache.onChunkUnload(this, chunk.getPos().pack());
    }

    @Inject(method = "close()V", at = @At("HEAD"))
    private void oalgo$onLevelClose(CallbackInfo ci) {
        ChunkSendCache.onLevelUnload(this);
    }
}
