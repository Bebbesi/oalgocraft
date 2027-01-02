package com.latexcraft.v3.boss.seraph.client;

import com.latexcraft.v3.boss.seraph.PrismaticSeraphEntity;
import com.latexcraft.v3.boss.seraph.PrismaticSeraphIds;
import com.latexcraft.v3.boss.seraph.PrismaticSeraphMath;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 {@link MobRenderer} for Giant Boss #5: {@code latexcraft:v3_prismatic_seraph}. */
public final class PrismaticSeraphRenderer
        extends MobRenderer<PrismaticSeraphEntity, PrismaticSeraphRenderState, PrismaticSeraphModel> {

    public static final Identifier TEXTURE =
            PrismaticSeraphIds.id("textures/entity/v3/" + PrismaticSeraphIds.ENTITY_ID + ".png");

    public PrismaticSeraphRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new PrismaticSeraphModel(context.bakeLayer(PrismaticSeraphModel.LAYER_LOCATION)),
                1.35F
        );
        this.addLayer(new PrismaticSeraphEmissiveLayer(this));
    }

    @Override
    public PrismaticSeraphRenderState createRenderState() {
        return new PrismaticSeraphRenderState();
    }

    @Override
    public void extractRenderState(
            PrismaticSeraphEntity entity,
            PrismaticSeraphRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.phase = entity.getPhase();
        state.actionState = entity.getActionState();
        state.actionProgress = entity.getActionProgress(partialTick);
        state.bankRoll = entity.getBankRoll();
        state.phaseShiftProgress = entity.getPhaseShiftProgress(partialTick);
        state.supernovaImpactProgress = entity.getSupernovaImpactProgress(partialTick);
        state.lanceStrikeProgress = entity.getLanceStrikeProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(PrismaticSeraphRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(PrismaticSeraphEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int phase = entity.getPhase();
        int bossGlow = phase >= PrismaticSeraphMath.PHASE_3 ? 15 : (phase == PrismaticSeraphMath.PHASE_2 ? 12 : 9);
        return Math.max(base, bossGlow);
    }
}
