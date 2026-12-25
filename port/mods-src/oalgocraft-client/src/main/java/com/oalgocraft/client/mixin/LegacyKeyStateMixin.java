package com.oalgocraft.client.mixin;

import com.oalgocraft.client.util.LegacyKeys;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyArg;

/** Lets these screens see Shift again, for finer steps while dragging a value; see {@link LegacyKeys}. */
@Pseudo
@Mixin(targets = {
        "com.sammy.malum.client.screen.waveform.DiodeValueConfigurationScreen",
        "com.sammy.malum.client.screen.waveform.GustGizmoConfigurationScreen"})
public abstract class LegacyKeyStateMixin {
    @ModifyArg(method = "*", remap = false, require = 0, at = @At(value = "INVOKE",
            target = "Lcom/mojang/blaze3d/platform/InputConstants;isKeyDown(I)Z"))
    private int oalgocraft$currentKey(int key) {
        return LegacyKeys.toSdl(key);
    }
}
