package com.latexcraft.v2.mob.v3.boss.client;

import com.latexcraft.v2.mob.v3.boss.AbyssalTentacleSovereignEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for Boss 1 {@code latexcraft:abyssal_tentacle_sovereign}.
 *
 * <p>Bakes {@link AbyssalTentacleSovereignModel} from {@link AbyssalTentacleSovereignModel#LAYER_LOCATION}
 * and attaches a Bliss-calibrated emissive {@link EyesLayer} illuminating the rose-crystal crown
 * horns, eldritch sternum core, 3 sovereign helm eyes, and bioluminescent tentacle nodes.
 */
public final class AbyssalTentacleSovereignRenderer
        extends MobRenderer<
                AbyssalTentacleSovereignEntity,
                AbyssalTentacleSovereignRenderState,
                AbyssalTentacleSovereignModel> {

    public static final Identifier TEXTURE = AbyssalTentacleSovereignModel.TEXTURE;
    public static final Identifier EMISSIVE_TEXTURE = AbyssalTentacleSovereignModel.EMISSIVE_TEXTURE;

    private static final RenderType EMISSIVE_RENDER_TYPE = RenderTypes.eyes(EMISSIVE_TEXTURE);

    public AbyssalTentacleSovereignRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new AbyssalTentacleSovereignModel(context.bakeLayer(AbyssalTentacleSovereignModel.LAYER_LOCATION)),
                1.25F
        );
        this.addLayer(new EyesLayer<>(this) {
            @Override
            public RenderType renderType() {
                return EMISSIVE_RENDER_TYPE;
            }
        });
    }

    @Override
    public AbyssalTentacleSovereignRenderState createRenderState() {
        return new AbyssalTentacleSovereignRenderState();
    }

    @Override
    public void extractRenderState(
            AbyssalTentacleSovereignEntity entity,
            AbyssalTentacleSovereignRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.phase2Enraged = entity.isPhase2Enraged();
        state.vortexActive = entity.isVortexActive();
        state.windupProgress = entity.getWindupProgress();
        state.slamProgress = entity.getSlamProgress(partialTick);
        state.pulseProgress = entity.getPulseProgress(partialTick);
        state.shockwaveProgress = entity.getShockwaveProgress(partialTick);
        state.roarProgress = entity.getRoarProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(AbyssalTentacleSovereignRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(AbyssalTentacleSovereignEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int bossGlow = entity.isPhase2Enraged() ? 10 : 6;
        return Math.max(base, bossGlow);
    }
}
