package dev.shadowsoffire.fastbench.util;

import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ResultContainer;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;

/** Compile-only stub for optional FastWorkbench runtime integration. */
public class FastBenchUtil {
    public static void slotChangedCraftingGrid(
            ServerLevel level,
            Player player,
            CraftingInventoryExt inv,
            ResultContainer result) {
        throw new AssertionError("stub");
    }

    public static ItemStack handleShiftCraft(
            Player player,
            AbstractContainerMenu container,
            Slot resultSlot,
            CraftingInventoryExt craftMatrix,
            ResultContainer craftResult,
            OutputMover mover) {
        throw new AssertionError("stub");
    }

    public interface OutputMover {
        boolean merge(AbstractContainerMenu container, ItemStack recipeOutput);
    }
}
