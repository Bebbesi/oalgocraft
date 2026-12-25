package com.hrznstudio.titanium.component.inventory;

/** Compile-only stub of a class in Titanium. */
public class MultiInventoryComponent {
    public abstract static class MultiInvCapabilityHandler<T> {
        public abstract InventoryComponent<T> getFromSlot(int slot);

        public abstract int getRelativeSlot(InventoryComponent<T> component, int slot);
    }
}
