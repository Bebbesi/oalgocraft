package com.oalgocraft.client.mixin;

import com.oalgocraft.client.gui.ScreenFit;
import net.minecraft.client.Minecraft;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyArg;

/** Lets {@link ScreenFit} lower the GUI scale whenever the game sets it, also when the window changes its size. */
@Mixin(Minecraft.class)
public abstract class MinecraftGuiScaleMixin {
    @ModifyArg(
            method = "resizeGui",
            at = @At(value = "INVOKE", target = "Lcom/mojang/blaze3d/platform/Window;setGuiScale(I)V"))
    private int oalgocraft$fitScreen(int scale) {
        return ScreenFit.scaleFor((Minecraft) (Object) this, scale);
    }
}
