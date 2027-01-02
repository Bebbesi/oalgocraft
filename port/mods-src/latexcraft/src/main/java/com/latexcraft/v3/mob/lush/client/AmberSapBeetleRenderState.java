package com.latexcraft.v3.mob.lush.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:v3_amber_sap_beetle}.
 */
public final class AmberSapBeetleRenderState extends LivingEntityRenderState {
    public boolean harvesting;
    public boolean startled;
    /** Stored amber tree-sap fullness in {@code [0..3]}. */
    public int sapLevel;
}
