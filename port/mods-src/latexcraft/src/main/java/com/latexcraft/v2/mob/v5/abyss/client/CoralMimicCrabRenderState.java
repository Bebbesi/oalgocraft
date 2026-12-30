package com.latexcraft.v2.mob.v5.abyss.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:coral_mimic_crab}.
 */
public class CoralMimicCrabRenderState extends LivingEntityRenderState {
    /** Normalized armored shell-guard charge in {@code [0..1]}. */
    public float guardCharge;
    /** Normalized snapping twin-pincer clamp progress in {@code [0..1]}. */
    public float pincerSnapProgress;
    public boolean inLiquid;
}
