package com.oalgocraft.client.mixin;

import com.oalgocraft.client.creative.CreateUnifiedTabRegistry;
import net.minecraft.world.item.CreativeModeTab;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Hides folded Creative Mode tabs (such as {@code ae2:facades}) via
 * {@link CreativeModeTab#shouldDisplay()} without emptying backing display
 * lists that mod integrations (e.g. AE2's {@code JEIPlugin.onRuntimeAvailable}
 * calling {@code FacadeCreativeTab.getDisplayItems()}) still read at runtime.
 */
@Mixin(CreativeModeTab.class)
public abstract class CreativeModeTabMixin {
    @Inject(method = "shouldDisplay", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$hideFoldedTab(CallbackInfoReturnable<Boolean> cir) {
        if (CreateUnifiedTabRegistry.isHiddenTab((CreativeModeTab) (Object) this)) {
            cir.setReturnValue(false);
        }
    }
}
