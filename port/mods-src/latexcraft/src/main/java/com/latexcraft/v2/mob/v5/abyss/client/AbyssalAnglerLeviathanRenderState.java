package com.latexcraft.v2.mob.v5.abyss.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:abyssal_angler_leviathan}.
 */
public class AbyssalAnglerLeviathanRenderState extends LivingEntityRenderState {
    public boolean inLiquid;
    /** Normalized horizontal swim speed in {@code [0..2]}. */
    public float swimSpeed;
    /** Smooth vertical swim pitch in {@code [-0.55..0.55]}. */
    public float verticalPitch;
    /** Normalized lantern-lure flare intensity in {@code [0..1]}. */
    public float lureFlare;
    /** Normalized snapping fanged jaw bite progress in {@code [0..1]}. */
    public float jawSnapProgress;
}
