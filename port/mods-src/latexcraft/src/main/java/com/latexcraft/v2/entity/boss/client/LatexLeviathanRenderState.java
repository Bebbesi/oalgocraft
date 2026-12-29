package com.latexcraft.v2.entity.boss.client;

import com.latexcraft.v2.client.model.LatexLeviathanModel;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:latex_leviathan}.
 *
 * <p>Implements {@link LatexLeviathanModel.LeviathanAnimState} so {@link LatexLeviathanModel#setupAnim}
 * automatically drives writhing tentacle waves, slam poses, and maw-roar animations.
 */
public class LatexLeviathanRenderState extends LivingEntityRenderState
        implements LatexLeviathanModel.LeviathanAnimState {

    /** Remaining attack/slam timer in ticks ({@code 0..20}). */
    public float attackTimer;

    /** Zero-based boss combat phase ({@code 0} = Phase 1, {@code 1} = Phase 2, {@code 2} = Phase 3). */
    public int phaseIndex;

    /** Normalized roar progress in {@code [0..1]}. */
    public float roarProgress;

    @Override
    public float getAttackTimer() {
        return this.attackTimer;
    }

    @Override
    public int getPhaseIndex() {
        return this.phaseIndex;
    }

    @Override
    public float getRoarProgress() {
        return this.roarProgress;
    }
}
