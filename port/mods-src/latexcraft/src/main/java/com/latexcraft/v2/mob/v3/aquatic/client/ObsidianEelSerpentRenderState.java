package com.latexcraft.v2.mob.v3.aquatic.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:obsidian_eel_serpent}.
 */
public class ObsidianEelSerpentRenderState extends LivingEntityRenderState {
    public boolean lunging;
    public boolean submerged;
    public float biteProgress;
    public float verticalPitch;
}
