package com.latexcraft.v2.mob.v6.boss.client;

import com.latexcraft.v2.mob.v6.boss.AbyssalTrenchBehemothEntity;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Emissive bioluminescent overlay illuminating the trench lantern orb, multi-tiered eyes, glowing
 * gullet & razor fangs, dorsal fin rays, lateral gill slits, and tentacle suction rings on
 * {@code latexcraft:abyssal_trench_behemoth}. Caches {@link RenderTypes#eyes(Identifier)} in its
 * constructor for zero per-frame allocations.
 */
public final class AbyssalTrenchBehemothEmissiveLayer
        extends EyesLayer<AbyssalTrenchBehemothRenderState, AbyssalTrenchBehemothModel> {

    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v6/" + AbyssalTrenchBehemothEntity.ENTITY_ID + "_emissive.png");

    private final RenderType emissiveRenderType;

    public AbyssalTrenchBehemothEmissiveLayer(
            RenderLayerParent<AbyssalTrenchBehemothRenderState, AbyssalTrenchBehemothModel> parent) {
        super(parent);
        this.emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
    }

    @Override
    public RenderType renderType() {
        return this.emissiveRenderType;
    }
}
