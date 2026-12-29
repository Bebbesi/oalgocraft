package com.latexcraft.v2.entity.cultist.client;

import com.latexcraft.v2.client.model.LatexCultistModel;
import com.latexcraft.v2.entity.cultist.LatexCultistEntity;
import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.ItemInHandLayer;
import net.minecraft.client.renderer.entity.state.ArmedEntityRenderState;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:latex_cultist}.
 *
 * <p>Uses {@link LatexCultistModel} baked from {@link LatexCultistModel#LAYER_LOCATION} with a
 * vanilla {@link ItemInHandLayer} so the cultist visibly wields {@code cult_goo_glaive}.
 */
public class LatexCultistRenderer
        extends MobRenderer<
                LatexCultistEntity,
                LatexCultistRenderState,
                LatexCultistModel<LatexCultistRenderState>> {

    public static final Identifier TEXTURE = LatexCultistModel.TEXTURE_LOCATION;

    public LatexCultistRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new LatexCultistModel<>(context.bakeLayer(LatexCultistModel.LAYER_LOCATION)),
                0.52F);
        this.addLayer(new ItemInHandLayer<>(this));
    }

    @Override
    public LatexCultistRenderState createRenderState() {
        return new LatexCultistRenderState();
    }

    @Override
    public void extractRenderState(
            LatexCultistEntity entity, LatexCultistRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        ArmedEntityRenderState.extractArmedEntityRenderState(
                entity, state, this.itemModelResolver, partialTick);

        state.attackProgress = entity.getAttackProgress(partialTick);
        state.chantProgress = entity.getChantProgress(partialTick);
        state.armRaiseProgress = entity.getArmRaiseProgress(partialTick);

        if (state.armRaiseProgress > 0.35F) {
            state.rightArmPose = HumanoidModel.ArmPose.THROW_TRIDENT;
        } else if (!entity.getMainHandItem().isEmpty()) {
            state.rightArmPose = HumanoidModel.ArmPose.ITEM;
        } else {
            state.rightArmPose = HumanoidModel.ArmPose.EMPTY;
        }

        state.leftArmPose = entity.getOffhandItem().isEmpty()
                ? HumanoidModel.ArmPose.EMPTY
                : HumanoidModel.ArmPose.ITEM;
    }

    @Override
    public Identifier getTextureLocation(LatexCultistRenderState state) {
        return TEXTURE;
    }
}
