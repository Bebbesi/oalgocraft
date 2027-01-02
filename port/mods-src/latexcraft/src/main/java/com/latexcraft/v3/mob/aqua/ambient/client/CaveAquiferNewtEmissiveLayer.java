package com.latexcraft.v3.mob.aqua.ambient.client;

import com.latexcraft.v3.mob.aqua.ambient.CaveAquiferNewtEntity;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Constructor-cached bioluminescent emissive overlay illuminating the cyan-aqua nocturnal eyes,
 * feathery turquoise gill fronds, dorsal fin crest, and lateral aquifer spots of
 * {@code v3_cave_aquifer_newt}.
 */
public final class CaveAquiferNewtEmissiveLayer
        extends EyesLayer<CaveAquiferNewtRenderState, CaveAquiferNewtModel> {

    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + CaveAquiferNewtEntity.ENTITY_ID + "_emissive.png");

    private final RenderType cachedRenderType;

    public CaveAquiferNewtEmissiveLayer(
            RenderLayerParent<CaveAquiferNewtRenderState, CaveAquiferNewtModel> parent
    ) {
        super(parent);
        this.cachedRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
    }

    @Override
    public RenderType renderType() {
        return this.cachedRenderType;
    }
}
