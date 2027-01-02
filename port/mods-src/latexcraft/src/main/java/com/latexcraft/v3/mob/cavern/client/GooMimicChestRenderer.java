package com.latexcraft.v3.mob.cavern.client;

import com.latexcraft.v3.mob.cavern.GooMimicChestEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 renderer for {@code latexcraft:v3_goo_mimic_chest} with constructor-cached emissive
 * maw-eyes, tongue, and latch glint layer.
 */
public final class GooMimicChestRenderer
        extends MobRenderer<GooMimicChestEntity, GooMimicChestRenderState, GooMimicChestModel> {

    public GooMimicChestRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new GooMimicChestModel(context.bakeLayer(GooMimicChestModel.LAYER_LOCATION)),
                0.56F
        );
        this.addLayer(new MimicChestEmissiveLayer(this));
    }

    @Override
    public GooMimicChestRenderState createRenderState() {
        return new GooMimicChestRenderState();
    }

    @Override
    public void extractRenderState(
            GooMimicChestEntity entity, GooMimicChestRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.disguised = entity.isDisguised();
        state.unfoldProgress = entity.getUnfoldProgress();
        state.chompProgress = entity.getChompProgress(partialTick);
        state.hopProgress = entity.getHopProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(GooMimicChestRenderState state) {
        return GooMimicChestModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(GooMimicChestEntity entity, BlockPos pos) {
        return entity.isDisguised()
                ? super.getBlockLightLevel(entity, pos)
                : Math.max(super.getBlockLightLevel(entity, pos), 11);
    }

    private static final class MimicChestEmissiveLayer
            extends EyesLayer<GooMimicChestRenderState, GooMimicChestModel> {
        private final RenderType emissiveRenderType;

        MimicChestEmissiveLayer(
                RenderLayerParent<GooMimicChestRenderState, GooMimicChestModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(GooMimicChestModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
