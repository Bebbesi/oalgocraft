package com.latexcraft.v2.mob.v8.boss.client;

import com.latexcraft.v2.mob.v8.boss.VelvetAbyssHydraQueenEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 {@link MobRenderer} for Boss 10 {@code latexcraft:velvet_abyss_hydra_queen}. */
public final class VelvetAbyssHydraQueenRenderer
        extends MobRenderer<
                VelvetAbyssHydraQueenEntity,
                VelvetAbyssHydraQueenRenderState,
                VelvetAbyssHydraQueenModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v8/" + VelvetAbyssHydraQueenEntity.ENTITY_ID + ".png");

    public VelvetAbyssHydraQueenRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new VelvetAbyssHydraQueenModel(context.bakeLayer(VelvetAbyssHydraQueenModel.LAYER_LOCATION)),
                1.80F);
        this.addLayer(new VelvetAbyssHydraQueenEmissiveLayer(this));
    }

    @Override
    public VelvetAbyssHydraQueenRenderState createRenderState() {
        return new VelvetAbyssHydraQueenRenderState();
    }

    @Override
    public void extractRenderState(
            VelvetAbyssHydraQueenEntity entity,
            VelvetAbyssHydraQueenRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.phase2Awakened = entity.isPhase2Awakened();
        state.breathActive = entity.isBreathActive();
        state.inLiquid = entity.isSyncedInLiquid();
        state.windupProgress = entity.getWindupProgress();
        state.leftBiteProgress = entity.getLeftBiteProgress(partialTick);
        state.centerBiteProgress = entity.getCenterBiteProgress(partialTick);
        state.rightBiteProgress = entity.getRightBiteProgress(partialTick);
        state.tendrilNovaProgress = entity.getTendrilNovaProgress(partialTick);
        state.tidalSurgeProgress = entity.getTidalSurgeProgress(partialTick);
        state.roarProgress = entity.getRoarProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(VelvetAbyssHydraQueenRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(VelvetAbyssHydraQueenEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int bossGlow = entity.isPhase2Awakened() || entity.isBreathActive() || entity.getWindupProgress() > 0.1F
                ? 12 : 7;
        return Math.max(base, bossGlow);
    }
}
