package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.client.render.gui.CatnipGuiBuilderBridge;
import net.createmod.catnip.api.client.gui.element.GuiGameElement;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Guards Catnip's {@code GuiGameElement.of(Fluid)} against virtual / non-{@code LiquidBlock} fluids
 * (e.g. {@code create:potion}, {@code fruitsdelight:fig_jello}, modded virtual jellos/chemicals)
 * whose {@code fluid.defaultFluidState().createLegacyBlock()} returns a {@link BlockState} without
 * {@code LiquidBlock.LEVEL} (such as {@code minecraft:air}), and attaches the original
 * {@link FluidState} so {@link com.oalgocraft.client.render.gui.OalgoGuiBlockRenderer} still renders
 * virtual fluids in Create's JEI Spout and Item Drain previews.
 */
@Pseudo
@Mixin(targets = "net.createmod.catnip.api.client.gui.element.GuiGameElement")
public abstract class CatnipGuiFluidMixin {
    @SuppressWarnings({"rawtypes", "unchecked"})
    @WrapOperation(
            method = "of(Lnet/minecraft/world/level/material/Fluid;)Lnet/createmod/catnip/api/client/gui/element/GuiGameElement$GuiRenderBuilder;",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/world/level/block/state/BlockState;setValue(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)Ljava/lang/Object;"
            ),
            remap = false
    )
    private static Object oalgo$safeSetFluidLevel(
            BlockState state, Property property, Comparable value, Operation<Object> original) {
        if (state != null && property != null && state.hasProperty(property)) {
            return original.call(state, property, value);
        }
        return state;
    }

    @Inject(
            method = "of(Lnet/minecraft/world/level/material/Fluid;)Lnet/createmod/catnip/api/client/gui/element/GuiGameElement$GuiRenderBuilder;",
            at = @At("RETURN"),
            remap = false
    )
    private static void oalgo$attachExplicitFluidState(
            Fluid fluid, CallbackInfoReturnable<GuiGameElement.GuiRenderBuilder> cir) {
        if (fluid != null
                && fluid != Fluids.EMPTY
                && cir.getReturnValue() instanceof CatnipGuiBuilderBridge.RenderBuilderAccess access) {
            FluidState fluidState = fluid.defaultFluidState();
            if (fluidState != null && !fluidState.isEmpty()) {
                access.oalgo$setExplicitFluidState(fluidState);
            }
        }
    }
}
