package com.latexcraft.v3.boss.inquisitor.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/** Client render state snapshot for Giant Boss #2 {@code latexcraft:v3_arch_inquisitor}. */
public final class ArchInquisitorRenderState extends LivingEntityRenderState {
    public int phase = 1;
    public int activeAttack;
    public float windupProgress;
    public float cleaveProgress;
    public float chainsProgress;
    public float choirProgress;
    public float novaProgress;
    public float roarProgress;
    public boolean beamActive;
}
