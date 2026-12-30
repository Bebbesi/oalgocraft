package com.latexcraft.v2.mob.v3.boss.client;

import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for Boss 4: {@code latexcraft:crimson_seraph_hydra}.
 */
public class CrimsonSeraphHydraRenderState extends LivingEntityRenderState
        implements CrimsonSeraphHydraModel.HydraAnimState {

    public int phaseIndex;
    public int actionState;
    public float actionProgress;
    public int activeHeadSlot;
    public float roarProgress;
    public float hoverBlend;

    @Override
    public int getPhaseIndex() {
        return this.phaseIndex;
    }

    @Override
    public int getActionState() {
        return this.actionState;
    }

    @Override
    public float getActionProgress() {
        return this.actionProgress;
    }

    @Override
    public int getActiveHeadSlot() {
        return this.activeHeadSlot;
    }

    @Override
    public float getRoarProgress() {
        return this.roarProgress;
    }

    @Override
    public float getHoverBlend() {
        return this.hoverBlend;
    }
}
