package com.latexcraft.v3.machine.foundry;

import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.RecipeInput;
import net.neoforged.neoforge.fluids.FluidStack;

/**
 * Recipe input snapshot for the Steel-Rubber Laminator ({@code latexcraft:laminating}):
 * structural steel/ferro-polymer substrate (slot 0), elastomer/latex bonding layer (slot 1),
 * and the optional internal liquid-latex bonding adhesive tank.
 */
public record LaminatingRecipeInput(
        ItemStack base,
        ItemStack layer,
        FluidStack bondingFluid
) implements RecipeInput {

    public LaminatingRecipeInput {
        base = base == null ? ItemStack.EMPTY : base;
        layer = layer == null ? ItemStack.EMPTY : layer;
        bondingFluid = bondingFluid == null ? FluidStack.EMPTY : bondingFluid;
    }

    @Override
    public ItemStack getItem(int index) {
        return switch (index) {
            case 0 -> base;
            case 1 -> layer;
            default -> ItemStack.EMPTY;
        };
    }

    @Override
    public int size() {
        return 2;
    }

    @Override
    public boolean isEmpty() {
        return base.isEmpty() && layer.isEmpty() && bondingFluid.isEmpty();
    }

    public int fluidAmountMb() {
        return bondingFluid.isEmpty() ? 0 : bondingFluid.getAmount();
    }
}
