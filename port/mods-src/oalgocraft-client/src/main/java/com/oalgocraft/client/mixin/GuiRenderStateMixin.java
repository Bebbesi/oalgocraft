package com.oalgocraft.client.mixin;

import net.minecraft.client.renderer.state.gui.GuiRenderState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Minecraft 26.4 draws the background before a screen draws itself. Many ported screens, such as the Eidolon codex, still
 * draw the background again, and the game crashes with "Can only blur once per frame". One blur is enough: skip the second.
 */
@Mixin(GuiRenderState.class)
public abstract class GuiRenderStateMixin {
    @Shadow
    private int firstStratumAfterBlur;

    @Inject(method = "blurBeforeThisStratum", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$blurOnlyOnce(CallbackInfo ci) {
        if (firstStratumAfterBlur != Integer.MAX_VALUE) ci.cancel();
    }
}
