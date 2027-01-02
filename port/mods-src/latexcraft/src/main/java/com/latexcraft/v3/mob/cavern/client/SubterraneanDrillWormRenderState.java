package com.latexcraft.v3.mob.cavern.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:v3_subterranean_drill_worm}.
 */
public final class SubterraneanDrillWormRenderState extends LivingEntityRenderState {
    /** Normalized rotary drill speed in {@code [0.2..1.0]}. */
    public float drillRpm = 0.40F;
    /** Burrow phase: {@code 0=SURFACE, 1=DIVING, 2=SUBTERRANEAN, 3=EMERGING}. */
    public int burrowState;
    public float breachProgress;
    public float biteProgress;
}
