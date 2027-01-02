package com.latexcraft.v3.machine.vulcanizer;

import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.RecipeInput;
import net.neoforged.neoforge.fluids.FluidStack;

/**
 * MC 26.4 {@link RecipeInput} carrying the Industrial Vulcanizer's primary slot, catalyst slot,
 * fluid tank contents, fluid classification, and current curing chamber heat.
 */
public record IndustrialVulcanizerRecipeInput(
        ItemStack primary,
        ItemStack catalyst,
        FluidStack fluid,
        int fluidKind,
        int heat
) implements RecipeInput {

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
}
