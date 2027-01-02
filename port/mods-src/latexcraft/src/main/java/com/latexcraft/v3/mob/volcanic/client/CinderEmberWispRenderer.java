package com.latexcraft.v3.mob.volcanic.client;

import com.latexcraft.v3.mob.volcanic.CinderEmberWispEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 renderer for {@code latexcraft:v3_cinder_ember_wisp} with constructor-cached glowing
 * cinder-spark emissive layer.
 */
public final class CinderEmberWispRenderer
        extends MobRenderer<CinderEmberWispEntity, CinderEmberWispRenderState, CinderEmberWispModel> {

    public CinderEmberWispRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new CinderEmberWispModel(context.bakeLayer(CinderEmberWispModel.LAYER_LOCATION)),
                0.32F
        );
        this.addLayer(new CinderWispEmberEmissiveLayer(this));
    }

    @Override
    public CinderEmberWispRenderState createRenderState() {
        return new CinderEmberWispRenderState();
    }

    @Override
    public void extractRenderState(
            CinderEmberWispEntity entity,
            CinderEmberWispRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.darting = entity.isDarting();
    }

    @Override
    public Identifier getTextureLocation(CinderEmberWispRenderState state) {
        return CinderEmberWispModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(CinderEmberWispEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), entity.isDarting() ? 15 : 13);
    }

    private static final class CinderWispEmberEmissiveLayer
            extends EyesLayer<CinderEmberWispRenderState, CinderEmberWispModel> {
        private final RenderType emissiveRenderType;

        CinderWispEmberEmissiveLayer(
                RenderLayerParent<CinderEmberWispRenderState, CinderEmberWispModel> parent
        ) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(CinderEmberWispModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
