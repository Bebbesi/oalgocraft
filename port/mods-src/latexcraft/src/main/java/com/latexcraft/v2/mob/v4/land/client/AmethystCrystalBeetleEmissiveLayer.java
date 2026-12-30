package com.latexcraft.v2.mob.v4.land.client;

import com.latexcraft.v2.mob.v4.land.AmethystCrystalBeetleEntity;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Emissive bioluminescent crystal-spire facets, elytra seam, and eye glow layer for
 * {@code latexcraft:amethyst_crystal_beetle}. Caches {@link RenderTypes#eyes(Identifier)} in
 * constructor for zero per-frame allocations.
 */
public final class AmethystCrystalBeetleEmissiveLayer
        extends EyesLayer<AmethystCrystalBeetleRenderState, AmethystCrystalBeetleModel> {

    private static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v4/" + AmethystCrystalBeetleEntity.ENTITY_ID + "_emissive.png");

    private final RenderType emissiveRenderType;

    public AmethystCrystalBeetleEmissiveLayer(
            RenderLayerParent<AmethystCrystalBeetleRenderState, AmethystCrystalBeetleModel> parent) {
        super(parent);
        this.emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
    }

    @Override
    public RenderType renderType() {
        return this.emissiveRenderType;
    }
}
