package com.latexcraft.v3.mob.crystal.client;

import com.latexcraft.v3.mob.crystal.PrismaticCrystalStagEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 renderer for {@code latexcraft:v3_prismatic_crystal_stag} with constructor-cached emissive layer. */
public final class PrismaticCrystalStagRenderer
        extends MobRenderer<PrismaticCrystalStagEntity, PrismaticCrystalStagRenderState, PrismaticCrystalStagModel> {

    public PrismaticCrystalStagRenderer(EntityRendererProvider.Context context) {
        super(context, new PrismaticCrystalStagModel(context.bakeLayer(PrismaticCrystalStagModel.LAYER_LOCATION)), 0.72F);
        this.addLayer(new StagEmissiveLayer(this));
    }

    @Override
    public PrismaticCrystalStagRenderState createRenderState() {
        return new PrismaticCrystalStagRenderState();
    }

    @Override
    public void extractRenderState(
            PrismaticCrystalStagEntity entity, PrismaticCrystalStagRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.antlerResonating = entity.isAntlerResonating();
        state.charging = entity.isCharging();
    }

    @Override
    public Identifier getTextureLocation(PrismaticCrystalStagRenderState state) {
        return PrismaticCrystalStagModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(PrismaticCrystalStagEntity entity, BlockPos pos) {
        int floor = entity.isAntlerResonating() ? 13 : 9;
        return Math.max(super.getBlockLightLevel(entity, pos), floor);
    }

    private static final class StagEmissiveLayer
            extends EyesLayer<PrismaticCrystalStagRenderState, PrismaticCrystalStagModel> {
        private final RenderType emissiveRenderType;

        StagEmissiveLayer(RenderLayerParent<PrismaticCrystalStagRenderState, PrismaticCrystalStagModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(PrismaticCrystalStagModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
