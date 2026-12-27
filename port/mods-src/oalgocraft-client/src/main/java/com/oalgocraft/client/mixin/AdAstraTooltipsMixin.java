package com.oalgocraft.client.mixin;

import com.oalgocraft.client.adastra.AdAstraTooltips;
import java.util.List;
import net.minecraft.network.chat.Component;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Pseudo
@Mixin(targets = "earth.terrarium.adastra.client.compat264.Pass37ClientCompat", remap = false)
abstract class AdAstraTooltipsMixin {
    @Inject(method = "setTooltipList", at = @At("HEAD"))
    private static void oalgocraft$showLines(List<Component> lines, CallbackInfo info) {
        AdAstraTooltips.show(lines);
    }

    @Inject(method = "setTooltipComp", at = @At("HEAD"))
    private static void oalgocraft$showLine(Component line, CallbackInfo info) {
        if (line != null) {
            AdAstraTooltips.show(List.of(line));
        }
    }
}
