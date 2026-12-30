package com.latexcraft.v2.mob.v7.canopy.client;

import com.latexcraft.v2.mob.v7.canopy.CrimsonTendrilWeaverEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:crimson_tendril_weaver} with a
 * constructor-cached emissive {@link EyesLayer}.
 */
public final class CrimsonTendrilWeaverRenderer
        extends MobRenderer<
                CrimsonTendrilWeaverEntity,
                CrimsonTendrilWeaverRenderState,
                CrimsonTendrilWeaverModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v7/" + CrimsonTendrilWeaverEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v7/" + CrimsonTendrilWeaverEntity.ENTITY_ID + "_emissive.png");

    public CrimsonTendrilWeaverRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new CrimsonTendrilWeaverModel(context.bakeLayer(CrimsonTendrilWeaverModel.LAYER_LOCATION)),
                0.70F
        );
        this.addLayer(new WeaverEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public CrimsonTendrilWeaverRenderState createRenderState() {
        return new CrimsonTendrilWeaverRenderState();
    }

    @Override
    public void extractRenderState(
            CrimsonTendrilWeaverEntity entity,
            CrimsonTendrilWeaverRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.aggroFlare = entity.getAggroFlare();
        state.lashProgress = entity.getLashProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(CrimsonTendrilWeaverRenderState state) {
        return TEXTURE;
    }

    private static final class WeaverEmissiveLayer
            extends EyesLayer<CrimsonTendrilWeaverRenderState, CrimsonTendrilWeaverModel> {
        private final RenderType cachedRenderType;

        private WeaverEmissiveLayer(
                RenderLayerParent<CrimsonTendrilWeaverRenderState, CrimsonTendrilWeaverModel> parent,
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
