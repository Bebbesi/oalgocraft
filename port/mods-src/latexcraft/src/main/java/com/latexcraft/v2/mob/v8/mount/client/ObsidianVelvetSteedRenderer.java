package com.latexcraft.v2.mob.v8.mount.client;

import com.latexcraft.v2.mob.v8.mount.ObsidianVelvetSteedEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:obsidian_velvet_steed} with a
 * constructor-cached emissive {@link EyesLayer} (zero per-frame {@code RenderType} churn).
 */
public final class ObsidianVelvetSteedRenderer
        extends MobRenderer<
                ObsidianVelvetSteedEntity,
                ObsidianVelvetSteedRenderState,
                ObsidianVelvetSteedModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v8/" + ObsidianVelvetSteedEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v8/" + ObsidianVelvetSteedEntity.ENTITY_ID + "_emissive.png");

    public ObsidianVelvetSteedRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new ObsidianVelvetSteedModel(context.bakeLayer(ObsidianVelvetSteedModel.LAYER_LOCATION)),
                0.82F
        );
        this.addLayer(new SteedEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public ObsidianVelvetSteedRenderState createRenderState() {
        return new ObsidianVelvetSteedRenderState();
    }

    @Override
    public void extractRenderState(
            ObsidianVelvetSteedEntity entity,
            ObsidianVelvetSteedRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.sprinting = entity.isMountSprinting();
        state.stridingLatex = entity.isStridingLatex();
        state.ridden = entity.hasControllingPassenger();
        state.rearAnim = entity.getRearAnim();
    }

    @Override
    public Identifier getTextureLocation(ObsidianVelvetSteedRenderState state) {
        return TEXTURE;
    }

    private static final class SteedEmissiveLayer
            extends EyesLayer<ObsidianVelvetSteedRenderState, ObsidianVelvetSteedModel> {
        private final RenderType cachedRenderType;

        private SteedEmissiveLayer(
                RenderLayerParent<ObsidianVelvetSteedRenderState, ObsidianVelvetSteedModel> parent,
                RenderType cachedRenderType
        ) {
            super(parent);
            this.cachedRenderType = cachedRenderType;
        }

        @Override
        public RenderType renderType() {
            return this.cachedRenderType;
        }
    }
}
