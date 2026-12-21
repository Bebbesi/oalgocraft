package com.oalgocraft.core.mixin;

import com.oalgocraft.core.resources.SupportTypeShapeCache;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(targets = "net.minecraft.world.level.block.SupportType$2")
public abstract class SupportTypeCenterMixin {
    @Shadow
    @Final
    private VoxelShape CENTER_SUPPORT_SHAPE;

    @Inject(method = "isSupporting", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$cachedCenterSupport(
            BlockState state,
            BlockGetter level,
            BlockPos pos,
            Direction direction,
            CallbackInfoReturnable<Boolean> cir
    ) {
        VoxelShape supportShape = state.getBlockSupportShape(level, pos);
        cir.setReturnValue(SupportTypeShapeCache.isSupporting(
                supportShape, direction, this.CENTER_SUPPORT_SHAPE, SupportTypeShapeCache.TYPE_CENTER));
    }
}
