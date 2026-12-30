package com.latexcraft.v2.mob.v9.pack.client;

import com.latexcraft.v2.mob.v9.pack.ObsidianGargoyleStalkerEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 renderer for {@code latexcraft:obsidian_gargoyle_stalker} with constructor-cached emissive layer. */
public final class ObsidianGargoyleStalkerRenderer
        extends MobRenderer<ObsidianGargoyleStalkerEntity, ObsidianGargoyleStalkerRenderState, ObsidianGargoyleStalkerModel> {

    public ObsidianGargoyleStalkerRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new ObsidianGargoyleStalkerModel(context.bakeLayer(ObsidianGargoyleStalkerModel.LAYER_LOCATION)),
                0.65F
        );
        this.addLayer(new GargoyleEmissiveLayer(this));
    }

    @Override
    public ObsidianGargoyleStalkerRenderState createRenderState() {
        return new ObsidianGargoyleStalkerRenderState();
    }

    @Override
    public void extractRenderState(
            ObsidianGargoyleStalkerEntity entity, ObsidianGargoyleStalkerRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.swooping = entity.isSwooping();
    }

    @Override
    public Identifier getTextureLocation(ObsidianGargoyleStalkerRenderState state) {
        return ObsidianGargoyleStalkerModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(ObsidianGargoyleStalkerEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), entity.isSwooping() ? 12 : 8);
    }

    private static final class GargoyleEmissiveLayer
            extends EyesLayer<ObsidianGargoyleStalkerRenderState, ObsidianGargoyleStalkerModel> {
        private final RenderType emissiveRenderType;

        GargoyleEmissiveLayer(
                RenderLayerParent<ObsidianGargoyleStalkerRenderState, ObsidianGargoyleStalkerModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(ObsidianGargoyleStalkerModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
