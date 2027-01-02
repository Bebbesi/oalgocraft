package com.latexcraft.v3.mob.aqua.benthic.client;

import com.latexcraft.v3.mob.aqua.benthic.ThermalVentPupEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_thermal_vent_pup} featuring a
 * constructor-cached molten-amber hydrothermal vent {@link EyesLayer}.
 */
public final class ThermalVentPupRenderer
        extends MobRenderer<ThermalVentPupEntity, ThermalVentPupRenderState, ThermalVentPupModel> {

    public ThermalVentPupRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new ThermalVentPupModel(context.bakeLayer(ThermalVentPupModel.LAYER_LOCATION)),
                0.48F
        );
        this.addLayer(new ThermalVentEmissiveLayer(this));
    }

    @Override
    public ThermalVentPupRenderState createRenderState() {
        return new ThermalVentPupRenderState();
    }

    @Override
    public void extractRenderState(
            ThermalVentPupEntity entity,
            ThermalVentPupRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        state.ventPressure = entity.getVentPressure();
        state.ventPuffProgress = entity.getVentPuffProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(ThermalVentPupRenderState state) {
        return ThermalVentPupModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(ThermalVentPupEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), entity.getVentPressure() > 0.7F ? 14 : 10);
    }

    private static final class ThermalVentEmissiveLayer
            extends EyesLayer<ThermalVentPupRenderState, ThermalVentPupModel> {
        private final RenderType emissiveRenderType;

        ThermalVentEmissiveLayer(
                RenderLayerParent<ThermalVentPupRenderState, ThermalVentPupModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(ThermalVentPupModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
