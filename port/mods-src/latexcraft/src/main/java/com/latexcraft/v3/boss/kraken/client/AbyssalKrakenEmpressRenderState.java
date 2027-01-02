package com.latexcraft.v3.boss.kraken.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/** MC 26.4 render state snapshot for Giant Boss #3 {@code latexcraft:v3_abyssal_kraken_empress}. */
public final class AbyssalKrakenEmpressRenderState extends LivingEntityRenderState {
    public int phase = 1;
    public boolean inLiquid;
    public boolean whirlpoolActive;
    public boolean tempestActive;
    public float windupProgress;
    public float lashProgress;
    public float inkWaveProgress;
    public float orbBarrageProgress;
    public float roarProgress;
    public float biolumPulse;
}
