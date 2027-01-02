package com.latexcraft.v3.boss.seraph.client;

import com.latexcraft.v3.boss.seraph.PrismaticSeraphIds;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Luminous prismatic emissive overlay for Giant Boss #5 ({@code latexcraft:v3_prismatic_seraph}),
 * illuminating the seraph visor, sternum crystal heart, counter-rotating geometric halos,
 * 6 crystal-glass wing prism edges, Radiant Prism Lance blade, and orbital crystal satellites.
 *
 * <p>Caches {@link RenderTypes#eyes(Identifier)} in the constructor for zero per-frame allocations.
 */
public final class PrismaticSeraphEmissiveLayer
        extends EyesLayer<PrismaticSeraphRenderState, PrismaticSeraphModel> {

    public static final Identifier EMISSIVE_TEXTURE =
            PrismaticSeraphIds.id("textures/entity/v3/" + PrismaticSeraphIds.ENTITY_ID + "_emissive.png");

    private final RenderType emissiveRenderType;

    public PrismaticSeraphEmissiveLayer(
            RenderLayerParent<PrismaticSeraphRenderState, PrismaticSeraphModel> parent
    ) {
        super(parent);
        this.emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
    }

    @Override
    public RenderType renderType() {
        return this.emissiveRenderType;
    }
}
