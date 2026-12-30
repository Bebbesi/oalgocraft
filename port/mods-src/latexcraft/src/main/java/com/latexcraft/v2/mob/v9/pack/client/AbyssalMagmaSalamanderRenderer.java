package com.latexcraft.v2.mob.v9.pack.client;

import com.latexcraft.v2.mob.v9.pack.AbyssalMagmaSalamanderEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 renderer for {@code latexcraft:abyssal_magma_salamander} with constructor-cached emissive layer. */
public final class AbyssalMagmaSalamanderRenderer
        extends MobRenderer<AbyssalMagmaSalamanderEntity, AbyssalMagmaSalamanderRenderState, AbyssalMagmaSalamanderModel> {

    public AbyssalMagmaSalamanderRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new AbyssalMagmaSalamanderModel(context.bakeLayer(AbyssalMagmaSalamanderModel.LAYER_LOCATION)),
                0.55F
        );
        this.addLayer(new SalamanderEmissiveLayer(this));
    }

    @Override
    public AbyssalMagmaSalamanderRenderState createRenderState() {
        return new AbyssalMagmaSalamanderRenderState();
    }

    @Override
    public void extractRenderState(
            AbyssalMagmaSalamanderEntity entity, AbyssalMagmaSalamanderRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.glowSurging = entity.isGlowSurging();
    }

    @Override
    public Identifier getTextureLocation(AbyssalMagmaSalamanderRenderState state) {
        return AbyssalMagmaSalamanderModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(AbyssalMagmaSalamanderEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), entity.isGlowSurging() ? 13 : 10);
    }

    private static final class SalamanderEmissiveLayer
            extends EyesLayer<AbyssalMagmaSalamanderRenderState, AbyssalMagmaSalamanderModel> {
        private final RenderType emissiveRenderType;

        SalamanderEmissiveLayer(
                RenderLayerParent<AbyssalMagmaSalamanderRenderState, AbyssalMagmaSalamanderModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(AbyssalMagmaSalamanderModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
