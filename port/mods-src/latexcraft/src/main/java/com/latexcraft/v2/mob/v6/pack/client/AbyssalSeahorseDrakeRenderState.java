package com.latexcraft.v2.mob.v6.pack.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:abyssal_seahorse_drake}.
 */
public class AbyssalSeahorseDrakeRenderState extends LivingEntityRenderState {
    public boolean inLiquid;
    /** Normalized horizontal swim speed in {@code [0..2]}. */
    public float swimSpeed;
    /** Smooth vertical glide pitch in {@code [-0.55..0.55]}. */
    public float verticalPitch;
    /** Normalized bioluminescent dorsal crest flare in {@code [0..1]}. */
    public float crestFlare;
    /** Normalized tidal surge lunge progress in {@code [0..1]}. */
    public float surgeProgress;
}
