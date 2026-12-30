package com.latexcraft.v2.mob.v6.boss.client;

import com.latexcraft.v2.mob.v6.boss.PrismaticGeodeMatriarchEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 {@link MobRenderer} for Boss 8 {@code latexcraft:prismatic_geode_matriarch}. */
public final class PrismaticGeodeMatriarchRenderer
        extends MobRenderer<
                PrismaticGeodeMatriarchEntity,
                PrismaticGeodeMatriarchRenderState,
                PrismaticGeodeMatriarchModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v6/" + PrismaticGeodeMatriarchEntity.ENTITY_ID + ".png");

    public PrismaticGeodeMatriarchRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new PrismaticGeodeMatriarchModel(
                        context.bakeLayer(PrismaticGeodeMatriarchModel.LAYER_LOCATION)),
                1.35F);
        this.addLayer(new PrismaticGeodeMatriarchEmissiveLayer(this));
    }

    @Override
    public PrismaticGeodeMatriarchRenderState createRenderState() {
        return new PrismaticGeodeMatriarchRenderState();
    }

    @Override
    public void extractRenderState(
            PrismaticGeodeMatriarchEntity entity,
            PrismaticGeodeMatriarchRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.phase2Ascendant = entity.isPhase2Ascendant();
        state.beamTelegraphing = entity.isBeamTelegraphing();
        state.windupProgress = entity.getWindupProgress();
        state.spikeProgress = entity.getSpikeProgress(partialTick);
        state.beamProgress = entity.getBeamProgress(partialTick);
        state.novaProgress = entity.getNovaProgress(partialTick);
        state.roarProgress = entity.getRoarProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(PrismaticGeodeMatriarchRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(PrismaticGeodeMatriarchEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int bossGlow = entity.isPhase2Ascendant() ? 13 : 9;
        return Math.max(base, bossGlow);
    }
}
