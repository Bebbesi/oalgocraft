package com.latexcraft.v2.entity.cultist.client;

import com.latexcraft.v2.client.model.LatexCultistModel;
import net.minecraft.client.renderer.entity.state.ArmedEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:latex_cultist}.
 *
 * <p>Extends {@link ArmedEntityRenderState} so vanilla {@code ItemInHandLayer} renders the held
 * {@code cult_goo_glaive}, and implements {@link LatexCultistModel.CultistPoseProvider} to drive
 * glaive slash, masked chanting sway, and ritual arm-raise poses.
 */
public class LatexCultistRenderState extends ArmedEntityRenderState
        implements LatexCultistModel.CultistPoseProvider {

    public float attackProgress;
    public float chantProgress;
    public float armRaiseProgress;

    @Override
    public float getCultistAttackProgress() {
        return this.attackProgress;
    }

    @Override
    public float getCultistChantProgress() {
        return this.chantProgress;
    }

    @Override
    public float getCultistArmRaiseProgress() {
        return this.armRaiseProgress;
    }
}
