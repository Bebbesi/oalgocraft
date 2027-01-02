package com.latexcraft.v3.boss.juggernaut.client;

import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;

/**
 * Emissive furnace-reactor, optic-visor, turbine-vent, cannon-muzzle, and pilebunker-tip glow
 * layer for {@code latexcraft:v3_ferro_juggernaut}. Caches {@link RenderTypes#eyes} in the
 * constructor for zero per-frame allocations and complies with Bliss anti-bloom luminance caps.
 */
public final class FerroPolymerJuggernautEmissiveLayer
        extends EyesLayer<FerroPolymerJuggernautRenderState, FerroPolymerJuggernautModel> {

    private final RenderType emissiveRenderType;

    public FerroPolymerJuggernautEmissiveLayer(
            RenderLayerParent<FerroPolymerJuggernautRenderState, FerroPolymerJuggernautModel> parent) {
        super(parent);
        this.emissiveRenderType = RenderTypes.eyes(FerroPolymerJuggernautModel.EMISSIVE_TEXTURE_LOCATION);
    }

    @Override
    public RenderType renderType() {
        return this.emissiveRenderType;
    }
}
