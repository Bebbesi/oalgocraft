package com.oalgocraft.core.mixin;

import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ChunkHolder;
import net.minecraft.world.level.chunk.LevelChunk;
import org.objectweb.asm.Opcodes;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Fixes the MC 26.4 + NeoForge re-entrancy subchunk freeze in {@link ChunkHolder#broadcastChanges}.
 *
 * <p>When {@code broadcastChanges} nulls {@code changedBlocksPerSection[i]} and then calls
 * {@code BlockEntity.getUpdatePacket()}, a lazy {@code getData(AttachmentType)} call can invoke
 * {@code BlockEntity.syncData} -&gt; {@code ServerChunkCache.blockChanged} re-entrantly, placing a
 * fresh {@code ShortOpenHashSet} back into {@code changedBlocksPerSection[i]}. Vanilla previously
 * cleared {@code hasChangedSections = false} <em>after</em> the section loop, leaving a non-null
 * {@code ShortSet} paired with {@code hasChangedSections == false} so subsequent edits in that
 * 16x16x16 section were never broadcast until another section in the same chunk changed.
 *
 * <p>Paired with {@link ServerChunkCacheMixin}, which snapshots and clears
 * {@code chunkHoldersToBroadcast} before iterating holders.
 */
@Mixin(ChunkHolder.class)
public abstract class ChunkHolderMixin {
    @Shadow
    private boolean hasChangedSections;

    @Inject(
            method = "broadcastChanges(Lnet/minecraft/world/level/chunk/LevelChunk;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/server/level/ChunkHolder$PlayerProvider;getPlayers(Lnet/minecraft/world/level/ChunkPos;Z)Ljava/util/List;",
                    ordinal = 1
            )
    )
    private void oalgocraft$clearChangedSectionsBeforeBroadcast(LevelChunk chunk, CallbackInfo ci) {
        this.hasChangedSections = false;
    }

    @Redirect(
            method = "broadcastChanges(Lnet/minecraft/world/level/chunk/LevelChunk;)V",
            at = @At(
                    value = "FIELD",
                    target = "Lnet/minecraft/server/level/ChunkHolder;hasChangedSections:Z",
                    opcode = Opcodes.PUTFIELD
            )
    )
    private void oalgocraft$skipTrailingClearChangedSections(ChunkHolder instance, boolean value) {
        // Already cleared right before the changedBlocksPerSection loop so any re-entrant
        // blockChanged() call preserves hasChangedSections == true for the next tick.
    }

    @Inject(
            method = "blockChanged(Lnet/minecraft/core/BlockPos;)Z",
            at = @At(
                    value = "INVOKE",
                    target = "Lit/unimi/dsi/fastutil/shorts/ShortSet;add(S)Z",
                    shift = At.Shift.AFTER
            )
    )
    private void oalgocraft$ensureHasChangedSectionsOnQueue(BlockPos pos, CallbackInfoReturnable<Boolean> cir) {
        // hadChangedSections was already captured before ShortSet.add, so the return value
        // (!hadChangedSections) remains intact while healing any pre-existing non-null slot.
        this.hasChangedSections = true;
    }
}
