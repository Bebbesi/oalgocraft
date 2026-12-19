package com.oalgocraft.client.mixin;

import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.components.AbstractButton;
import net.minecraft.client.gui.screens.TitleScreen;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(AbstractButton.class)
public abstract class TitleButtonMixin {
    @Inject(method = "extractDefaultSprite", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$drawAgeButton(GuiGraphicsExtractor graphics, CallbackInfo ci) {
        Minecraft mc = Minecraft.getInstance();
        if (!(mc.gui.screen() instanceof TitleScreen)) return;
        ci.cancel();
        AbstractButton button = (AbstractButton) (Object) this;
        int x = button.getX();
        int y = button.getY();
        int right = button.getRight();
        int bottom = button.getBottom();
        boolean active = button.isActive();
        boolean lit = active && (button.isHovered() || button.isFocused());
        int edge = active ? (lit ? 0xFFFFD977 : 0xFFC59A47) : 0xFF665A49;
        int face = active ? (lit ? 0xF04D3021 : 0xE82B211C) : 0xC0292523;
        graphics.fill(x - 2, y - 2, right + 2, bottom + 2, 0xC9000000);
        graphics.fill(x - 1, y - 1, right + 1, bottom + 1, edge);
        graphics.fill(x, y, right, bottom, face);
        graphics.fill(x + 2, y + 2, right - 2, y + 3, lit ? 0xFFFFE6A3 : 0xFFAD7B39);
    }
}
