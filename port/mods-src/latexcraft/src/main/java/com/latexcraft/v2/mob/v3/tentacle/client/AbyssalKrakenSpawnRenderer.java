package com.latexcraft.v2.mob.v3.tentacle.client;

import com.latexcraft.v2.mob.v3.tentacle.AbyssalKrakenSpawnEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:abyssal_kraken_spawn} with bioluminescent
 * {@link AbyssalKrakenSpawnEyesLayer}.
 */
public class AbyssalKrakenSpawnRenderer
        extends MobRenderer<AbyssalKrakenSpawnEntity, AbyssalKrakenSpawnRenderState, AbyssalKrakenSpawnModel> {

    public static final Identifier TEXTURE = AbyssalKrakenSpawnModel.TEXTURE;

    public AbyssalKrakenSpawnRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new AbyssalKrakenSpawnModel(context.bakeLayer(AbyssalKrakenSpawnModel.LAYER_LOCATION)),
                0.68F
        );
        this.addLayer(new AbyssalKrakenSpawnEyesLayer(this));
    }

    @Override
    public AbyssalKrakenSpawnRenderState createRenderState() {
        return new AbyssalKrakenSpawnRenderState();
    }

    @Override
    public void extractRenderState(
            AbyssalKrakenSpawnEntity entity,
            AbyssalKrakenSpawnRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.swimBlend = entity.getSwimBlend(partialTick);
        state.graspCharge = entity.getGraspCharge();
        state.attackProgress = entity.getAttackProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(AbyssalKrakenSpawnRenderState state) {
        return TEXTURE;
    }
}
