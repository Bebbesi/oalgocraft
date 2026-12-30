package com.latexcraft.v2.mob.v3.cave.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:cavern_spore_stalker}.
 */
public class CavernSporeStalkerRenderState extends LivingEntityRenderState {
    /** Normalized spore-cloud burst windup tension in {@code [0..1]}. */
    public float burstCharge;
    /** Normalized active spore-cloud burst progress in {@code [0..1]}. */
    public float burstProgress;
    /** Normalized elongated claw slash progress in {@code [0..1]}. */
    public float slashProgress;
}
