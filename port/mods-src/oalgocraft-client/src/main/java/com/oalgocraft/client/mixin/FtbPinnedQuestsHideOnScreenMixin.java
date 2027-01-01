package com.oalgocraft.client.mixin;

import com.oalgocraft.client.ui.FtbPinnedQuestsGuard;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Prevents FTB Quests' right-edge {@code PinnedQuestsTracker} HUD from drawing behind or
 * overlapping JEI's right sidebar while a container or menu screen is open, while leaving
 * the gameplay HUD completely untouched.
 */
@Pseudo
@Mixin(targets = "dev.ftb.mods.ftbquests.client.PinnedQuestsTracker", remap = false)
public abstract class FtbPinnedQuestsHideOnScreenMixin {
    @Inject(method = "render", at = @At("HEAD"), cancellable = true, remap = false, require = 0)
    private void oalgo$hidePinnedQuestsOnOpenScreen(
            Minecraft mc, GuiGraphicsExtractor graphics, CallbackInfo ci) {
        if (mc != null && mc.gui != null && FtbPinnedQuestsGuard.shouldHideForScreen(mc.gui.screen())) {
            ci.cancel();
        }
    }
}
