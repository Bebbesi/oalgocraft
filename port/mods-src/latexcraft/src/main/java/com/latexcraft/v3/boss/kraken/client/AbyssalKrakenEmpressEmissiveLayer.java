package com.latexcraft.v3.boss.kraken.client;

import com.latexcraft.v3.boss.kraken.KrakenEmpressMath;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.resources.Identifier;
import net.minecraft.util.ARGB;
import net.minecraft.util.LightCoordsUtil;
import net.minecraft.util.Mth;

/**
 * Vivid pulsing cyan-violet bioluminescent emissive overlay for Giant Boss #3
 * ({@code latexcraft:v3_abyssal_kraken_empress}).
 *
 * <p>Uses a Bliss-safe calibrated emissive atlas ({@code maxRGB <= 232, maxLum <= 210}) modulated
 * smoothly in real time between electric neon cyan ({@code #5EF6FF}) and abyssal imperial violet
 * ({@code #CE72FF}), surging brightly during Phase 2/3, Windups, Whirlpool, and Deep-Trench Tempest.
 * Zero per-frame allocations.
 */
public final class AbyssalKrakenEmpressEmissiveLayer
        extends RenderLayer<AbyssalKrakenEmpressRenderState, AbyssalKrakenEmpressModel> {

    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + KrakenEmpressMath.ENTITY_ID + "_emissive.png");

    private final RenderType emissiveRenderType;

    public AbyssalKrakenEmpressEmissiveLayer(
            RenderLayerParent<AbyssalKrakenEmpressRenderState, AbyssalKrakenEmpressModel> parent) {
        super(parent);
        this.emissiveRenderType = RenderTypes.entityTranslucentEmissive(EMISSIVE_TEXTURE);
    }

    @Override
    public void submit(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            int packedLight,
            AbyssalKrakenEmpressRenderState state,
            float yRot,
            float xRot) {
        if (state.isInvisible) {
            return;
        }
        int tintArgb = computePulsingCyanVioletTint(
                state.biolumPulse,
                state.phase,
                state.tempestActive || state.whirlpoolActive || state.windupProgress > 0.1F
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
                state.outlineColor
        );
    }

    /** Computes smooth cyan <-> violet pulsing ARGB tint without exceeding Bliss bloom limits. */
    public static int computePulsingCyanVioletTint(float pulse01, int phase, boolean surging) {
        float t = Float.isFinite(pulse01) ? Math.clamp(pulse01, 0.0F, 1.0F) : 0.5F;
        // Blend between bright neon cyan (160, 245, 255) and luminous abyssal violet (235, 165, 255)
        int r = Math.clamp(Math.round(Mth.lerp(t, 160.0F, 235.0F)), 0, 255);
        int g = Math.clamp(Math.round(Mth.lerp(t, 245.0F, 165.0F)), 0, 255);
        int b = 255;
        float baseAlpha = surging ? 0.96F : (0.78F + (Math.clamp(phase, 1, 3) - 1) * 0.07F);
        int a = Math.clamp(Math.round((baseAlpha + 0.08F * t) * 255.0F), 160, 255);
        return ARGB.color(a, r, g, b);
    }
}
