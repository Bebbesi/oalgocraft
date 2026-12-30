package com.latexcraft.v2.mob.v6.pack.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:crystal_mantis_stalker}.
 */
public class CrystalMantisStalkerRenderState extends LivingEntityRenderState {
    /** Normalized prismatic scythe leap-charge telegraph in {@code [0..1]}. */
    public float leapCharge;
    /** Normalized twin scythe cleave progress in {@code [0..1]}. */
    public float slashProgress;
}
