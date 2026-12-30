package com.latexcraft.v2.mob.v3.tentacle.client;

import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;

/**
 * Fullbright bioluminescent violet eye, dorsal spine pore, and tentacle sucker emissive layer for
 * {@code latexcraft:abyssal_kraken_spawn}.
 */
public class AbyssalKrakenSpawnEyesLayer
        extends EyesLayer<AbyssalKrakenSpawnRenderState, AbyssalKrakenSpawnModel> {
    private static final RenderType EYES_RENDER_TYPE =
            RenderTypes.eyes(AbyssalKrakenSpawnModel.EMISSIVE_TEXTURE);

    public AbyssalKrakenSpawnEyesLayer(
            RenderLayerParent<AbyssalKrakenSpawnRenderState, AbyssalKrakenSpawnModel> parent
    ) {
        super(parent);
    }

    @Override
    public RenderType renderType() {
        return EYES_RENDER_TYPE;
    }
}
