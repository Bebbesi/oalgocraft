package com.latexcraft.v3.boss.goomother.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 render state snapshot for Giant Boss #6 — <b>The Primordial Goo-Mother Hive</b>
 * ({@code latexcraft:v3_primordial_goomother}).
 */
public final class PrimordialGooMotherRenderState extends LivingEntityRenderState {
    public int phaseIndex = 1;
    public float windupProgress = 0.0F;
    public float eruptionProgress = 0.0F;
    public float floodwaveProgress = 0.0F;
    public float broodPodProgress = 0.0F;
    public float sporeRainProgress = 0.0F;
    public float roarProgress = 0.0F;
    public boolean gravityPullActive = false;
    public boolean rampageActive = false;
}
