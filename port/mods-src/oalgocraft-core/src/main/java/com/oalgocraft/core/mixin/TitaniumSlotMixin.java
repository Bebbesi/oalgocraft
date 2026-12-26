package com.oalgocraft.core.mixin;

import com.hrznstudio.titanium.component.inventory.InventoryComponent;
import net.minecraft.world.item.ItemStack;
import net.neoforged.neoforge.transfer.item.ResourceHandlerSlot;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** Players still cannot put items into an output slot, see {@link TitaniumInventoryMixin}. */
@Pseudo
@Mixin(
        targets = {
            "com.hrznstudio.titanium.container.addon.UpdatableSlotItemHandler",
            "com.hrznstudio.titanium.container.impl.DisableableItemHandlerSlot"
        },
        remap = false)
abstract class TitaniumSlotMixin {
    @Inject(method = "mayPlace(Lnet/minecraft/world/item/ItemStack;)Z", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$filterPlayer(ItemStack stack, CallbackInfoReturnable<Boolean> cir) {
        ResourceHandlerSlot self = (ResourceHandlerSlot) (Object) this;
        if (self.getResourceHandler() instanceof InventoryComponent<?> component
                && !stack.isEmpty()
                && !component.isItemValid(self.getSlotIndex(), stack)) {
            cir.setReturnValue(false);
        }
    }
}
