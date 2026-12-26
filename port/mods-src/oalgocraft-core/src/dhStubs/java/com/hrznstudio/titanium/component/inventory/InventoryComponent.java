package com.hrznstudio.titanium.component.inventory;

import net.minecraft.world.item.ItemStack;
import net.neoforged.neoforge.transfer.item.ItemStacksResourceHandler;

/** Compile-only stub of a class in Titanium. */
public class InventoryComponent<T> extends ItemStacksResourceHandler {
    public InventoryComponent(int size) {
        super(size);
    }

    public boolean isItemValid(int slot, ItemStack stack) {
        throw new UnsupportedOperationException();
    }
}
