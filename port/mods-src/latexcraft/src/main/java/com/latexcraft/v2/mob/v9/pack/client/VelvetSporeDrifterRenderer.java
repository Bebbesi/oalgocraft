package com.latexcraft.v2.mob.v9.pack.client;

import com.latexcraft.v2.mob.v9.pack.VelvetSporeDrifterEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 renderer for {@code latexcraft:velvet_spore_drifter} with constructor-cached emissive layer. */
public final class VelvetSporeDrifterRenderer
        extends MobRenderer<VelvetSporeDrifterEntity, VelvetSporeDrifterRenderState, VelvetSporeDrifterModel> {

    public VelvetSporeDrifterRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new VelvetSporeDrifterModel(context.bakeLayer(VelvetSporeDrifterModel.LAYER_LOCATION)),
                0.45F
        );
        this.addLayer(new SporeDrifterEmissiveLayer(this));
    }

    @Override
    public VelvetSporeDrifterRenderState createRenderState() {
        return new VelvetSporeDrifterRenderState();
    }

    @Override
    public void extractRenderState(
            VelvetSporeDrifterEntity entity, VelvetSporeDrifterRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.bloomGlowing = entity.isBloomGlowing();
    }

    @Override
    public Identifier getTextureLocation(VelvetSporeDrifterRenderState state) {
        return VelvetSporeDrifterModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(VelvetSporeDrifterEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), entity.isBloomGlowing() ? 14 : 11);
    }

    private static final class SporeDrifterEmissiveLayer
            extends EyesLayer<VelvetSporeDrifterRenderState, VelvetSporeDrifterModel> {
        private final RenderType emissiveRenderType;

        SporeDrifterEmissiveLayer(
                RenderLayerParent<VelvetSporeDrifterRenderState, VelvetSporeDrifterModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(VelvetSporeDrifterModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
