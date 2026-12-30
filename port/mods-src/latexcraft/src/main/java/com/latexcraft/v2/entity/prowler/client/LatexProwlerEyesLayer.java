package com.latexcraft.v2.entity.prowler.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.LatexProwlerModel;
import com.latexcraft.v2.entity.prowler.ModMobProwlerV2;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;

/**
 * Emissive bioluminescent eye, rose-stripe, and whip-tail glow layer for
 * {@code latexcraft:latex_prowler}.
 */
public class LatexProwlerEyesLayer extends EyesLayer<LatexProwlerRenderState, LatexProwlerModel> {
    private static final RenderType EYES_RENDER_TYPE =
            RenderTypes.eyes(ModIdsV2.id("textures/entity/" + ModMobProwlerV2.ENTITY_ID + "_eyes.png"));

    public LatexProwlerEyesLayer(RenderLayerParent<LatexProwlerRenderState, LatexProwlerModel> parent) {
        super(parent);
    }

    @Override
    public RenderType renderType() {
        return EYES_RENDER_TYPE;
    }
}
