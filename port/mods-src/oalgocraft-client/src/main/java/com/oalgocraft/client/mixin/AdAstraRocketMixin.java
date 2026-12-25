package com.oalgocraft.client.mixin;

import com.oalgocraft.client.adastra.RocketCountdown;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;

@Pseudo
@Mixin(targets = "earth.terrarium.adastra.common.entities.vehicles.Rocket", remap = false)
abstract class AdAstraRocketMixin implements RocketCountdown {
    @Shadow
    public abstract boolean isLaunching();

    @Shadow
    public abstract int launchTicks();

    @Override
    public int oalgocraft$launchTicks() {
        return this.isLaunching() ? this.launchTicks() : -1;
    }
}
