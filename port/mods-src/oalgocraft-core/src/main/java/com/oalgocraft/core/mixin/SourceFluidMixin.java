package com.oalgocraft.core.mixin;

import net.minecraft.world.level.material.FlowingFluid;
import net.minecraft.world.level.material.FluidState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Before Minecraft 26.4 a fluid was two objects, and the still one could always say that it is a full source. Now one
 * object is both still and flowing. With the old answer each flowing block is a new source, and one bucket floods the
 * world.
 */
@Pseudo
@Mixin(targets = {
        "earth.terrarium.adastra.compat264.FluidCompat$Still",
        "com.Polarice3.Goety.common.blocks.fluids.EndMineralFluid$Source",
        "com.Polarice3.Goety.common.blocks.fluids.EndMudFluid$Source",
        "com.Polarice3.Goety.common.blocks.fluids.VoidFluid$Source",
        "quek.undergarden.block.fluid.VirulentMixFluid$Source",
        "com.buuz135.industrial.fluid.OreFluid$Source",
        "com.hrznstudio.titanium.fluid.TitaniumFluid$Source"}, remap = false)
abstract class SourceFluidMixin {
    @Inject(method = "isSource", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$readSource(FluidState state, CallbackInfoReturnable<Boolean> result) {
        result.setReturnValue(state.getValue(FlowingFluid.SOURCE));
    }

    @Inject(method = "getAmount", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$readAmount(FluidState state, CallbackInfoReturnable<Integer> result) {
        result.setReturnValue(state.getValue(FlowingFluid.LEVEL));
    }
}
