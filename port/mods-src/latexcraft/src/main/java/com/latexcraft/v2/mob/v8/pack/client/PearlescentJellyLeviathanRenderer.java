package com.latexcraft.v2.mob.v8.pack.client;

import com.latexcraft.v2.mob.v8.pack.PearlescentJellyLeviathanEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 renderer for {@code latexcraft:pearlescent_jelly_leviathan} with constructor-cached emissive layer. */
public final class PearlescentJellyLeviathanRenderer
        extends MobRenderer<
                PearlescentJellyLeviathanEntity,
                PearlescentJellyLeviathanRenderState,
                PearlescentJellyLeviathanModel> {

    public PearlescentJellyLeviathanRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new PearlescentJellyLeviathanModel(context.bakeLayer(PearlescentJellyLeviathanModel.LAYER_LOCATION)),
                0.78F);
        this.addLayer(new MedusaEmissiveLayer(this));
    }

    @Override
    public PearlescentJellyLeviathanRenderState createRenderState() {
        return new PearlescentJellyLeviathanRenderState();
    }

    @Override
    public void extractRenderState(
            PearlescentJellyLeviathanEntity entity, PearlescentJellyLeviathanRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        state.pulseCharge = entity.getPulseCharge();
        state.pulseFlash = entity.getPulseFlashProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(PearlescentJellyLeviathanRenderState state) {
        return PearlescentJellyLeviathanModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(PearlescentJellyLeviathanEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), entity.getPulseCharge() > 0.25F ? 13 : 10);
    }

    private static final class MedusaEmissiveLayer
            extends EyesLayer<PearlescentJellyLeviathanRenderState, PearlescentJellyLeviathanModel> {
        private final RenderType emissiveRenderType;

        MedusaEmissiveLayer(
                RenderLayerParent<PearlescentJellyLeviathanRenderState, PearlescentJellyLeviathanModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(PearlescentJellyLeviathanModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
