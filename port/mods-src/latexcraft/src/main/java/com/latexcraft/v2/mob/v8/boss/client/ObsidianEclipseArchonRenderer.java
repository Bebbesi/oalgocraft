package com.latexcraft.v2.mob.v8.boss.client;

import com.latexcraft.v2.mob.v8.boss.ObsidianEclipseArchonEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 {@link MobRenderer} for Boss 9 {@code latexcraft:obsidian_eclipse_archon}. */
public final class ObsidianEclipseArchonRenderer
        extends MobRenderer<
                ObsidianEclipseArchonEntity,
                ObsidianEclipseArchonRenderState,
                ObsidianEclipseArchonModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v8/" + ObsidianEclipseArchonEntity.ENTITY_ID + ".png");

    public ObsidianEclipseArchonRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new ObsidianEclipseArchonModel(context.bakeLayer(ObsidianEclipseArchonModel.LAYER_LOCATION)),
                1.35F);
        this.addLayer(new ObsidianEclipseArchonEmissiveLayer(this));
    }

    @Override
    public ObsidianEclipseArchonRenderState createRenderState() {
        return new ObsidianEclipseArchonRenderState();
    }

    @Override
    public void extractRenderState(
            ObsidianEclipseArchonEntity entity,
            ObsidianEclipseArchonRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.phase2Eclipse = entity.isPhase2Eclipse();
        state.vortexActive = entity.isVortexActive();
        state.windupProgress = entity.getWindupProgress();
        state.slashProgress = entity.getSlashProgress(partialTick);
        state.meteorProgress = entity.getMeteorProgress(partialTick);
        state.roarProgress = entity.getRoarProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(ObsidianEclipseArchonRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(ObsidianEclipseArchonEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int bossGlow = entity.isPhase2Eclipse() ? 13 : 8;
        return Math.max(base, bossGlow);
    }
}
