package com.latexcraft.v2.mob.v3.boss.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for Boss 1 {@code latexcraft:abyssal_tentacle_sovereign}.
 */
public final class AbyssalTentacleSovereignRenderState extends LivingEntityRenderState {
    public boolean phase2Enraged;
    public boolean vortexActive;
    public float windupProgress;
    public float slamProgress;
    public float pulseProgress;
    public float shockwaveProgress;
    public float roarProgress;
}
