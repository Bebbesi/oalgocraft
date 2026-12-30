package com.latexcraft.v2.mob.v3.aquatic.client;

import com.latexcraft.v2.mob.v3.aquatic.ObsidianEelSerpentEntity;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Emissive glowing eyes, horn tips, lateral scale nodes, and rose-gold fin glow layer for
 * {@code latexcraft:obsidian_eel_serpent}.
 */
public final class ObsidianEelSerpentEmissiveLayer
        extends EyesLayer<ObsidianEelSerpentRenderState, ObsidianEelSerpentModel> {

    private static final RenderType EMISSIVE_RENDER_TYPE = RenderTypes.eyes(
            Identifier.fromNamespaceAndPath(
                    "latexcraft", "textures/entity/v3/" + ObsidianEelSerpentEntity.ENTITY_ID + "_emissive.png"));

    public ObsidianEelSerpentEmissiveLayer(
            RenderLayerParent<ObsidianEelSerpentRenderState, ObsidianEelSerpentModel> parent) {
        super(parent);
    }

    @Override
    public RenderType renderType() {
        return EMISSIVE_RENDER_TYPE;
    }
}
