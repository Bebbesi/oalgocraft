package com.latexcraft.v3.machine.foundry;

import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Optional;

/**
 * Pure-Java mathematical, hydraulic-pressure, and recipe-resolution helpers for the
 * <strong>Steel-Rubber Laminator</strong> ({@code latexcraft:steel_rubber_laminator}).
 *
 * <p>Deliberately free of Minecraft static registry initialization so JUnit 5 tests can directly
 * verify laminating recipes, order-independent substrate+layer matching, hydraulic ram pressurization,
 * liquid-latex bonding adhesive consumption, 16-bit ContainerData clamping, and output stacking.
 */
public final class SteelLaminatorLogic {
    // Capacities & rates (all synced ContainerData ceilings strictly <= Short.MAX_VALUE = 32767)
    public static final int TANK_CAPACITY_MB = 4_000;
    public static final int BOTTLE_LATEX_MB = 250;
    public static final int BUCKET_VOLUME_MB = 1_000;
    public static final int ENERGY_CAPACITY_FE = 30_000;
    public static final int ENERGY_MAX_RECEIVE_FE = 300;
    public static final int DEFAULT_FE_PER_TICK = 30;
    public static final int DEFAULT_PRESS_TIME = 160;
    public static final int MAX_SYNCED_VALUE = Short.MAX_VALUE;

    // Hydraulic pressure curve (Bar)
    public static final int MIN_PRESSURE = 0;
    public static final int PRESS_WORK_THRESHOLD = 200;
    public static final int MAX_PRESSURE = 1_000;
    public static final int PRESSURE_GAIN_PER_TICK = 12;
    public static final int PRESSURE_DECAY_PER_TICK = 4;

    // Container slots
    public static final int SLOT_BASE_PLATE = 0;
    public static final int SLOT_LATEX_LAYER = 1;
    public static final int SLOT_FUEL = 2;
    public static final int SLOT_OUTPUT = 3;
    public static final int SLOT_COUNT = 4;

    // Synced ContainerData indices (10 signed 16-bit shorts)
    public static final int DATA_PROGRESS = 0;
    public static final int DATA_MAX_PROGRESS = 1;
    public static final int DATA_BURN_TIME = 2;
    public static final int DATA_BURN_DURATION = 3;
    public static final int DATA_FLUID_AMOUNT = 4;
    public static final int DATA_FLUID_CAPACITY = 5;
    public static final int DATA_ENERGY = 6;
    public static final int DATA_ENERGY_CAPACITY = 7;
    public static final int DATA_PRESSURE = 8;
    public static final int DATA_MAX_PRESSURE = 9;
    public static final int DATA_COUNT = 10;

    /**
     * Pure-Java descriptor of a built-in Steel-Rubber Laminator bonding recipe.
     *
     * @param id             canonical recipe path identifier
     * @param baseId         required structural metal/plate substrate ID
     * @param layerId        required elastomer/latex bonding layer ID
     * @param fluidCostMb    optional liquid-latex adhesive mB from internal tank ({@code 0} for dry bond)
     * @param outputId       canonical laminated output item ID
     * @param outputCount    output stack count per press cycle
     * @param pressTimeTicks hydraulic pressing duration in ticks
     * @param experience     XP awarded per press cycle
     */
    public record LaminateRecipeSpec(
            String id,
            String baseId,
            String layerId,
            int fluidCostMb,
            String outputId,
            int outputCount,
            int pressTimeTicks,
            float experience
    ) {
        public boolean matches(String slot0Id, String slot1Id, int latexFluidMb) {
            if (latexFluidMb < fluidCostMb) {
                return false;
            }
            if (slot0Id == null || slot0Id.isEmpty() || slot1Id == null || slot1Id.isEmpty()) {
                return false;
            }
            return (baseId.equals(slot0Id) && layerId.equals(slot1Id))
                    || (baseId.equals(slot1Id) && layerId.equals(slot0Id));
        }

        public boolean isSwappedMatch(String slot0Id, String slot1Id) {
            return !(baseId.equals(slot0Id) && layerId.equals(slot1Id))
                    && baseId.equals(slot1Id) && layerId.equals(slot0Id);
        }
    }

    private static final String ID_STEEL_INGOT = FoundryLaminatorIds.full(FoundryLaminatorIds.MOLTEN_FOUNDRY_STEEL_INGOT);
    private static final String ID_OBSIDIAN_RUBBER = FoundryLaminatorIds.full(FoundryLaminatorIds.MOLTEN_FOUNDRY_OBSIDIAN_RUBBER_INGOT);
    private static final String ID_STRUCTURAL_BEAM = FoundryLaminatorIds.full(FoundryLaminatorIds.MOLTEN_FOUNDRY_STRUCTURAL_BEAM);
    private static final String ID_ALLOY_ROD = FoundryLaminatorIds.full(FoundryLaminatorIds.MOLTEN_FOUNDRY_ALLOY_ROD);
    private static final String ID_TEMPERED_PLATE = FoundryLaminatorIds.full(FoundryLaminatorIds.MOLTEN_FOUNDRY_TEMPERED_PLATE);

    private static final String ID_ARMORED_PLATE = FoundryLaminatorIds.full(FoundryLaminatorIds.STEEL_LAMINATOR_ARMORED_PLATE);
    private static final String ID_BALLISTIC_MESH = FoundryLaminatorIds.full(FoundryLaminatorIds.STEEL_LAMINATOR_BALLISTIC_MESH);
    private static final String ID_BULKHEAD = FoundryLaminatorIds.full(FoundryLaminatorIds.STEEL_LAMINATOR_CONTAINMENT_BULKHEAD);
    private static final String ID_BOSS_LINING = FoundryLaminatorIds.full(FoundryLaminatorIds.STEEL_LAMINATOR_BOSS_ARMOR_LINING);
    private static final String ID_COMPOSITE_SHEET = FoundryLaminatorIds.full(FoundryLaminatorIds.STEEL_LAMINATOR_COMPOSITE_SHEET);
    private static final String ID_HYDRAULIC_SEAL = FoundryLaminatorIds.full(FoundryLaminatorIds.STEEL_LAMINATOR_HYDRAULIC_SEAL);

    private static final List<LaminateRecipeSpec> BUILTIN_RECIPES = List.of(
            // Wave-1 Dimension Mineral Flagship Lamination Recipes (Ferro-Polymer, Chrome-Ferrite, Elastium, Carbon-Black, Silicone, Aether-Elastomer)
            new LaminateRecipeSpec(
                    "steel_laminator_armored_plate_from_ferro_polymer",
                    "latexcraft:ferro_polymer_plate",
                    ModIds.full(ModIds.VULCANIZED_RUBBER),
                    0,
                    ID_ARMORED_PLATE,
                    2,
                    160,
                    1.05F
            ),
            new LaminateRecipeSpec(
                    "steel_laminator_armored_plate_from_chrome_ferrite",
                    "latexcraft:chrome_ferrite_plate",
                    ModIds.full(ModIds.VULCANIZED_RUBBER),
                    250,
                    ID_ARMORED_PLATE,
                    2,
                    160,
                    1.00F
            ),
            new LaminateRecipeSpec(
                    "steel_laminator_ballistic_mesh_from_elastium",
                    "latexcraft:elastium_sheet",
                    "latexcraft:carbon_black_dust",
                    250,
                    ID_BALLISTIC_MESH,
                    3,
                    180,
                    1.30F
            ),
            new LaminateRecipeSpec(
                    "steel_laminator_containment_bulkhead_from_ferro_beam",
                    "latexcraft:ferro_polymer_plate",
                    ID_STRUCTURAL_BEAM,
                    250,
                    ID_BULKHEAD,
                    3,
                    220,
                    1.65F
            ),
            new LaminateRecipeSpec(
                    "steel_laminator_boss_armor_lining_from_aether",
                    "latexcraft:aether_elastomer_ingot",
                    ID_BALLISTIC_MESH,
                    500,
                    ID_BOSS_LINING,
                    2,
                    260,
                    2.60F
            ),
            new LaminateRecipeSpec(
                    "steel_laminator_hydraulic_seal_from_silicone",
                    "latexcraft:chrome_ferrite_plate",
                    "latexcraft:refined_silicone",
                    250,
                    ID_HYDRAULIC_SEAL,
                    4,
                    140,
                    0.95F
            ),
            // Armored Rubber-Steel Plates (standalone v1/v2/vanilla paths)
            new LaminateRecipeSpec(
                    "steel_laminator_armored_plate_from_tempered",
                    ID_TEMPERED_PLATE,
                    ModIds.full(ModIds.VULCANIZED_RUBBER),
                    0,
                    ID_ARMORED_PLATE,
                    2,
                    160,
                    0.90F
            ),
            new LaminateRecipeSpec(
                    "steel_laminator_armored_plate_from_steel",
                    ID_STEEL_INGOT,
                    ModIds.full(ModIds.LATEX_SHEET),
                    250,
                    ID_ARMORED_PLATE,
                    2,
                    180,
                    1.00F
            ),
            new LaminateRecipeSpec(
                    "steel_laminator_armored_plate_from_rubber_steel",
                    ModIds.full(ModIds.RUBBER_STEEL_INGOT),
                    ID_COMPOSITE_SHEET,
                    0,
                    ID_ARMORED_PLATE,
                    1,
                    160,
                    0.80F
            ),
            // Ballistic Elastomer Mesh
            new LaminateRecipeSpec(
                    "steel_laminator_ballistic_mesh_from_composite",
                    ID_COMPOSITE_SHEET,
                    ModIds.full(ModIds.LATEX_STRAP),
                    250,
                    ID_BALLISTIC_MESH,
                    2,
                    180,
                    1.00F
            ),
            new LaminateRecipeSpec(
                    "steel_laminator_ballistic_mesh_from_ring",
                    ModIds.full(ModIds.STEEL_RING),
                    ModIds.full(ModIds.VULCANIZED_RUBBER),
                    250,
                    ID_BALLISTIC_MESH,
                    2,
                    160,
                    0.85F
            ),
            new LaminateRecipeSpec(
                    "steel_laminator_ballistic_mesh_from_obsidian",
                    ID_OBSIDIAN_RUBBER,
                    ModIds.full(ModIds.LATEX_SHEET),
                    0,
                    ID_BALLISTIC_MESH,
                    2,
                    180,
                    1.10F
            ),
            // Containment Bulkhead Panels
            new LaminateRecipeSpec(
                    "steel_laminator_containment_bulkhead_from_beam",
                    ID_STRUCTURAL_BEAM,
                    ID_ARMORED_PLATE,
                    250,
                    ID_BULKHEAD,
                    2,
                    220,
                    1.40F
            ),
            new LaminateRecipeSpec(
                    "steel_laminator_containment_bulkhead_from_wall",
                    ModIdsV2.full(ModIdsV2.REINFORCED_PRISON_WALL),
                    ID_TEMPERED_PLATE,
                    250,
                    ID_BULKHEAD,
                    2,
                    200,
                    1.30F
            ),
            // Boss-Tier Armor Linings
            new LaminateRecipeSpec(
                    "steel_laminator_boss_armor_lining_from_obsidian",
                    ID_BALLISTIC_MESH,
                    ID_OBSIDIAN_RUBBER,
                    500,
                    ID_BOSS_LINING,
                    1,
                    260,
                    2.00F
            ),
            new LaminateRecipeSpec(
                    "steel_laminator_boss_armor_lining_from_amethyst",
                    ID_ARMORED_PLATE,
                    ModIdsV2.full(ModIdsV2.AMETHYST_LATEX_GEODE_CORE),
                    500,
                    ID_BOSS_LINING,
                    2,
                    280,
                    2.20F
            ),
            new LaminateRecipeSpec(
                    "steel_laminator_boss_armor_lining_from_netherite",
                    ID_BALLISTIC_MESH,
                    "minecraft:netherite_ingot",
                    500,
                    ID_BOSS_LINING,
                    3,
                    280,
                    2.50F
            ),
            // Laminated Composite Sheets
            new LaminateRecipeSpec(
                    "steel_laminator_composite_sheet_dry",
                    ModIds.full(ModIds.LATEX_SHEET),
                    ModIds.full(ModIds.VULCANIZED_RUBBER),
                    0,
                    ID_COMPOSITE_SHEET,
                    2,
                    120,
                    0.50F
            ),
            new LaminateRecipeSpec(
                    "steel_laminator_composite_sheet_wet",
                    ModIds.full(ModIds.LATEX_SHEET),
                    "minecraft:iron_nugget",
                    250,
                    ID_COMPOSITE_SHEET,
                    3,
                    140,
                    0.60F
            ),
            // Hydraulic Gasket Seals
            new LaminateRecipeSpec(
                    "steel_laminator_hydraulic_seal_dry",
                    ModIds.full(ModIds.STEEL_RING),
                    ModIds.full(ModIds.LATEX_SHEET),
                    0,
                    ID_HYDRAULIC_SEAL,
                    2,
                    120,
                    0.50F
            ),
            new LaminateRecipeSpec(
                    "steel_laminator_hydraulic_seal_goo",
                    ModIds.full(ModIds.STEEL_RING),
                    ModIds.full(ModIds.LATEX_GOO_BALL),
                    250,
                    ID_HYDRAULIC_SEAL,
                    4,
                    140,
                    0.65F
            ),
            // Industrial Structural Lamination Chains
            new LaminateRecipeSpec(
                    "steel_laminator_reinforced_prison_wall",
                    ID_BULKHEAD,
                    ModIds.full(ModIds.RUBBER_STEEL_BLOCK),
                    0,
                    ModIdsV2.full(ModIdsV2.REINFORCED_PRISON_WALL),
                    4,
                    160,
                    0.90F
            ),
            new LaminateRecipeSpec(
                    "steel_laminator_rubber_steel_grate",
                    ID_ALLOY_ROD,
                    ModIds.full(ModIds.VULCANIZED_RUBBER),
                    0,
                    ModIds.full(ModIds.RUBBER_STEEL_GRATE),
                    4,
                    140,
                    0.60F
            ),
            new LaminateRecipeSpec(
                    "steel_laminator_padded_latex_block",
                    ID_COMPOSITE_SHEET,
                    ModIds.full(ModIds.BLACK_LATEX_BLOCK),
                    250,
                    ModIds.full(ModIds.PADDED_LATEX_BLOCK),
                    4,
                    140,
                    0.70F
            )
    );

    private SteelLaminatorLogic() {}

    public static List<LaminateRecipeSpec> getBuiltinRecipes() {
        return BUILTIN_RECIPES;
    }

    public static Optional<LaminateRecipeSpec> resolveBuiltinRecipe(String slot0Id, String slot1Id, int latexFluidMb) {
        int safeFluid = Math.max(0, latexFluidMb);
        for (LaminateRecipeSpec spec : BUILTIN_RECIPES) {
            if (spec.matches(slot0Id, slot1Id, safeFluid)) {
                return Optional.of(spec);
            }
        }
        return Optional.empty();
    }

    /**
     * Advances hydraulic ram pressure (0..1000 Bar) per tick.
     */
    public static int stepPressure(int currentPressure, boolean pressurized) {
        int clamped = clampPressure(currentPressure);
        if (pressurized) {
            return Math.min(MAX_PRESSURE, clamped + PRESSURE_GAIN_PER_TICK);
        }
        return Math.max(MIN_PRESSURE, clamped - PRESSURE_DECAY_PER_TICK);
    }

    public static boolean isPressurizedForBonding(int currentPressure) {
        return currentPressure >= PRESS_WORK_THRESHOLD;
    }

    /**
     * Returns pressing progress step per tick (1 normally; 2 at peak hydraulic compression >= 850 Bar).
     */
    public static int computePressSpeedStep(int currentPressure) {
        if (currentPressure < PRESS_WORK_THRESHOLD) {
            return 0;
        }
        return currentPressure >= 850 ? 2 : 1;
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

    public static int clampPressTime(int ticks) {
        if (ticks <= 0) {
            return DEFAULT_PRESS_TIME;
        }
        return Math.min(ticks, MAX_SYNCED_VALUE);
    }

    public static int clampProgress(int progress, int maxProgress) {
        int safeMax = clampPressTime(maxProgress);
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

    public static int clampPressure(int pressure) {
        return Math.max(MIN_PRESSURE, Math.min(pressure, MAX_PRESSURE));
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
}
