package com.latexcraft.v2.mob.v4.land.client;

import com.latexcraft.v2.mob.v4.land.RubberSlimePupEntity;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Emissive glowing eyes, collar accent, and glossy pink tail-tip layer for
 * {@code latexcraft:rubber_slime_pup}. Caches {@link RenderTypes#eyes(Identifier)} in constructor
 * for zero per-frame allocations.
 */
public final class RubberSlimePupEmissiveLayer
        extends EyesLayer<RubberSlimePupRenderState, RubberSlimePupModel> {

    private static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v4/" + RubberSlimePupEntity.ENTITY_ID + "_emissive.png");

    private final RenderType emissiveRenderType;

    public RubberSlimePupEmissiveLayer(
            RenderLayerParent<RubberSlimePupRenderState, RubberSlimePupModel> parent) {
        super(parent);
        this.emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
    }

    @Override
    public RenderType renderType() {
        return this.emissiveRenderType;
    }
}
