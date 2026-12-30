package com.latexcraft.v2.mob.v3.tentacle.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:abyssal_kraken_spawn}.
 */
public class AbyssalKrakenSpawnRenderState extends LivingEntityRenderState {
    /** Smooth amphibious transition blend: {@code 0.0F} = terrestrial crawl, {@code 1.0F} = aquatic jet glide. */
    public float swimBlend;
    /** Normalized grasping tentacle coil wind-up in {@code [0..1]}. */
    public float graspCharge;
    /** Normalized lash &amp; beak-snap attack progress in {@code [0..1]}. */
    public float attackProgress;
}
