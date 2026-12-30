package com.latexcraft.v2.mob.v3.aquatic.client;

import com.latexcraft.v2.mob.v3.aquatic.PearlescentNautilusEntity;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Emissive bioluminescent cyan eye, pearl-aqua shell shimmer, and glowing tentacle tip layer for
 * {@code latexcraft:pearlescent_nautilus}.
 */
public final class PearlescentNautilusEmissiveLayer
        extends EyesLayer<PearlescentNautilusRenderState, PearlescentNautilusModel> {

    private static final RenderType EMISSIVE_RENDER_TYPE = RenderTypes.eyes(
            Identifier.fromNamespaceAndPath(
                    "latexcraft", "textures/entity/v3/" + PearlescentNautilusEntity.ENTITY_ID + "_emissive.png"));

    public PearlescentNautilusEmissiveLayer(
            RenderLayerParent<PearlescentNautilusRenderState, PearlescentNautilusModel> parent) {
        super(parent);
    }

    @Override
    public RenderType renderType() {
        return EMISSIVE_RENDER_TYPE;
    }
}
