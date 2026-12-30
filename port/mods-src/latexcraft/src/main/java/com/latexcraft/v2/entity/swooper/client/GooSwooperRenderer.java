package com.latexcraft.v2.entity.swooper.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.GooSwooperModel;
import com.latexcraft.v2.entity.swooper.GooSwooperEntity;
import com.latexcraft.v2.entity.swooper.ModMobSwooperV2;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:goo_swooper} with emissive
 * {@link GooSwooperEyesLayer}.
 */
public final class GooSwooperRenderer
        extends MobRenderer<GooSwooperEntity, GooSwooperRenderState, GooSwooperModel> {

    public static final Identifier TEXTURE =
            ModIdsV2.id("textures/entity/" + ModMobSwooperV2.ENTITY_ID + ".png");

    public GooSwooperRenderer(EntityRendererProvider.Context context) {
        super(context, new GooSwooperModel(context.bakeLayer(GooSwooperModel.LAYER_LOCATION)), 0.58F);
        this.addLayer(new GooSwooperEyesLayer(this));
    }

    @Override
    public GooSwooperRenderState createRenderState() {
        return new GooSwooperRenderState();
    }

    @Override
    public void extractRenderState(
            GooSwooperEntity entity, GooSwooperRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.diving = entity.isDiving();
        state.diveWindupProgress = entity.getDiveWindupProgress();
        state.strikeProgress = entity.getStrikeProgress(partialTick);
        Vec3 vel = entity.getDeltaMovement();
        state.verticalPitch = (float) Math.clamp(-vel.y * 1.4, -0.5, 0.5);
        float bodyYawRad = entity.yBodyRot * Mth.DEG_TO_RAD;
        double rightX = Mth.cos(bodyYawRad);
        double rightZ = Mth.sin(bodyYawRad);
        double lateralVel = vel.x * rightX + vel.z * rightZ;
        float turnDelta = Mth.wrapDegrees(entity.yHeadRot - entity.yBodyRot);
        state.bankRoll = (float) Math.clamp(-turnDelta * 0.014F - lateralVel * 0.85, -0.52, 0.52);
    }

    @Override
    public Identifier getTextureLocation(GooSwooperRenderState state) {
        return TEXTURE;
    }
}
