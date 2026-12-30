package com.latexcraft.v2.entity.drone.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.LatexDroneModel;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.texture.OverlayTexture;

/**
 * Dynamic emissive visor, antenna beacon, chest status core, and pressurized dorsal tank layer for
 * {@code latexcraft:latex_drone}.
 *
 * <p>Glows electric cyan during patrol and switches to blazing crimson-red when locking onto prey
 * ({@link LatexDroneRenderState#scannerAlert}) or charging restraint goo spit
 * ({@link LatexDroneRenderState#spitCharging}).
 */
public class LatexDroneEmissiveLayer
        extends RenderLayer<LatexDroneRenderState, LatexDroneModel<LatexDroneRenderState>> {

    private static final RenderType PATROL_EYES =
            RenderTypes.eyes(ModIdsV2.id("textures/entity/" + ModIdsV2.LATEX_DRONE + "_eyes.png"));
    private static final RenderType ALERT_EYES =
            RenderTypes.eyes(ModIdsV2.id("textures/entity/" + ModIdsV2.LATEX_DRONE + "_eyes_alert.png"));

    public LatexDroneEmissiveLayer(
            RenderLayerParent<LatexDroneRenderState, LatexDroneModel<LatexDroneRenderState>> parent) {
        super(parent);
    }

    @Override
    public void submit(
            PoseStack poseStack,
            SubmitNodeCollector submitNodeCollector,
            int packedLight,
            LatexDroneRenderState state,
            float yRot,
            float xRot) {
        RenderType type = (state.scannerAlert || state.spitCharging) ? ALERT_EYES : PATROL_EYES;
        submitNodeCollector.order(1).submitModel(
                this.getParentModel(),
                state,
                poseStack,
                type,
                packedLight,
                OverlayTexture.NO_OVERLAY,
                state.outlineColor
        );
    }
}
