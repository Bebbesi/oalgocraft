package com.latexcraft.v3.mob.aqua.predators.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:v3_abyssal_angler_eel}.
 */
public class AbyssalAnglerEelRenderState extends LivingEntityRenderState {
    public boolean inLiquid;
    public boolean lunging;
    /** Normalized horizontal swim speed in {@code [0..2]}. */
    public float swimSpeed;
    /** Smooth vertical swim pitch in {@code [-0.55..0.55]}. */
    public float verticalPitch;
    /** Synced glowing esca lure flicker intensity in {@code [0..1]}. */
    public float lureFlicker;
    /** Normalized snapping jaw bite progress in {@code [0..1]}. */
    public float jawSnapProgress;
}
