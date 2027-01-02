package com.latexcraft.v3.mob.aqua.ambient.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client-only render state for {@code latexcraft:v3_cave_aquifer_newt}.
 */
public final class CaveAquiferNewtRenderState extends LivingEntityRenderState {
    public boolean inLiquid = true;
    public boolean aquiferGlowing;
    public float swimSpeed;
    public float verticalPitch;
}
