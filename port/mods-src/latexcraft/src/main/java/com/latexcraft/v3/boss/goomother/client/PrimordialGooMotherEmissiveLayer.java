package com.latexcraft.v3.boss.goomother.client;

import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.resources.Identifier;
import net.minecraft.util.LightCoordsUtil;

/**
 * Pulsing magenta-cyan bioluminescent emissive {@link RenderLayer} for
 * {@code latexcraft:v3_primordial_goomother}.
 *
 * <p>Caches {@link RenderTypes#entityTranslucentEmissive(Identifier)} in its constructor (zero
 * per-frame RenderType allocations) and smoothly breathes between bioluminescent magenta and
 * abyssal cyan across all 6 brood sacs, central abyssal maw gullet, 6 clustered eyes, carapace
 * fissures, and 10 tendril nodes — accelerating in Phase 2/3, Gravity Pull, and Rampage.
 */
public final class PrimordialGooMotherEmissiveLayer
        extends RenderLayer<PrimordialGooMotherRenderState, PrimordialGooMotherModel> {

    public static final Identifier EMISSIVE_TEXTURE = PrimordialGooMotherModel.EMISSIVE_TEXTURE;

    // Soft calibrated white-tinted magenta <-> cyan pulse range (multiplies against Bliss-capped PNG!)
    public static final int MAGENTA_PULSE_RGB = 0xF5B8EC;
    public static final int CYAN_PULSE_RGB = 0xB8F0F5;

    private final RenderType emissiveRenderType;

    public PrimordialGooMotherEmissiveLayer(
            RenderLayerParent<PrimordialGooMotherRenderState, PrimordialGooMotherModel> parent
    ) {
        super(parent);
        this.emissiveRenderType = RenderTypes.entityTranslucentEmissive(EMISSIVE_TEXTURE);
    }

    @Override
    public void submit(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            int packedLight,
            PrimordialGooMotherRenderState state,
            float yRot,
            float xRot
    ) {
        if (state.isInvisible && state.isInvisibleToPlayer) {
            return;
        }
        int tintArgb = computePulsingEmissiveArgb(
                state.ageInTicks,
                state.phaseIndex,
                state.gravityPullActive,
                state.rampageActive
        );
        collector.order(1).submitModel(
                this.getParentModel(),
                state,
                poseStack,
                this.emissiveRenderType,
                LightCoordsUtil.FULL_BRIGHT,
                OverlayTexture.NO_OVERLAY,
                tintArgb,
                null,
                0
        );
    }

    /**
     * Pure-Java smooth magenta-to-cyan pulse ARGB modulator (unit-tested directly in JUnit).
     */
    public static int computePulsingEmissiveArgb(
            float ageInTicks,
            int phaseIndex,
            boolean gravityPullActive,
            boolean rampageActive
    ) {
        float safeAge = Float.isFinite(ageInTicks) ? ageInTicks : 0.0F;
        int phase = Math.clamp(phaseIndex, 1, 3);
        float speed = 0.085F + (phase - 1) * 0.035F + (rampageActive ? 0.065F : 0.0F) + (gravityPullActive ? 0.055F : 0.0F);
        float colorMix = 0.5F + 0.5F * (float) Math.sin(safeAge * speed);
        float alphaWave = 0.5F + 0.5F * (float) Math.sin(safeAge * (speed * 1.42F) + 0.85F);

        float minAlpha = (phase >= 3 || gravityPullActive || rampageActive) ? 0.82F : (phase == 2 ? 0.72F : 0.62F);
        float alpha = Math.clamp(minAlpha + (1.0F - minAlpha) * alphaWave, 0.55F, 1.0F);

        int r0 = (MAGENTA_PULSE_RGB >>> 16) & 0xFF;
        int g0 = (MAGENTA_PULSE_RGB >>> 8) & 0xFF;
        int b0 = MAGENTA_PULSE_RGB & 0xFF;
        int r1 = (CYAN_PULSE_RGB >>> 16) & 0xFF;
        int g1 = (CYAN_PULSE_RGB >>> 8) & 0xFF;
        int b1 = CYAN_PULSE_RGB & 0xFF;

        int r = Math.clamp(Math.round(r0 + (r1 - r0) * colorMix), 0, 255);
        int g = Math.clamp(Math.round(g0 + (g1 - g0) * colorMix), 0, 255);
        int b = Math.clamp(Math.round(b0 + (b1 - b0) * colorMix), 0, 255);
        int a = Math.clamp(Math.round(alpha * 255.0F), 0, 255);
        return (a << 24) | (r << 16) | (g << 8) | b;
    }
}
