package com.latexcraft.v2.mob.v9.pack.client;

import com.latexcraft.v2.mob.v9.pack.GeodeCrystalCrabEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 renderer for {@code latexcraft:geode_crystal_crab} with constructor-cached emissive layer. */
public final class GeodeCrystalCrabRenderer
        extends MobRenderer<GeodeCrystalCrabEntity, GeodeCrystalCrabRenderState, GeodeCrystalCrabModel> {

    public GeodeCrystalCrabRenderer(EntityRendererProvider.Context context) {
        super(context, new GeodeCrystalCrabModel(context.bakeLayer(GeodeCrystalCrabModel.LAYER_LOCATION)), 0.55F);
        this.addLayer(new CrabEmissiveLayer(this));
    }

    @Override
    public GeodeCrystalCrabRenderState createRenderState() {
        return new GeodeCrystalCrabRenderState();
    }

    @Override
    public void extractRenderState(
            GeodeCrystalCrabEntity entity, GeodeCrystalCrabRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.pincerSnapping = entity.isPincerSnapping();
    }

    @Override
    public Identifier getTextureLocation(GeodeCrystalCrabRenderState state) {
        return GeodeCrystalCrabModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(GeodeCrystalCrabEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), 8);
    }

    private static final class CrabEmissiveLayer
            extends EyesLayer<GeodeCrystalCrabRenderState, GeodeCrystalCrabModel> {
        private final RenderType emissiveRenderType;

        CrabEmissiveLayer(RenderLayerParent<GeodeCrystalCrabRenderState, GeodeCrystalCrabModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(GeodeCrystalCrabModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
