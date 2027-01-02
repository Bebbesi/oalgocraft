package com.latexcraft.v3.mob.aqua.predators.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:v3_radiant_sea_serpent}.
 */
public class RadiantSeaSerpentRenderState extends LivingEntityRenderState {
    public boolean inLiquid;
    public boolean shockActive;
    /** Normalized horizontal swim speed in {@code [0..2]}. */
    public float swimSpeed;
    /** Smooth vertical swim pitch in {@code [-0.55..0.55]}. */
    public float verticalPitch;
    /** Bio-electric shock-coil charge in {@code [0..1]}. */
    public float coilCharge;
    /** Active shock-coil discharge animation progress in {@code [0..1]}. */
    public float shockProgress;
    /** Serpentine fang bite progress in {@code [0..1]}. */
    public float biteProgress;
}
