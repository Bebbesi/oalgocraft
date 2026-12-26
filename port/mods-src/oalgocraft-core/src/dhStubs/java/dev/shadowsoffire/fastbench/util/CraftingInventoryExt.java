package dev.shadowsoffire.fastbench.util;

import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.TransientCraftingContainer;

/** Compile-only stub for optional FastWorkbench runtime integration. */
public class CraftingInventoryExt extends TransientCraftingContainer {
    public boolean checkChanges = true;

    public CraftingInventoryExt(AbstractContainerMenu container, int width, int height) {
        super(container, width, height);
    }
}
