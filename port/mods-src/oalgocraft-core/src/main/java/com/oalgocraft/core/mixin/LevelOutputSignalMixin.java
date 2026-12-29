package com.oalgocraft.core.mixin;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.redstone.Orientation;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Eliminates per-direction {@link BlockPos} allocations in {@link Level#updateNeighbourForOutputSignal}
 * (up to 8 allocations per {@code BlockEntity.setChanged()} / Create {@code SyncedBlockEntity.notifyUpdate}).
 *
 * <p>Reuses a single {@link BlockPos.MutableBlockPos} across all directions in {@code NEIGHBOR_UPDATE_LIST},
 * materializing {@code mutable.immutable()} only when an adjacent comparator/analog receiver actually
 * requires a {@code neighborChanged} callback.
 *
 * <p>Kill-switch: {@code -Doalgocraft.level.mutableOutputSignal=false}
 */
@Mixin(Level.class)
public abstract class LevelOutputSignalMixin {
    @Unique
    private static final boolean OALGO_ENABLED =
            !"false".equalsIgnoreCase(System.getProperty("oalgocraft.level.mutableOutputSignal", "true"));

    @Shadow
    @Final
    private static Direction[] NEIGHBOR_UPDATE_LIST;

    @Shadow
    public abstract BlockState getBlockState(BlockPos pos);

    @Shadow
    public abstract void neighborChanged(BlockState state, BlockPos pos, Block block, Orientation orientation, boolean movedByPiston);

    @Inject(method = "updateNeighbourForOutputSignal", at = @At("HEAD"), cancellable = true)
    private void oalgo$updateNeighbourForOutputSignalMutable(BlockPos pos, Block block, CallbackInfo ci) {
        if (!OALGO_ENABLED) {
            return;
        }
        Level self = (Level) (Object) this;
        BlockPos.MutableBlockPos neighborPos = new BlockPos.MutableBlockPos();
        int lastChunkX = Integer.MIN_VALUE;
        int lastChunkZ = Integer.MIN_VALUE;
        LevelChunk lastChunk = null;
        for (Direction dir : NEIGHBOR_UPDATE_LIST) {
            neighborPos.setWithOffset(pos, dir);
            int ny = neighborPos.getY();
            if (self.isOutsideBuildHeight(ny)) {
                continue;
            }
            int cx = neighborPos.getX() >> 4;
            int cz = neighborPos.getZ() >> 4;
            LevelChunk chunk;
            if (cx == lastChunkX && cz == lastChunkZ) {
                chunk = lastChunk;
            } else {
                chunk = self.getChunkSource().getChunkNow(cx, cz);
                lastChunkX = cx;
                lastChunkZ = cz;
                lastChunk = chunk;
            }
            if (chunk == null) {
                continue;
            }
            BlockState state = chunk.getBlockState(neighborPos);
            if (state.isAir()) {
                continue;
            }
            Direction opposite = dir.getOpposite();
            if (state.handlesAnalogSignal(self, pos, opposite, false)) {
                this.neighborChanged(state, neighborPos.immutable(), block, null, false);
            } else if (state.isRedstoneConductor(self, neighborPos)) {
                neighborPos.move(dir);
                int icx = neighborPos.getX() >> 4;
                int icz = neighborPos.getZ() >> 4;
                LevelChunk indirectChunk;
                if (icx == lastChunkX && icz == lastChunkZ) {
                    indirectChunk = lastChunk;
                } else {
                    indirectChunk = self.getChunkSource().getChunkNow(icx, icz);
                    lastChunkX = icx;
                    lastChunkZ = icz;
                    lastChunk = indirectChunk;
                }
                if (indirectChunk != null) {
                    BlockState indirectState = indirectChunk.getBlockState(neighborPos);
                    if (!indirectState.isAir() && indirectState.handlesAnalogSignal(self, pos, opposite, true)) {
                        this.neighborChanged(indirectState, neighborPos.immutable(), block, null, false);
                    }
                }
            }
        }
        ci.cancel();
    }
}
