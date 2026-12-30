package com.latexcraft.v2.mob.v3.boss.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:cavern_brood_mother}.
 */
public class CavernBroodMotherRenderState extends LivingEntityRenderState {
    /** Zero-based boss phase ({@code 0} = Phase 1, {@code 1} = Phase 2 enraged). */
    public int phaseIndex;

    /** Normalized leap-bite lunge progress in {@code [0, 1]}. */
    public float leapBiteProgress;

    /** Normalized Phase-2 crystal-shard AoE slam progress in {@code [0, 1]}. */
    public float slamProgress;

    /** Normalized regeneration roar curve in {@code [0, 1]}. */
    public float roarProgress;
}
