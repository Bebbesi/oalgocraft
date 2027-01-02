package com.latexcraft.v3.boss.inquisitor.client;

import com.latexcraft.v3.boss.inquisitor.ArchInquisitorBossMath;
import com.latexcraft.v3.boss.inquisitor.ArchInquisitorEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 {@link MobRenderer} for Giant Boss #2 {@code latexcraft:v3_arch_inquisitor}. */
public final class ArchInquisitorRenderer
        extends MobRenderer<ArchInquisitorEntity, ArchInquisitorRenderState, ArchInquisitorModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            ArchInquisitorBossMath.MOD_ID,
            "textures/entity/v3/" + ArchInquisitorBossMath.ENTITY_ID + ".png"
    );

    public ArchInquisitorRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new ArchInquisitorModel(context.bakeLayer(ArchInquisitorModel.LAYER_LOCATION)),
                1.35F
        );
        this.addLayer(new ArchInquisitorEmissiveLayer(this));
    }

    @Override
    public ArchInquisitorRenderState createRenderState() {
        return new ArchInquisitorRenderState();
    }

    @Override
    public void extractRenderState(
            ArchInquisitorEntity entity,
            ArchInquisitorRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.phase = entity.getBossPhase();
        state.activeAttack = entity.getActiveAttackId();
        state.windupProgress = entity.getWindupProgress();
        state.cleaveProgress = entity.getCleaveProgress(partialTick);
        state.chainsProgress = entity.getChainsProgress(partialTick);
        state.choirProgress = entity.getChoirProgress(partialTick);
        state.novaProgress = entity.getNovaProgress(partialTick);
        state.roarProgress = entity.getRoarProgress(partialTick);
        state.beamActive = entity.isJudgmentBeamActive();
    }

    @Override
    public Identifier getTextureLocation(ArchInquisitorRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(ArchInquisitorEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int bossGlow = entity.isJudgmentBeamActive() ? 14
                : (entity.getBossPhase() >= ArchInquisitorBossMath.PHASE_3 ? 12
                : (entity.getBossPhase() == ArchInquisitorBossMath.PHASE_2 ? 10 : 8));
        return Math.max(base, bossGlow);
    }
}
