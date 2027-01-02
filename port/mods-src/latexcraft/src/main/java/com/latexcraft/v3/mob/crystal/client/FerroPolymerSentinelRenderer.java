package com.latexcraft.v3.mob.crystal.client;

import com.latexcraft.v3.mob.crystal.FerroPolymerSentinelEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 renderer for {@code latexcraft:v3_ferro_polymer_sentinel} with constructor-cached emissive layer. */
public final class FerroPolymerSentinelRenderer
        extends MobRenderer<FerroPolymerSentinelEntity, FerroPolymerSentinelRenderState, FerroPolymerSentinelModel> {

    public FerroPolymerSentinelRenderer(EntityRendererProvider.Context context) {
        super(context, new FerroPolymerSentinelModel(context.bakeLayer(FerroPolymerSentinelModel.LAYER_LOCATION)), 0.65F);
        this.addLayer(new SentinelEmissiveLayer(this));
    }

    @Override
    public FerroPolymerSentinelRenderState createRenderState() {
        return new FerroPolymerSentinelRenderState();
    }

    @Override
    public void extractRenderState(
            FerroPolymerSentinelEntity entity, FerroPolymerSentinelRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.shieldPulseActive = entity.isShieldPulseActive();
        state.shieldCharge = entity.getShieldCharge();
    }

    @Override
    public Identifier getTextureLocation(FerroPolymerSentinelRenderState state) {
        return FerroPolymerSentinelModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(FerroPolymerSentinelEntity entity, BlockPos pos) {
        int floor = entity.isShieldPulseActive() ? 12 : 7;
        return Math.max(super.getBlockLightLevel(entity, pos), floor);
    }

    private static final class SentinelEmissiveLayer
            extends EyesLayer<FerroPolymerSentinelRenderState, FerroPolymerSentinelModel> {
        private final RenderType emissiveRenderType;

        SentinelEmissiveLayer(RenderLayerParent<FerroPolymerSentinelRenderState, FerroPolymerSentinelModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(FerroPolymerSentinelModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
