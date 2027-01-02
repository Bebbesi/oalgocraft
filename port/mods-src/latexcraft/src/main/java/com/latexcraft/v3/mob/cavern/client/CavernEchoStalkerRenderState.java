package com.latexcraft.v3.mob.cavern.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:v3_cavern_echo_stalker}.
 */
public final class CavernEchoStalkerRenderState extends LivingEntityRenderState {
    /** Normalized acoustic alert intensity in {@code [0..1]}. */
    public float alertLevel;
    public boolean echoPulsing;
    public float lungeProgress;
    public float slashProgress;
}
