package com.latexcraft.v3.mob.aqua.ambient.client;

import com.latexcraft.v3.mob.aqua.ambient.AbyssalStarJellyEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_abyssal_star_jelly} with glowing
 * cyan/violet {@link AbyssalStarJellyEmissiveLayer}.
 */
public final class AbyssalStarJellyRenderer
        extends MobRenderer<AbyssalStarJellyEntity, AbyssalStarJellyRenderState, AbyssalStarJellyModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + AbyssalStarJellyEntity.ENTITY_ID + ".png");

    public AbyssalStarJellyRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new AbyssalStarJellyModel(context.bakeLayer(AbyssalStarJellyModel.LAYER_LOCATION)),
                0.38F
        );
        this.addLayer(new AbyssalStarJellyEmissiveLayer(this));
    }

    @Override
    public AbyssalStarJellyRenderState createRenderState() {
        return new AbyssalStarJellyRenderState();
    }

    @Override
    public void extractRenderState(
            AbyssalStarJellyEntity entity,
            AbyssalStarJellyRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        state.pulseStrength = entity.getPulseStrength();
        Vec3 vel = entity.getDeltaMovement();
        state.driftSpeed = (float) Math.clamp(vel.length() * 3.5, 0.0, 1.5);
        state.tiltX = (float) Math.clamp(vel.z * 1.1, -0.40, 0.40);
        state.tiltZ = (float) Math.clamp(-vel.x * 1.1, -0.40, 0.40);
    }

    @Override
    public Identifier getTextureLocation(AbyssalStarJellyRenderState state) {
        return TEXTURE;
    }
}
