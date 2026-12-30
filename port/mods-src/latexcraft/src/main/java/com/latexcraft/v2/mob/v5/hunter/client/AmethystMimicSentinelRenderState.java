package com.latexcraft.v2.mob.v5.hunter.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:amethyst_mimic_sentinel}.
 */
public class AmethystMimicSentinelRenderState extends LivingEntityRenderState {

    /** Arcane pulse shard-convergence progress in {@code [0..1]}. */
    public float pulseChargeProgress;

    /** Arcane pulse discharge recoil progress in {@code [0..1]}. */
    public float pulseFlashProgress;
}
