package com.oalgocraft.core.mixin;

import com.oalgocraft.core.mem.MemOptConfig;
import com.oalgocraft.core.mem.WallShapeTable;
import java.util.function.Function;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.WallBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Replaces per-block {@link WallBlock#makeShapes(float, float)} map construction with a shared,
 * stateless 162-entry {@link VoxelShape} lookup table per {@code (postHeight, wallTop)} pair.
 */
@Mixin(WallBlock.class)
public abstract class WallBlockShapeDedupMixin {
    @Inject(
            method = "makeShapes(FF)Ljava/util/function/Function;",
            at = @At("HEAD"),
            cancellable = true
    )
    private void oalgocraft$deduplicateWallShapes(
            float postHeight,
            float wallTop,
            CallbackInfoReturnable<Function<BlockState, VoxelShape>> cir) {
        if (!MemOptConfig.WALL_SHAPE_DEDUP) {
            return;
        }
        Block self = (Block) (Object) this;
        if (WallShapeTable.hasStandardWallProperties(self.getStateDefinition())) {
            cir.setReturnValue(WallShapeTable.getOrBuild(postHeight, wallTop));
        }
    }
}
