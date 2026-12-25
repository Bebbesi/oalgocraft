package com.oalgocraft.client.mixin;

import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.gen.Accessor;

@Pseudo
@Mixin(targets = "earth.terrarium.adastra.common.items.armor.SpaceSuitItem", remap = false)
public interface AdAstraSuitTankAccessor {
    @Accessor("tankSize")
    long getTankSize();
}
