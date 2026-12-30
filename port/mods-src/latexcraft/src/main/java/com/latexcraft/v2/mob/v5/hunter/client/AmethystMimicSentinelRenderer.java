package com.latexcraft.v2.mob.v5.hunter.client;

import com.latexcraft.v2.mob.v5.hunter.AmethystMimicSentinelEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:amethyst_mimic_sentinel} with constructor-cached
 * Bliss-safe cyan-magenta arcane core and prism-shard emissive overlay.
 */
public class AmethystMimicSentinelRenderer
        extends MobRenderer<
                AmethystMimicSentinelEntity,
                AmethystMimicSentinelRenderState,
                AmethystMimicSentinelModel> {

    public static final Identifier TEXTURE = AmethystMimicSentinelModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = AmethystMimicSentinelModel.EMISSIVE_TEXTURE_LOCATION;

    public AmethystMimicSentinelRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new AmethystMimicSentinelModel(context.bakeLayer(AmethystMimicSentinelModel.LAYER_LOCATION)),
                0.55F);
        this.addLayer(new SentinelEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public AmethystMimicSentinelRenderState createRenderState() {
        return new AmethystMimicSentinelRenderState();
    }

    @Override
    public void extractRenderState(
            AmethystMimicSentinelEntity entity,
            AmethystMimicSentinelRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.pulseChargeProgress = entity.getPulseChargeProgress(partialTick);
        state.pulseFlashProgress = entity.getPulseFlashProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(AmethystMimicSentinelRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(AmethystMimicSentinelEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int floor = entity.getPulseFlashTicks() > 0 ? 14 : (entity.getPulseChargeTicks() > 0 ? 12 : 8);
        return Math.max(base, floor);
    }

    private static final class SentinelEmissiveLayer
            extends EyesLayer<AmethystMimicSentinelRenderState, AmethystMimicSentinelModel> {
        private final RenderType emissiveRenderType;

        private SentinelEmissiveLayer(
                RenderLayerParent<AmethystMimicSentinelRenderState, AmethystMimicSentinelModel> parent,
                RenderType emissiveRenderType) {
            super(parent);
            this.emissiveRenderType = emissiveRenderType;
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
