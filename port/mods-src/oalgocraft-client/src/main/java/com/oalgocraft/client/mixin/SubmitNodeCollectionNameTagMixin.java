package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.nametag.NameTagTweakConfig;
import com.oalgocraft.client.nametag.UiTheme;
import com.oalgocraft.client.nametag.VrcIconHelper;
import com.oalgocraft.client.util.PotatoMode;
import java.lang.ref.WeakReference;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.renderer.SubmitNodeCollection;
import net.minecraft.client.renderer.feature.TextFeatureRenderer;
import net.minecraft.client.renderer.state.OptionsRenderState;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.network.chat.Component;
import net.minecraft.util.FormattedCharSequence;
import net.minecraft.util.LightCoordsUtil;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(SubmitNodeCollection.class)
public class SubmitNodeCollectionNameTagMixin {
    @Unique
    private static final int OALGO$WIDTH_CACHE_MASK = 63;
    @Unique
    @SuppressWarnings("unchecked")
    private static final WeakReference<Component>[] OALGO$WIDTH_KEYS = new WeakReference[OALGO$WIDTH_CACHE_MASK + 1];
    @Unique
    private static final int[] OALGO$WIDTH_VALS = new int[OALGO$WIDTH_CACHE_MASK + 1];
    @Unique
    private static Font oalgo$lastWidthFont;

    @Unique
    private static int oalgo$cachedTextWidth(Font font, Component text) {
        if (font != oalgo$lastWidthFont) {
            oalgo$lastWidthFont = font;
            java.util.Arrays.fill(OALGO$WIDTH_KEYS, null);
        }
        int slot = System.identityHashCode(text) & OALGO$WIDTH_CACHE_MASK;
        WeakReference<Component> ref = OALGO$WIDTH_KEYS[slot];
        if (ref != null && ref.get() == text) {
            return OALGO$WIDTH_VALS[slot];
        }
        int width = font.width(text);
        OALGO$WIDTH_KEYS[slot] = new WeakReference<>(text);
        OALGO$WIDTH_VALS[slot] = width;
        return width;
    }

    @Redirect(
        method = "submitNameTag(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/world/phys/Vec3;ILnet/minecraft/network/chat/Component;ZILnet/minecraft/client/renderer/state/level/CameraRenderState;)V",
        at = @At(value = "INVOKE", target = "Lcom/mojang/blaze3d/vertex/PoseStack;scale(FFF)V")
    )
    private void oalgo$scaleNameTag(PoseStack poseStack, float x, float y, float z) {
        NameTagTweakConfig.maybeReload();
        float s = NameTagTweakConfig.snapshot().scale();
        poseStack.scale(x * s, y * s, z * s);
    }

    @Redirect(
        method = "submitNameTag(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/world/phys/Vec3;ILnet/minecraft/network/chat/Component;ZILnet/minecraft/client/renderer/state/level/CameraRenderState;)V",
        at = @At(value = "INVOKE", target = "Lnet/minecraft/client/renderer/state/OptionsRenderState;getBackgroundOpacity(F)F")
    )
    private float oalgo$nameTagBgOpacity(OptionsRenderState options, float fallback) {
        return NameTagTweakConfig.snapshot().backgroundOpacity();
    }

    @Redirect(
        method = "nameTag(Lorg/joml/Matrix4f;FFLnet/minecraft/util/FormattedCharSequence;IIILnet/minecraft/client/gui/Font$DisplayMode;)Lnet/minecraft/client/renderer/feature/TextFeatureRenderer$Submit;",
        at = @At(value = "NEW", target = "(FFLnet/minecraft/util/FormattedCharSequence;ZIII)Lnet/minecraft/client/renderer/feature/TextFeatureRenderer$Content$Text;")
    )
    private static TextFeatureRenderer.Content.Text oalgo$nameTagDropShadow(
        float x, float y, FormattedCharSequence string, boolean dropShadow, int color, int backgroundColor, int outlineColor
    ) {
        NameTagTweakConfig.ConfigSnapshot cfg = NameTagTweakConfig.snapshot();
        int themedColor = cfg.resolveTextArgb(color);
        return new TextFeatureRenderer.Content.Text(x, y, string, cfg.dropShadow() || dropShadow, themedColor, backgroundColor, outlineColor);
    }

    @Inject(
        method = "submitNameTag(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/world/phys/Vec3;ILnet/minecraft/network/chat/Component;ZILnet/minecraft/client/renderer/state/level/CameraRenderState;)V",
        at = @At(value = "INVOKE", target = "Lcom/mojang/blaze3d/vertex/PoseStack;popPose()V")
    )
    private void oalgo$renderVrcPill(
        PoseStack poseStack, Vec3 offset, int yOffset, Component text, boolean seeThrough, int lightCoords, CameraRenderState camera, CallbackInfo ci
    ) {
        if (PotatoMode.isEnabled() || text == null || offset == null) return;
        NameTagTweakConfig.ConfigSnapshot cfg = NameTagTweakConfig.snapshot();
        if (!cfg.vrcPillStyle()) return;
        int textWidth = oalgo$cachedTextWidth(Minecraft.getInstance().font, text);
        if (textWidth <= 0) return;

        UiTheme theme = cfg.uiTheme();
        int normalTint = cfg.plateTintArgb(1.0f);
        int seeThroughTint = cfg.plateTintArgb(0.55f);

        final float pillH = 12.8f;
        final float sy = pillH / 8.0f;
        final float capW = pillH;
        final float padX = 2.0f;
        final float midW = Math.max(0.5f, textWidth + padX * 2.0f - capW * 0.36f);
        final float totalW = capW + midW + capW;
        final float leftX = -totalW * 0.5f - 0.5f;
        final float pillY = yOffset - 0.8f + cfg.pillOffsetY();
        final float zBack = -0.05f;
        final int emittedLight = LightCoordsUtil.lightCoordsWithEmission(lightCoords, 2);

        SubmitNodeCollection self = (SubmitNodeCollection) (Object) this;
        submitPillSlice(self, poseStack, VrcIconHelper.plateLeftSeq(theme), leftX, pillY, zBack, capW / 8.0f, sy, seeThrough, emittedLight, normalTint, seeThroughTint);
        submitPillSlice(self, poseStack, VrcIconHelper.plateMidSeq(theme), leftX + capW - 0.15f, pillY, zBack, (midW + 0.30f) / 8.0f, sy, seeThrough, emittedLight, normalTint, seeThroughTint);
        submitPillSlice(self, poseStack, VrcIconHelper.plateRightSeq(theme), leftX + capW + midW - 0.10f, pillY, zBack, capW / 8.0f, sy, seeThrough, emittedLight, normalTint, seeThroughTint);
    }

    private static void submitPillSlice(
        SubmitNodeCollection self, PoseStack poseStack, FormattedCharSequence sprite,
        float x, float y, float z, float sx, float sy, boolean seeThrough, int lightCoords,
        int normalTint, int seeThroughTint
    ) {
        poseStack.pushPose();
        poseStack.translate(x, y, z);
        poseStack.scale(sx, sy, 1.0f);
        self.submitText(poseStack, 0.0f, 0.0f, sprite, false, Font.DisplayMode.NORMAL, lightCoords, normalTint, 0, 0);
        if (seeThrough) {
            self.submitText(poseStack, 0.0f, 0.0f, sprite, false, Font.DisplayMode.SEE_THROUGH, lightCoords, seeThroughTint, 0, 0);
        }
        poseStack.popPose();
    }
}
