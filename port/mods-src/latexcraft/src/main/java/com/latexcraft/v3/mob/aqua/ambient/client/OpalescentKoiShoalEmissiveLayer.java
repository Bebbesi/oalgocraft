package com.latexcraft.v3.mob.aqua.ambient.client;

import com.latexcraft.v3.mob.aqua.ambient.OpalescentKoiShoalEntity;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Constructor-cached bioluminescent emissive overlay illuminating the opalescent pearl crown,
 * lateral shimmer scales, eyes, and iridescent fin veins of {@code v3_opalescent_koi_shoal}.
 */
public final class OpalescentKoiShoalEmissiveLayer
        extends EyesLayer<OpalescentKoiShoalRenderState, OpalescentKoiShoalModel> {

    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + OpalescentKoiShoalEntity.ENTITY_ID + "_emissive.png");

    private final RenderType cachedRenderType;

    public OpalescentKoiShoalEmissiveLayer(
            RenderLayerParent<OpalescentKoiShoalRenderState, OpalescentKoiShoalModel> parent
    ) {
        super(parent);
        this.cachedRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
    }

    @Override
    public RenderType renderType() {
        return this.cachedRenderType;
    }
}
