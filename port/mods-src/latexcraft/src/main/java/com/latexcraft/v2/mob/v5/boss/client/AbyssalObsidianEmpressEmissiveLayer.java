package com.latexcraft.v2.mob.v5.boss.client;

import com.latexcraft.v2.mob.v5.boss.AbyssalObsidianEmpressEntity;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Emissive layer illuminating the floating crystal halo crown, sovereign eyes, sternum crystal
 * heart, glowing scythe crescent edges, and ribbon bioluminescence on
 * {@code latexcraft:abyssal_obsidian_empress}. Caches {@link RenderTypes#eyes(Identifier)} in
 * constructor for zero per-frame allocations.
 */
public final class AbyssalObsidianEmpressEmissiveLayer
        extends EyesLayer<AbyssalObsidianEmpressRenderState, AbyssalObsidianEmpressModel> {

    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v5/" + AbyssalObsidianEmpressEntity.ENTITY_ID + "_emissive.png");

    private final RenderType emissiveRenderType;

    public AbyssalObsidianEmpressEmissiveLayer(
            RenderLayerParent<AbyssalObsidianEmpressRenderState, AbyssalObsidianEmpressModel> parent) {
        super(parent);
        this.emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
    }

    @Override
    public RenderType renderType() {
        return this.emissiveRenderType;
    }
}
