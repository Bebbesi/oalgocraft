package com.latexcraft.v3.mob.aqua.pelagic.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:v3_luminous_manta_ray}.
 */
public class LuminousMantaRayV3RenderState extends LivingEntityRenderState {
    /** True when submerged in water, liquid latex, or liquid goo. */
    public boolean inLiquid;
    /** Horizontal glide speed scaling wingbeat frequency and amplitude. */
    public float swimSpeed;
    /** Pitch angle in radians derived from vertical glide velocity. */
    public float verticalPitch;
    /** Banking roll angle in radians during curved turns. */
    public float bankRoll;
    /** Normalized {@code [0..1]} defensive tail-lash animation progress. */
    public float tailLashProgress;
    /** True when defensively provoked after being attacked. */
    public boolean provoked;
}
