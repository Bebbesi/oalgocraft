package com.oalgocraft.core.compat;

import com.hrznstudio.titanium.component.inventory.InventoryComponent;
import net.neoforged.neoforge.transfer.DelegatingResourceHandler;
import net.neoforged.neoforge.transfer.item.ItemResource;
import net.neoforged.neoforge.transfer.transaction.TransactionContext;

/** A Titanium inventory that keeps its input filter while the machine pulls items from a neighbour. */
public final class TitaniumPullTarget extends DelegatingResourceHandler<ItemResource> {
    private final InventoryComponent<?> component;

    public TitaniumPullTarget(InventoryComponent<?> component) {
        super(component);
        this.component = component;
    }

    public static boolean accepts(InventoryComponent<?> component, int slot, ItemResource resource) {
        return !resource.isEmpty() && component.isItemValid(slot, resource.toStack(1));
    }

    @Override
    public boolean isValid(int index, ItemResource resource) {
        return accepts(this.component, index, resource);
    }

    @Override
    public int insert(int index, ItemResource resource, int amount, TransactionContext transaction) {
        return this.isValid(index, resource) ? super.insert(index, resource, amount, transaction) : 0;
    }

    @Override
    public int insert(ItemResource resource, int amount, TransactionContext transaction) {
        int inserted = 0;
        for (int index = 0; index < this.size() && inserted < amount; index++) {
            inserted += this.insert(index, resource, amount - inserted, transaction);
        }
        return inserted;
    }
}
