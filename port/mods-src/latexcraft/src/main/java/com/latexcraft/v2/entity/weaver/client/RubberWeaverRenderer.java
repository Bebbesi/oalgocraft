package com.latexcraft.v2.entity.weaver.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.RubberWeaverModel;
import com.latexcraft.v2.entity.weaver.ModMobWeaverV2;
import com.latexcraft.v2.entity.weaver.RubberWeaverEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:rubber_weaver} with emissive
 * {@link RubberWeaverEyesLayer}.
 */
public final class RubberWeaverRenderer
        extends MobRenderer<RubberWeaverEntity, RubberWeaverRenderState, RubberWeaverModel> {

    public static final Identifier TEXTURE =
            ModIdsV2.id("textures/entity/" + ModMobWeaverV2.ENTITY_ID + ".png");

    public RubberWeaverRenderer(EntityRendererProvider.Context context) {
        super(context, new RubberWeaverModel(context.bakeLayer(RubberWeaverModel.LAYER_LOCATION)), 0.72F);
        this.addLayer(new RubberWeaverEyesLayer(this));
    }

    @Override
    public RubberWeaverRenderState createRenderState() {
        return new RubberWeaverRenderState();
    }

    @Override
    public void extractRenderState(
            RubberWeaverEntity entity, RubberWeaverRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.spitCharging = entity.isSpitCharging();
        state.spitChargeProgress = entity.getSpitChargeProgress();
        state.biteProgress = entity.getBiteProgress(partialTick);
        state.spitRecoilProgress = entity.getSpitRecoilProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(RubberWeaverRenderState state) {
        return TEXTURE;
    }
}
