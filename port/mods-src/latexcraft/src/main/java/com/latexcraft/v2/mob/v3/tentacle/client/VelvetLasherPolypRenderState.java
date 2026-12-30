package com.latexcraft.v2.mob.v3.tentacle.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:velvet_lasher_polyp}.
 */
public class VelvetLasherPolypRenderState extends LivingEntityRenderState {

    /** {@code true} when dormant/coiled in ambush bud posture. */
    public boolean coiled;

    /** Whip-lash wind-up telegraph progress in {@code [0..1]}. */
    public float lashChargeProgress;

    /** Active explosive whip-strike progress in {@code [0..1]}. */
    public float lashStrikeProgress;
}
