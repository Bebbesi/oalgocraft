package com.latexcraft.v3.mob.aqua.pelagic.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:v3_neon_jellyfish_drifter}.
 */
public class NeonJellyfishDrifterV3RenderState extends LivingEntityRenderState {
    /** True when submerged in water, liquid latex, or liquid goo. */
    public boolean inLiquid;
    /** Bell propulsion pulse intensity in {@code [0.25..1.45]}. */
    public float pulseIntensity = 0.75F;
    /** Normalized {@code [0..1]} defensive sting flare progress. */
    public float stingProgress;
    /** True while actively pulsing defensively after being attacked. */
    public boolean defensiveGlow;
    /** Horizontal drift magnitude driving trailing tendril wave lag. */
    public float driftSpeed;
    /** Gentle bell forward/back pitch tilt in radians. */
    public float tiltX;
    /** Gentle bell lateral roll tilt in radians. */
    public float tiltZ;
}
