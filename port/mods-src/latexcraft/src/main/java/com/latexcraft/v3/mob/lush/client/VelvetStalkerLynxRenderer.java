package com.latexcraft.v3.mob.lush.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.lush.VelvetStalkerLynxEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_velvet_stalker_lynx} with a
 * constructor-cached subtle glowing lynx eye &amp; ear-tuft {@link EyesLayer}.
 */
public final class VelvetStalkerLynxRenderer
        extends MobRenderer<VelvetStalkerLynxEntity, VelvetStalkerLynxRenderState, VelvetStalkerLynxModel> {

    public static final Identifier TEXTURE =
            ModIds.id("textures/entity/" + VelvetStalkerLynxEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE =
            ModIds.id("textures/entity/" + VelvetStalkerLynxEntity.ENTITY_ID + "_emissive.png");

    public VelvetStalkerLynxRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new VelvetStalkerLynxModel(context.bakeLayer(VelvetStalkerLynxModel.LAYER_LOCATION)),
                0.52F
        );
        this.addLayer(new LynxEyesEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public VelvetStalkerLynxRenderState createRenderState() {
        return new VelvetStalkerLynxRenderState();
    }

    @Override
    public void extractRenderState(
            VelvetStalkerLynxEntity entity,
            VelvetStalkerLynxRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.stalking = entity.isStalking();
        state.pounceCharge = entity.getPounceCharge();
        state.pounceProgress = entity.getPounceProgress(partialTick);
        state.attackProgress = entity.getAttackProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(VelvetStalkerLynxRenderState state) {
        return TEXTURE;
    }

    private static final class LynxEyesEmissiveLayer
            extends EyesLayer<VelvetStalkerLynxRenderState, VelvetStalkerLynxModel> {
        private final RenderType cachedRenderType;

        private LynxEyesEmissiveLayer(
                RenderLayerParent<VelvetStalkerLynxRenderState, VelvetStalkerLynxModel> parent,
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
