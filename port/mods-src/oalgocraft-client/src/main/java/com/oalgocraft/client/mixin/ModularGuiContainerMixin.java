package com.oalgocraft.client.mixin;

import codechicken.lib.gui.modular.ModularGui;
import codechicken.lib.gui.modular.lib.geometry.GeoParam;
import com.oalgocraft.client.gui.FittedScreen;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Tells Minecraft how big the CodeChickenLib screens (all of Draconic Evolution) really are.
 *
 * <p>The library copied the size of its own layout into {@code imageWidth} and {@code imageHeight} on every frame.
 * Those fields became final in 26.4 and the port dropped the two lines, so every screen claimed to be 176x166. JEI
 * then drew its item list over the part beyond that, more than half of the 478 wide Draconium Chest, and a click
 * there counted as a click outside the window.
 */
@Pseudo
@Mixin(targets = "codechicken.lib.gui.modular.ModularGuiContainer")
public abstract class ModularGuiContainerMixin implements FittedScreen {
    @Shadow(remap = false)
    @Final
    public ModularGui modularGui;

    @Inject(method = "extractRenderState", at = @At("HEAD"), remap = false)
    private void oalgocraft$syncSize(GuiGraphicsExtractor graphics, CallbackInfo ci) {
        ContainerScreenSizeAccessor screen = (ContainerScreenSizeAccessor) this;
        screen.oalgocraft$setImageWidth(this.oalgocraft$fittedWidth());
        screen.oalgocraft$setImageHeight(this.oalgocraft$fittedHeight());
    }

    @Override
    public int oalgocraft$fittedWidth() {
        return (int) this.modularGui.getRoot().getValue(GeoParam.WIDTH);
    }

    @Override
    public int oalgocraft$fittedHeight() {
        return (int) this.modularGui.getRoot().getValue(GeoParam.HEIGHT);
    }
}
