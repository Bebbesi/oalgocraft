package com.latexcraft.v3.machine.synthesis;

import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.RecipeInput;
import net.neoforged.neoforge.fluids.FluidStack;

/**
 * Recipe input snapshot for the Bioluminescent Resin Synthesizer ({@code latexcraft:bio_synthesis}):
 * primary bio-reagent (slot 0), optional secondary amber/catalyst (slot 1), and internal latex tank.
 */
public record BioSynthesisRecipeInput(
        ItemStack primary,
        ItemStack secondary,
        FluidStack fluid
) implements RecipeInput {
    public BioSynthesisRecipeInput {
        primary = primary == null ? ItemStack.EMPTY : primary;
        secondary = secondary == null ? ItemStack.EMPTY : secondary;
        fluid = fluid == null ? FluidStack.EMPTY : fluid;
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
        return primary.isEmpty() && secondary.isEmpty() && fluid.isEmpty();
    }

    public int fluidAmountMb() {
        return fluid.isEmpty() ? 0 : fluid.getAmount();
    }
}
