package com.latexcraft.v2.entity.prowler.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:latex_prowler}.
 */
public class LatexProwlerRenderState extends LivingEntityRenderState {
    public boolean stalking;
    /** Normalized stealth-stalk telegraph coil tension in {@code [0..1]}. */
    public float stalkCharge;
    public float pounceProgress;
    public float attackProgress;
}
