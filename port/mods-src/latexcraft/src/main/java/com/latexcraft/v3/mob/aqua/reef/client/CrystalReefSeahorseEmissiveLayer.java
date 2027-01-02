package com.latexcraft.v3.mob.aqua.reef.client;

import com.latexcraft.v3.mob.aqua.reef.CrystalReefSeahorseEntity;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Bioluminescent dorsal crest, coronet, eyes, and crystal frond emissive overlay for
 * {@code latexcraft:v3_crystal_reef_seahorse}.
 */
public final class CrystalReefSeahorseEmissiveLayer
        extends EyesLayer<CrystalReefSeahorseRenderState, CrystalReefSeahorseModel> {

    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + CrystalReefSeahorseEntity.ENTITY_ID + "_emissive.png");

    private static final RenderType EMISSIVE_RENDER_TYPE = RenderTypes.eyes(EMISSIVE_TEXTURE);

    public CrystalReefSeahorseEmissiveLayer(
            RenderLayerParent<CrystalReefSeahorseRenderState, CrystalReefSeahorseModel> parent) {
        super(parent);
    }

    @Override
    public RenderType renderType() {
        return EMISSIVE_RENDER_TYPE;
    }
}
