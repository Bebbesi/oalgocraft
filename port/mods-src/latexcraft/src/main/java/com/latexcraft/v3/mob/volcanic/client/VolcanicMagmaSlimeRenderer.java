package com.latexcraft.v3.mob.volcanic.client;

import com.latexcraft.v3.mob.volcanic.VolcanicMagmaSlimeEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 renderer for {@code latexcraft:v3_volcanic_magma_slime} with constructor-cached molten
 * lava-vein emissive layer.
 */
public final class VolcanicMagmaSlimeRenderer
        extends MobRenderer<VolcanicMagmaSlimeEntity, VolcanicMagmaSlimeRenderState, VolcanicMagmaSlimeModel> {

    public VolcanicMagmaSlimeRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new VolcanicMagmaSlimeModel(context.bakeLayer(VolcanicMagmaSlimeModel.LAYER_LOCATION)),
                0.56F
        );
        this.addLayer(new MagmaSlimeLavaVeinEmissiveLayer(this));
    }

    @Override
    public VolcanicMagmaSlimeRenderState createRenderState() {
        return new VolcanicMagmaSlimeRenderState();
    }

    @Override
    public void extractRenderState(
            VolcanicMagmaSlimeEntity entity,
            VolcanicMagmaSlimeRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.squashProgress = entity.getSquashProgress(partialTick);
        state.airborne = !entity.onGround();
    }

    @Override
    public Identifier getTextureLocation(VolcanicMagmaSlimeRenderState state) {
        return VolcanicMagmaSlimeModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(VolcanicMagmaSlimeEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), 11);
    }

    private static final class MagmaSlimeLavaVeinEmissiveLayer
            extends EyesLayer<VolcanicMagmaSlimeRenderState, VolcanicMagmaSlimeModel> {
        private final RenderType emissiveRenderType;

        MagmaSlimeLavaVeinEmissiveLayer(
                RenderLayerParent<VolcanicMagmaSlimeRenderState, VolcanicMagmaSlimeModel> parent
        ) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(VolcanicMagmaSlimeModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
