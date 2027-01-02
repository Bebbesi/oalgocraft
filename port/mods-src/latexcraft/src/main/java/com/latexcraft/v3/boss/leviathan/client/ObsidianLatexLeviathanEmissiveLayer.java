package com.latexcraft.v3.boss.leviathan.client;

import com.latexcraft.v3.boss.leviathan.ObsidianLeviathanIds;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Glowing crimson-magma emissive layer illuminating the eyes, molten gullet, cobra-hood heat vents,
 * 12 dorsal volcanic spines, obsidian crack seams, and tail lance core on
 * {@code latexcraft:v3_obsidian_leviathan}.
 *
 * <p>Caches {@link RenderTypes#eyes(Identifier)} once in the constructor for zero per-frame allocations.
 */
public final class ObsidianLatexLeviathanEmissiveLayer
        extends EyesLayer<ObsidianLatexLeviathanRenderState, ObsidianLatexLeviathanModel> {

    public static final Identifier EMISSIVE_TEXTURE = ObsidianLeviathanIds.id(
            "textures/entity/v3/" + ObsidianLeviathanIds.ENTITY_ID + "_emissive.png");

    private final RenderType emissiveRenderType;

    public ObsidianLatexLeviathanEmissiveLayer(
            RenderLayerParent<ObsidianLatexLeviathanRenderState, ObsidianLatexLeviathanModel> parent) {
        super(parent);
        this.emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
    }

    @Override
    public RenderType renderType() {
        return this.emissiveRenderType;
    }
}
