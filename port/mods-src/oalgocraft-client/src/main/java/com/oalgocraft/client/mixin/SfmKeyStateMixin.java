package com.oalgocraft.client.mixin;

import com.oalgocraft.client.util.LegacyKeys;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyArg;

/** Lets Super Factory Manager see Shift, Ctrl and Alt again; see {@link LegacyKeys}. */
@Pseudo
@Mixin(targets = "ca.teamdman.sfm.client.screen.SFMWidgetUtils")
public abstract class SfmKeyStateMixin {
    @ModifyArg(method = {"hasShiftDown", "hasCtrlDown", "hasAltDown"}, remap = false, require = 0,
            at = @At(value = "INVOKE",
            target = "Lcom/mojang/blaze3d/platform/InputConstants;isKeyDown(I)Z"))
    private static int oalgocraft$currentKey(int key) {
        return LegacyKeys.toSdl(key);
    }
}
