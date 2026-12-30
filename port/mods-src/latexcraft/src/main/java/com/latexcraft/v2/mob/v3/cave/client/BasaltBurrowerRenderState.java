package com.latexcraft.v2.mob.v3.cave.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:basalt_burrower}.
 */
public class BasaltBurrowerRenderState extends LivingEntityRenderState {
    public boolean drilling;
    /** Normalized mandible drill-rev charge in {@code [0..1]}. */
    public float drillCharge;
    /** Normalized active drill-lunge progress in {@code [0..1]}. */
    public float lungeProgress;
    /** Normalized melee mandible snap progress in {@code [0..1]}. */
    public float biteProgress;
}
