package com.latexcraft.v2.entity.drone.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.LatexDroneModel;
import com.latexcraft.v2.entity.drone.LatexDroneEntity;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;

/**
 * MC 26.4 {@link MobRenderer} for {@link LatexDroneEntity} using {@link LatexDroneModel}.
 */
public class LatexDroneRenderer
        extends MobRenderer<LatexDroneEntity, LatexDroneRenderState, LatexDroneModel<LatexDroneRenderState>> {

    public static final Identifier TEXTURE =
            ModIdsV2.id("textures/entity/" + ModIdsV2.LATEX_DRONE + ".png");

    public LatexDroneRenderer(EntityRendererProvider.Context context) {
        super(context, new AnimatedDroneModel(context.bakeLayer(LatexDroneModel.LAYER_LOCATION)), 0.55f);
        this.addLayer(new LatexDroneEmissiveLayer(this));
    }

    @Override
    public LatexDroneRenderState createRenderState() {
        return new LatexDroneRenderState();
    }

    @Override
    public void extractRenderState(LatexDroneEntity entity, LatexDroneRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.attackProgress = entity.getAttackAnimProgress(partialTick);
        state.scannerAlert = entity.isScannerAlert();
        state.spitCharging = entity.isSpitCharging();
        state.spitChargeProgress = entity.getSpitChargeProgress();
        state.scannerPulse = 0.5f + 0.5f * Mth.sin((entity.tickCount + partialTick) * 0.25f);
    }

    @Override
    public Identifier getTextureLocation(LatexDroneRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(LatexDroneEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int scannerFloor = entity.isSpitCharging() ? 9 : (entity.isScannerAlert() ? 6 : 4);
        return Math.max(base, scannerFloor);
    }

    /**
     * Bridges {@link LatexDroneRenderState#attackProgress} into {@link LatexDroneModel#applyAttackProgress}.
     */
    private static final class AnimatedDroneModel extends LatexDroneModel<LatexDroneRenderState> {
        private AnimatedDroneModel(ModelPart root) {
            super(root);
        }

        @Override
        public void setupAnim(LatexDroneRenderState state) {
            super.setupAnim(state);
            if (state.attackProgress > 0.0f) {
                this.applyAttackProgress(state.attackProgress);
            }
        }
    }
}
