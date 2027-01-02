package com.latexcraft.v3.boss.juggernaut.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/** Client render state snapshot for Giant Boss #4 {@code latexcraft:v3_ferro_juggernaut}. */
public final class FerroPolymerJuggernautRenderState extends LivingEntityRenderState {
    public int bossPhase = 1;
    public boolean shieldingStance;
    public boolean pilebunkerCharging;
    public boolean overdriveVenting;
    public float windupProgress;
    public float stompProgress;
    public float chargeProgress;
    public float cannonProgress;
    public float overdriveProgress;
    public float phaseRoarProgress;
}
