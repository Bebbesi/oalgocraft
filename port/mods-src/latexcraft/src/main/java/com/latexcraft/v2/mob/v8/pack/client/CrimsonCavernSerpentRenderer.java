package com.latexcraft.v2.mob.v8.pack.client;

import com.latexcraft.v2.mob.v8.pack.CrimsonCavernSerpentEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 renderer for {@code latexcraft:crimson_cavern_serpent} with constructor-cached emissive layer. */
public final class CrimsonCavernSerpentRenderer
        extends MobRenderer<CrimsonCavernSerpentEntity, CrimsonCavernSerpentRenderState, CrimsonCavernSerpentModel> {

    public CrimsonCavernSerpentRenderer(EntityRendererProvider.Context context) {
        super(context, new CrimsonCavernSerpentModel(context.bakeLayer(CrimsonCavernSerpentModel.LAYER_LOCATION)), 0.65F);
        this.addLayer(new SerpentEmissiveLayer(this));
    }

    @Override
    public CrimsonCavernSerpentRenderState createRenderState() {
        return new CrimsonCavernSerpentRenderState();
    }

    @Override
    public void extractRenderState(
            CrimsonCavernSerpentEntity entity, CrimsonCavernSerpentRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.coilCharge = entity.getCoilCharge();
        state.strikeProgress = entity.getStrikeProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(CrimsonCavernSerpentRenderState state) {
        return CrimsonCavernSerpentModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(CrimsonCavernSerpentEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), entity.getCoilCharge() > 0.25F ? 9 : 5);
    }

    private static final class SerpentEmissiveLayer
            extends EyesLayer<CrimsonCavernSerpentRenderState, CrimsonCavernSerpentModel> {
        private final RenderType emissiveRenderType;

        SerpentEmissiveLayer(RenderLayerParent<CrimsonCavernSerpentRenderState, CrimsonCavernSerpentModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(CrimsonCavernSerpentModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
