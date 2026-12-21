package com.oalgocraft.core.mixin;

import com.oalgocraft.core.resources.SupportTypeShapeCache;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(targets = "net.minecraft.world.level.block.SupportType$1")
public abstract class SupportTypeFullMixin {
    @Inject(method = "isSupporting", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$cachedFullSupport(
            BlockState state,
            BlockGetter level,
            BlockPos pos,
            Direction direction,
            CallbackInfoReturnable<Boolean> cir
    ) {
        VoxelShape supportShape = state.getBlockSupportShape(level, pos);
        cir.setReturnValue(SupportTypeShapeCache.isSupportingFull(supportShape, direction));
    }
}
