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
    public float scannerPulse;
}
