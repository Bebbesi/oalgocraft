package com.latexcraft.v2.mob.v8.pack.client;

import com.latexcraft.v2.mob.v8.pack.ObsidianLanternOwlEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 renderer for {@code latexcraft:obsidian_lantern_owl} with constructor-cached emissive layer. */
public final class ObsidianLanternOwlRenderer
        extends MobRenderer<ObsidianLanternOwlEntity, ObsidianLanternOwlRenderState, ObsidianLanternOwlModel> {

    public ObsidianLanternOwlRenderer(EntityRendererProvider.Context context) {
        super(context, new ObsidianLanternOwlModel(context.bakeLayer(ObsidianLanternOwlModel.LAYER_LOCATION)), 0.45F);
        this.addLayer(new OwlEmissiveLayer(this));
    }

    @Override
    public ObsidianLanternOwlRenderState createRenderState() {
        return new ObsidianLanternOwlRenderState();
    }

    @Override
    public void extractRenderState(
            ObsidianLanternOwlEntity entity, ObsidianLanternOwlRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.gliding = entity.isGliding();
        state.bankRoll = entity.getBankRoll();
    }

    @Override
    public Identifier getTextureLocation(ObsidianLanternOwlRenderState state) {
        return ObsidianLanternOwlModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(ObsidianLanternOwlEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), 9);
    }

    private static final class OwlEmissiveLayer
            extends EyesLayer<ObsidianLanternOwlRenderState, ObsidianLanternOwlModel> {
        private final RenderType emissiveRenderType;

        OwlEmissiveLayer(RenderLayerParent<ObsidianLanternOwlRenderState, ObsidianLanternOwlModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(ObsidianLanternOwlModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
