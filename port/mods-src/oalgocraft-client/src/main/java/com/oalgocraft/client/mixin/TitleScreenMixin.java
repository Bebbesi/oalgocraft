package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.OalgoLoadingScreenStyle;
import com.oalgocraft.client.util.PotatoMode;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.client.gui.components.LogoRenderer;
import net.minecraft.client.gui.components.SplashRenderer;
import net.minecraft.client.gui.screens.LoadingOverlay;
import net.minecraft.client.gui.screens.TitleScreen;
import net.minecraft.client.renderer.texture.TextureManager;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(TitleScreen.class)
public abstract class TitleScreenMixin {
    private static final Identifier SKY = Identifier.fromNamespaceAndPath(
            "oalgocraft_client", "textures/gui/title/sky.png");
    private static final Identifier FAR = Identifier.fromNamespaceAndPath(
            "oalgocraft_client", "textures/gui/title/far.png");
    private static final Identifier NEAR = Identifier.fromNamespaceAndPath(
            "oalgocraft_client", "textures/gui/title/near.png");
    @Unique
    private static final Identifier OALGOCRAFT$LOGO = Identifier.fromNamespaceAndPath(
            "oalgocraft_client", "textures/gui/title/logo.png");
    @Unique
    private static final long OALGOCRAFT$START_NANOS = System.nanoTime();

    @Redirect(
            method = "extractRenderState",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/gui/screens/TitleScreen;extractPanorama(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V"))
    private void oalgocraft$drawAgePanorama(TitleScreen screen, GuiGraphicsExtractor graphics) {
        if (PotatoMode.isEnabled()) {
            graphics.fillGradient(
                    0, 0, screen.width, screen.height,
                    OalgoLoadingScreenStyle.OBSIDIAN_TOP,
                    OalgoLoadingScreenStyle.OBSIDIAN_BOTTOM);
            return;
        }
        double elapsedMs = (System.nanoTime() - OALGOCRAFT$START_NANOS) * 1.0e-6;
        oalgocraft$drawLayer(graphics, SKY, 1920, 0.0, 0.0, screen.width, screen.height);
        oalgocraft$drawLayer(graphics, FAR, 2880, 0.18, elapsedMs, screen.width, screen.height);
        oalgocraft$drawLayer(graphics, NEAR, 3840, 0.32, elapsedMs, screen.width, screen.height);
    }

    @Redirect(
            method = "extractRenderState",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/gui/components/LogoRenderer;extractRenderState(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IF)V"))
    private void oalgocraft$skipVanillaLogo(LogoRenderer logoRenderer, GuiGraphicsExtractor graphics, int width, float alpha) {
        // Replaced by TitleScreenEvents.onTitleRender.
    }

    @Redirect(
            method = "extractRenderState",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/gui/components/SplashRenderer;extractRenderState(Lnet/minecraft/client/gui/GuiGraphicsExtractor;ILnet/minecraft/client/gui/Font;F)V"))
    private void oalgocraft$skipVanillaSplash(SplashRenderer splash, GuiGraphicsExtractor graphics, int width, Font font, float alpha) {
        // Hidden so splash text never overlaps the OalgoCraft tagline.
    }

    @Inject(method = "removed", at = @At("TAIL"))
    private void oalgocraft$releaseTitleTextures(CallbackInfo ci) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) return;
        boolean hasLevel = mc.level != null;
        boolean overlayActive = mc.gui != null && mc.gui.overlay() instanceof LoadingOverlay;
        if (!OalgoLoadingScreenStyle.shouldReleaseTitleTextures(hasLevel, overlayActive)) {
            return;
        }
        TextureManager textures = mc.getTextureManager();
        if (textures == null) return;
        textures.release(SKY);
        textures.release(FAR);
        textures.release(NEAR);
        textures.release(OALGOCRAFT$LOGO);
    }

    @Unique
    private void oalgocraft$drawLayer(GuiGraphicsExtractor graphics, Identifier texture, int textureWidth,
                                      double parallax, double elapsedMs, int screenWidth, int screenHeight) {
        // Pan via UV offset over exactly screenWidth pixels to avoid off-screen overdraw on Vulkan.
        float u = OalgoLoadingScreenStyle.computeParallaxU(
                textureWidth, parallax, elapsedMs, OalgoLoadingScreenStyle.TITLE_PARALLAX_SPEED);
        graphics.blit(GuiPipeline.TEXTURED, texture, 0, 0,
                u, 0.0F, screenWidth, screenHeight, 1920, 1080, textureWidth, 1080);
    }
}
