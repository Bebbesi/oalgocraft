package com.latexcraft.v2.entity.goo.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.GooSlimeStalkerModel;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.texture.OverlayTexture;

/**
 * Emissive bioluminescent slit-eyes, dorsal spine cores, and glowing cyan claw-vein layer for
 * {@code latexcraft:goo_slime_stalker}.
 */
public class GooSlimeStalkerEyesLayer
        extends RenderLayer<GooSlimeStalkerRenderState, GooSlimeStalkerModel> {
    private static final RenderType EYES_RENDER_TYPE =
            RenderTypes.eyes(ModIdsV2.id("textures/entity/" + ModIdsV2.GOO_SLIME_STALKER + "_eyes.png"));

    public GooSlimeStalkerEyesLayer(
            RenderLayerParent<GooSlimeStalkerRenderState, GooSlimeStalkerModel> parent) {
        super(parent);
    }

    @Override
    public void submit(
            PoseStack poseStack,
            SubmitNodeCollector submitNodeCollector,
            int packedLight,
            GooSlimeStalkerRenderState state,
            float yRot,
            float xRot) {
        submitNodeCollector.order(1).submitModel(
                this.getParentModel(),
                state,
                poseStack,
                EYES_RENDER_TYPE,
                packedLight,
                OverlayTexture.NO_OVERLAY,
                state.outlineColor
        );
    }
}
