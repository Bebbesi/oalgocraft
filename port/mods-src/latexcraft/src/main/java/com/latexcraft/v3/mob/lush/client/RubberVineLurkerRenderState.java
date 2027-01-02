package com.latexcraft.v3.mob.lush.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:v3_rubber_vine_lurker}.
 */
public final class RubberVineLurkerRenderState extends LivingEntityRenderState {
    public boolean camouflaged;
    /** Normalized pull-lash telegraph coil charge in {@code [0..1]}. */
    public float lashCharge;
    public float lashProgress;
    public float attackProgress;
}
