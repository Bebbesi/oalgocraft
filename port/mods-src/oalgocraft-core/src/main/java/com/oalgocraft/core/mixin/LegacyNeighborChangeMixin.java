package com.oalgocraft.core.mixin;

import com.oalgocraft.core.compat.LegacyCallbacks;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * NeoForge used to tell all six neighbours of a changed block entity through {@code onNeighborChange}. Hopper
 * upgrades of Sophisticated Storage, reactor ports and faucets rely on it to notice a new or changed inventory.
 */
@Mixin(value = Level.class, priority = 900)
public abstract class LegacyNeighborChangeMixin {
    @Unique
    private static final Direction[] OALGO$DIRECTIONS = Direction.values();

    @Inject(method = "updateNeighbourForOutputSignal", at = @At("HEAD"))
    private void oalgocraft$legacyNeighborChange(BlockPos pos, Block changedBlock, CallbackInfo ci) {
        Level self = (Level) (Object) this;
        BlockPos.MutableBlockPos neighborPos = new BlockPos.MutableBlockPos();
        int lastChunkX = Integer.MIN_VALUE;
        int lastChunkZ = Integer.MIN_VALUE;
        LevelChunk lastChunk = null;
        for (Direction direction : OALGO$DIRECTIONS) {
            neighborPos.setWithOffset(pos, direction);
            if (self.isOutsideBuildHeight(neighborPos.getY())) {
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
            if (chunk != null) {
                BlockState state = chunk.getBlockState(neighborPos);
                if (!state.isAir()) {
                    LegacyCallbacks.neighborChange(state, self, neighborPos, pos);
                }
            }
        }
    }
}
