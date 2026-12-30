package com.latexcraft.v2.mob.v4.land.client;

import com.latexcraft.v2.mob.v4.land.AmethystCrystalBeetleEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.resources.Identifier;

/** MC 26.4 {@link MobRenderer} for {@code latexcraft:amethyst_crystal_beetle}. */
public final class AmethystCrystalBeetleRenderer
        extends MobRenderer<
                AmethystCrystalBeetleEntity,
                AmethystCrystalBeetleRenderState,
                AmethystCrystalBeetleModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v4/" + AmethystCrystalBeetleEntity.ENTITY_ID + ".png");

    public AmethystCrystalBeetleRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new AmethystCrystalBeetleModel(context.bakeLayer(AmethystCrystalBeetleModel.LAYER_LOCATION)),
                0.45F);
        this.addLayer(new AmethystCrystalBeetleEmissiveLayer(this));
    }

    @Override
    public AmethystCrystalBeetleRenderState createRenderState() {
        return new AmethystCrystalBeetleRenderState();
    }

    @Override
    public void extractRenderState(
            AmethystCrystalBeetleEntity entity,
            AmethystCrystalBeetleRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.startled = entity.isStartled();
        state.skittering = entity.isSkittering();
    }

    @Override
    public Identifier getTextureLocation(AmethystCrystalBeetleRenderState state) {
        return TEXTURE;
    }
}
