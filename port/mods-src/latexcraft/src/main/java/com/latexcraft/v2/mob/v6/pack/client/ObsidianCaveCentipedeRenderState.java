package com.latexcraft.v2.mob.v6.pack.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:obsidian_cave_centipede}.
 */
public class ObsidianCaveCentipedeRenderState extends LivingEntityRenderState {
    /** Normalized venom-lunge rear-up coil charge in {@code [0..1]}. */
    public float coilCharge;
    /** Normalized mandible snap strike progress in {@code [0..1]}. */
    public float biteProgress;
}
