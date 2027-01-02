package com.latexcraft.v3.mob.cavern.client;

import com.latexcraft.v3.mob.cavern.CavernEchoStalkerEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 renderer for {@code latexcraft:v3_cavern_echo_stalker} with constructor-cached
 * bioluminescent ribcage &amp; acoustic slit emissive layer.
 */
public final class CavernEchoStalkerRenderer
        extends MobRenderer<CavernEchoStalkerEntity, CavernEchoStalkerRenderState, CavernEchoStalkerModel> {

    public CavernEchoStalkerRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new CavernEchoStalkerModel(context.bakeLayer(CavernEchoStalkerModel.LAYER_LOCATION)),
                0.52F
        );
        this.addLayer(new EchoStalkerEmissiveLayer(this));
    }

    @Override
    public CavernEchoStalkerRenderState createRenderState() {
        return new CavernEchoStalkerRenderState();
    }

    @Override
    public void extractRenderState(
            CavernEchoStalkerEntity entity, CavernEchoStalkerRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.alertLevel = entity.getAlertLevel();
        state.echoPulsing = entity.isEchoPulsing();
        state.lungeProgress = entity.getLungeProgress(partialTick);
        state.slashProgress = entity.getSlashProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(CavernEchoStalkerRenderState state) {
        return CavernEchoStalkerModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(CavernEchoStalkerEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), entity.isEchoPulsing() ? 13 : 9);
    }

    private static final class EchoStalkerEmissiveLayer
            extends EyesLayer<CavernEchoStalkerRenderState, CavernEchoStalkerModel> {
        private final RenderType emissiveRenderType;

        EchoStalkerEmissiveLayer(
                RenderLayerParent<CavernEchoStalkerRenderState, CavernEchoStalkerModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(CavernEchoStalkerModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
