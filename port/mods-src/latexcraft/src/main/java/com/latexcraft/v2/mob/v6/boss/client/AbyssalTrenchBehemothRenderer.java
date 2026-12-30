package com.latexcraft.v2.mob.v6.boss.client;

import com.latexcraft.v2.mob.v6.boss.AbyssalTrenchBehemothEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 {@link MobRenderer} for Boss 7 {@code latexcraft:abyssal_trench_behemoth}. */
public final class AbyssalTrenchBehemothRenderer
        extends MobRenderer<
                AbyssalTrenchBehemothEntity,
                AbyssalTrenchBehemothRenderState,
                AbyssalTrenchBehemothModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v6/" + AbyssalTrenchBehemothEntity.ENTITY_ID + ".png");

    public AbyssalTrenchBehemothRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new AbyssalTrenchBehemothModel(context.bakeLayer(AbyssalTrenchBehemothModel.LAYER_LOCATION)),
                1.65F);
        this.addLayer(new AbyssalTrenchBehemothEmissiveLayer(this));
    }

    @Override
    public AbyssalTrenchBehemothRenderState createRenderState() {
        return new AbyssalTrenchBehemothRenderState();
    }

    @Override
    public void extractRenderState(
            AbyssalTrenchBehemothEntity entity,
            AbyssalTrenchBehemothRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.phase2Hadal = entity.isPhase2Hadal();
        state.whirlpoolActive = entity.isWhirlpoolActive();
        state.inLiquid = entity.isSyncedInLiquid();
        state.windupProgress = entity.getWindupProgress();
        state.jawSnapProgress = entity.getJawSnapProgress(partialTick);
        state.inkPulseProgress = entity.getInkPulseProgress(partialTick);
        state.sonarProgress = entity.getSonarProgress(partialTick);
        state.roarProgress = entity.getRoarProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(AbyssalTrenchBehemothRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(AbyssalTrenchBehemothEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int bossGlow = entity.isPhase2Hadal() || entity.getWindupProgress() > 0.1F ? 12 : 7;
        return Math.max(base, bossGlow);
    }
}
