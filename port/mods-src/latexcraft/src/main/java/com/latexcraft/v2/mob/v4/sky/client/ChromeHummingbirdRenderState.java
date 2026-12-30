package com.latexcraft.v2.mob.v4.sky.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:chrome_hummingbird}.
 */
public class ChromeHummingbirdRenderState extends LivingEntityRenderState {
    /** True when hovering upright in mid-air. */
    public boolean hovering;
    /** True when dipping needle beak to sip nectar from dimension flora. */
    public boolean sipping;
    /** Horizontal darting speed driving streamlined posture. */
    public float dartSpeed;
}
