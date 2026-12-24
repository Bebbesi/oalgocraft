package com.oalgocraft.core.mixin;

import com.oalgocraft.core.net.ChunkSendCache;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.chunk.LevelChunk;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Invalidates {@link ChunkSendCache} whenever a {@link BlockEntity} is added, removed, or marked
 * unsaved ({@code setChanged()} -> {@code markUnsaved()}) in a server {@link LevelChunk}.
 */
@Mixin(LevelChunk.class)
public abstract class ChunkSendCacheChunkMixin {
    @Shadow
    @Final
    private Level level;

    @Inject(method = "setBlockEntity(Lnet/minecraft/world/level/block/entity/BlockEntity;)V", at = @At("HEAD"))
    private void oalgo$onSetBlockEntity(BlockEntity blockEntity, CallbackInfo ci) {
        if (this.level instanceof ServerLevel sl) {
            ChunkPos pos = ((LevelChunk) (Object) this).getPos();
            ChunkSendCache.markDirty(sl, pos.pack());
        }
    }

    @Inject(method = "removeBlockEntity(Lnet/minecraft/core/BlockPos;)V", at = @At("HEAD"))
    private void oalgo$onRemoveBlockEntity(BlockPos pos, CallbackInfo ci) {
        if (this.level instanceof ServerLevel sl) {
            ChunkSendCache.markDirty(sl, ChunkPos.pack(pos));
        }
    }

    @Inject(method = "markUnsaved()V", at = @At("HEAD"))
    private void oalgo$onMarkUnsaved(CallbackInfo ci) {
        if (this.level instanceof ServerLevel sl) {
            ChunkPos pos = ((LevelChunk) (Object) this).getPos();
            ChunkSendCache.markDirty(sl, pos.pack());
        }
    }
}
