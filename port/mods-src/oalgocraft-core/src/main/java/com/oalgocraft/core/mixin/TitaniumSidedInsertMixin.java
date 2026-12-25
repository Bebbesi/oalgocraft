package com.oalgocraft.core.mixin;

import com.hrznstudio.titanium.component.inventory.InventoryComponent;
import com.hrznstudio.titanium.component.inventory.MultiInventoryComponent.MultiInvCapabilityHandler;
import com.oalgocraft.core.compat.TitaniumPullTarget;
import net.neoforged.neoforge.transfer.item.ItemResource;
import net.neoforged.neoforge.transfer.transaction.TransactionContext;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** Pipes and hoppers still respect the input filter, see {@link TitaniumInventoryMixin}. */
@Pseudo
@Mixin(
        targets = "com.hrznstudio.titanium.component.inventory.MultiInventoryComponent$MultiInvCapabilityHandler",
        remap = false)
abstract class TitaniumSidedInsertMixin {
    @Inject(
            method = "insert(ILnet/neoforged/neoforge/transfer/item/ItemResource;I"
                    + "Lnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I",
            at = @At("HEAD"),
            cancellable = true)
    private void oalgocraft$filterInsert(
            int slot,
            ItemResource resource,
            int amount,
            TransactionContext transaction,
            CallbackInfoReturnable<Integer> cir) {
        if (!this.oalgocraft$accepts(slot, resource)) {
            cir.setReturnValue(0);
        }
    }

    @Inject(
            method = "isValid(ILnet/neoforged/neoforge/transfer/item/ItemResource;)Z",
            at = @At("HEAD"),
            cancellable = true)
    private void oalgocraft$filterIsValid(int slot, ItemResource resource, CallbackInfoReturnable<Boolean> cir) {
        cir.setReturnValue(this.oalgocraft$accepts(slot, resource));
    }

    @Unique
    @SuppressWarnings("unchecked")
    private boolean oalgocraft$accepts(int slot, ItemResource resource) {
        var self = (MultiInvCapabilityHandler<Object>) (Object) this;
        InventoryComponent<Object> component = self.getFromSlot(slot);
        return component != null
                && TitaniumPullTarget.accepts(component, self.getRelativeSlot(component, slot), resource);
    }
}
