package com.oalgocraft.client.mixin;

import com.blakebr0.mysticalagriculture.client.tesr.state.EssenceVesselRenderState;
import com.blakebr0.mysticalagriculture.crafting.EssenceVesselColorManager;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.client.renderer.texture.TextureAtlas;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.data.AtlasIds;
import net.minecraft.resources.Identifier;
import net.minecraft.util.ARGB;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Draws the essence inside the Essence Vessel of Mystical Agriculture again.
 *
 * <p>The port to 26.4 left the method empty, so a full vessel looked like an empty one.
 */
@Pseudo
@Mixin(targets = "com.blakebr0.mysticalagriculture.client.tesr.renderer.EssenceVesselRenderer")
public abstract class EssenceVesselRendererMixin {
    @Unique
    private static final Identifier OALGOCRAFT$CONTENTS =
            Identifier.fromNamespaceAndPath("mysticalagriculture", "block/essence_vessel_contents");

    @Unique
    private static final float OALGOCRAFT$MIN = 0.2F;

    @Unique
    private static final float OALGOCRAFT$MAX = 0.8F;

    @Unique
    private static final float OALGOCRAFT$BOTTOM = 0.75F;

    /** Height of the contents of a full vessel. */
    @Unique
    private static final float OALGOCRAFT$HEIGHT = 0.4F;

    @Inject(
            method = "submit(Lcom/blakebr0/mysticalagriculture/client/tesr/state/EssenceVesselRenderState;"
                    + "Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;"
                    + "Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V",
            at = @At("HEAD"),
            remap = false)
    private void oalgocraft$drawContents(
            EssenceVesselRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState camera,
            CallbackInfo ci) {
        if (state.itemResource == null || state.itemResource.isEmpty() || state.fillPercentage <= 0.0F) {
            return;
        }
        TextureAtlasSprite sprite = Minecraft.getInstance()
                .getAtlasManager()
                .getAtlasOrThrow(AtlasIds.BLOCKS)
                .getSprite(OALGOCRAFT$CONTENTS);
        int color = ARGB.opaque(EssenceVesselColorManager.INSTANCE.getColor(state.itemResource));
        int light = state.lightCoords;
        float fill = Math.min(state.fillPercentage, 1.0F);
        float top = OALGOCRAFT$BOTTOM + OALGOCRAFT$HEIGHT * fill;
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entityCutout(TextureAtlas.LOCATION_BLOCKS),
                (pose, consumer) -> oalgocraft$box(pose, consumer, sprite, top, fill, color, light));
    }

    @Unique
    private static void oalgocraft$box(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            TextureAtlasSprite sprite,
            float top,
            float fill,
            int color,
            int light) {
        float a = OALGOCRAFT$MIN;
        float b = OALGOCRAFT$MAX;
        float y = OALGOCRAFT$BOTTOM;
        float side = sprite.getV(1.0F - OALGOCRAFT$HEIGHT * fill / (b - a));
        float[][] faces = {
            {a, top, b, b, top, b, b, top, a, a, top, a, 0, 1, 0},
            {a, y, a, b, y, a, b, y, b, a, y, b, 0, -1, 0},
            {a, y, b, b, y, b, b, top, b, a, top, b, 0, 0, 1},
            {b, y, a, a, y, a, a, top, a, b, top, a, 0, 0, -1},
            {b, y, b, b, y, a, b, top, a, b, top, b, 1, 0, 0},
            {a, y, a, a, y, b, a, top, b, a, top, a, -1, 0, 0}
        };
        for (int face = 0; face < faces.length; face++) {
            float[] q = faces[face];
            float v0 = face < 2 ? sprite.getV0() : side;
            for (int corner = 0; corner < 4; corner++) {
                consumer.addVertex(pose, q[corner * 3], q[corner * 3 + 1], q[corner * 3 + 2])
                        .setColor(color)
                        .setUv(corner == 0 || corner == 3 ? sprite.getU0() : sprite.getU1(), corner < 2 ? sprite.getV1() : v0)
                        .setOverlay(OverlayTexture.NO_OVERLAY)
                        .setLight(light)
                        .setNormal(pose, q[12], q[13], q[14]);
            }
        }
    }
}
