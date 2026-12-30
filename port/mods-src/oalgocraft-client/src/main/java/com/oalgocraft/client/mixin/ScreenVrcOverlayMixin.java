package com.oalgocraft.client.mixin;

import com.oalgocraft.client.nametag.NameTagTweakConfig;
import com.oalgocraft.client.nametag.VrcHudOverlay;
import com.oalgocraft.client.util.PotatoMode;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.PauseScreen;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.options.OptionsScreen;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Screen.class)
public abstract class ScreenVrcOverlayMixin {
    @Shadow @Final protected Minecraft minecraft;
    @Shadow @Final protected Font font;

    @Inject(method = "extractRenderState(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V", at = @At("TAIL"))
    private void oalgo$renderVrcMenuBadge(GuiGraphicsExtractor graphics, CallbackInfo ci) {
        Object self = this;
        if (!(self instanceof PauseScreen || self instanceof OptionsScreen)) return;
        if (PotatoMode.isEnabled() || !NameTagTweakConfig.snapshot().showInMenu()) return;
        VrcHudOverlay.renderCornerBadge(graphics, this.minecraft, this.font);
    }
}
