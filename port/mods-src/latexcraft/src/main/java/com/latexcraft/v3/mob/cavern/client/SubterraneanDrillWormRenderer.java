package com.latexcraft.v3.mob.cavern.client;

import com.latexcraft.v3.mob.cavern.SubterraneanDrillWormEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 renderer for {@code latexcraft:v3_subterranean_drill_worm} with constructor-cached
 * emissive thermal magma-ridge &amp; superheated drill-core layer.
 */
public final class SubterraneanDrillWormRenderer
        extends MobRenderer<SubterraneanDrillWormEntity, SubterraneanDrillWormRenderState, SubterraneanDrillWormModel> {

    public SubterraneanDrillWormRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new SubterraneanDrillWormModel(context.bakeLayer(SubterraneanDrillWormModel.LAYER_LOCATION)),
                0.78F
        );
        this.addLayer(new DrillWormEmissiveLayer(this));
    }

    @Override
    public SubterraneanDrillWormRenderState createRenderState() {
        return new SubterraneanDrillWormRenderState();
    }

    @Override
    public void extractRenderState(
            SubterraneanDrillWormEntity entity, SubterraneanDrillWormRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.drillRpm = entity.getDrillRpm();
        state.burrowState = entity.getBurrowState();
        state.breachProgress = entity.getBreachProgress(partialTick);
        state.biteProgress = entity.getBiteProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(SubterraneanDrillWormRenderState state) {
        return SubterraneanDrillWormModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(SubterraneanDrillWormEntity entity, BlockPos pos) {
        return Math.max(
                super.getBlockLightLevel(entity, pos),
                entity.getBurrowState() != SubterraneanDrillWormEntity.BURROW_SURFACE ? 13 : 9
        );
    }

    private static final class DrillWormEmissiveLayer
            extends EyesLayer<SubterraneanDrillWormRenderState, SubterraneanDrillWormModel> {
        private final RenderType emissiveRenderType;

        DrillWormEmissiveLayer(
                RenderLayerParent<SubterraneanDrillWormRenderState, SubterraneanDrillWormModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(SubterraneanDrillWormModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
