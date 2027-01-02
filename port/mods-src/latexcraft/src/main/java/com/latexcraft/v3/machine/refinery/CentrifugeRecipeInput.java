package com.latexcraft.v3.machine.refinery;

import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.RecipeInput;
import net.neoforged.neoforge.fluids.FluidStack;

/**
 * Immutable recipe input snapshot for {@link CentrifugeRecipe}: optional solid input stack and
 * current input fluid tank contents.
 */
public record CentrifugeRecipeInput(ItemStack item, FluidStack inputFluid) implements RecipeInput {
    public CentrifugeRecipeInput {
        item = item == null ? ItemStack.EMPTY : item;
        inputFluid = inputFluid == null ? FluidStack.EMPTY : inputFluid;
    }

    @Override
    public ItemStack getItem(int index) {
        return index == 0 ? item : ItemStack.EMPTY;
    }

    @Override
    public int size() {
        return 1;
    }

    @Override
    public boolean isEmpty() {
        return item.isEmpty() && inputFluid.isEmpty();
    }

    public int inputFluidMb() {
        return inputFluid.isEmpty() ? 0 : inputFluid.getAmount();
    }
}
