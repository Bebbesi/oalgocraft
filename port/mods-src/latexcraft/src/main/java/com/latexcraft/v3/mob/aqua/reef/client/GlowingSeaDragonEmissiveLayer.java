package com.latexcraft.v3.mob.aqua.reef.client;

import com.latexcraft.v3.mob.aqua.reef.GlowingSeaDragonEntity;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Bioluminescent prismatic amber-cyan leafy fin vein, horn, eye, and caudal plume emissive overlay
 * for {@code latexcraft:v3_glowing_sea_dragon}.
 */
public final class GlowingSeaDragonEmissiveLayer
        extends EyesLayer<GlowingSeaDragonRenderState, GlowingSeaDragonModel> {

    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + GlowingSeaDragonEntity.ENTITY_ID + "_emissive.png");

    private static final RenderType EMISSIVE_RENDER_TYPE = RenderTypes.eyes(EMISSIVE_TEXTURE);

    public GlowingSeaDragonEmissiveLayer(
            RenderLayerParent<GlowingSeaDragonRenderState, GlowingSeaDragonModel> parent) {
        super(parent);
    }

    @Override
    public RenderType renderType() {
        return EMISSIVE_RENDER_TYPE;
    }
}
