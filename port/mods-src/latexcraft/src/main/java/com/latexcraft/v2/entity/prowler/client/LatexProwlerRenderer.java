package com.latexcraft.v2.entity.prowler.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.LatexProwlerModel;
import com.latexcraft.v2.entity.prowler.LatexProwlerEntity;
import com.latexcraft.v2.entity.prowler.ModMobProwlerV2;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:latex_prowler} with emissive
 * {@link LatexProwlerEyesLayer}.
 */
public final class LatexProwlerRenderer
        extends MobRenderer<LatexProwlerEntity, LatexProwlerRenderState, LatexProwlerModel> {

    public static final Identifier TEXTURE =
            ModIdsV2.id("textures/entity/" + ModMobProwlerV2.ENTITY_ID + ".png");

    public LatexProwlerRenderer(EntityRendererProvider.Context context) {
        super(context, new LatexProwlerModel(context.bakeLayer(LatexProwlerModel.LAYER_LOCATION)), 0.52F);
        this.addLayer(new LatexProwlerEyesLayer(this));
    }

    @Override
    public LatexProwlerRenderState createRenderState() {
        return new LatexProwlerRenderState();
    }

    @Override
    public void extractRenderState(
            LatexProwlerEntity entity, LatexProwlerRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.stalking = entity.isStalking();
        state.stalkCharge = entity.getStalkCharge();
        state.pounceProgress = entity.getPounceProgress(partialTick);
        state.attackProgress = entity.getAttackProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(LatexProwlerRenderState state) {
        return TEXTURE;
    }
}
