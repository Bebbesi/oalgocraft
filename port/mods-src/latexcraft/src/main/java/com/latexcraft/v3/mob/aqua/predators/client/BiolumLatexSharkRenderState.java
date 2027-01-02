package com.latexcraft.v3.mob.aqua.predators.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:v3_biolum_latex_shark}.
 */
public class BiolumLatexSharkRenderState extends LivingEntityRenderState {
    public boolean inLiquid;
    public boolean darting;
    /** Normalized horizontal swim speed in {@code [0..2]}. */
    public float swimSpeed;
    /** Smooth vertical swim pitch in {@code [-0.55..0.55]}. */
    public float verticalPitch;
    /** Hydrodynamic turn banking roll in {@code [-0.55..0.55]}. */
    public float bankRoll;
    /** Neon-cyan dorsal/gill stripe charge in {@code [0..1]}. */
    public float stripeCharge;
    /** Normalized shark bite snap progress in {@code [0..1]}. */
    public float biteProgress;
}
