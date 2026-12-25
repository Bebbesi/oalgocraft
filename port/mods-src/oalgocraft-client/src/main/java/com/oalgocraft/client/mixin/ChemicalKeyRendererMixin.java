package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import me.ramidzkh.mekae2.ae2.AMChemicalStackRenderer;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.util.ARGB;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Draws the icon of a Mekanism chemical on the monitors of Applied Energistics 2.
 *
 * <p>The port of Applied Mekanistics to 26.4 left the method empty. The size matches the fluid icons of AE2.
 */
@Pseudo
@Mixin(targets = "me.ramidzkh.mekae2.ae2.AMChemicalStackRenderer")
public abstract class ChemicalKeyRendererMixin {
    @Unique
    private static final float OALGOCRAFT$HALF = 0.5F;

    /** Keeps the icon in front of the block face. */
    @Unique
    private static final float OALGOCRAFT$OFFSET = 0.01F;

    @Inject(
            method = "submit(Lcom/mojang/blaze3d/vertex/PoseStack;"
                    + "Lme/ramidzkh/mekae2/ae2/AMChemicalStackRenderer$RenderState;"
                    + "Lnet/minecraft/client/renderer/SubmitNodeCollector;I)V",
            at = @At("HEAD"),
            remap = false)
    private void oalgocraft$drawIcon(
            PoseStack poseStack,
            AMChemicalStackRenderer.RenderState state,
            SubmitNodeCollector collector,
            int light,
            CallbackInfo ci) {
        TextureAtlasSprite sprite = state.sprite;
        if (sprite == null) {
            return;
        }
        int color = ARGB.opaque(state.color);
        collector.submitCustomGeometry(poseStack, RenderTypes.entitySolid(sprite.atlasLocation()), (pose, consumer) -> {
            oalgocraft$corner(pose, consumer, -1, -1, sprite.getU0(), sprite.getV1(), color, light);
            oalgocraft$corner(pose, consumer, 1, -1, sprite.getU1(), sprite.getV1(), color, light);
            oalgocraft$corner(pose, consumer, 1, 1, sprite.getU1(), sprite.getV0(), color, light);
            oalgocraft$corner(pose, consumer, -1, 1, sprite.getU0(), sprite.getV0(), color, light);
        });
    }

    @Unique
    private static void oalgocraft$corner(
            PoseStack.Pose pose, VertexConsumer consumer, int x, int y, float u, float v, int color, int light) {
        consumer.addVertex(pose, x * OALGOCRAFT$HALF, y * OALGOCRAFT$HALF, OALGOCRAFT$OFFSET)
                .setColor(color)
                .setUv(u, v)
                .setOverlay(OverlayTexture.NO_OVERLAY)
                .setLight(light)
                .setNormal(0, 0, 1);
    }
}
