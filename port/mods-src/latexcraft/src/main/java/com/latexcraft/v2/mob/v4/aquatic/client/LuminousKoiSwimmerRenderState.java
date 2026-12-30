package com.latexcraft.v2.mob.v4.aquatic.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:luminous_koi_swimmer}.
 */
public class LuminousKoiSwimmerRenderState extends LivingEntityRenderState {

    public boolean inLiquid;
    public float swimSpeed;
    public float verticalPitch;
    public float bankRoll;
}
