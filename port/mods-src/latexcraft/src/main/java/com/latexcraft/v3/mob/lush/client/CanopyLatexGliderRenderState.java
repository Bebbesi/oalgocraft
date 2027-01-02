package com.latexcraft.v3.mob.lush.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:v3_canopy_latex_glider}.
 */
public final class CanopyLatexGliderRenderState extends LivingEntityRenderState {
    /** Smooth aerial banking roll in radians ({@code [-0.60..0.60]}). */
    public float bankRoll;
    public boolean gliding;
    public boolean swooping;
    public float swoopProgress;
}
