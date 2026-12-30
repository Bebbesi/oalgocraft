package com.latexcraft.v2.entity.goo.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.GooSlimeStalkerModel;
import com.latexcraft.v2.entity.goo.GooSlimeStalkerEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:goo_slime_stalker}.
 *
 * <p>Uses {@link GooSlimeStalkerModel} baked from {@link GooSlimeStalkerModel#LAYER_LOCATION} and
 * applies melee/pounce lunge kinematics from {@link GooSlimeStalkerRenderState}.
 */
public final class GooSlimeStalkerRenderer
        extends MobRenderer<GooSlimeStalkerEntity, GooSlimeStalkerRenderState, GooSlimeStalkerModel> {

    public static final Identifier TEXTURE =
            ModIdsV2.id("textures/entity/" + ModIdsV2.GOO_SLIME_STALKER + ".png");

    public GooSlimeStalkerRenderer(EntityRendererProvider.Context context) {
        super(context, createAnimatedModel(context), 0.55F);
        this.addLayer(new GooSlimeStalkerEyesLayer(this));
    }

    private static GooSlimeStalkerModel createAnimatedModel(EntityRendererProvider.Context context) {
        return new GooSlimeStalkerModel(context.bakeLayer(GooSlimeStalkerModel.LAYER_LOCATION)) {
            @Override
            public void setupAnim(LivingEntityRenderState state) {
                super.setupAnim(state);
                if (state instanceof GooSlimeStalkerRenderState gooState
                        && gooState.attackLungeProgress > 0.0F) {
                    applyAttackLunge(gooState.attackLungeProgress);
                }
            }
        };
    }

    @Override
    public GooSlimeStalkerRenderState createRenderState() {
        return new GooSlimeStalkerRenderState();
    }

    @Override
    public void extractRenderState(
            GooSlimeStalkerEntity entity, GooSlimeStalkerRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.attackLungeProgress = entity.getAttackLungeProgress(partialTick);
        state.pounceWindupProgress = entity.getPounceWindupProgress();
        state.isLeaping = !entity.onGround() && entity.getDeltaMovement().y > 0.05;
    }

    @Override
    public Identifier getTextureLocation(GooSlimeStalkerRenderState state) {
        return TEXTURE;
    }
}
