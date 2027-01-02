package com.latexcraft.v3.mob.aqua.reef.client;

import com.latexcraft.v3.mob.aqua.reef.PhosphorNautilusEntity;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Bioluminescent phosphor tentacle tips, luminous eyes, and spiral shell chamber suture emissive
 * overlay for {@code latexcraft:v3_phosphor_nautilus}.
 */
public final class PhosphorNautilusEmissiveLayer
        extends EyesLayer<PhosphorNautilusRenderState, PhosphorNautilusModel> {

    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + PhosphorNautilusEntity.ENTITY_ID + "_emissive.png");

    private static final RenderType EMISSIVE_RENDER_TYPE = RenderTypes.eyes(EMISSIVE_TEXTURE);

    public PhosphorNautilusEmissiveLayer(
            RenderLayerParent<PhosphorNautilusRenderState, PhosphorNautilusModel> parent) {
        super(parent);
    }

    @Override
    public RenderType renderType() {
        return EMISSIVE_RENDER_TYPE;
    }
}
