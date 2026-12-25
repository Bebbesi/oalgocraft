package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.ModifyReturnValue;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;

/** Let's Do armor without a dye has the color 0. NeoForge does not draw a layer with this color. */
@Pseudo
@Mixin(targets = "net.satisfy.foundation.neoforge.client.FoundationArmorExtensions", remap = false)
abstract class LetsDoArmorMixin {
    @ModifyReturnValue(method = "getDefaultDyeColor", at = @At("RETURN"))
    private int oalgocraft$whiteIfNotDyed(int color) {
        return color == 0 ? -1 : color;
    }
}
