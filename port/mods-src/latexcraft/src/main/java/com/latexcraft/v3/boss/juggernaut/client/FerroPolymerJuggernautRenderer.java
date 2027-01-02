package com.latexcraft.v3.boss.juggernaut.client;

import com.latexcraft.v3.boss.juggernaut.FerroJuggernautMath;
import com.latexcraft.v3.boss.juggernaut.FerroPolymerJuggernautEntity;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for Giant Boss #4 {@code latexcraft:v3_ferro_juggernaut}, rendering
 * the colossal 5.5-block industrial mech chassis with its cached Bliss-safe emissive vents/reactor
 * overlay.
 */
public final class FerroPolymerJuggernautRenderer
        extends MobRenderer<
                FerroPolymerJuggernautEntity,
                FerroPolymerJuggernautRenderState,
                FerroPolymerJuggernautModel> {

    public static final Identifier TEXTURE = FerroPolymerJuggernautModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = FerroPolymerJuggernautModel.EMISSIVE_TEXTURE_LOCATION;

    public FerroPolymerJuggernautRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new FerroPolymerJuggernautModel(context.bakeLayer(FerroPolymerJuggernautModel.LAYER_LOCATION)),
                1.85F);
        this.addLayer(new FerroPolymerJuggernautEmissiveLayer(this));
    }

    @Override
    public FerroPolymerJuggernautRenderState createRenderState() {
        return new FerroPolymerJuggernautRenderState();
    }

    @Override
    public void extractRenderState(
            FerroPolymerJuggernautEntity entity,
            FerroPolymerJuggernautRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.bossPhase = entity.getBossPhase();
        state.shieldingStance = entity.isShieldingStance();
        state.pilebunkerCharging = entity.isPilebunkerCharging();
        state.overdriveVenting = entity.isOverdriveVenting();
        state.windupProgress = entity.getWindupProgress();
        state.stompProgress = entity.getStompProgress(partialTick);
        state.chargeProgress = entity.getChargeProgress(partialTick);
        state.cannonProgress = entity.getCannonProgress(partialTick);
        state.overdriveProgress = entity.getOverdriveProgress(partialTick);
        state.phaseRoarProgress = entity.getPhaseRoarProgress(partialTick);
    }

    @Override
    protected void scale(FerroPolymerJuggernautRenderState state, PoseStack poseStack) {
        float s = FerroPolymerJuggernautModel.RENDER_SCALE;
        poseStack.scale(s, s, s);
    }

    @Override
    public Identifier getTextureLocation(FerroPolymerJuggernautRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(FerroPolymerJuggernautEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int bossGlow = entity.isOverdriveVenting()
                ? 14
                : (entity.getBossPhase() >= FerroJuggernautMath.PHASE_3
                        ? 12
                        : (entity.getBossPhase() >= FerroJuggernautMath.PHASE_2 ? 10 : 8));
        return Math.max(base, bossGlow);
    }
}
