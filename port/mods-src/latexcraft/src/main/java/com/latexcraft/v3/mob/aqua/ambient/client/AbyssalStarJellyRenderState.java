package com.latexcraft.v3.mob.aqua.ambient.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client-only render state for {@code latexcraft:v3_abyssal_star_jelly}.
 */
public final class AbyssalStarJellyRenderState extends LivingEntityRenderState {
    public boolean inLiquid = true;
    public float pulseStrength = 0.75F;
    public float driftSpeed;
    public float tiltX;
    public float tiltZ;
}
