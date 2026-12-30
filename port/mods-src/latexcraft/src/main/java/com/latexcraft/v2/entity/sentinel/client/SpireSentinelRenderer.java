package com.latexcraft.v2.entity.sentinel.client;

import com.latexcraft.v2.client.model.SpireSentinelModel;
import com.latexcraft.v2.entity.sentinel.SpireSentinelEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:spire_sentinel} with rose-violet emissive
 * optic core and orbiting ring energy glow layer.
 */
public class SpireSentinelRenderer
        extends MobRenderer<
                SpireSentinelEntity,
                SpireSentinelRenderState,
                SpireSentinelModel<SpireSentinelRenderState>> {

    public static final Identifier TEXTURE = SpireSentinelModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = SpireSentinelModel.EMISSIVE_TEXTURE_LOCATION;

    public SpireSentinelRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new SpireSentinelModel<>(context.bakeLayer(SpireSentinelModel.LAYER_LOCATION)),
                0.62F);
        this.addLayer(new EyesLayer<>(this) {
            @Override
            public RenderType renderType() {
                return RenderTypes.eyes(EMISSIVE_TEXTURE);
            }
        });
    }

    @Override
    public SpireSentinelRenderState createRenderState() {
        return new SpireSentinelRenderState();
    }

    @Override
    public void extractRenderState(
            SpireSentinelEntity entity,
            SpireSentinelRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.chargeProgress = entity.getChargeProgress(partialTick);
        state.firingVolley = entity.isFiringVolley();

        Vec3 vel = entity.getDeltaMovement();
        float bodyYawRad = entity.yBodyRot * Mth.DEG_TO_RAD;
        double forwardX = -Mth.sin(bodyYawRad);
        double forwardZ = Mth.cos(bodyYawRad);
        double rightX = Mth.cos(bodyYawRad);
        double rightZ = Mth.sin(bodyYawRad);
        double forwardSpeed = vel.x * forwardX + vel.z * forwardZ;
        double strafeSpeed = vel.x * rightX + vel.z * rightZ;
        float turnDelta = Mth.wrapDegrees(entity.yHeadRot - entity.yBodyRot);
        state.hoverPitch = (float) Math.clamp(forwardSpeed * 1.35, -0.28, 0.32);
        state.hoverRoll = (float) Math.clamp(-strafeSpeed * 1.45 - turnDelta * 0.005F, -0.34, 0.34);
    }

    @Override
    public Identifier getTextureLocation(SpireSentinelRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(SpireSentinelEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int floor = entity.isFiringVolley() ? 12 : (entity.getChargeTicks() > 0 ? 9 : 6);
        return Math.max(base, floor);
    }
}
