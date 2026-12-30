package com.latexcraft.v2.mob.v4.sky.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:velvet_glow_moth}.
 */
public class VelvetGlowMothRenderState extends LivingEntityRenderState {
    /** True when actively orbiting a glowing block or neon tube. */
    public boolean orbitingLight;
    /** Horizontal flight speed used to scale wingbeat frequency. */
    public float flightSpeed;
    /** Gentle body pitch derived from vertical ascent/descent. */
    public float verticalPitch;
}
