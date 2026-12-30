package com.latexcraft.v2.mob.v4.land.client;

import com.latexcraft.v2.mob.v4.land.RubberSlimePupEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.resources.Identifier;

/** MC 26.4 {@link MobRenderer} for {@code latexcraft:rubber_slime_pup}. */
public final class RubberSlimePupRenderer
        extends MobRenderer<RubberSlimePupEntity, RubberSlimePupRenderState, RubberSlimePupModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v4/" + RubberSlimePupEntity.ENTITY_ID + ".png");

    public RubberSlimePupRenderer(EntityRendererProvider.Context context) {
        super(context, new RubberSlimePupModel(context.bakeLayer(RubberSlimePupModel.LAYER_LOCATION)), 0.42F);
        this.addLayer(new RubberSlimePupEmissiveLayer(this));
    }

    @Override
    public RubberSlimePupRenderState createRenderState() {
        return new RubberSlimePupRenderState();
    }

    @Override
    public void extractRenderState(
            RubberSlimePupEntity entity, RubberSlimePupRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.happy = entity.isHappy();
        state.tempted = entity.isTempted();
        state.happyProgress = entity.getHappyProgress(partialTick);
        state.onGround = entity.onGround();
    }

    @Override
    public Identifier getTextureLocation(RubberSlimePupRenderState state) {
        return TEXTURE;
    }
}
