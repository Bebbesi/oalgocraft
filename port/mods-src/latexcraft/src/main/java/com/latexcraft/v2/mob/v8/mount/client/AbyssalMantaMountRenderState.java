package com.latexcraft.v2.mob.v8.mount.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/** Client-only render state for {@code latexcraft:abyssal_manta_mount}. */
public final class AbyssalMantaMountRenderState extends LivingEntityRenderState {
    public boolean inLiquid;
    public boolean gliding;
    public boolean sprinting;
    public boolean ridden;
    public float bankRoll;
    public float pitchTilt;
}
