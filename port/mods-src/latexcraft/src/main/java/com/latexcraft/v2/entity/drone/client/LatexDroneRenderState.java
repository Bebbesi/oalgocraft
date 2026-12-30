package com.latexcraft.v2.entity.drone.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * Client-only render state for {@code latexcraft:latex_drone}, carrying containment lunge progress
 * and glowing visor scanner alert/charge state into {@link LatexDroneRenderer}.
 */
public class LatexDroneRenderState extends LivingEntityRenderState {
    public float attackProgress;
    public boolean scannerAlert;
    public boolean spitCharging;
    /** Normalized pressurized restraint-goo spit telegraph charge in {@code [0..1]}. */
    public float spitChargeProgress;
    public float scannerPulse;
}
