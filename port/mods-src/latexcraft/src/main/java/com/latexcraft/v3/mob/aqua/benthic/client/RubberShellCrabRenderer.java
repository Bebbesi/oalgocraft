package com.latexcraft.v3.mob.aqua.benthic.client;

import com.latexcraft.v3.mob.aqua.benthic.RubberShellCrabEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_rubber_shell_crab} with constructor-cached
 * glowing pincer-tip &amp; bioluminescent seam {@link EyesLayer}.
 */
public final class RubberShellCrabRenderer
        extends MobRenderer<RubberShellCrabEntity, RubberShellCrabRenderState, RubberShellCrabModel> {

    public RubberShellCrabRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new RubberShellCrabModel(context.bakeLayer(RubberShellCrabModel.LAYER_LOCATION)),
                0.52F
        );
        this.addLayer(new CrabPincerEmissiveLayer(this));
    }

    @Override
    public RubberShellCrabRenderState createRenderState() {
        return new RubberShellCrabRenderState();
    }

    @Override
    public void extractRenderState(
            RubberShellCrabEntity entity,
            RubberShellCrabRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        state.guardCharge = entity.getGuardCharge();
        state.pincerSnapProgress = entity.getPincerSnapProgress(partialTick);
        state.alert = entity.isAlert();
    }

    @Override
    public Identifier getTextureLocation(RubberShellCrabRenderState state) {
        return RubberShellCrabModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(RubberShellCrabEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), entity.isAlert() ? 11 : 8);
    }

    private static final class CrabPincerEmissiveLayer
            extends EyesLayer<RubberShellCrabRenderState, RubberShellCrabModel> {
        private final RenderType emissiveRenderType;

        CrabPincerEmissiveLayer(
                RenderLayerParent<RubberShellCrabRenderState, RubberShellCrabModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(RubberShellCrabModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
