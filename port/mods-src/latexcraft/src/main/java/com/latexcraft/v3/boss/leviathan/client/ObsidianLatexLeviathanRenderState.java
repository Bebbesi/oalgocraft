package com.latexcraft.v3.boss.leviathan.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/** Client-only render state snapshot for Giant Boss #1 ({@code latexcraft:v3_obsidian_leviathan}). */
public final class ObsidianLatexLeviathanRenderState extends LivingEntityRenderState {
    public int bossPhase = 1;
    public int attackState = 0;
    public float windupProgress = 0.0F;
    public boolean breathActive = false;
    public float geyserSlamProgress = 0.0F;
    public float coilSweepProgress = 0.0F;
    public float breathWaveProgress = 0.0F;
    public float shardRingProgress = 0.0F;
    public float eruptionProgress = 0.0F;
    public float roarProgress = 0.0F;
}
