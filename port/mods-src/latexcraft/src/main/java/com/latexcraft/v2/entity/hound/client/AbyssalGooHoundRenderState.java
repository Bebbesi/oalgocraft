package com.latexcraft.v2.entity.hound.client;

import com.latexcraft.v2.client.model.AbyssalGooHoundModel;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * MC 26.4 client render state for {@code latexcraft:abyssal_goo_hound}.
 */
public class AbyssalGooHoundRenderState extends LivingEntityRenderState
        implements AbyssalGooHoundModel.HoundAnimState {

    public float biteProgress;
    public float howlProgress;
    public boolean leaping;
    public boolean hunting;

    @Override
    public float getBiteProgress() {
        return this.biteProgress;
    }

    @Override
    public float getHowlProgress() {
        return this.howlProgress;
    }

    @Override
    public boolean isLeaping() {
        return this.leaping;
    }

    @Override
    public boolean isHunting() {
        return this.hunting;
    }
}
