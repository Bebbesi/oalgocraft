package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.client.ItemNameFallback;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(Item.class)
public abstract class ItemNameFallbackMixin {
    @Inject(method = "getName", at = @At("RETURN"), cancellable = true)
    private void oalgocraft$fallbackMissingName(ItemStack stack, CallbackInfoReturnable<Component> cir) {
        Component original = cir.getReturnValue();
        Component resolved = ItemNameFallback.resolveAndCopyMutable((Item) (Object) this, original);
        if (resolved != original) {
            cir.setReturnValue(resolved);
        }
    }
}
