package com.latexcraft.v2.mob.v6.boss.client;

import com.latexcraft.v2.mob.v6.boss.PrismaticGeodeMatriarchEntity;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Constructor-cached emissive layer illuminating the 4 prismatic eyes, sternum crystal heart,
 * towering amethyst crown, seraph wing crystal veins, arachnid limb joints, and all 6 orbiting
 * amethyst prism shards on {@code latexcraft:prismatic_geode_matriarch}.
 */
public final class PrismaticGeodeMatriarchEmissiveLayer
        extends EyesLayer<PrismaticGeodeMatriarchRenderState, PrismaticGeodeMatriarchModel> {

    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v6/" + PrismaticGeodeMatriarchEntity.ENTITY_ID + "_emissive.png");

    private final RenderType emissiveRenderType;

    public PrismaticGeodeMatriarchEmissiveLayer(
            RenderLayerParent<PrismaticGeodeMatriarchRenderState, PrismaticGeodeMatriarchModel> parent) {
        super(parent);
        this.emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
    }

    @Override
    public RenderType renderType() {
        return this.emissiveRenderType;
    }
}
