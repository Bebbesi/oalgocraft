package com.oalgocraft.core.mixin;

import net.minecraft.world.level.material.FlowingFluid;
import net.minecraft.world.level.material.FluidState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * The fluids of Industrial Foregoing flowed as a second fluid. In Minecraft 26.4 that one does not know its source, so
 * it vanished and came back all the time. Now they flow as the source fluid, like water.
 */
@Pseudo
@Mixin(targets = {"com.buuz135.industrial.fluid.OreFluid", "com.hrznstudio.titanium.fluid.TitaniumFluid"},
        remap = false)
abstract class TitaniumFluidMixin {
    @Inject(method = "getFlowing(I)Lnet/minecraft/world/level/material/FluidState;", at = @At("HEAD"),
            cancellable = true)
    private void oalgocraft$flowAsSource(int amount, CallbackInfoReturnable<FluidState> result) {
        FluidState source = ((FlowingFluid) (Object) this).getSource();
        result.setReturnValue(source.setValue(FlowingFluid.LEVEL, amount).setValue(FlowingFluid.SOURCE, false));
    }
}
