package com.latexcraft.v2.mob.v5.boss.client;

import com.latexcraft.v2.mob.v5.boss.VulcanizedTitanColossusEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for Boss 6 ({@code latexcraft:vulcanized_titan_colossus}) with
 * cached Bliss-safe molten amber furnace core, visor, smokestack, piston knuckle, and magma-pipe
 * emissive overlay.
 */
public class VulcanizedTitanColossusRenderer
        extends MobRenderer<
                VulcanizedTitanColossusEntity,
                VulcanizedTitanColossusRenderState,
                VulcanizedTitanColossusModel> {

    public static final Identifier TEXTURE = VulcanizedTitanColossusModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = VulcanizedTitanColossusModel.EMISSIVE_TEXTURE_LOCATION;

    public VulcanizedTitanColossusRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new VulcanizedTitanColossusModel(context.bakeLayer(VulcanizedTitanColossusModel.LAYER_LOCATION)),
                1.45F);
        this.addLayer(new ColossusEmissiveLayer(this));
    }

    @Override
    public VulcanizedTitanColossusRenderState createRenderState() {
        return new VulcanizedTitanColossusRenderState();
    }

    @Override
    public void extractRenderState(
            VulcanizedTitanColossusEntity entity,
            VulcanizedTitanColossusRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.bossPhase = entity.getBossPhase();
        state.attackState = entity.getAttackState();
        state.attackProgress = entity.getAttackProgress(partialTick);
        state.punchProgress = entity.getPunchProgress(partialTick);
        state.punchLeft = entity.isPunchLeft();
    }

    @Override
    public Identifier getTextureLocation(VulcanizedTitanColossusRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(VulcanizedTitanColossusEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), entity.isMeltdownActive() ? 13 : 8);
    }

    public static final class ColossusEmissiveLayer
            extends EyesLayer<VulcanizedTitanColossusRenderState, VulcanizedTitanColossusModel> {
        private static final RenderType EMISSIVE_RENDER_TYPE = RenderTypes.eyes(EMISSIVE_TEXTURE);

        public ColossusEmissiveLayer(
                RenderLayerParent<VulcanizedTitanColossusRenderState, VulcanizedTitanColossusModel> parent) {
            super(parent);
        }

        @Override
        public RenderType renderType() {
            return EMISSIVE_RENDER_TYPE;
        }
    }
}
