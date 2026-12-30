package com.latexcraft.v2.entity.sentinel.client;

import com.latexcraft.v2.client.model.SpireSentinelModel;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:spire_sentinel}.
 */
public class SpireSentinelRenderState extends LivingEntityRenderState
        implements SpireSentinelModel.SentinelAnimState {

    public float chargeProgress;
    public boolean firingVolley;

    @Override
    public float getChargeProgress() {
        return this.chargeProgress;
    }

    @Override
    public boolean isFiringVolley() {
        return this.firingVolley;
    }
}
