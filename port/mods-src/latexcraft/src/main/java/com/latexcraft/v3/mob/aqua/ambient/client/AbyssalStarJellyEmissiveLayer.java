package com.latexcraft.v3.mob.aqua.ambient.client;

import com.latexcraft.v3.mob.aqua.ambient.AbyssalStarJellyEntity;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Constructor-cached bioluminescent emissive overlay illuminating the 5 cyan/violet star-arm ribs,
 * astral nucleus, and trailing tentacle light beads of {@code v3_abyssal_star_jelly}.
 */
public final class AbyssalStarJellyEmissiveLayer
        extends EyesLayer<AbyssalStarJellyRenderState, AbyssalStarJellyModel> {

    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + AbyssalStarJellyEntity.ENTITY_ID + "_emissive.png");

    private final RenderType cachedRenderType;

    public AbyssalStarJellyEmissiveLayer(
            RenderLayerParent<AbyssalStarJellyRenderState, AbyssalStarJellyModel> parent
    ) {
        super(parent);
        this.cachedRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
    }

    @Override
    public RenderType renderType() {
        return this.cachedRenderType;
    }
}
