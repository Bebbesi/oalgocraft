package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.platform.Window;
import com.oalgocraft.client.gui.ScreenFit;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Lets {@link ScreenFit} lower the GUI scale.
 *
 * <p>The game and FancyMenu both ask this method for the scale. FancyMenu sets it again right after the game did, so a
 * change in {@code Minecraft.resizeGui} would not last.
 */
@Mixin(Window.class)
public abstract class WindowGuiScaleMixin {
    @Inject(method = "calculateScale", at = @At("RETURN"), cancellable = true)
    private void oalgocraft$fitScreen(int maxScale, boolean enforceUnicode, CallbackInfoReturnable<Integer> cir) {
        int scale = cir.getReturnValueI();
        int fitted = ScreenFit.scaleFor((Window) (Object) this, scale);
        if (fitted != scale) {
            cir.setReturnValue(fitted);
        }
    }
}
