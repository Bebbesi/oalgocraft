package com.latexcraft.v3.machine.refinery;

import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.RecipeInput;
import net.neoforged.neoforge.fluids.FluidStack;

/**
 * Immutable recipe input snapshot for {@link AutoclaveRecipe}: primary item (armor/weapon/core),
 * optional reagent/seal item, pressurized fluid tank contents, and current chamber pressure in kPa.
 */
public record AutoclaveRecipeInput(
        ItemStack primary,
        ItemStack reagent,
        FluidStack fluid,
        int currentPressureKpa
) implements RecipeInput {
    public AutoclaveRecipeInput {
        primary = primary == null ? ItemStack.EMPTY : primary;
        reagent = reagent == null ? ItemStack.EMPTY : reagent;
        fluid = fluid == null ? FluidStack.EMPTY : fluid;
        currentPressureKpa = CuringAutoclaveLogic.clampPressure(currentPressureKpa);
    }

    @Override
    public ItemStack getItem(int index) {
        return switch (index) {
            case 0 -> primary;
            case 1 -> reagent;
            default -> ItemStack.EMPTY;
        };
    }

    @Override
    public int size() {
        return 2;
    }

    @Override
    public boolean isEmpty() {
        return primary.isEmpty() && reagent.isEmpty() && fluid.isEmpty();
    }

    public int fluidAmountMb() {
        return fluid.isEmpty() ? 0 : fluid.getAmount();
    }
}
