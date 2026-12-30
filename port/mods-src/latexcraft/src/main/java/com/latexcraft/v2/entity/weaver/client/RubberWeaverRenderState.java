package com.latexcraft.v2.entity.weaver.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:rubber_weaver}.
 */
public class RubberWeaverRenderState extends LivingEntityRenderState {
    public boolean spitCharging;
    /** Normalized web-spit wind-up telegraph progress in {@code [0..1]}. */
    public float spitChargeProgress;
    public float biteProgress;
    public float spitRecoilProgress;
}
