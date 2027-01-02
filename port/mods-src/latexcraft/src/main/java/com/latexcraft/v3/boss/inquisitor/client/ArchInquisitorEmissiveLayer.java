package com.latexcraft.v3.boss.inquisitor.client;

import com.latexcraft.v3.boss.inquisitor.ArchInquisitorBossMath;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Emissive layer illuminating the crimson gas-mask optic goggles, spinning crimson-gold Judgment
 * Halo &amp; 6 corona rays, sternum inquisitor seal reliquary, glowing censer cores, and
 * rune-etched Censer-Scythe edge on {@code latexcraft:v3_arch_inquisitor}.
 *
 * <p>Caches {@link RenderTypes#eyes(Identifier)} in constructor for zero per-frame allocations.
 */
public final class ArchInquisitorEmissiveLayer
        extends EyesLayer<ArchInquisitorRenderState, ArchInquisitorModel> {

    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            ArchInquisitorBossMath.MOD_ID,
            "textures/entity/v3/" + ArchInquisitorBossMath.ENTITY_ID + "_emissive.png"
    );

    private final RenderType emissiveRenderType;

    public ArchInquisitorEmissiveLayer(
            RenderLayerParent<ArchInquisitorRenderState, ArchInquisitorModel> parent) {
        super(parent);
        this.emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
    }

    @Override
    public RenderType renderType() {
        return this.emissiveRenderType;
    }
}
