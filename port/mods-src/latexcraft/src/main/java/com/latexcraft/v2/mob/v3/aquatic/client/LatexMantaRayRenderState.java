package com.latexcraft.v2.mob.v3.aquatic.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:latex_manta_ray}.
 */
public class LatexMantaRayRenderState extends LivingEntityRenderState {
    /** True when submerged in water, liquid latex, or liquid goo. */
    public boolean inLiquid;
    /** Horizontal glide speed used to drive travelling-wave wing cadence. */
    public float swimSpeed;
    /** Pitch angle in radians derived from vertical glide velocity. */
    public float verticalPitch;
    /** Banking roll angle in radians during curved turns. */
    public float bankRoll;
    /** Normalized {@code [0..1]} whip-tail attack lash progress. */
    public float tailWhipProgress;
}
