package com.latexcraft.v3.machine.foundry;

import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Optional;

/**
 * Pure-Java mathematical, thermal, fluid-fuel, and recipe-resolution helpers for the
 * <strong>Molten Latex Foundry</strong> ({@code latexcraft:molten_latex_foundry}).
 *
 * <p>Deliberately free of Minecraft static registry initialization so JUnit 5 tests can directly
 * verify molten alloying recipes, order-independent dual-slot matching, molten-latex self-heating
 * fuel reservation, crucible temperature dynamics, 16-bit ContainerData clamping, and output stacking.
 */
public final class MoltenFoundryLogic {
    // Capacities & rates (all synced ContainerData ceilings strictly <= Short.MAX_VALUE = 32767)
    public static final int TANK_CAPACITY_MB = 8_000;
    public static final int BUCKET_VOLUME_MB = 1_000;
    public static final int ENERGY_CAPACITY_FE = 30_000;
    public static final int ENERGY_MAX_RECEIVE_FE = 400;
    public static final int DEFAULT_FE_PER_TICK = 40;
    public static final int DEFAULT_COOK_TIME = 200;
    public static final int MAX_SYNCED_VALUE = Short.MAX_VALUE;

    // Molten Black Latex Lava self-heating parameters
    public static final int MOLTEN_FUEL_COST_MB = 100;
    public static final int MOLTEN_FUEL_BURN_TICKS = 400;

    // Crucible thermal curve (Celsius)
    public static final int AMBIENT_HEAT = 20;
    public static final int MIN_SMELT_HEAT = 300;
    public static final int MAX_HEAT = 1_600;
    public static final int HEAT_GAIN_PER_TICK = 8;
    public static final int HEAT_LOSS_PER_TICK = 2;

    // Container slots
    public static final int SLOT_PRIMARY = 0;
    public static final int SLOT_SECONDARY = 1;
    public static final int SLOT_FUEL = 2;
    public static final int SLOT_OUTPUT = 3;
    public static final int SLOT_COUNT = 4;

    // Synced ContainerData indices (10 signed 16-bit shorts, all max <= 30000 < 32767)
    public static final int DATA_PROGRESS = 0;
    public static final int DATA_MAX_PROGRESS = 1;
    public static final int DATA_BURN_TIME = 2;
    public static final int DATA_BURN_DURATION = 3;
    public static final int DATA_FLUID_AMOUNT = 4;
    public static final int DATA_FLUID_CAPACITY = 5;
    public static final int DATA_ENERGY = 6;
    public static final int DATA_ENERGY_CAPACITY = 7;
    public static final int DATA_HEAT = 8;
    public static final int DATA_MAX_HEAT = 9;
    public static final int DATA_COUNT = 10;

    /**
     * Pure-Java descriptor of a built-in Molten Latex Foundry alloying recipe.
     *
     * @param id              canonical recipe path identifier
     * @param primaryId       required first solid ingredient item ID
     * @param secondaryId     optional second solid alloying ingredient item ID ({@code null} if single-input)
     * @param fluidCostMb     required Molten Black Latex Lava in mB from the reservoir
     * @param outputId        canonical forged output item ID
     * @param outputCount     items produced per smelting cycle
     * @param cookTimeTicks   alloying duration in ticks
     * @param experience      XP awarded per smelt
     */
    public record AlloyRecipeSpec(
            String id,
            String primaryId,
            String secondaryId,
            int fluidCostMb,
            String outputId,
            int outputCount,
            int cookTimeTicks,
            float experience
    ) {
        public boolean hasSecondary() {
            return secondaryId != null && !secondaryId.isEmpty();
        }

        /**
         * Order-independent match against slots 0 &amp; 1 plus reservoir fluid level.
         */
        public boolean matches(String slot0Id, String slot1Id, int moltenFluidMb) {
            if (moltenFluidMb < fluidCostMb) {
                return false;
            }
            boolean has0 = slot0Id != null && !slot0Id.isEmpty();
            boolean has1 = slot1Id != null && !slot1Id.isEmpty();
            if (!hasSecondary()) {
                return (has0 && !has1 && primaryId.equals(slot0Id))
                        || (!has0 && has1 && primaryId.equals(slot1Id));
            }
            if (!has0 || !has1) {
                return false;
            }
            return (primaryId.equals(slot0Id) && secondaryId.equals(slot1Id))
                    || (primaryId.equals(slot1Id) && secondaryId.equals(slot0Id));
        }

        /**
         * Returns whether slot 0 matched {@code secondaryId} and slot 1 matched {@code primaryId}.
         */
        public boolean isSwappedMatch(String slot0Id, String slot1Id) {
            if (!hasSecondary()) {
                return (slot0Id == null || slot0Id.isEmpty()) && primaryId.equals(slot1Id);
            }
            return !(primaryId.equals(slot0Id) && secondaryId.equals(slot1Id))
                    && primaryId.equals(slot1Id) && secondaryId.equals(slot0Id);
        }
    }

    private static final String ID_STEEL_INGOT = FoundryLaminatorIds.full(FoundryLaminatorIds.MOLTEN_FOUNDRY_STEEL_INGOT);
    private static final String ID_OBSIDIAN_RUBBER = FoundryLaminatorIds.full(FoundryLaminatorIds.MOLTEN_FOUNDRY_OBSIDIAN_RUBBER_INGOT);
    private static final String ID_STRUCTURAL_BEAM = FoundryLaminatorIds.full(FoundryLaminatorIds.MOLTEN_FOUNDRY_STRUCTURAL_BEAM);
    private static final String ID_ALLOY_ROD = FoundryLaminatorIds.full(FoundryLaminatorIds.MOLTEN_FOUNDRY_ALLOY_ROD);
    private static final String ID_SLAG_CATALYST = FoundryLaminatorIds.full(FoundryLaminatorIds.MOLTEN_FOUNDRY_SLAG_CATALYST);
    private static final String ID_TEMPERED_PLATE = FoundryLaminatorIds.full(FoundryLaminatorIds.MOLTEN_FOUNDRY_TEMPERED_PLATE);

    private static final List<AlloyRecipeSpec> BUILTIN_RECIPES = List.of(
            // Wave-1 Dimension Mineral Flagship Alloying Recipes (Obsidian-Quartz, Ferro-Polymer, Chrome-Ferrite, Vulcanite, Cinnabar, Abyssal Latexite)
            new AlloyRecipeSpec(
                    "molten_foundry_obsidian_rubber_from_obsidian_quartz",
                    "latexcraft:obsidian_quartz_shard",
                    ModIds.full(ModIds.VULCANIZED_RUBBER),
                    250,
                    ID_OBSIDIAN_RUBBER,
                    2,
                    200,
                    1.25F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_obsidian_rubber_from_polished_quartz",
                    "latexcraft:polished_obsidian_quartz",
                    "latexcraft:raw_vulcanite",
                    500,
                    ID_OBSIDIAN_RUBBER,
                    4,
                    240,
                    1.80F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_steel_ingot_from_ferro_polymer",
                    "latexcraft:ferro_polymer_ingot",
                    "latexcraft:raw_vulcanite",
                    250,
                    ID_STEEL_INGOT,
                    3,
                    200,
                    1.45F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_steel_ingot_from_chrome_ferrite",
                    "latexcraft:chrome_ferrite_ingot",
                    "latexcraft:raw_vulcanite",
                    250,
                    ID_STEEL_INGOT,
                    2,
                    200,
                    1.25F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_structural_beam_from_ferro_chrome",
                    "latexcraft:ferro_polymer_ingot",
                    "latexcraft:chrome_ferrite_ingot",
                    500,
                    ID_STRUCTURAL_BEAM,
                    3,
                    240,
                    1.65F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_slag_catalyst_from_vulcanite_cinnabar",
                    "latexcraft:raw_vulcanite",
                    "latexcraft:cinnabar_crystal",
                    250,
                    ID_SLAG_CATALYST,
                    3,
                    160,
                    1.15F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_tempered_plate_from_abyssal_chrome",
                    "latexcraft:abyssal_latexite_ingot",
                    "latexcraft:chrome_ferrite_plate",
                    500,
                    ID_TEMPERED_PLATE,
                    3,
                    220,
                    1.70F
            ),
            // High-tier Molten-Latex Steel Ingots (standalone v1/v2/vanilla paths)
            new AlloyRecipeSpec(
                    "molten_foundry_steel_ingot_from_rubber_steel",
                    ModIds.full(ModIds.RUBBER_STEEL_INGOT),
                    "minecraft:iron_ingot",
                    250,
                    ID_STEEL_INGOT,
                    2,
                    200,
                    1.00F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_steel_ingot_from_netherite_scrap",
                    ModIds.full(ModIds.RUBBER_STEEL_INGOT),
                    "minecraft:netherite_scrap",
                    500,
                    ID_STEEL_INGOT,
                    4,
                    260,
                    2.00F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_steel_ingot_from_chrome_cluster",
                    ModIdsV2.full(ModIdsV2.CHROME_MINERAL_CLUSTER),
                    "minecraft:iron_ingot",
                    250,
                    ID_STEEL_INGOT,
                    2,
                    220,
                    1.20F
            ),
            // Obsidian-Rubber Ingots
            new AlloyRecipeSpec(
                    "molten_foundry_obsidian_rubber_from_obsidian",
                    "minecraft:obsidian",
                    ModIds.full(ModIds.VULCANIZED_RUBBER),
                    250,
                    ID_OBSIDIAN_RUBBER,
                    2,
                    220,
                    1.10F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_obsidian_rubber_from_crystal",
                    ModIdsV2.full(ModIdsV2.OBSIDIAN_LATEX_CRYSTAL),
                    ModIds.full(ModIds.VULCANIZED_RUBBER),
                    250,
                    ID_OBSIDIAN_RUBBER,
                    3,
                    200,
                    1.40F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_obsidian_rubber_from_quartz",
                    "minecraft:obsidian",
                    "minecraft:quartz",
                    500,
                    ID_OBSIDIAN_RUBBER,
                    2,
                    240,
                    1.30F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_obsidian_rubber_from_crimson_resin",
                    ModIdsV2.full(ModIdsV2.CRIMSON_RESIN_STONE),
                    ID_SLAG_CATALYST,
                    250,
                    ID_OBSIDIAN_RUBBER,
                    2,
                    200,
                    1.10F
            ),
            // Reinforced Structural Beams
            new AlloyRecipeSpec(
                    "molten_foundry_structural_beam_from_pillar",
                    ID_STEEL_INGOT,
                    ModIdsV2.full(ModIdsV2.INDUSTRIAL_STEEL_PILLAR),
                    250,
                    ID_STRUCTURAL_BEAM,
                    2,
                    240,
                    1.30F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_structural_beam_from_block",
                    ModIds.full(ModIds.RUBBER_STEEL_BLOCK),
                    ID_ALLOY_ROD,
                    500,
                    ID_STRUCTURAL_BEAM,
                    3,
                    280,
                    1.60F
            ),
            // Vulcanized Alloy Rods
            new AlloyRecipeSpec(
                    "molten_foundry_alloy_rod_from_steel",
                    ID_STEEL_INGOT,
                    ModIds.full(ModIds.STEEL_RING),
                    150,
                    ID_ALLOY_ROD,
                    4,
                    160,
                    0.70F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_alloy_rod_from_iron",
                    "minecraft:iron_ingot",
                    ModIds.full(ModIds.LATEX_STRAP),
                    250,
                    ID_ALLOY_ROD,
                    2,
                    180,
                    0.60F
            ),
            // Crimson Crucible Slag Catalysts
            new AlloyRecipeSpec(
                    "molten_foundry_slag_catalyst_from_crimson",
                    ModIdsV2.full(ModIdsV2.CRIMSON_CRYSTAL_CLUSTER),
                    "minecraft:blaze_powder",
                    250,
                    ID_SLAG_CATALYST,
                    2,
                    180,
                    0.90F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_slag_catalyst_from_magma",
                    "minecraft:magma_cream",
                    "minecraft:gunpowder",
                    250,
                    ID_SLAG_CATALYST,
                    2,
                    160,
                    0.80F
            ),
            // Tempered Crucible Plates
            new AlloyRecipeSpec(
                    "molten_foundry_tempered_plate_from_steel",
                    ID_STEEL_INGOT,
                    ID_SLAG_CATALYST,
                    250,
                    ID_TEMPERED_PLATE,
                    2,
                    220,
                    1.20F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_tempered_plate_from_obsidian",
                    ID_OBSIDIAN_RUBBER,
                    ModIds.full(ModIds.RUBBER_STEEL_INGOT),
                    250,
                    ID_TEMPERED_PLATE,
                    2,
                    220,
                    1.20F
            ),
            // High-Yield Bulk Foundry Smelts
            new AlloyRecipeSpec(
                    "molten_foundry_rubber_steel_bulk",
                    "minecraft:iron_block",
                    ModIds.full(ModIds.RUBBER_BLOCK),
                    500,
                    ModIds.full(ModIds.RUBBER_STEEL_INGOT),
                    12,
                    260,
                    1.80F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_vulcanized_portal_frame",
                    ModIdsV2.full(ModIdsV2.VULCANIZED_BASALT),
                    ID_OBSIDIAN_RUBBER,
                    500,
                    ModIdsV2.full(ModIdsV2.VULCANIZED_PORTAL_FRAME),
                    2,
                    260,
                    1.50F
            ),
            new AlloyRecipeSpec(
                    "molten_foundry_gilded_obsidian_bricks",
                    ModIdsV2.full(ModIdsV2.VULCANIZED_BASALT_BRICKS),
                    "minecraft:gold_ingot",
                    250,
                    ModIdsV2.full(ModIdsV2.GILDED_OBSIDIAN_BRICKS),
                    4,
                    200,
                    1.00F
            )
    );

    private MoltenFoundryLogic() {}

    public static List<AlloyRecipeSpec> getBuiltinRecipes() {
        return BUILTIN_RECIPES;
    }

    public static Optional<AlloyRecipeSpec> resolveBuiltinRecipe(String slot0Id, String slot1Id, int moltenFluidMb) {
        int safeFluid = Math.max(0, moltenFluidMb);
        for (AlloyRecipeSpec spec : BUILTIN_RECIPES) {
            if (spec.matches(slot0Id, slot1Id, safeFluid)) {
                return Optional.of(spec);
            }
        }
        return Optional.empty();
    }

    /**
     * Returns {@code true} when the reservoir holds enough Molten Black Latex Lava to burn
     * {@link #MOLTEN_FUEL_COST_MB} for self-heating WITHOUT starving the active recipe's alloying cost.
     */
    public static boolean canBurnMoltenLatexAsFuel(int storedFluidMb, int recipeFluidCostMb) {
        int required = Math.max(0, recipeFluidCostMb) + MOLTEN_FUEL_COST_MB;
        return storedFluidMb >= required;
    }

    /**
     * Advances crucible temperature by one server tick, warming while heated and cooling toward
     * {@link #AMBIENT_HEAT} when unpowered.
     */
    public static int stepCrucibleHeat(int currentHeat, boolean heated) {
        int clamped = clampHeat(currentHeat);
        if (heated) {
            return Math.min(MAX_HEAT, clamped + HEAT_GAIN_PER_TICK);
        }
        return Math.max(AMBIENT_HEAT, clamped - HEAT_LOSS_PER_TICK);
    }

    /**
     * Returns whether crucible heat is high enough to advance molten alloying progress.
     */
    public static boolean isAtSmeltingTemperature(int currentHeat) {
        return currentHeat >= MIN_SMELT_HEAT;
    }

    /**
     * Computes smelting progress increment per tick (1 normally; 2 when crucible is superheated >= 1200°C).
     */
    public static int computeSmeltSpeedStep(int currentHeat) {
        if (currentHeat < MIN_SMELT_HEAT) {
            return 0;
        }
        return currentHeat >= 1200 ? 2 : 1;
    }

    public static boolean shouldConsumeFe(int burnTimeRemaining, int storedEnergy, int fePerTick) {
        return burnTimeRemaining <= 0 && fePerTick > 0 && storedEnergy >= fePerTick;
    }

    public static boolean canAcceptOutput(
            String currentOutputId,
            int currentOutputCount,
            int maxStackSize,
            String recipeOutputId,
            int recipeOutputCount
    ) {
        if (recipeOutputId == null || recipeOutputId.isEmpty() || recipeOutputCount <= 0 || maxStackSize <= 0) {
            return false;
        }
        if (currentOutputId == null || currentOutputId.isEmpty() || currentOutputCount <= 0) {
            return recipeOutputCount <= maxStackSize;
        }
        return currentOutputId.equals(recipeOutputId)
                && (currentOutputCount + recipeOutputCount) <= maxStackSize;
    }

    public static int clampFluid(int amountMb, int capacityMb) {
        int safeCap = Math.max(0, Math.min(capacityMb, MAX_SYNCED_VALUE));
        return Math.max(0, Math.min(amountMb, safeCap));
    }

    public static int clampEnergy(int energyFe, int capacityFe) {
        int safeCap = Math.max(0, Math.min(capacityFe, MAX_SYNCED_VALUE));
        return Math.max(0, Math.min(energyFe, safeCap));
    }

    public static int clampCookTime(int ticks) {
        if (ticks <= 0) {
            return DEFAULT_COOK_TIME;
        }
        return Math.min(ticks, MAX_SYNCED_VALUE);
    }

    public static int clampProgress(int progress, int maxProgress) {
        int safeMax = clampCookTime(maxProgress);
        return Math.max(0, Math.min(progress, safeMax));
    }

    public static int clampBurnTime(int burnTime) {
        return Math.max(0, Math.min(burnTime, MAX_SYNCED_VALUE));
    }

    public static int clampBurnDuration(int burnDuration, int burnTime) {
        int safeBurn = clampBurnTime(burnTime);
        int clamped = Math.max(0, Math.min(burnDuration, MAX_SYNCED_VALUE));
        return Math.max(clamped, safeBurn);
    }

    public static int clampHeat(int heat) {
        return Math.max(AMBIENT_HEAT, Math.min(heat, MAX_HEAT));
    }

    public static float sanitizeExperience(float experience) {
        return Float.isFinite(experience) ? Math.max(0.0F, experience) : 0.0F;
    }

    public static float computeProgressRatio(int value, int max) {
        if (max <= 0 || value <= 0) {
            return 0.0F;
        }
        return Math.min(1.0F, (float) value / (float) max);
    }

    public static int computeScaledPixels(int value, int max, int maxPixels) {
        if (value <= 0 || max <= 0 || maxPixels <= 0) {
            return 0;
        }
        if (value >= max) {
            return maxPixels;
        }
        return Math.max(1, (int) Math.ceil((double) value * maxPixels / (double) max));
    }

    public static boolean isMoltenBucketId(String itemId) {
        return FoundryLaminatorIds.MOLTEN_LATEX_BUCKET_PRIMARY.equals(itemId);
    }
}
