package com.latexcraft.v3.machine.synthesis;

import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.RecipeInput;
import net.neoforged.neoforge.fluids.FluidStack;

/**
 * Recipe input snapshot for the Latex-Steel Infusion Chamber ({@code latexcraft:latex_infusion}):
 * base blank/chassis (slot 0), boss/crystal core (slot 1), optional pressurized catalyst (slot 2),
 * pressurized liquid latex tank, and current chamber pressure in kPa.
 */
public record LatexInfusionRecipeInput(
        ItemStack base,
        ItemStack core,
        ItemStack catalyst,
        FluidStack fluid,
        int pressureKpa
) implements RecipeInput {
    public LatexInfusionRecipeInput {
        base = base == null ? ItemStack.EMPTY : base;
        core = core == null ? ItemStack.EMPTY : core;
        catalyst = catalyst == null ? ItemStack.EMPTY : catalyst;
        fluid = fluid == null ? FluidStack.EMPTY : fluid;
        pressureKpa = SynthesisMath.clampPressure(pressureKpa, InfusionChamberLogic.MAX_PRESSURE_KPA);
    }

    @Override
    public ItemStack getItem(int index) {
        return switch (index) {
            case 0 -> base;
            case 1 -> core;
            case 2 -> catalyst;
            default -> ItemStack.EMPTY;
        };
    }

    @Override
    public int size() {
        return 3;
    }

    @Override
    public boolean isEmpty() {
        return base.isEmpty() && core.isEmpty() && catalyst.isEmpty() && fluid.isEmpty();
    }

    public int fluidAmountMb() {
        return fluid.isEmpty() ? 0 : fluid.getAmount();
    }
}
