package com.latexcraft.v2.entity.swooper.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:goo_swooper}.
 */
public class GooSwooperRenderState extends LivingEntityRenderState {
    public boolean diving;
    /** Normalized pre-dive shriek hover flare telegraph in {@code [0..1]}. */
    public float diveWindupProgress;
    public float strikeProgress;
    public float verticalPitch;
    /** Dynamic banking roll angle (radians) driven by aerial turn inertia and lateral velocity. */
    public float bankRoll;
}
