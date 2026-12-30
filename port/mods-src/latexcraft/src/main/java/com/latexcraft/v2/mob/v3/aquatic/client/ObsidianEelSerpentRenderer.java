package com.latexcraft.v2.mob.v3.aquatic.client;

import com.latexcraft.v2.mob.v3.aquatic.ObsidianEelSerpentEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:obsidian_eel_serpent} with glowing rose-gold
 * {@link ObsidianEelSerpentEmissiveLayer}.
 */
public final class ObsidianEelSerpentRenderer
        extends MobRenderer<ObsidianEelSerpentEntity, ObsidianEelSerpentRenderState, ObsidianEelSerpentModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + ObsidianEelSerpentEntity.ENTITY_ID + ".png");

    public ObsidianEelSerpentRenderer(EntityRendererProvider.Context context) {
        super(context, new ObsidianEelSerpentModel(context.bakeLayer(ObsidianEelSerpentModel.LAYER_LOCATION)), 0.55F);
        this.addLayer(new ObsidianEelSerpentEmissiveLayer(this));
    }

    @Override
    public ObsidianEelSerpentRenderState createRenderState() {
        return new ObsidianEelSerpentRenderState();
    }

    @Override
    public void extractRenderState(
            ObsidianEelSerpentEntity entity, ObsidianEelSerpentRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.lunging = entity.isLunging();
        state.submerged = entity.isSubmergedInFluid();
        state.biteProgress = entity.getBiteProgress(partialTick);
        Vec3 vel = entity.getDeltaMovement();
        state.verticalPitch = (float) Math.clamp(-vel.y * 1.35, -0.5, 0.5);
    }

    @Override
    public Identifier getTextureLocation(ObsidianEelSerpentRenderState state) {
        return TEXTURE;
    }
}
