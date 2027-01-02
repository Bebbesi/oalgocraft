package com.latexcraft.v3.mob.aqua.reef.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:v3_glowing_sea_dragon}.
 */
public final class GlowingSeaDragonRenderState extends LivingEntityRenderState {
    public boolean inLiquid = true;
    public float swimSpeed;
    public float verticalPitch;
    public float finFlare = 0.20F;
    public float lashProgress;
}
