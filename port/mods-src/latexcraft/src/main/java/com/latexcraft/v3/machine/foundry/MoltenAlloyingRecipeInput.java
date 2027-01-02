package com.latexcraft.v3.machine.foundry;

import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.RecipeInput;
import net.neoforged.neoforge.fluids.FluidStack;

/**
 * Recipe input snapshot for the Molten Latex Foundry ({@code latexcraft:molten_alloying}):
 * primary solid material (slot 0), optional secondary alloying flux/material (slot 1), and the
 * internal Molten Black Latex Lava reservoir snapshot.
 */
public record MoltenAlloyingRecipeInput(
        ItemStack primary,
        ItemStack secondary,
        FluidStack moltenFluid
) implements RecipeInput {

    public MoltenAlloyingRecipeInput {
        primary = primary == null ? ItemStack.EMPTY : primary;
        secondary = secondary == null ? ItemStack.EMPTY : secondary;
        moltenFluid = moltenFluid == null ? FluidStack.EMPTY : moltenFluid;
    }

    @Override
    public ItemStack getItem(int index) {
        return switch (index) {
            case 0 -> primary;
            case 1 -> secondary;
            default -> ItemStack.EMPTY;
        };
    }

    @Override
    public int size() {
        return 2;
    }

    @Override
    public boolean isEmpty() {
        return primary.isEmpty() && secondary.isEmpty() && moltenFluid.isEmpty();
    }

    public int fluidAmountMb() {
        return moltenFluid.isEmpty() ? 0 : moltenFluid.getAmount();
    }
}
