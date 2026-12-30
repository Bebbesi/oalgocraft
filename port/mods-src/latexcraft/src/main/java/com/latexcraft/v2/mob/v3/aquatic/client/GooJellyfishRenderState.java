package com.latexcraft.v2.mob.v3.aquatic.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:goo_jellyfish}.
 */
public class GooJellyfishRenderState extends LivingEntityRenderState {
    /** True when suspended in water, liquid latex, or liquid goo. */
    public boolean inLiquid;
    /** Bell contraction intensity multiplier in {@code [0.2..1.5]}. */
    public float pulseIntensity = 0.75F;
    /** Horizontal drift magnitude driving trailing tentacle lag. */
    public float driftSpeed;
    /** Normalized {@code [0..1]} sting-pulse attack progress. */
    public float stingProgress;
    /** Gentle forward/backward bell pitch tilt derived from drift velocity. */
    public float tiltX;
    /** Gentle lateral bell roll tilt derived from drift velocity. */
    public float tiltZ;
}
