package com.latexcraft.v3.mob.aqua.reef.client;

import com.latexcraft.v3.mob.aqua.reef.AquaReefFluidHelper;
import com.latexcraft.v3.mob.aqua.reef.CrystalReefSeahorseEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_crystal_reef_seahorse} with bioluminescent
 * {@link CrystalReefSeahorseEmissiveLayer}.
 */
public final class CrystalReefSeahorseRenderer
        extends MobRenderer<CrystalReefSeahorseEntity, CrystalReefSeahorseRenderState, CrystalReefSeahorseModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + CrystalReefSeahorseEntity.ENTITY_ID + ".png");

    public CrystalReefSeahorseRenderer(EntityRendererProvider.Context context) {
        super(context, new CrystalReefSeahorseModel(context.bakeLayer(CrystalReefSeahorseModel.LAYER_LOCATION)), 0.34F);
        this.addLayer(new CrystalReefSeahorseEmissiveLayer(this));
    }

    @Override
    public CrystalReefSeahorseRenderState createRenderState() {
        return new CrystalReefSeahorseRenderState();
    }

    @Override
    public void extractRenderState(
            CrystalReefSeahorseEntity entity,
            CrystalReefSeahorseRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        state.crestGlow = entity.getCrestGlow();
        Vec3 vel = entity.getDeltaMovement();
        state.swimSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 5.0, 0.0, 2.0);
        state.verticalPitch = AquaReefFluidHelper.computeVerticalPitch(vel.y, 0.42F);
    }

    @Override
    public Identifier getTextureLocation(CrystalReefSeahorseRenderState state) {
        return TEXTURE;
    }
}
