package com.latexcraft.v2.mob.v5.hunter.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:obsidian_sky_wyvern}.
 */
public class ObsidianSkyWyvernRenderState extends LivingEntityRenderState {

    /** Pre-dive flare wind-up progress in {@code [0..1]}. */
    public float diveChargeProgress;

    /** {@code true} during high-speed peregrine swoop dive. */
    public boolean diving;

    /** Banking roll angle in radians during circling orbit. */
    public float bankRoll;
}
