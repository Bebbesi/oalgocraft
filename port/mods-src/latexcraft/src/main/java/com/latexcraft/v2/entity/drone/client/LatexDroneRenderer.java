package com.latexcraft.v2.entity.drone.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.LatexDroneModel;
import com.latexcraft.v2.entity.drone.LatexDroneEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@link LatexDroneEntity} using {@link LatexDroneModel}.
 */
public final class LatexDroneRenderer
        extends MobRenderer<LatexDroneEntity, LatexDroneRenderState, LatexDroneModel<LatexDroneRenderState>> {

    public static final Identifier TEXTURE =
            ModIdsV2.id("textures/entity/" + ModIdsV2.LATEX_DRONE + ".png");

    public LatexDroneRenderer(EntityRendererProvider.Context context) {
        super(context, new LatexDroneModel<>(context.bakeLayer(LatexDroneModel.LAYER_LOCATION)), 0.55f);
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

        Vec3 vel = entity.getDeltaMovement();
        float bodyYawRad = entity.yBodyRot * Mth.DEG_TO_RAD;
        double forwardX = -Mth.sin(bodyYawRad);
        double forwardZ = Mth.cos(bodyYawRad);
        double rightX = Mth.cos(bodyYawRad);
        double rightZ = Mth.sin(bodyYawRad);
        double forwardSpeed = vel.x * forwardX + vel.z * forwardZ;
        double strafeSpeed = vel.x * rightX + vel.z * rightZ;
        float turnDelta = Mth.wrapDegrees(entity.yHeadRot - entity.yBodyRot);
        state.hoverTiltPitch = (float) Math.clamp(forwardSpeed * 0.95, -0.18, 0.26);
        state.hoverTiltRoll = (float) Math.clamp(-strafeSpeed * 1.1 - turnDelta * 0.0045F, -0.24, 0.24);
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
}
