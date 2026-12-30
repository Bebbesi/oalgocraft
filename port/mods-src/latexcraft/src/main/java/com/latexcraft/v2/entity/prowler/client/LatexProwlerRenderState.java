package com.latexcraft.v2.entity.prowler.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:latex_prowler}.
 */
public class LatexProwlerRenderState extends LivingEntityRenderState {
    public boolean stalking;
    public float pounceProgress;
    public float attackProgress;
}
