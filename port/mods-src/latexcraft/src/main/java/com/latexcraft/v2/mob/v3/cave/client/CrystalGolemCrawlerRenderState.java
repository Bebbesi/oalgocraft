package com.latexcraft.v2.mob.v3.cave.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:crystal_golem_crawler}.
 */
public class CrystalGolemCrawlerRenderState extends LivingEntityRenderState {

    public float slamProgress;
    public float poundProgress;
    public boolean poundLeft;
    public boolean crystalCharged;
}
