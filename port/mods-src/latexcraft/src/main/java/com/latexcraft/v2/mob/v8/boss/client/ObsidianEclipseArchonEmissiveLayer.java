package com.latexcraft.v2.mob.v8.boss.client;

import com.latexcraft.v2.mob.v8.boss.ObsidianEclipseArchonEntity;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Emissive layer illuminating the solar-gold eclipse corona halo, archon visor eyes, sternum
 * eclipse core, twin solar-rose crescent edges, and wingtip feathers on
 * {@code latexcraft:obsidian_eclipse_archon}. Caches {@link RenderTypes#eyes(Identifier)} in
 * constructor for zero per-frame allocations.
 */
public final class ObsidianEclipseArchonEmissiveLayer
        extends EyesLayer<ObsidianEclipseArchonRenderState, ObsidianEclipseArchonModel> {

    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v8/" + ObsidianEclipseArchonEntity.ENTITY_ID + "_emissive.png");

    private final RenderType emissiveRenderType;

    public ObsidianEclipseArchonEmissiveLayer(
            RenderLayerParent<ObsidianEclipseArchonRenderState, ObsidianEclipseArchonModel> parent) {
        super(parent);
        this.emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
    }

    @Override
    public RenderType renderType() {
        return this.emissiveRenderType;
    }
}
