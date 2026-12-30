package com.latexcraft.v2.mob.v8.pack.client;

import com.latexcraft.v2.mob.v8.pack.AmethystCrystalFoxEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 renderer for {@code latexcraft:amethyst_crystal_fox} with constructor-cached emissive layer. */
public final class AmethystCrystalFoxRenderer
        extends MobRenderer<AmethystCrystalFoxEntity, AmethystCrystalFoxRenderState, AmethystCrystalFoxModel> {

    public AmethystCrystalFoxRenderer(EntityRendererProvider.Context context) {
        super(context, new AmethystCrystalFoxModel(context.bakeLayer(AmethystCrystalFoxModel.LAYER_LOCATION)), 0.42F);
        this.addLayer(new FoxEmissiveLayer(this));
    }

    @Override
    public AmethystCrystalFoxRenderState createRenderState() {
        return new AmethystCrystalFoxRenderState();
    }

    @Override
    public void extractRenderState(
            AmethystCrystalFoxEntity entity, AmethystCrystalFoxRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.curious = entity.isCurious();
        state.pounceProgress = entity.getPounceProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(AmethystCrystalFoxRenderState state) {
        return AmethystCrystalFoxModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(AmethystCrystalFoxEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), 6);
    }

    private static final class FoxEmissiveLayer
            extends EyesLayer<AmethystCrystalFoxRenderState, AmethystCrystalFoxModel> {
        private final RenderType emissiveRenderType;

        FoxEmissiveLayer(RenderLayerParent<AmethystCrystalFoxRenderState, AmethystCrystalFoxModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(AmethystCrystalFoxModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
