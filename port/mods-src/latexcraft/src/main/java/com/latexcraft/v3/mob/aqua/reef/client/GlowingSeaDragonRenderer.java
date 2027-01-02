package com.latexcraft.v3.mob.aqua.reef.client;

import com.latexcraft.v3.mob.aqua.reef.AquaReefFluidHelper;
import com.latexcraft.v3.mob.aqua.reef.GlowingSeaDragonEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_glowing_sea_dragon} with bioluminescent
 * {@link GlowingSeaDragonEmissiveLayer}.
 */
public final class GlowingSeaDragonRenderer
        extends MobRenderer<GlowingSeaDragonEntity, GlowingSeaDragonRenderState, GlowingSeaDragonModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + GlowingSeaDragonEntity.ENTITY_ID + ".png");

    public GlowingSeaDragonRenderer(EntityRendererProvider.Context context) {
        super(context, new GlowingSeaDragonModel(context.bakeLayer(GlowingSeaDragonModel.LAYER_LOCATION)), 0.52F);
        this.addLayer(new GlowingSeaDragonEmissiveLayer(this));
    }

    @Override
    public GlowingSeaDragonRenderState createRenderState() {
        return new GlowingSeaDragonRenderState();
    }

    @Override
    public void extractRenderState(
            GlowingSeaDragonEntity entity,
            GlowingSeaDragonRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        state.finFlare = entity.getFinFlare();
        state.lashProgress = entity.getLashProgress(partialTick);
        Vec3 vel = entity.getDeltaMovement();
        state.swimSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 4.5, 0.0, 2.0);
        state.verticalPitch = AquaReefFluidHelper.computeVerticalPitch(vel.y, 0.48F);
    }

    @Override
    public Identifier getTextureLocation(GlowingSeaDragonRenderState state) {
        return TEXTURE;
    }
}
