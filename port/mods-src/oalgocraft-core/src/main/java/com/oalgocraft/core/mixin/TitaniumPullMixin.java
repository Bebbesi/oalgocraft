package com.oalgocraft.core.mixin;

import com.hrznstudio.titanium.component.inventory.InventoryComponent;
import com.oalgocraft.core.compat.TitaniumPullTarget;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.item.ItemResource;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyArg;

/** A machine that pulls items from a neighbour respects its input filter, see {@link TitaniumInventoryMixin}. */
@Pseudo
@Mixin(targets = "com.hrznstudio.titanium.component.inventory.SidedInventoryComponent", remap = false)
abstract class TitaniumPullMixin {
    @ModifyArg(
            method = "workSides",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/neoforged/neoforge/transfer/ResourceHandlerUtil;move("
                            + "Lnet/neoforged/neoforge/transfer/ResourceHandler;"
                            + "Lnet/neoforged/neoforge/transfer/ResourceHandler;"
                            + "Ljava/util/function/Predicate;I"
                            + "Lnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I"),
            index = 1)
    private ResourceHandler<ItemResource> oalgocraft$filterPull(ResourceHandler<ItemResource> target) {
        return target == (Object) this ? new TitaniumPullTarget((InventoryComponent<?>) target) : target;
    }
}
