package com.latexcraft.v3.boss.goomother.client;

import com.latexcraft.v3.boss.goomother.PrimordialGooMotherEntity;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for Giant Boss #6 — <b>The Primordial Goo-Mother Hive</b>
 * ({@code latexcraft:v3_primordial_goomother}).
 *
 * <p>Scales the 47-bone {@link PrimordialGooMotherModel} by {@value #RENDER_SCALE}x to command an
 * immense ~6-block subterranean silhouette and attaches {@link PrimordialGooMotherEmissiveLayer}
 * for smooth magenta-cyan bioluminescent pulsing.
 */
public final class PrimordialGooMotherRenderer
        extends MobRenderer<
                PrimordialGooMotherEntity,
                PrimordialGooMotherRenderState,
                PrimordialGooMotherModel> {

    /** 2.0x render scale turns our 47px-tall carapace &amp; crown into a true ~5.9-block cavern titan! */
    public static final float RENDER_SCALE = 2.0F;
    public static final float SHADOW_RADIUS = 2.6F;

    public static final Identifier TEXTURE = PrimordialGooMotherModel.TEXTURE;
    public static final Identifier EMISSIVE_TEXTURE = PrimordialGooMotherModel.EMISSIVE_TEXTURE;

    public PrimordialGooMotherRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new PrimordialGooMotherModel(context.bakeLayer(PrimordialGooMotherModel.LAYER_LOCATION)),
                SHADOW_RADIUS
        );
        this.addLayer(new PrimordialGooMotherEmissiveLayer(this));
    }

    @Override
    public PrimordialGooMotherRenderState createRenderState() {
        return new PrimordialGooMotherRenderState();
    }

    @Override
    public void extractRenderState(
            PrimordialGooMotherEntity entity,
            PrimordialGooMotherRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.phaseIndex = entity.getPhaseIndex();
        state.windupProgress = entity.getWindupProgress();
        state.eruptionProgress = entity.getEruptionProgress(partialTick);
        state.floodwaveProgress = entity.getFloodwaveProgress(partialTick);
        state.broodPodProgress = entity.getBroodPodProgress(partialTick);
        state.sporeRainProgress = entity.getSporeRainProgress(partialTick);
        state.roarProgress = entity.getRoarProgress(partialTick);
        state.gravityPullActive = entity.isGravityPullActive();
        state.rampageActive = entity.isRampageActive();
    }

    @Override
    protected void scale(PrimordialGooMotherRenderState state, PoseStack poseStack) {
        float rageSwell = state.rampageActive ? 1.05F : 1.0F;
        float s = RENDER_SCALE * rageSwell;
        poseStack.scale(s, s, s);
    }

    @Override
    public Identifier getTextureLocation(PrimordialGooMotherRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(PrimordialGooMotherEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int glow = entity.isGravityPullActive() || entity.isRampageActive()
                ? 13
                : (entity.getPhaseIndex() >= 3 ? 12 : (entity.getPhaseIndex() == 2 ? 10 : 7));
        return Math.max(base, glow);
    }
}
