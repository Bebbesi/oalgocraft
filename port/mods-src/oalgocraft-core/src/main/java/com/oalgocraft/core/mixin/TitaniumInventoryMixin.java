package com.oalgocraft.core.mixin;

import net.neoforged.neoforge.transfer.item.ItemResource;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * The output slots of Industrial Foregoing refuse every item, so that pipes cannot fill them. In the port this also
 * stopped the machine itself: it never stored a result. The filter counts for pipes, hoppers and the screen only;
 * {@link TitaniumSidedInsertMixin}, {@link TitaniumPullMixin} and {@link TitaniumSlotMixin} keep it there.
 */
@Pseudo
@Mixin(targets = "com.hrznstudio.titanium.component.inventory.InventoryComponent", remap = false)
abstract class TitaniumInventoryMixin {
    @Inject(
            method = "isValid(ILnet/neoforged/neoforge/transfer/item/ItemResource;)Z",
            at = @At("HEAD"),
            cancellable = true)
    private void oalgocraft$letTheMachineFillItsOutput(
            int slot, ItemResource resource, CallbackInfoReturnable<Boolean> cir) {
        cir.setReturnValue(!resource.isEmpty());
    }
}
