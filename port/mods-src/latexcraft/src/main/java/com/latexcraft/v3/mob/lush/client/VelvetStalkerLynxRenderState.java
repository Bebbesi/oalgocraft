package com.latexcraft.v3.mob.lush.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:v3_velvet_stalker_lynx}.
 */
public final class VelvetStalkerLynxRenderState extends LivingEntityRenderState {
    public boolean stalking;
    /** Normalized feline ambush stalk charge in {@code [0..1]}. */
    public float pounceCharge;
    public float pounceProgress;
    public float attackProgress;
}
