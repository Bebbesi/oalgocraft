package com.latexcraft.v2.entity.juggernaut.client;

import com.latexcraft.v2.client.model.VulcanizedJuggernautModel;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:vulcanized_juggernaut}.
 */
public class VulcanizedJuggernautRenderState extends LivingEntityRenderState
        implements VulcanizedJuggernautModel.JuggernautAnimState {

    public float slamProgress;
    public float swingProgress;
    public boolean pressureVenting;

    @Override
    public float getSlamProgress() {
        return this.slamProgress;
    }

    @Override
    public float getMeleeSwingProgress() {
        return this.swingProgress;
    }

    @Override
    public boolean isPressureVenting() {
        return this.pressureVenting;
    }
}
