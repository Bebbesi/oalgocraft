package com.latexcraft.v2.entity.swooper.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.GooSwooperModel;
import com.latexcraft.v2.entity.swooper.ModMobSwooperV2;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;

/**
 * Emissive glowing eyes, bioluminescent ribcage, iridescent wing veins, and barbed tail glow layer
 * for {@code latexcraft:goo_swooper}.
 */
public class GooSwooperEyesLayer extends EyesLayer<GooSwooperRenderState, GooSwooperModel> {
    private static final RenderType EYES_RENDER_TYPE =
            RenderTypes.eyes(ModIdsV2.id("textures/entity/" + ModMobSwooperV2.ENTITY_ID + "_eyes.png"));

    public GooSwooperEyesLayer(RenderLayerParent<GooSwooperRenderState, GooSwooperModel> parent) {
        super(parent);
    }

    @Override
    public RenderType renderType() {
        return EYES_RENDER_TYPE;
    }
}
