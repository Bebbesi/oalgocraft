package com.latexcraft.v3.machine.vulcanizer;

import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.RecipeInput;

/**
 * MC 26.4 {@link RecipeInput} carrying the High-Pressure Polymer Extruder's polymer feedstock,
 * optional metal/alloy core, and current hydraulic pressure (bar).
 */
public record PolymerExtruderRecipeInput(
        ItemStack polymer,
        ItemStack core,
        int pressure
) implements RecipeInput {

    @Override
    public ItemStack getItem(int index) {
        return switch (index) {
            case 0 -> polymer;
            case 1 -> core;
            default -> ItemStack.EMPTY;
        };
    }

    @Override
    public int size() {
        return 2;
    }

    @Override
    public boolean isEmpty() {
        return polymer.isEmpty() && core.isEmpty();
    }
}
