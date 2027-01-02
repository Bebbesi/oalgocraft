package com.latexcraft.v3.mob.volcanic.client;

import com.latexcraft.v3.mob.volcanic.ObsidianSpireGolemEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 renderer for {@code latexcraft:v3_obsidian_spire_golem} with constructor-cached glowing
 * lava-crack emissive layer.
 */
public final class ObsidianSpireGolemRenderer
        extends MobRenderer<ObsidianSpireGolemEntity, ObsidianSpireGolemRenderState, ObsidianSpireGolemModel> {

    public ObsidianSpireGolemRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new ObsidianSpireGolemModel(context.bakeLayer(ObsidianSpireGolemModel.LAYER_LOCATION)),
                0.92F
        );
        this.addLayer(new SpireGolemLavaCrackEmissiveLayer(this));
    }

    @Override
    public ObsidianSpireGolemRenderState createRenderState() {
        return new ObsidianSpireGolemRenderState();
    }

    @Override
    public void extractRenderState(
            ObsidianSpireGolemEntity entity,
            ObsidianSpireGolemRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.slamProgress = entity.getSlamProgress(partialTick);
        state.meleeSwingProgress = entity.getMeleeSwingProgress(partialTick);
        state.overheated = entity.isOverheated();
    }

    @Override
    public Identifier getTextureLocation(ObsidianSpireGolemRenderState state) {
        return ObsidianSpireGolemModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(ObsidianSpireGolemEntity entity, BlockPos pos) {
        int floor = entity.isOverheated() ? 14 : 9;
        return Math.max(super.getBlockLightLevel(entity, pos), floor);
    }

    private static final class SpireGolemLavaCrackEmissiveLayer
            extends EyesLayer<ObsidianSpireGolemRenderState, ObsidianSpireGolemModel> {
        private final RenderType emissiveRenderType;

        SpireGolemLavaCrackEmissiveLayer(
                RenderLayerParent<ObsidianSpireGolemRenderState, ObsidianSpireGolemModel> parent
        ) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(ObsidianSpireGolemModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
