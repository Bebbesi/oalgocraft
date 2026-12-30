package com.latexcraft.v2.mob.v6.pack.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:velvet_tentacle_mimic}.
 */
public class VelvetTentacleMimicRenderState extends LivingEntityRenderState {
    /** {@code 0.0} when disguised as a dormant velvet bud; {@code 1.0} when fully unfurled. */
    public float unfurlRatio;
    /** Normalized whipping tendril lash progress in {@code [0..1]}. */
    public float lashProgress;
}
