package com.latexcraft.machine;

import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.RecipeInput;
import net.neoforged.neoforge.fluids.FluidStack;

/**
 * Recipe input snapshot for the Vulcanizer: optional primary item (slot 0), optional catalyst item
 * (slot 1), and current internal liquid latex fluid tank contents.
 */
public record VulcanizerRecipeInput(ItemStack primary, ItemStack catalyst, FluidStack fluid) implements RecipeInput {
    public VulcanizerRecipeInput {
        primary = primary == null ? ItemStack.EMPTY : primary;
        catalyst = catalyst == null ? ItemStack.EMPTY : catalyst;
        fluid = fluid == null ? FluidStack.EMPTY : fluid;
    }

    @Override
    public ItemStack getItem(int index) {
        return switch (index) {
            case 0 -> primary;
            case 1 -> catalyst;
            default -> ItemStack.EMPTY;
        };
    }

    @Override
    public int size() {
        return 2;
    }

    @Override
    public boolean isEmpty() {
        return primary.isEmpty() && catalyst.isEmpty() && fluid.isEmpty();
    }

    public int fluidAmountMb() {
        return fluid.isEmpty() ? 0 : fluid.getAmount();
    }
}
