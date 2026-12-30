package com.latexcraft.v2.mob.v5.hunter.client;

import com.latexcraft.v2.mob.v5.hunter.ObsidianSkyWyvernEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:obsidian_sky_wyvern} with constructor-cached
 * Bliss-safe rose-amber emissive eyes, wing tips, and crystal tail spade overlay.
 */
public class ObsidianSkyWyvernRenderer
        extends MobRenderer<ObsidianSkyWyvernEntity, ObsidianSkyWyvernRenderState, ObsidianSkyWyvernModel> {

    public static final Identifier TEXTURE = ObsidianSkyWyvernModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = ObsidianSkyWyvernModel.EMISSIVE_TEXTURE_LOCATION;

    public ObsidianSkyWyvernRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new ObsidianSkyWyvernModel(context.bakeLayer(ObsidianSkyWyvernModel.LAYER_LOCATION)),
                0.75F);
        this.addLayer(new WyvernEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public ObsidianSkyWyvernRenderState createRenderState() {
        return new ObsidianSkyWyvernRenderState();
    }

    @Override
    public void extractRenderState(
            ObsidianSkyWyvernEntity entity,
            ObsidianSkyWyvernRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.diveChargeProgress = entity.getDiveChargeProgress(partialTick);
        state.diving = entity.isDiving();
        state.bankRoll = entity.getBankRoll();
    }

    @Override
    public Identifier getTextureLocation(ObsidianSkyWyvernRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(ObsidianSkyWyvernEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int floor = entity.isDiving() ? 10 : 5;
        return Math.max(base, floor);
    }

    private static final class WyvernEmissiveLayer
            extends EyesLayer<ObsidianSkyWyvernRenderState, ObsidianSkyWyvernModel> {
        private final RenderType emissiveRenderType;

        private WyvernEmissiveLayer(
                RenderLayerParent<ObsidianSkyWyvernRenderState, ObsidianSkyWyvernModel> parent,
                RenderType emissiveRenderType) {
            super(parent);
            this.emissiveRenderType = emissiveRenderType;
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
