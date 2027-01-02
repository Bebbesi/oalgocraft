package com.latexcraft.v3.mob.aqua.pelagic.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:v3_phantom_comb_jelly}.
 */
public class PhantomCombJellyV3RenderState extends LivingEntityRenderState {
    /** True when submerged in water, liquid latex, or liquid goo. */
    public boolean inLiquid;
    /** True when startled/hurt, accelerating rainbow-cyan comb cilia ripple cadence. */
    public boolean startled;
    /** Horizontal drift magnitude scaling oral-lobe flutter and trailing tentilla lag. */
    public float driftSpeed;
    /** Gentle forward/back pitch tilt in radians. */
    public float tiltX;
    /** Gentle lateral roll tilt in radians. */
    public float tiltZ;
}
