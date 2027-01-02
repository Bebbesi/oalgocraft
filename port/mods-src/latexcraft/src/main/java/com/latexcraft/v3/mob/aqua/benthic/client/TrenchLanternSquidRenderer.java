package com.latexcraft.v3.mob.aqua.benthic.client;

import com.latexcraft.v3.mob.aqua.benthic.TrenchLanternSquidEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_trench_lantern_squid} featuring a
 * constructor-cached bioluminescent photophore {@link EyesLayer}.
 */
public final class TrenchLanternSquidRenderer
        extends MobRenderer<TrenchLanternSquidEntity, TrenchLanternSquidRenderState, TrenchLanternSquidModel> {

    public TrenchLanternSquidRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new TrenchLanternSquidModel(context.bakeLayer(TrenchLanternSquidModel.LAYER_LOCATION)),
                0.48F
        );
        this.addLayer(new SquidPhotophoreEmissiveLayer(this));
    }

    @Override
    public TrenchLanternSquidRenderState createRenderState() {
        return new TrenchLanternSquidRenderState();
    }

    @Override
    public void extractRenderState(
            TrenchLanternSquidEntity entity,
            TrenchLanternSquidRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.jetPulse = entity.getJetPulse();
        state.startled = entity.isStartled();
        Vec3 vel = entity.getDeltaMovement();
        state.verticalPitch = (float) Math.clamp(-vel.y * 1.15, -0.45, 0.45);
    }

    @Override
    public Identifier getTextureLocation(TrenchLanternSquidRenderState state) {
        return TrenchLanternSquidModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(TrenchLanternSquidEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), entity.isStartled() ? 13 : 10);
    }

    private static final class SquidPhotophoreEmissiveLayer
            extends EyesLayer<TrenchLanternSquidRenderState, TrenchLanternSquidModel> {
        private final RenderType emissiveRenderType;

        SquidPhotophoreEmissiveLayer(
                RenderLayerParent<TrenchLanternSquidRenderState, TrenchLanternSquidModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(TrenchLanternSquidModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
