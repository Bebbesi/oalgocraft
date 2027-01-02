package com.latexcraft.v3.mob.aqua.reef.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:v3_crystal_reef_seahorse}.
 */
public final class CrystalReefSeahorseRenderState extends LivingEntityRenderState {
    public boolean inLiquid = true;
    public float swimSpeed;
    public float verticalPitch;
    public float crestGlow = 0.25F;
}
