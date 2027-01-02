package com.latexcraft.v3.mob.aqua.ambient.client;

import com.latexcraft.v3.mob.aqua.ambient.OpalescentKoiShoalEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_opalescent_koi_shoal} with opalescent
 * emissive {@link OpalescentKoiShoalEmissiveLayer}.
 */
public final class OpalescentKoiShoalRenderer
        extends MobRenderer<OpalescentKoiShoalEntity, OpalescentKoiShoalRenderState, OpalescentKoiShoalModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + OpalescentKoiShoalEntity.ENTITY_ID + ".png");

    public OpalescentKoiShoalRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new OpalescentKoiShoalModel(context.bakeLayer(OpalescentKoiShoalModel.LAYER_LOCATION)),
                0.28F
        );
        this.addLayer(new OpalescentKoiShoalEmissiveLayer(this));
    }

    @Override
    public OpalescentKoiShoalRenderState createRenderState() {
        return new OpalescentKoiShoalRenderState();
    }

    @Override
    public void extractRenderState(
            OpalescentKoiShoalEntity entity,
            OpalescentKoiShoalRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        state.shoalSurging = entity.isShoalSurging();
        Vec3 vel = entity.getDeltaMovement();
        state.swimSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 4.0, 0.0, 2.0);
        state.verticalPitch = (float) Math.clamp(-vel.y * 1.45, -0.55, 0.55);
        state.bankRoll = entity.getBankRoll();
    }

    @Override
    public Identifier getTextureLocation(OpalescentKoiShoalRenderState state) {
        return TEXTURE;
    }
}
