package com.oalgocraft.client.mixin;

import com.blakebr0.mysticalagriculture.client.tesr.state.EssenceVesselRenderState;
import com.blakebr0.mysticalagriculture.crafting.EssenceVesselColorManager;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import com.oalgocraft.client.render.AtlasSpriteCache;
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
    private static final AtlasSpriteCache OALGOCRAFT$CONTENTS_SPRITE =
            new AtlasSpriteCache(OALGOCRAFT$CONTENTS);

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
        if (state == null || state.itemResource == null || state.itemResource.isEmpty() || state.fillPercentage <= 0.0F) {
            return;
        }
        TextureAtlasSprite sprite = OALGOCRAFT$CONTENTS_SPRITE.get(
                Minecraft.getInstance().getAtlasManager().getAtlasOrThrow(AtlasIds.BLOCKS));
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
        float u0 = sprite.getU0();
        float u1 = sprite.getU1();
        float v0 = sprite.getV0();
        float v1 = sprite.getV1();
        float side = sprite.getV(1.0F - OALGOCRAFT$HEIGHT * fill / (b - a));
        oalgocraft$quad(pose, consumer, a, top, b, b, top, b, b, top, a, a, top, a, 0, 1, 0, u0, u1, v0, v1, color, light);
        oalgocraft$quad(pose, consumer, a, y, a, b, y, a, b, y, b, a, y, b, 0, -1, 0, u0, u1, v0, v1, color, light);
        oalgocraft$quad(pose, consumer, a, y, b, b, y, b, b, top, b, a, top, b, 0, 0, 1, u0, u1, side, v1, color, light);
        oalgocraft$quad(pose, consumer, b, y, a, a, y, a, a, top, a, b, top, a, 0, 0, -1, u0, u1, side, v1, color, light);
        oalgocraft$quad(pose, consumer, b, y, b, b, y, a, b, top, a, b, top, b, 1, 0, 0, u0, u1, side, v1, color, light);
        oalgocraft$quad(pose, consumer, a, y, a, a, y, b, a, top, b, a, top, a, -1, 0, 0, u0, u1, side, v1, color, light);
    }

    @Unique
    private static void oalgocraft$quad(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float x0, float y0, float z0,
            float x1, float y1, float z1,
            float x2, float y2, float z2,
            float x3, float y3, float z3,
            float nx, float ny, float nz,
            float u0, float u1, float vTop, float vBot,
            int color, int light) {
        consumer.addVertex(pose, x0, y0, z0).setColor(color).setUv(u0, vBot).setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(pose, x1, y1, z1).setColor(color).setUv(u1, vBot).setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(pose, x2, y2, z2).setColor(color).setUv(u1, vTop).setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(pose, x3, y3, z3).setColor(color).setUv(u0, vTop).setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
    }
}
