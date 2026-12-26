package com.oalgocraft.core.mixin;

import com.oalgocraft.core.safety.ServerLevelDifficultyGuard;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ChunkHolder;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.DifficultyInstance;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Pack-wide defense-in-depth against off-thread {@link ServerLevel#getCurrentDifficultyAt(BlockPos)}
 * worldgen deadlocks.
 *
 * <p>On the Server thread, this mixin exits immediately with zero overhead. On any off-thread
 * caller (worldgen workers, Distant Horizons threads, etc.), it avoids
 * {@code ServerLevel.getChunk(cx, cz, ChunkStatus.FULL, false)} (which blocks waiting on the
 * Server thread executor) and instead performs a lock-free lookup via
 * {@link net.minecraft.server.level.ChunkMap#getVisibleChunkIfPresent(long)} and
 * {@link ChunkHolder#getChunkIfPresent(ChunkStatus)}.
 */
@Mixin(ServerLevel.class)
public abstract class ServerLevelDifficultyDeadlockMixin {
    @Shadow
    @Final
    private MinecraftServer server;

    @Shadow
    @Final
    private ServerChunkCache chunkSource;

    @Shadow
    public abstract float getMoonBrightness(BlockPos pos);

    @Inject(
            method = "getCurrentDifficultyAt(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/DifficultyInstance;",
            at = @At("HEAD"),
            cancellable = true
    )
    private void oalgocraft$guardOffThreadGetCurrentDifficultyAt(
            BlockPos pos,
            CallbackInfoReturnable<DifficultyInstance> cir
    ) {
        if (!ServerLevelDifficultyGuard.shouldGuardOffThread(
                Thread.currentThread(),
                this.server != null ? this.server.getRunningThread() : null
        )) {
            return;
        }

        ChunkAccess fullChunk = null;
        if (this.chunkSource != null && this.chunkSource.chunkMap != null) {
            long chunkKey = ChunkPos.pack(
                    SectionPos.blockToSectionCoord(pos.getX()),
                    SectionPos.blockToSectionCoord(pos.getZ())
            );
            ChunkHolder holder = this.chunkSource.chunkMap.getVisibleChunkIfPresent(chunkKey);
            if (holder != null) {
                fullChunk = holder.getChunkIfPresent(ChunkStatus.FULL);
            }
        }

        ServerLevel self = (ServerLevel) (Object) this;
        boolean chunkPresent = fullChunk != null;
        long inhabitedTime = chunkPresent ? fullChunk.getInhabitedTime() : 0L;
        float moonBrightness = 0.0F;
        if (chunkPresent) {
            try {
                moonBrightness = this.getMoonBrightness(pos);
            } catch (NullPointerException ignored) {
                // ValueSampler.getDimensionValue reads non-volatile cachedTickValue twice while
                // the Server thread calls invalidateTickCache().
                moonBrightness = 0.0F;
            }
        }
        cir.setReturnValue(ServerLevelDifficultyGuard.resolveOffThreadDifficulty(
                self.getDifficulty(),
                self.getOverworldClockTime(),
                chunkPresent,
                inhabitedTime,
                moonBrightness
        ));
    }
}
