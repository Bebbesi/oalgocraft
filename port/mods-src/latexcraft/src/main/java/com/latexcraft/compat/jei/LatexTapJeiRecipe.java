package com.latexcraft.compat.jei;

import com.latexcraft.ModConfig;
import com.latexcraft.fluid.FluidMath;
import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.machine.MachineRegistry;
import java.util.List;
import java.util.Locale;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;

/**
 * Immutable display recipe model for {@link LatexTapRecipeCategory}, representing standalone
 * tree-log latex extraction via {@code latexcraft:latex_tap}.
 *
 * <p>Deliberately free of {@code mezz.jei.*} and {@code net.minecraft.client.*} imports so helper
 * formulas remain directly unit-testable without JEI or client bootstrap.
 *
 * @param mode              whether the tap drips into a Latex Vat or fills a Glass Bottle
 * @param logInputs         valid {@code #minecraft:logs} stacks the tap can mount onto
 * @param tapStack          the {@code latexcraft:latex_tap} item stack
 * @param secondaryStack    {@code latexcraft:latex_vat} (vat mode) or {@code minecraft:glass_bottle} (bottle mode)
 * @param fluidOutputMb     produced {@code latexcraft:liquid_latex} volume in mB
 * @param dripIntervalTicks configured ticks between individual tap drips
 * @param dripAmountMb      configured mB produced per drip
 * @param itemOutput        {@code latexcraft:raw_latex_bottle} in bottle mode, or {@link ItemStack#EMPTY} in vat mode
 */
public record LatexTapJeiRecipe(
        Mode mode,
        List<ItemStack> logInputs,
        ItemStack tapStack,
        ItemStack secondaryStack,
        int fluidOutputMb,
        int dripIntervalTicks,
        int dripAmountMb,
        ItemStack itemOutput
) {
    public enum Mode {
        VAT_DRIP,
        BOTTLE_FILL
    }

    public LatexTapJeiRecipe {
        logInputs = logInputs == null ? List.of() : List.copyOf(logInputs);
        tapStack = tapStack == null ? ItemStack.EMPTY : tapStack;
        secondaryStack = secondaryStack == null ? ItemStack.EMPTY : secondaryStack;
        fluidOutputMb = Math.max(1, fluidOutputMb);
        dripIntervalTicks = Math.max(FluidMath.MIN_TAP_INTERVAL_TICKS, dripIntervalTicks);
        dripAmountMb = Math.max(1, dripAmountMb);
        itemOutput = itemOutput == null ? ItemStack.EMPTY : itemOutput;
    }

    /**
     * Total ticks required to produce one display cycle ({@link #dripIntervalTicks()} for a single
     * vat drip, or the full 250 mB spout fill duration for a raw latex bottle).
     */
    public int totalCycleTicks() {
        if (mode == Mode.BOTTLE_FILL) {
            return computeBottleFillTicks(dripIntervalTicks, dripAmountMb);
        }
        return dripIntervalTicks;
    }

    /**
     * Pure-Java helper calculating total ticks to fill one 250 mB {@code raw_latex_bottle} from a
     * mounted {@code latex_tap}.
     */
    public static int computeBottleFillTicks(int dripIntervalTicks, int dripAmountMb) {
        int safeInterval = Math.max(FluidMath.MIN_TAP_INTERVAL_TICKS, dripIntervalTicks);
        int safeAmount = Math.max(1, dripAmountMb);
        int dripsNeeded = (FluidMath.BOTTLE_VOLUME_MB + safeAmount - 1) / safeAmount;
        return Math.max(safeInterval, dripsNeeded * safeInterval);
    }

    /**
     * Formats a tick duration cleanly into seconds (e.g. {@code 100} -> {@code "5.0"},
     * {@code 250} -> {@code "12.5"}).
     */
    public static String formatSeconds(int ticks) {
        double seconds = Math.max(0, ticks) / 20.0;
        return String.format(Locale.ROOT, "%.1f", seconds);
    }

    /**
     * Builds the canonical pair of JEI tree-tapping entries (Vat fluid drip + Glass Bottle harvest)
     * reflecting the active {@link ModConfig} drip interval and drip volume.
     */
    public static List<LatexTapJeiRecipe> buildDefaultRecipes(List<ItemStack> logStacks) {
        int interval = Math.max(FluidMath.MIN_TAP_INTERVAL_TICKS, ModConfig.tapDripIntervalTicks());
        int dripAmount = Math.max(1, ModConfig.tapDripAmountMb());

        ItemStack tapStack = FluidRegistry.LATEX_TAP_ITEM.isBound()
                ? new ItemStack(FluidRegistry.LATEX_TAP_ITEM.get())
                : ItemStack.EMPTY;
        ItemStack vatStack = FluidRegistry.LATEX_VAT_ITEM.isBound()
                ? new ItemStack(FluidRegistry.LATEX_VAT_ITEM.get())
                : ItemStack.EMPTY;
        ItemStack bottleOut = MachineRegistry.RAW_LATEX_BOTTLE.isBound()
                ? new ItemStack(MachineRegistry.RAW_LATEX_BOTTLE.get())
                : ItemStack.EMPTY;

        LatexTapJeiRecipe vatDrip = new LatexTapJeiRecipe(
                Mode.VAT_DRIP,
                logStacks,
                tapStack,
                vatStack,
                dripAmount,
                interval,
                dripAmount,
                ItemStack.EMPTY
        );

        LatexTapJeiRecipe bottleFill = new LatexTapJeiRecipe(
                Mode.BOTTLE_FILL,
                logStacks,
                tapStack,
                new ItemStack(Items.GLASS_BOTTLE),
                FluidMath.BOTTLE_VOLUME_MB,
                interval,
                dripAmount,
                bottleOut
        );

        return List.of(vatDrip, bottleFill);
    }
}
