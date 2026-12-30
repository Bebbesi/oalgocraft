package com.latexcraft.v2.mob.v8.boss.client;

import com.latexcraft.v2.mob.v8.boss.VelvetAbyssHydraQueenEntity;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Emissive bioluminescent overlay illuminating all 3 elemental hydra heads (Frost-Cyan left,
 * Royal Amethyst Alpha center crown, Crimson Venom right), glowing throat sacs &amp; gullets,
 * sovereign dorsal crest veins, tail fluke rays, and barbed tendril suction rings on
 * {@code latexcraft:velvet_abyss_hydra_queen}. Caches {@link RenderTypes#eyes(Identifier)} in its
 * constructor for zero per-frame allocations.
 */
public final class VelvetAbyssHydraQueenEmissiveLayer
        extends EyesLayer<VelvetAbyssHydraQueenRenderState, VelvetAbyssHydraQueenModel> {

    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v8/" + VelvetAbyssHydraQueenEntity.ENTITY_ID + "_emissive.png");

    private final RenderType emissiveRenderType;

    public VelvetAbyssHydraQueenEmissiveLayer(
            RenderLayerParent<VelvetAbyssHydraQueenRenderState, VelvetAbyssHydraQueenModel> parent) {
        super(parent);
        this.emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
    }

    @Override
    public RenderType renderType() {
        return this.emissiveRenderType;
    }
}
