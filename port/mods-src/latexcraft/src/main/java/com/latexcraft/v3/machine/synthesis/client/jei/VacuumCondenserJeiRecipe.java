package com.latexcraft.v3.machine.synthesis.client.jei;

import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.machine.MachineRegistry;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v3.machine.synthesis.ModSynthesisMachinesV3;
import com.latexcraft.v3.machine.synthesis.VacuumCondenserLogic;
import java.util.List;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;

/**
 * Immutable JEI display model describing the 4 harvesting &amp; condensation modes of the
 * <strong>Vacuum Latex Condenser</strong> ({@code latexcraft:vacuum_latex_condenser}).
 */
public record VacuumCondenserJeiRecipe(
        String labelKey,
        String detailKey,
        ItemStack sourceIcon,
        ItemStack containerInput,
        int fluidOutputMb,
        ItemStack itemOutput
) {
    public VacuumCondenserJeiRecipe {
        sourceIcon = sourceIcon == null ? ItemStack.EMPTY : sourceIcon;
        containerInput = containerInput == null ? ItemStack.EMPTY : containerInput;
        fluidOutputMb = Math.max(0, fluidOutputMb);
        itemOutput = itemOutput == null ? ItemStack.EMPTY : itemOutput;
    }

    public static List<VacuumCondenserJeiRecipe> buildDefaultRecipes() {
        ItemStack latexLog = BuiltInRegistries.ITEM.getOptional(ModIdsV2.id(ModIdsV2.LATEX_TREE_LOG))
                .map(ItemStack::new)
                .orElseGet(() -> new ItemStack(Items.OAK_LOG));
        ItemStack latexBucket = FluidRegistry.LIQUID_LATEX_BUCKET.isBound()
                ? new ItemStack(FluidRegistry.LIQUID_LATEX_BUCKET.get())
                : new ItemStack(Items.BUCKET);
        ItemStack pearl = ModSynthesisMachinesV3.VACUUM_CONDENSER_RUBBER_PEARL.isBound()
                ? new ItemStack(ModSynthesisMachinesV3.VACUUM_CONDENSER_RUBBER_PEARL.get())
                : ItemStack.EMPTY;
        ItemStack mistCanister = ModSynthesisMachinesV3.VACUUM_CONDENSER_MIST_CANISTER.isBound()
                ? new ItemStack(ModSynthesisMachinesV3.VACUUM_CONDENSER_MIST_CANISTER.get())
                : ItemStack.EMPTY;
        ItemStack rawBottle = MachineRegistry.RAW_LATEX_BOTTLE.isBound()
                ? new ItemStack(MachineRegistry.RAW_LATEX_BOTTLE.get())
                : ItemStack.EMPTY;

        return List.of(
                new VacuumCondenserJeiRecipe(
                        "jei.latexcraft.vacuum_condenser.mode_dim",
                        "jei.latexcraft.vacuum_condenser.mode_dim_desc",
                        mistCanister,
                        new ItemStack(Items.GLASS_BOTTLE),
                        VacuumCondenserLogic.DIM_MIST_BASE_MB_PER_SEC,
                        mistCanister
                ),
                new VacuumCondenserJeiRecipe(
                        "jei.latexcraft.vacuum_condenser.mode_tree",
                        "jei.latexcraft.vacuum_condenser.mode_tree_desc",
                        latexLog,
                        new ItemStack(Items.GLASS_BOTTLE),
                        VacuumCondenserLogic.LATEX_TREE_LOG_BONUS_MB_PER_SEC,
                        rawBottle
                ),
                new VacuumCondenserJeiRecipe(
                        "jei.latexcraft.vacuum_condenser.mode_pool",
                        "jei.latexcraft.vacuum_condenser.mode_pool_desc",
                        latexBucket,
                        new ItemStack(Items.BUCKET),
                        VacuumCondenserLogic.ADJACENT_LIQUID_BONUS_MB_PER_SEC,
                        latexBucket
                ),
                new VacuumCondenserJeiRecipe(
                        "jei.latexcraft.vacuum_condenser.mode_pearl",
                        "jei.latexcraft.vacuum_condenser.mode_pearl_desc",
                        latexBucket,
                        ItemStack.EMPTY,
                        VacuumCondenserLogic.PEARL_FLUID_COST_MB,
                        pearl
                )
        );
    }
}
