package com.oalgocraft.client.mixin;

import com.oalgocraft.client.OalgoCraftClient;
import com.oalgocraft.client.render.OalgoLoadingScreenStyle;
import com.oalgocraft.client.util.PotatoMode;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.client.gui.screens.LoadingOverlay;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.ReloadInstance;
import net.minecraft.util.ARGB;
import net.minecraft.util.Mth;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Replaces the vanilla red Mojang loading overlay with a Native Vulkan-safe OalgoCraft-themed
 * loading screen featuring our layered parallax artwork, official OalgoCraft emblem, sleek
 * obsidian-and-gold animated progress bar, and live percentage/status readout.
 */
@Mixin(LoadingOverlay.class)
public abstract class OalgoLoadingOverlayMixin {
    @Unique
    private static final Identifier OALGO$SKY = Identifier.fromNamespaceAndPath(
            OalgoCraftClient.MOD_ID, "textures/gui/title/sky.png");
    @Unique
    private static final Identifier OALGO$FAR = Identifier.fromNamespaceAndPath(
            OalgoCraftClient.MOD_ID, "textures/gui/title/far.png");
    @Unique
    private static final Identifier OALGO$NEAR = Identifier.fromNamespaceAndPath(
            OalgoCraftClient.MOD_ID, "textures/gui/title/near.png");
    @Unique
    private static final Identifier OALGO$LOGO = Identifier.fromNamespaceAndPath(
            OalgoCraftClient.MOD_ID, "textures/gui/title/logo.png");
    @Unique
    private static final long OALGO$START_NANOS = System.nanoTime();

    @Shadow
    @Final
    private Minecraft minecraft;

    @Shadow
    @Final
    private ReloadInstance reload;

    @Shadow
    @Final
    private boolean fadeIn;

    @Shadow
    private float currentProgress;

    @Unique
    private boolean oalgocraft$resourcesChecked;

    @Unique
    private boolean oalgocraft$lastPotatoMode;

    @Unique
    private boolean oalgocraft$hasLogo;

    @Unique
    private boolean oalgocraft$hasParallaxTextures;

    @Shadow
    protected abstract float fadeOutAnim();

    @Shadow
    protected abstract float fadeInAnim();

    @Inject(method = "extractRenderState", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$renderCustomLoadingScreen(GuiGraphicsExtractor graphics, CallbackInfo ci) {
        if (!OalgoLoadingScreenStyle.isEnabled()) {
            return;
        }
        ci.cancel();

        int width = graphics.guiWidth();
        int height = graphics.guiHeight();
        float fadeOutAnim = this.fadeOutAnim();
        float fadeInAnim = this.fadeInAnim();
        float contentAlpha;

        if (fadeOutAnim >= 1.0F) {
            Screen screen = this.minecraft.gui.screen();
            if (screen != null) {
                graphics.extractWithoutMouse(() -> screen.extractRenderStateWithTooltipAndSubtitles(graphics));
            } else {
                this.minecraft.gui.hud.extractDeferredSubtitles();
            }
            contentAlpha = 1.0F - Math.clamp(fadeOutAnim - 1.0F, 0.0F, 1.0F);
            graphics.nextStratum();
            oalgocraft$drawBackdrop(graphics, width, height, contentAlpha);
        } else if (this.fadeIn) {
            if (this.minecraft.gui.screen() != null && fadeInAnim < 1.0F) {
                this.minecraft.gui.screen().extractRenderStateWithTooltipAndSubtitles(graphics);
            } else {
                this.minecraft.gui.hud.extractDeferredSubtitles();
            }
            contentAlpha = Math.clamp(fadeInAnim, 0.0F, 1.0F);
            float bgAlpha = Math.clamp(fadeInAnim, 0.15F, 1.0F);
            graphics.nextStratum();
            oalgocraft$drawBackdrop(graphics, width, height, bgAlpha);
        } else {
            ARGB.setVector4fFromARGB32(
                    this.minecraft.gameRenderer.gameRenderState().guiRenderState.clearColorOverride,
                    OalgoLoadingScreenStyle.OBSIDIAN_TOP);
            contentAlpha = 1.0F;
            oalgocraft$drawBackdrop(graphics, width, height, 1.0F);
        }

        if (contentAlpha <= 0.01F) {
            return;
        }

        // Centered OalgoCraft emblem (fallback gracefully to golden banner text if texture isn't ready yet)
        int centerX = width / 2;
        int logoWidth = OalgoLoadingScreenStyle.computeLogoWidth(width, height);
        int logoHeight = logoWidth * 180 / 1300;
        int logoY = (int) (height * 0.36) - logoHeight / 2;
        int whiteTint = ARGB.white(contentAlpha);

        boolean hasLogo = oalgocraft$hasLogoCached();
        if (hasLogo) {
            graphics.blit(
                    GuiPipeline.TEXTURED,
                    OALGO$LOGO,
                    centerX - logoWidth / 2,
                    logoY,
                    0.0F,
                    0.0F,
                    logoWidth,
                    logoHeight,
                    1300,
                    180,
                    1300,
                    180,
                    whiteTint);
        }

        Font font = this.minecraft.font;
        boolean fontReady = font != null && OalgoLoadingScreenStyle.shouldUseMinecraftFont(this.reload.isDone());
        if (fontReady) {
            if (!hasLogo) {
                graphics.centeredText(
                        font,
                        "OALGOCRAFT",
                        centerX,
                        logoY + logoHeight / 2 - 4,
                        OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.GOLD_BRIGHT, contentAlpha));
            }
            graphics.centeredText(
                    font,
                    OalgoLoadingScreenStyle.TAGLINE,
                    centerX,
                    logoY + logoHeight + 6,
                    OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.GOLD_MAIN, contentAlpha * 0.92F));
        }

        // Sleek obsidian-and-gold progress bar
        if (fadeOutAnim < 1.0F) {
            float barAlpha = contentAlpha * (1.0F - Math.clamp(fadeOutAnim, 0.0F, 1.0F));
            if (barAlpha > 0.01F) {
                int barWidth = OalgoLoadingScreenStyle.computeBarWidth(width);
                int barHeight = 10;
                int x0 = centerX - barWidth / 2;
                int x1 = x0 + barWidth;
                int y0 = (int) (height * 0.76);
                int y1 = y0 + barHeight;
                oalgocraft$drawProgressBar(graphics, x0, y0, x1, y1, barAlpha);
            }
        }

        // Bottom-right "BETA TEST" watermark (5x7 pixel-art via fill(), zero FontManager dependency)
        OalgoLoadingScreenStyle.drawRightAlignedPixelText(
                OalgoLoadingScreenStyle.WATERMARK_TEXT,
                width - 10,
                height - 10 - OalgoLoadingScreenStyle.PIXEL_GLYPH_HEIGHT,
                1,
                OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.GOLD_MAIN, contentAlpha * 0.85F),
                OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.PIXEL_SHADOW, contentAlpha * 0.80F),
                graphics::fill);
    }

    @Unique
    private void oalgocraft$drawBackdrop(GuiGraphicsExtractor graphics, int width, int height, float alpha) {
        graphics.fillGradient(
                0,
                0,
                width,
                height,
                OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.OBSIDIAN_TOP, alpha),
                OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.OBSIDIAN_BOTTOM, alpha));

        if (!PotatoMode.isEnabled() && oalgocraft$hasParallaxCached()) {
            double elapsedMs = (System.nanoTime() - OALGO$START_NANOS) * 1.0e-6;
            int tint = ARGB.white(alpha);
            oalgocraft$drawParallaxLayer(graphics, OALGO$SKY, 1920, 0.0, elapsedMs, width, height, tint);
            oalgocraft$drawParallaxLayer(graphics, OALGO$FAR, 2880, 0.18, elapsedMs, width, height, tint);
            oalgocraft$drawParallaxLayer(graphics, OALGO$NEAR, 3840, 0.32, elapsedMs, width, height, tint);
            // Subtle dark vignette so the gold emblem & progress bar pop cleanly
            graphics.fillGradient(
                    0,
                    0,
                    width,
                    height,
                    OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.VIGNETTE_TINT, alpha * 0.42F),
                    OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.VIGNETTE_TINT, alpha * 0.62F));
        }
    }

    @Unique
    private void oalgocraft$drawParallaxLayer(
            GuiGraphicsExtractor graphics,
            Identifier texture,
            int textureWidth,
            double parallax,
            double elapsedMs,
            int width,
            int height,
            int tint) {
        float u = OalgoLoadingScreenStyle.computeParallaxU(textureWidth, parallax, elapsedMs);
        graphics.blit(
                GuiPipeline.TEXTURED,
                texture,
                0,
                0,
                u,
                0.0F,
                width,
                height,
                1920,
                1080,
                textureWidth,
                1080,
                tint);
    }

    @Unique
    private void oalgocraft$drawProgressBar(
            GuiGraphicsExtractor graphics, int x0, int y0, int x1, int y1, float alpha) {
        int border = OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.BAR_BORDER, alpha);
        int goldEdge = OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.GOLD_MAIN, alpha * 0.85F);
        int track = OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.BAR_TRACK, alpha * 0.90F);

        // Outer border + dark obsidian track
        graphics.fill(x0 - 1, y0 - 1, x1 + 1, y1 + 1, border);
        graphics.fill(x0, y0, x1, y1, track);
        // Subtle top gold hairline accent
        graphics.fill(x0, y0 - 1, x1, y0, goldEdge);

        int innerWidth = Math.max(0, (x1 - x0) - 4);
        int fillWidth = Mth.ceil(innerWidth * Math.clamp(this.currentProgress, 0.0F, 1.0F));
        if (fillWidth > 0) {
            int fx0 = x0 + 2;
            int fy0 = y0 + 2;
            int fx1 = fx0 + fillWidth;
            int fy1 = y1 - 2;
            graphics.fillGradient(
                    fx0,
                    fy0,
                    fx1,
                    fy1,
                    OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.GOLD_BRIGHT, alpha),
                    OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.GOLD_DEEP, alpha));
            // Glowing leading tip
            int glowX0 = Math.max(fx0, fx1 - 3);
            graphics.fill(
                    glowX0,
                    fy0,
                    fx1,
                    fy1,
                    OalgoLoadingScreenStyle.withAlpha(0xFFFFFFFF, alpha * 0.65F));
        }

        // Crisp 5x7 pixel-art percentage directly via fill() — zero FontManager dependency, zero tofu boxes
        String pctText = OalgoLoadingScreenStyle.formatPercentText(this.currentProgress);
        OalgoLoadingScreenStyle.drawCenteredPixelText(
                pctText,
                (x0 + x1) / 2,
                y1 + 8,
                1,
                OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.GOLD_PERCENT, alpha),
                OalgoLoadingScreenStyle.withAlpha(OalgoLoadingScreenStyle.PIXEL_SHADOW, alpha * 0.80F),
                graphics::fill);
    }

    @Unique
    private void oalgocraft$ensureResourcesChecked() {
        boolean potato = PotatoMode.isEnabled();
        if (!this.oalgocraft$resourcesChecked || this.oalgocraft$lastPotatoMode != potato) {
            this.oalgocraft$hasLogo = oalgocraft$hasResource(OALGO$LOGO);
            this.oalgocraft$hasParallaxTextures = !potato
                    && oalgocraft$hasResource(OALGO$SKY)
                    && oalgocraft$hasResource(OALGO$FAR)
                    && oalgocraft$hasResource(OALGO$NEAR);
            this.oalgocraft$lastPotatoMode = potato;
            this.oalgocraft$resourcesChecked = true;
        }
    }

    @Unique
    private boolean oalgocraft$hasLogoCached() {
        oalgocraft$ensureResourcesChecked();
        return this.oalgocraft$hasLogo;
    }

    @Unique
    private boolean oalgocraft$hasParallaxCached() {
        oalgocraft$ensureResourcesChecked();
        return this.oalgocraft$hasParallaxTextures;
    }

    @Unique
    private boolean oalgocraft$hasResource(Identifier id) {
        try {
            return this.minecraft.getResourceManager().getResource(id).isPresent();
        } catch (Throwable ignored) {
            return false;
        }
    }
}
