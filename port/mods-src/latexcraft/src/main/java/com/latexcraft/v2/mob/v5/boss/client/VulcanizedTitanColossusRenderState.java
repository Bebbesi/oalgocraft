package com.latexcraft.v2.mob.v5.boss.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for Boss 6: {@code latexcraft:vulcanized_titan_colossus}.
 */
public class VulcanizedTitanColossusRenderState extends LivingEntityRenderState {

    public int bossPhase = 1;
    public int attackState;
    public float attackProgress;
    public float punchProgress;
    public boolean punchLeft;
}
