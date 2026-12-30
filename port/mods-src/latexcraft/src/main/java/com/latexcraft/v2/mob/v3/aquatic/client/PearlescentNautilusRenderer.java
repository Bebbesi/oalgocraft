package com.latexcraft.v2.mob.v3.aquatic.client;

import com.latexcraft.v2.mob.v3.aquatic.PearlescentNautilusEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:pearlescent_nautilus} with bioluminescent
 * {@link PearlescentNautilusEmissiveLayer}.
 */
public final class PearlescentNautilusRenderer
        extends MobRenderer<PearlescentNautilusEntity, PearlescentNautilusRenderState, PearlescentNautilusModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + PearlescentNautilusEntity.ENTITY_ID + ".png");

    public PearlescentNautilusRenderer(EntityRendererProvider.Context context) {
        super(context, new PearlescentNautilusModel(context.bakeLayer(PearlescentNautilusModel.LAYER_LOCATION)), 0.48F);
        this.addLayer(new PearlescentNautilusEmissiveLayer(this));
    }

    @Override
    public PearlescentNautilusRenderState createRenderState() {
        return new PearlescentNautilusRenderState();
    }

    @Override
    public void extractRenderState(
            PearlescentNautilusEntity entity, PearlescentNautilusRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.jetPulse = entity.getJetPulse();
        state.startled = entity.isStartled();
        Vec3 vel = entity.getDeltaMovement();
        state.verticalPitch = (float) Math.clamp(-vel.y * 1.15, -0.42, 0.42);
    }

    @Override
    public Identifier getTextureLocation(PearlescentNautilusRenderState state) {
        return TEXTURE;
    }
}
