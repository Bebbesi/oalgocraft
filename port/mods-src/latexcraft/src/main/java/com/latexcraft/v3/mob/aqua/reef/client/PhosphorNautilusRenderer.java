package com.latexcraft.v3.mob.aqua.reef.client;

import com.latexcraft.v3.mob.aqua.reef.AquaReefFluidHelper;
import com.latexcraft.v3.mob.aqua.reef.PhosphorNautilusEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_phosphor_nautilus} with bioluminescent
 * {@link PhosphorNautilusEmissiveLayer}.
 */
public final class PhosphorNautilusRenderer
        extends MobRenderer<PhosphorNautilusEntity, PhosphorNautilusRenderState, PhosphorNautilusModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + PhosphorNautilusEntity.ENTITY_ID + ".png");

    public PhosphorNautilusRenderer(EntityRendererProvider.Context context) {
        super(context, new PhosphorNautilusModel(context.bakeLayer(PhosphorNautilusModel.LAYER_LOCATION)), 0.48F);
        this.addLayer(new PhosphorNautilusEmissiveLayer(this));
    }

    @Override
    public PhosphorNautilusRenderState createRenderState() {
        return new PhosphorNautilusRenderState();
    }

    @Override
    public void extractRenderState(
            PhosphorNautilusEntity entity,
            PhosphorNautilusRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        state.provoked = entity.isProvoked();
        state.jetPulse = entity.getJetPulse();
        state.strikeProgress = entity.getStrikeProgress(partialTick);
        Vec3 vel = entity.getDeltaMovement();
        state.verticalPitch = AquaReefFluidHelper.computeVerticalPitch(vel.y, 0.42F);
    }

    @Override
    public Identifier getTextureLocation(PhosphorNautilusRenderState state) {
        return TEXTURE;
    }
}
