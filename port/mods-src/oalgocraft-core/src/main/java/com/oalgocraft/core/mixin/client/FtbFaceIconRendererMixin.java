package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.client.PlayerSkinResolver;
import dev.ftb.mods.ftblibrary.icon.FaceIcon;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Fixes FTB Library / FTB Teams player face icons on offline-mode + SkinRestorer servers by
 * routing {@code FaceIconRenderer} through {@link PlayerSkinResolver} instead of calling
 * {@code SkinManager.get(profile)} on a textureless offline {@code GameProfile}.
 */
@Pseudo
@Mixin(targets = "dev.ftb.mods.ftblibrary.client.icon.FaceIconRenderer", remap = false)
public abstract class FtbFaceIconRendererMixin {
    @Inject(
            method = "requestFaceFromSkinManager(Ldev/ftb/mods/ftblibrary/icon/FaceIcon;)V",
            at = @At("HEAD"),
            cancellable = true,
            remap = false,
            require = 0)
    private static void oalgocraft$replaceSkinManagerRequest(FaceIcon icon, CallbackInfo ci) {
        PlayerSkinResolver.refreshFaceIcon(icon);
        ci.cancel();
    }

    @Inject(
            method = "render(Ldev/ftb/mods/ftblibrary/icon/FaceIcon;Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIII)V",
            at = @At("HEAD"),
            remap = false,
            require = 0)
    private void oalgocraft$refreshFaceIconOnRender(
            FaceIcon icon, GuiGraphicsExtractor graphics, int x, int y, int w, int h, CallbackInfo ci) {
        PlayerSkinResolver.refreshFaceIcon(icon);
    }
}
