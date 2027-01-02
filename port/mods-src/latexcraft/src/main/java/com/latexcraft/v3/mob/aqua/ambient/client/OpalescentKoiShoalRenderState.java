package com.latexcraft.v3.mob.aqua.ambient.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client-only render state for {@code latexcraft:v3_opalescent_koi_shoal}.
 */
public final class OpalescentKoiShoalRenderState extends LivingEntityRenderState {
    public boolean inLiquid = true;
    public boolean shoalSurging;
    public float swimSpeed;
    public float verticalPitch;
    public float bankRoll;
}
