package com.latexcraft.v3.boss.seraph.client;

import com.latexcraft.v3.boss.seraph.PrismaticSeraphMath;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/** Client render state snapshot for Giant Boss #5: {@code latexcraft:v3_prismatic_seraph}. */
public final class PrismaticSeraphRenderState extends LivingEntityRenderState {
    public int phase = PrismaticSeraphMath.PHASE_1;
    public int actionState = PrismaticSeraphMath.ACTION_IDLE;
    public float actionProgress;
    public float bankRoll;
    public float phaseShiftProgress;
    public float supernovaImpactProgress;
    public float lanceStrikeProgress;
}
