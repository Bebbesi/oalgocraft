package com.oalgocraft.client.mixin;

import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Property;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

/**
 * Guards Catnip's {@code GuiGameElement.of(Fluid)} against virtual / non-{@code LiquidBlock} fluids
 * (e.g. {@code fruitsdelight:fig_jello}, modded virtual jellos/chemicals/potions) whose
 * {@code fluid.defaultFluidState().createLegacyBlock()} returns a {@link BlockState} without
 * {@code LiquidBlock.LEVEL} (such as {@code minecraft:air}).
 *
 * <p>Without this guard, {@code setValue(LiquidBlock.LEVEL, 0)} throws
 * {@link IllegalArgumentException}, crashing Create's JEI {@code Item Draining} / {@code Spout}
 * recipes ("This recipe crashed. Please see the client logs for details.").
 */
@Pseudo
@Mixin(targets = "net.createmod.catnip.api.client.gui.element.GuiGameElement")
public abstract class CatnipGuiFluidMixin {
    @SuppressWarnings({"rawtypes", "unchecked"})
    @Redirect(
            method = "of(Lnet/minecraft/world/level/material/Fluid;)Lnet/createmod/catnip/api/client/gui/element/GuiGameElement$GuiRenderBuilder;",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/world/level/block/state/BlockState;setValue(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)Ljava/lang/Object;"
            ),
            remap = false
    )
    private static Object oalgo$safeSetFluidLevel(BlockState state, Property property, Comparable value) {
        if (state != null && property != null && state.hasProperty(property)) {
            return state.setValue(property, value);
        }
        return state;
    }
}
