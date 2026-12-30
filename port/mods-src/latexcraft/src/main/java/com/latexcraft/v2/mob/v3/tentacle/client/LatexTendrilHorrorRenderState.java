package com.latexcraft.v2.mob.v3.tentacle.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:latex_tendril_horror}.
 */
public class LatexTendrilHorrorRenderState extends LivingEntityRenderState {

    /** Telegraphed constriction grab wind-up progress in {@code [0..1]}. */
    public float grabProgress;

    /** Active forward tentacle grab-strike progress in {@code [0..1]}. */
    public float strikeProgress;

    /** Whether the horror is actively charging or executing a grab lunge. */
    public boolean grabbing;
}
