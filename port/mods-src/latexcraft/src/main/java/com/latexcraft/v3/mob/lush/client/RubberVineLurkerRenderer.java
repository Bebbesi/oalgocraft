package com.latexcraft.v3.mob.lush.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.lush.RubberVineLurkerEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_rubber_vine_lurker} with a
 * constructor-cached subtle emissive eye &amp; vine-node {@link EyesLayer}.
 */
public final class RubberVineLurkerRenderer
        extends MobRenderer<RubberVineLurkerEntity, RubberVineLurkerRenderState, RubberVineLurkerModel> {

    public static final Identifier TEXTURE =
            ModIds.id("textures/entity/" + RubberVineLurkerEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE =
            ModIds.id("textures/entity/" + RubberVineLurkerEntity.ENTITY_ID + "_emissive.png");

    public RubberVineLurkerRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new RubberVineLurkerModel(context.bakeLayer(RubberVineLurkerModel.LAYER_LOCATION)),
                0.55F
        );
        this.addLayer(new LurkerEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public RubberVineLurkerRenderState createRenderState() {
        return new RubberVineLurkerRenderState();
    }

    @Override
    public void extractRenderState(
            RubberVineLurkerEntity entity,
            RubberVineLurkerRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.camouflaged = entity.isCamouflaged();
        state.lashCharge = entity.getLashCharge();
        state.lashProgress = entity.getLashProgress(partialTick);
        state.attackProgress = entity.getAttackProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(RubberVineLurkerRenderState state) {
        return TEXTURE;
    }

    private static final class LurkerEmissiveLayer
            extends EyesLayer<RubberVineLurkerRenderState, RubberVineLurkerModel> {
        private final RenderType cachedRenderType;

        private LurkerEmissiveLayer(
                RenderLayerParent<RubberVineLurkerRenderState, RubberVineLurkerModel> parent,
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
