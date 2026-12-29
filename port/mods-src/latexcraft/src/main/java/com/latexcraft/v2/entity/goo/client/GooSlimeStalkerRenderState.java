package com.latexcraft.v2.entity.goo.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:goo_slime_stalker}.
 */
public class GooSlimeStalkerRenderState extends LivingEntityRenderState {
    /** Normalized attack/pounce lunge progress in {@code [0..1]}. */
    public float attackLungeProgress;

    /** True while the stalker is airborne during a forward leap-pounce. */
    public boolean isLeaping;
}
