package com.latexcraft.v3.mob.cavern.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:v3_goo_mimic_chest}.
 */
public final class GooMimicChestRenderState extends LivingEntityRenderState {
    public boolean disguised;
    /** Normalized vault-unfold progress in {@code [0..1]} ({@code 0} = sealed chest, {@code 1} = full maw). */
    public float unfoldProgress;
    public float chompProgress;
    public float hopProgress;
}
