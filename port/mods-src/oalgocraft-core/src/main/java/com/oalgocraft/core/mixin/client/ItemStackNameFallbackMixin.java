package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.client.ItemNameFallback;
import net.minecraft.core.component.DataComponents;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(ItemStack.class)
public abstract class ItemStackNameFallbackMixin {
    @Inject(method = "getItemName", at = @At("RETURN"), cancellable = true)
    private void oalgocraft$fallbackMissingItemName(CallbackInfoReturnable<Component> cir) {
        Component original = cir.getReturnValue();
        ItemStack self = (ItemStack) (Object) this;
        Component resolved = ItemNameFallback.resolveForItemStack(
                self.getItem(), original, self.get(DataComponents.ITEM_NAME));
        if (resolved != original) {
            cir.setReturnValue(resolved);
        }
    }
}
