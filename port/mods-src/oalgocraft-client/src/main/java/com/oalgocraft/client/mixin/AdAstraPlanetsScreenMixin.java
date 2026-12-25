package com.oalgocraft.client.mixin;

import com.oalgocraft.client.adastra.PlanetsBackground;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * The planet menu opens when a rocket reaches space. The mod draws its background with a shader method that Minecraft
 * no longer has, so the game crashed there and nobody could travel to a planet.
 */
@Pseudo
@Mixin(targets = "earth.terrarium.adastra.client.screens.PlanetsScreen", remap = false)
abstract class AdAstraPlanetsScreenMixin {
    @Shadow
    private Identifier selectedSolarSystem;

    @Shadow
    protected abstract void renderSelectionMenu(GuiGraphicsExtractor graphics);

    @Inject(method = "renderBackground", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$drawWithoutShader(GuiGraphicsExtractor graphics, int mouseX, int mouseY, float partialTick,
                                              CallbackInfo info) {
        PlanetsBackground.draw(graphics, graphics.guiWidth(), graphics.guiHeight(), this.selectedSolarSystem);
        this.renderSelectionMenu(graphics);
        info.cancel();
    }
}
