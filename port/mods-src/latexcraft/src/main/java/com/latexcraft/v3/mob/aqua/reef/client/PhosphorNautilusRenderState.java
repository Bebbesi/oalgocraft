package com.latexcraft.v3.mob.aqua.reef.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:v3_phosphor_nautilus}.
 */
public final class PhosphorNautilusRenderState extends LivingEntityRenderState {
    public boolean inLiquid = true;
    public boolean provoked;
    public float jetPulse;
    public float verticalPitch;
    public float strikeProgress;
}
