package com.latexcraft.v3.boss.kraken.client;

import com.latexcraft.v3.boss.kraken.AbyssalKrakenEmpressEntity;
import com.latexcraft.v3.boss.kraken.KrakenEmpressMath;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 {@link MobRenderer} for Giant Boss #3 {@code latexcraft:v3_abyssal_kraken_empress}. */
public final class AbyssalKrakenEmpressRenderer
        extends MobRenderer<
                AbyssalKrakenEmpressEntity,
                AbyssalKrakenEmpressRenderState,
                AbyssalKrakenEmpressModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + KrakenEmpressMath.ENTITY_ID + ".png");

    public AbyssalKrakenEmpressRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new AbyssalKrakenEmpressModel(context.bakeLayer(AbyssalKrakenEmpressModel.LAYER_LOCATION)),
                2.20F);
        this.addLayer(new AbyssalKrakenEmpressEmissiveLayer(this));
    }

    @Override
    public AbyssalKrakenEmpressRenderState createRenderState() {
        return new AbyssalKrakenEmpressRenderState();
    }

    @Override
    public void extractRenderState(
            AbyssalKrakenEmpressEntity entity,
            AbyssalKrakenEmpressRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        int phase = entity.getBossPhase();
        boolean surging = entity.isTempestActive()
                || entity.isWhirlpoolActive()
                || entity.getWindupProgress() > 0.1F;
        state.phase = phase;
        state.inLiquid = entity.isSyncedInLiquid();
        state.whirlpoolActive = entity.isWhirlpoolActive();
        state.tempestActive = entity.isTempestActive();
        state.windupProgress = entity.getWindupProgress();
        state.lashProgress = entity.getLashProgress(partialTick);
        state.inkWaveProgress = entity.getInkWaveProgress(partialTick);
        state.orbBarrageProgress = entity.getOrbBarrageProgress(partialTick);
        state.roarProgress = entity.getRoarProgress(partialTick);
        state.biolumPulse = KrakenEmpressMath.computeBiolumPulse(state.ageInTicks, phase, surging);
    }

    @Override
    public Identifier getTextureLocation(AbyssalKrakenEmpressRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(AbyssalKrakenEmpressEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int phaseGlow = entity.isTempestActive()
                ? 15
                : (entity.getBossPhase() >= KrakenEmpressMath.PHASE_3 ? 13 : (entity.getBossPhase() == KrakenEmpressMath.PHASE_2 ? 11 : 9));
        return Math.max(base, phaseGlow);
    }
}
