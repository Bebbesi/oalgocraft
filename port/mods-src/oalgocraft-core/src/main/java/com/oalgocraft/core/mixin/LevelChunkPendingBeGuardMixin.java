package com.oalgocraft.core.mixin;

import net.minecraft.core.BlockPos;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.chunk.LevelChunk;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Guards LevelChunk.promotePendingBlockEntity against orphaned pending BlockEntity NBT entries
 * left behind when a structure, carver, or feature overwrites a block (e.g. chest -> air or
 * aura_bloom -> stone) during worldgen. Returning null cleanly discards the stale pending BE
 * without logging an IllegalStateException stack trace on chunk save/unload.
 */
@Mixin(LevelChunk.class)
public abstract class LevelChunkPendingBeGuardMixin {

    @Inject(method = "promotePendingBlockEntity", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$skipOrphanPendingBe(
            BlockPos pos,
            CompoundTag tag,
            CallbackInfoReturnable<BlockEntity> cir
    ) {
        if (!((LevelChunk) (Object) this).getBlockState(pos).hasBlockEntity()) {
            cir.setReturnValue(null);
        }
    }
}
