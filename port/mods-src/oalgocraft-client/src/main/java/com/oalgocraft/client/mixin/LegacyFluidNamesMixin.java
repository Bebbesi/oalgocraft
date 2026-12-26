package com.oalgocraft.client.mixin;

import com.oalgocraft.client.util.LegacyFluidNames;
import java.util.Map;
import net.minecraft.client.resources.language.ClientLanguage;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** Shows names like "Creosote Oil" instead of "fluid.immersiveengineering.creosote", see {@link LegacyFluidNames}. */
@Mixin(ClientLanguage.class)
public abstract class LegacyFluidNamesMixin {
    @Shadow
    @Final
    private Map<String, String> storage;

    @Inject(method = "getOrDefault", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$oldFluidName(String key, String fallback, CallbackInfoReturnable<String> cir) {
        String name = LegacyFluidNames.find(this.storage, key);
        if (name != null) {
            cir.setReturnValue(name);
        }
    }

    @Inject(method = "has", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$hasOldFluidName(String key, CallbackInfoReturnable<Boolean> cir) {
        if (LegacyFluidNames.find(this.storage, key) != null) {
            cir.setReturnValue(true);
        }
    }
}
