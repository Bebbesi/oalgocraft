package com.oalgocraft.core.mixin;

import com.oalgocraft.core.compat.LegacyCallbacks;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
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
        for (Direction direction : OALGO$DIRECTIONS) {
            neighborPos.setWithOffset(pos, direction);
            if (self.hasChunkAt(neighborPos)) {
                LegacyCallbacks.neighborChange(
                        self.getBlockState(neighborPos), self, neighborPos, pos);
            }
        }
    }
}
