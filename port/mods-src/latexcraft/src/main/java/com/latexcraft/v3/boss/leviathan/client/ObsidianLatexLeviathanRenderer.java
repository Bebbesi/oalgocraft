package com.latexcraft.v3.boss.leviathan.client;

import com.latexcraft.v3.boss.leviathan.ObsidianLatexLeviathanEntity;
import com.latexcraft.v3.boss.leviathan.ObsidianLeviathanIds;
import com.latexcraft.v3.boss.leviathan.ObsidianLeviathanMath;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for Giant Boss #1 ({@code latexcraft:v3_obsidian_leviathan}).
 *
 * <p>Vanilla {@code LivingEntityRenderer} automatically applies the entity's {@code 3.2x}
 * {@code Attributes.SCALE} to both geometry and shadow radius ({@code 0.75F * 3.2 = 2.40} blocks).
 */
public final class ObsidianLatexLeviathanRenderer
        extends MobRenderer<
                ObsidianLatexLeviathanEntity,
                ObsidianLatexLeviathanRenderState,
                ObsidianLatexLeviathanModel> {

    public static final Identifier TEXTURE = ObsidianLeviathanIds.id(
            "textures/entity/v3/" + ObsidianLeviathanIds.ENTITY_ID + ".png");

    public ObsidianLatexLeviathanRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new ObsidianLatexLeviathanModel(context.bakeLayer(ObsidianLatexLeviathanModel.LAYER_LOCATION)),
                0.75F
        );
        this.addLayer(new ObsidianLatexLeviathanEmissiveLayer(this));
    }

    @Override
    public ObsidianLatexLeviathanRenderState createRenderState() {
        return new ObsidianLatexLeviathanRenderState();
    }

    @Override
    public void extractRenderState(
            ObsidianLatexLeviathanEntity entity,
            ObsidianLatexLeviathanRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.bossPhase = entity.getBossPhase();
        state.attackState = entity.getAttackState();
        state.windupProgress = entity.getWindupProgress();
        state.breathActive = entity.isBreathActive();
        state.geyserSlamProgress = entity.getGeyserSlamProgress(partialTick);
        state.coilSweepProgress = entity.getCoilSweepProgress(partialTick);
        state.breathWaveProgress = entity.getBreathWaveProgress(partialTick);
        state.shardRingProgress = entity.getShardRingProgress(partialTick);
        state.eruptionProgress = entity.getEruptionProgress(partialTick);
        state.roarProgress = entity.getRoarProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(ObsidianLatexLeviathanRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(ObsidianLatexLeviathanEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int phase = entity.getBossPhase();
        int volcanicGlow = phase >= ObsidianLeviathanMath.PHASE_3_CALDERA_FURY ? 14
                : (phase >= ObsidianLeviathanMath.PHASE_2_PRESSURIZED_BREATH || entity.getWindupProgress() > 0.1F
                        ? 11 : 8);
        return Math.max(base, volcanicGlow);
    }
}
