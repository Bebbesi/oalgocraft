package com.latexcraft.v3.machine.vulcanizer;

import com.latexcraft.ModIds;
import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.Set;

/**
 * Pure-Java mathematical, thermodynamic, fluid-classification, and recipe-resolution helpers for
 * the V3 Industrial Vulcanizer ({@code latexcraft:industrial_vulcanizer}).
 *
 * <p>Kept strictly free of Minecraft registry/bootstrap static initialization so JUnit 5 tests can
 * verify curing recipes, heat curves, fluid/catalyst consumption, NBT clamping, and GUI gauge math
 * directly.
 */
public final class IndustrialVulcanizerLogic {
    // Capacities & thermodynamic constants (all <= Short.MAX_VALUE for 16-bit ContainerData sync)
    public static final int TANK_CAPACITY_MB = 8_000;
    public static final int ENERGY_CAPACITY_FE = 32_000;
    public static final int ENERGY_MAX_RECEIVE_FE = 400;
    public static final int DEFAULT_FE_PER_TICK = 32;
    public static final int DEFAULT_COOK_TIME = 160;
    public static final int BOTTLE_LATEX_MB = 250;
    public static final int BUCKET_LATEX_MB = 1_000;
    public static final int MAX_SYNCED_SHORT = Short.MAX_VALUE;

    // Chamber temperature scale (20 C ambient .. 1000 C superheated vulcanizing autoclave)
    public static final int AMBIENT_HEAT = 20;
    public static final int MOLTEN_BASELINE_HEAT = 360;
    public static final int OVERDRIVE_HEAT_THRESHOLD = 750;
    public static final int MAX_HEAT = 1_000;
    public static final int HEAT_GAIN_POWERED = 4;
    public static final int HEAT_GAIN_MOLTEN_BONUS = 4;
    public static final int HEAT_COOL_RATE = 2;

    // Subtle audio cooldown (minimum ticks between active curing sound triggers)
    public static final int SOUND_COOLDOWN_TICKS = 90;

    // Container slots
    public static final int SLOT_PRIMARY = 0;
    public static final int SLOT_CATALYST = 1;
    public static final int SLOT_FUEL = 2;
    public static final int SLOT_OUTPUT = 3;
    public static final int SLOT_BYPRODUCT = 4;
    public static final int SLOT_COUNT = 5;

    // ContainerData indices
    public static final int DATA_PROGRESS = 0;
    public static final int DATA_MAX_PROGRESS = 1;
    public static final int DATA_BURN_TIME = 2;
    public static final int DATA_BURN_DURATION = 3;
    public static final int DATA_FLUID_AMOUNT = 4;
    public static final int DATA_FLUID_CAPACITY = 5;
    public static final int DATA_ENERGY = 6;
    public static final int DATA_ENERGY_CAPACITY = 7;
    public static final int DATA_HEAT = 8;
    public static final int DATA_FLUID_KIND = 9;
    public static final int DATA_COUNT = 10;

    // Synced fluid visual kinds for GUI tank rendering
    public static final int FLUID_KIND_EMPTY = 0;
    public static final int FLUID_KIND_LIQUID_LATEX = 1;
    public static final int FLUID_KIND_BLACK_LATEX = 2;
    public static final int FLUID_KIND_WHITE_LATEX = 3;
    public static final int FLUID_KIND_MOLTEN_LATEX = 4;
    public static final int FLUID_KIND_LIQUID_GOO = 5;

    // Recipe fluid requirement modes
    public static final String FLUID_REQ_NONE = "none";
    public static final String FLUID_REQ_ANY_LATEX = "any_latex";
    public static final String FLUID_REQ_LIQUID_LATEX = "liquid_latex";
    public static final String FLUID_REQ_MOLTEN_LATEX = "molten_latex";

    // Canonical fluid IDs
    private static final String ID_BLACK_LATEX = ModIdsV2.full(ModIdsV2.BLACK_LIQUID_LATEX);
    private static final String ID_BLACK_LATEX_FLOW = ModIdsV2.full(ModIdsV2.BLACK_LIQUID_LATEX_FLOWING);
    private static final String ID_WHITE_LATEX = ModIdsV2.full(ModIdsV2.WHITE_LIQUID_LATEX);
    private static final String ID_WHITE_LATEX_FLOW = ModIdsV2.full(ModIdsV2.WHITE_LIQUID_LATEX_FLOWING);
    private static final String ID_LIQUID_GOO = ModIdsV2.full(ModIdsV2.LIQUID_GOO);
    private static final String ID_LIQUID_GOO_FLOW = ModIdsV2.full(ModIdsV2.LIQUID_GOO_FLOWING);

    // Canonical item IDs
    private static final String ID_RAW_LATEX_BOTTLE = ModIds.full(ModIds.RAW_LATEX_BOTTLE);
    private static final String ID_LATEX_SHEET = ModIds.full(ModIds.LATEX_SHEET);
    private static final String ID_VULCANIZED_RUBBER = ModIds.full(ModIds.VULCANIZED_RUBBER);
    private static final String ID_RUBBER_STEEL_INGOT = ModIds.full(ModIds.RUBBER_STEEL_INGOT);
    private static final String ID_LATEX_GOO_BALL = ModIds.full(ModIds.LATEX_GOO_BALL);
    private static final String ID_RUBBER_BLOCK = ModIds.full(ModIds.RUBBER_BLOCK);
    private static final String ID_PADDED_LATEX_BLOCK = ModIds.full(ModIds.PADDED_LATEX_BLOCK);
    private static final String ID_HAZARD_RUBBER_BLOCK = ModIds.full(ModIds.HAZARD_RUBBER_BLOCK);
    private static final String ID_BLACK_LATEX_BLOCK = ModIds.full(ModIds.BLACK_LATEX_BLOCK);
    private static final String ID_CRIMSON_LATEX_BLOCK = ModIds.full(ModIds.CRIMSON_LATEX_BLOCK);
    private static final String ID_PROCESSED_LATEX_ORB = ModIdsV2.full(ModIdsV2.PROCESSED_LATEX_ORB);
    private static final String ID_VULCANIZED_BASALT = ModIdsV2.full(ModIdsV2.VULCANIZED_BASALT);
    private static final String ID_VULCANIZED_PORTAL_FRAME = ModIdsV2.full(ModIdsV2.VULCANIZED_PORTAL_FRAME);
    private static final String ID_VULCANIZER_RUBBER_SHEET = VulcanizerExtruderIds.full(VulcanizerExtruderIds.VULCANIZER_RUBBER_SHEET);
    private static final String ID_VULCANIZER_HARDENED_CORE = VulcanizerExtruderIds.full(VulcanizerExtruderIds.VULCANIZER_HARDENED_CORE);
    private static final String ID_VULCANIZER_ELASTOMER_PLATE = VulcanizerExtruderIds.full(VulcanizerExtruderIds.VULCANIZER_ELASTOMER_PLATE);

    private static final Set<String> CARBON_CATALYSTS = Set.of(
            "minecraft:coal",
            "minecraft:charcoal",
            "latexcraft:carbon_black_dust",
            "latexcraft:vulcanite_dust"
    );

    private static final Set<String> SULFUR_THERMAL_CATALYSTS = Set.of(
            "minecraft:blaze_powder",
            "minecraft:gunpowder",
            "minecraft:glowstone_dust",
            "latexcraft:vulcanite_crystal",
            "latexcraft:vulcanite_dust",
            "latexcraft:cinnabar_dust",
            "latexcraft:cinnabar_crystal"
    );

    private static final Set<String> CRIMSON_CATALYSTS = Set.of(
            "minecraft:redstone",
            "minecraft:magma_cream",
            "minecraft:blaze_powder",
            "latexcraft:cinnabar_dust",
            "latexcraft:cinnabar_crystal"
    );

    private static final Set<String> METAL_REINFORCEMENT_CATALYSTS = Set.of(
            "minecraft:iron_ingot",
            "latexcraft:chrome_ferrite_ingot",
            "latexcraft:ferro_polymer_ingot"
    );

    /**
     * Pure-Java curing recipe descriptor used for built-in fallback resolution and JUnit testing.
     */
    public record RecipeSpec(
            String id,
            String requiredPrimaryId,
            Set<String> allowedCatalystIds,
            String fluidRequirement,
            int fluidCostMb,
            int minHeat,
            String outputId,
            int outputCount,
            String byproductId,
            int byproductCount,
            float byproductChance,
            int cookTimeTicks,
            int fePerTick,
            float experience
    ) {
        public boolean consumesPrimary() {
            return requiredPrimaryId != null && !requiredPrimaryId.isEmpty();
        }

        public boolean consumesCatalyst() {
            return allowedCatalystIds != null && !allowedCatalystIds.isEmpty();
        }

        public boolean matchesIngredients(
                String primaryItemId,
                String catalystItemId,
                int fluidKind,
                int fluidMb
        ) {
            if (fluidCostMb > 0) {
                if (fluidMb < fluidCostMb || !matchesFluidRequirement(fluidRequirement, fluidKind)) {
                    return false;
                }
            }
            boolean hasPrimary = primaryItemId != null && !primaryItemId.isEmpty();
            boolean hasCatalyst = catalystItemId != null && !catalystItemId.isEmpty();

            if (consumesPrimary()) {
                if (!requiredPrimaryId.equals(primaryItemId)) {
                    return false;
                }
            } else if (hasPrimary) {
                return false;
            }

            if (consumesCatalyst()) {
                return hasCatalyst && allowedCatalystIds.contains(catalystItemId);
            }
            return !hasCatalyst;
        }

        public boolean matches(
                String primaryItemId,
                String catalystItemId,
                int fluidKind,
                int fluidMb,
                int currentHeat
        ) {
            return currentHeat >= minHeat && matchesIngredients(primaryItemId, catalystItemId, fluidKind, fluidMb);
        }
    }

    /**
     * 16 built-in Industrial Vulcanizer recipes mirroring the JSON datapack recipes.
     */
    private static final List<RecipeSpec> BUILTIN_RECIPES = List.of(
            // 1. Molten-cured Reinforced Elastomer Plate (high-tier molten latex + iron/chrome-ferrite)
            new RecipeSpec(
                    "vulcanizer_industrial_elastomer_plate_molten",
                    ID_VULCANIZER_RUBBER_SHEET,
                    METAL_REINFORCEMENT_CATALYSTS,
                    FLUID_REQ_MOLTEN_LATEX,
                    500,
                    500,
                    ID_VULCANIZER_ELASTOMER_PLATE,
                    2,
                    ID_VULCANIZED_RUBBER,
                    1,
                    0.35F,
                    180,
                    48,
                    0.95F
            ),
            // 2. Standard Reinforced Elastomer Plate (liquid latex + vulcanized rubber sheet + metal)
            new RecipeSpec(
                    "vulcanizer_industrial_elastomer_plate",
                    ID_VULCANIZER_RUBBER_SHEET,
                    METAL_REINFORCEMENT_CATALYSTS,
                    FLUID_REQ_ANY_LATEX,
                    500,
                    300,
                    ID_VULCANIZER_ELASTOMER_PLATE,
                    1,
                    ID_LATEX_SHEET,
                    1,
                    0.25F,
                    200,
                    40,
                    0.80F
            ),
            // 3. Hardened Latex Core from Molten Latex + Obsidian
            new RecipeSpec(
                    "vulcanizer_industrial_hardened_core_molten",
                    "minecraft:obsidian",
                    SULFUR_THERMAL_CATALYSTS,
                    FLUID_REQ_MOLTEN_LATEX,
                    500,
                    450,
                    ID_VULCANIZER_HARDENED_CORE,
                    2,
                    ID_VULCANIZED_RUBBER,
                    1,
                    0.40F,
                    180,
                    44,
                    0.90F
            ),
            // 4. Hardened Latex Core from Vulcanized Rubber + Thermal Catalyst + Fluid
            new RecipeSpec(
                    "vulcanizer_industrial_hardened_core",
                    ID_VULCANIZED_RUBBER,
                    SULFUR_THERMAL_CATALYSTS,
                    FLUID_REQ_ANY_LATEX,
                    500,
                    250,
                    ID_VULCANIZER_HARDENED_CORE,
                    1,
                    ID_LATEX_GOO_BALL,
                    1,
                    0.30F,
                    180,
                    36,
                    0.75F
            ),
            // 5. High-yield Vulcanized Rubber from Molten Latex + Carbon (more specific molten recipe first!)
            new RecipeSpec(
                    "vulcanizer_industrial_vulcanized_rubber_molten",
                    null,
                    CARBON_CATALYSTS,
                    FLUID_REQ_MOLTEN_LATEX,
                    500,
                    360,
                    ID_VULCANIZED_RUBBER,
                    5,
                    ID_VULCANIZER_RUBBER_SHEET,
                    1,
                    0.30F,
                    140,
                    40,
                    0.65F
            ),
            // 6. Vulcanized Rubber Sheet from Liquid Latex + Carbon Catalyst
            new RecipeSpec(
                    "vulcanizer_industrial_rubber_sheet_fluid",
                    null,
                    CARBON_CATALYSTS,
                    FLUID_REQ_ANY_LATEX,
                    500,
                    150,
                    ID_VULCANIZER_RUBBER_SHEET,
                    3,
                    ID_LATEX_SHEET,
                    1,
                    0.25F,
                    140,
                    32,
                    0.55F
            ),
            // 7. Vulcanized Rubber Sheet from Latex Sheet + Carbon Catalyst (dry/low-fluid upgrade)
            new RecipeSpec(
                    "vulcanizer_industrial_rubber_sheet_from_sheet",
                    ID_LATEX_SHEET,
                    CARBON_CATALYSTS,
                    FLUID_REQ_NONE,
                    0,
                    120,
                    ID_VULCANIZER_RUBBER_SHEET,
                    2,
                    null,
                    0,
                    0.0F,
                    130,
                    28,
                    0.45F
            ),
            // 8. High-yield Rubber-Steel Ingot from Vulcanized Rubber + Metal + Fluid
            new RecipeSpec(
                    "vulcanizer_industrial_rubber_steel_ingot",
                    ID_VULCANIZED_RUBBER,
                    METAL_REINFORCEMENT_CATALYSTS,
                    FLUID_REQ_ANY_LATEX,
                    250,
                    250,
                    ID_RUBBER_STEEL_INGOT,
                    3,
                    ModIds.full(ModIds.RUBBER_STEEL_NUGGET),
                    2,
                    0.35F,
                    160,
                    36,
                    0.80F
            ),
            // 9. Bulk Latex Sheets from Tank Fluid (no catalyst)
            new RecipeSpec(
                    "vulcanizer_industrial_latex_sheet_bulk",
                    null,
                    Set.of(),
                    FLUID_REQ_ANY_LATEX,
                    500,
                    80,
                    ID_LATEX_SHEET,
                    5,
                    null,
                    0,
                    0.0F,
                    110,
                    24,
                    0.35F
            ),
            // 10. Bottle Curing into Vulcanized Rubber Sheet
            new RecipeSpec(
                    "vulcanizer_industrial_sheet_from_bottle",
                    ID_RAW_LATEX_BOTTLE,
                    CARBON_CATALYSTS,
                    FLUID_REQ_NONE,
                    0,
                    100,
                    ID_VULCANIZER_RUBBER_SHEET,
                    2,
                    null,
                    0,
                    0.0F,
                    120,
                    24,
                    0.45F
            ),
            // 11. Processed Latex Orb (v2) from Raw Bottle + Crimson/Cinnabar Catalyst
            new RecipeSpec(
                    "vulcanizer_industrial_processed_orb",
                    ID_RAW_LATEX_BOTTLE,
                    CRIMSON_CATALYSTS,
                    FLUID_REQ_ANY_LATEX,
                    250,
                    200,
                    ID_PROCESSED_LATEX_ORB,
                    2,
                    ID_LATEX_GOO_BALL,
                    1,
                    0.30F,
                    150,
                    32,
                    0.60F
            ),
            // 12. Compressed Rubber Block from Rubber Sheets + Fluid
            new RecipeSpec(
                    "vulcanizer_industrial_rubber_block",
                    ID_VULCANIZER_RUBBER_SHEET,
                    Set.of(),
                    FLUID_REQ_ANY_LATEX,
                    500,
                    180,
                    ID_RUBBER_BLOCK,
                    2,
                    null,
                    0,
                    0.0F,
                    150,
                    32,
                    0.50F
            ),
            // 13. Padded Latex Block from Wool + Fluid
            new RecipeSpec(
                    "vulcanizer_industrial_padded_block",
                    "minecraft:white_wool",
                    Set.of(),
                    FLUID_REQ_ANY_LATEX,
                    500,
                    120,
                    ID_PADDED_LATEX_BLOCK,
                    2,
                    null,
                    0,
                    0.0F,
                    130,
                    28,
                    0.45F
            ),
            // 14. Crimson Latex Block from Black Latex Block + Crimson/Cinnabar Catalyst
            new RecipeSpec(
                    "vulcanizer_industrial_crimson_block",
                    ID_BLACK_LATEX_BLOCK,
                    CRIMSON_CATALYSTS,
                    FLUID_REQ_ANY_LATEX,
                    250,
                    200,
                    ID_CRIMSON_LATEX_BLOCK,
                    2,
                    null,
                    0,
                    0.0F,
                    140,
                    32,
                    0.50F
            ),
            // 15. Vulcanized Basalt from Basalt + Molten/Liquid Latex
            new RecipeSpec(
                    "vulcanizer_industrial_vulcanized_basalt",
                    "minecraft:basalt",
                    Set.of(),
                    FLUID_REQ_ANY_LATEX,
                    250,
                    260,
                    ID_VULCANIZED_BASALT,
                    4,
                    null,
                    0,
                    0.0F,
                    140,
                    32,
                    0.45F
            ),
            // 16. Vulcanized Portal Frame from Obsidian + Hardened Core + Molten Latex
            new RecipeSpec(
                    "vulcanizer_industrial_portal_frame",
                    "minecraft:crying_obsidian",
                    Set.of(ID_VULCANIZER_HARDENED_CORE),
                    FLUID_REQ_MOLTEN_LATEX,
                    1000,
                    650,
                    ID_VULCANIZED_PORTAL_FRAME,
                    2,
                    ID_VULCANIZED_BASALT,
                    2,
                    0.50F,
                    220,
                    56,
                    1.20F
            ),
            // 17. Hazard Rubber Block from Rubber Block + Yellow Dye
            new RecipeSpec(
                    "vulcanizer_industrial_hazard_rubber",
                    ID_RUBBER_BLOCK,
                    Set.of("minecraft:yellow_dye"),
                    FLUID_REQ_NONE,
                    0,
                    100,
                    ID_HAZARD_RUBBER_BLOCK,
                    2,
                    null,
                    0,
                    0.0F,
                    110,
                    24,
                    0.35F
            ),
            // 18. High-yield Goo Balls from Slime + Fluid
            new RecipeSpec(
                    "vulcanizer_industrial_goo_ball_bulk",
                    null,
                    Set.of("minecraft:slime_ball", "minecraft:magma_cream"),
                    FLUID_REQ_ANY_LATEX,
                    500,
                    100,
                    ID_LATEX_GOO_BALL,
                    8,
                    null,
                    0,
                    0.0F,
                    110,
                    24,
                    0.40F
            )
    );

    private IndustrialVulcanizerLogic() {}

    public static List<RecipeSpec> getBuiltinRecipes() {
        return BUILTIN_RECIPES;
    }

    /**
     * Classifies a canonical fluid ID string into its synced visual/functional kind.
     */
    public static int classifyFluidId(String fluidId, boolean ifCompatEnabled) {
        if (fluidId == null || fluidId.isBlank()) {
            return FLUID_KIND_EMPTY;
        }
        if (VulcanizerExtruderIds.FLUID_MOLTEN_LATEX.equals(fluidId)
                || VulcanizerExtruderIds.FLUID_MOLTEN_LATEX_FLOWING.equals(fluidId)) {
            return FLUID_KIND_MOLTEN_LATEX;
        }
        if (ID_BLACK_LATEX.equals(fluidId) || ID_BLACK_LATEX_FLOW.equals(fluidId)) {
            return FLUID_KIND_BLACK_LATEX;
        }
        if (ID_WHITE_LATEX.equals(fluidId) || ID_WHITE_LATEX_FLOW.equals(fluidId)) {
            return FLUID_KIND_WHITE_LATEX;
        }
        if (ID_LIQUID_GOO.equals(fluidId) || ID_LIQUID_GOO_FLOW.equals(fluidId)) {
            return FLUID_KIND_LIQUID_GOO;
        }
        if (IndustrialForegoingCompat.isAcceptedLatexFluidId(fluidId, ifCompatEnabled)) {
            return FLUID_KIND_LIQUID_LATEX;
        }
        return FLUID_KIND_EMPTY;
    }

    /**
     * Returns whether a fluid ID is accepted by the Industrial Vulcanizer's internal tank.
     */
    public static boolean isAcceptedFluidId(String fluidId, boolean hasLatexTag, boolean ifCompatEnabled) {
        int kind = classifyFluidId(fluidId, ifCompatEnabled);
        if (kind != FLUID_KIND_EMPTY) {
            return true;
        }
        return IndustrialForegoingCompat.isAcceptedLatexFluid(fluidId, false, hasLatexTag, ifCompatEnabled);
    }

    /**
     * Normalizes a recipe's {@code fluid_kind} requirement string.
     */
    public static String normalizeFluidRequirement(String requirement) {
        if (requirement == null || requirement.isBlank()) {
            return FLUID_REQ_ANY_LATEX;
        }
        String norm = requirement.trim().toLowerCase(Locale.ROOT);
        return switch (norm) {
            case FLUID_REQ_NONE, FLUID_REQ_ANY_LATEX, FLUID_REQ_LIQUID_LATEX, FLUID_REQ_MOLTEN_LATEX -> norm;
            default -> FLUID_REQ_ANY_LATEX;
        };
    }

    /**
     * Checks whether the currently stored fluid kind satisfies a recipe's fluid requirement.
     */
    public static boolean matchesFluidRequirement(String requirement, int fluidKind) {
        String norm = normalizeFluidRequirement(requirement);
        return switch (norm) {
            case FLUID_REQ_NONE -> true;
            case FLUID_REQ_MOLTEN_LATEX -> fluidKind == FLUID_KIND_MOLTEN_LATEX;
            case FLUID_REQ_LIQUID_LATEX -> fluidKind == FLUID_KIND_LIQUID_LATEX
                    || fluidKind == FLUID_KIND_BLACK_LATEX
                    || fluidKind == FLUID_KIND_WHITE_LATEX
                    || fluidKind == FLUID_KIND_LIQUID_GOO;
            case FLUID_REQ_ANY_LATEX -> fluidKind != FLUID_KIND_EMPTY;
            default -> false;
        };
    }

    /**
     * Resolves the first matching built-in recipe by ingredients &amp; fluid regardless of current
     * chamber heat (so a cold autoclave knows to pre-heat for a valid queued recipe).
     */
    public static Optional<RecipeSpec> resolveBuiltinRecipeForPreheating(
            String primaryItemId,
            String catalystItemId,
            int fluidKind,
            int fluidMb
    ) {
        int safeFluid = Math.max(0, fluidMb);
        for (RecipeSpec spec : BUILTIN_RECIPES) {
            if (spec.matchesIngredients(primaryItemId, catalystItemId, fluidKind, safeFluid)) {
                return Optional.of(spec);
            }
        }
        return Optional.empty();
    }

    /**
     * Resolves the first matching built-in recipe for the given slots, fluid, and chamber heat.
     */
    public static Optional<RecipeSpec> resolveBuiltinRecipe(
            String primaryItemId,
            String catalystItemId,
            int fluidKind,
            int fluidMb,
            int currentHeat
    ) {
        int safeFluid = Math.max(0, fluidMb);
        int safeHeat = clampHeat(currentHeat);
        for (RecipeSpec spec : BUILTIN_RECIPES) {
            if (spec.matches(primaryItemId, catalystItemId, fluidKind, safeFluid, safeHeat)) {
                return Optional.of(spec);
            }
        }
        return Optional.empty();
    }

    /**
     * Steps the curing chamber heat by one server tick.
     *
     * @param currentHeat  current heat in [AMBIENT_HEAT..MAX_HEAT]
     * @param powered      whether the chamber is actively drawing fuel or FE this tick
     * @param hasMolten    whether the internal tank currently holds molten latex
     * @return updated heat value clamped cleanly into [AMBIENT_HEAT..MAX_HEAT]
     */
    public static int stepHeat(int currentHeat, boolean powered, boolean hasMolten) {
        int heat = clampHeat(currentHeat);
        int floorHeat = hasMolten ? MOLTEN_BASELINE_HEAT : AMBIENT_HEAT;
        if (powered) {
            int gain = HEAT_GAIN_POWERED + (hasMolten ? HEAT_GAIN_MOLTEN_BONUS : 0);
            return clampHeat(heat + gain);
        }
        if (heat < floorHeat) {
            return clampHeat(Math.min(floorHeat, heat + HEAT_GAIN_MOLTEN_BONUS));
        }
        if (heat > floorHeat) {
            return clampHeat(Math.max(floorHeat, heat - HEAT_COOL_RATE));
        }
        return heat;
    }

    /**
     * Computes progress increment per tick (1 normally; 2 every other tick or accelerated at
     * superheated overdrive {@code >= 750 C}, yielding up to 1.5x curing throughput).
     */
    public static int computeProgressStep(int currentHeat, int currentProgress) {
        if (currentHeat >= OVERDRIVE_HEAT_THRESHOLD) {
            return (currentProgress & 1) == 0 ? 2 : 1;
        }
        return 1;
    }

    public static int clampHeat(int heat) {
        return Math.max(AMBIENT_HEAT, Math.min(heat, MAX_HEAT));
    }

    public static int clampFluid(int amountMb, int capacityMb) {
        int safeCap = Math.max(0, capacityMb);
        return Math.max(0, Math.min(amountMb, safeCap));
    }

    public static int clampEnergy(int energyFe, int capacityFe) {
        int safeCap = Math.max(0, capacityFe);
        return Math.max(0, Math.min(energyFe, safeCap));
    }

    public static int clampCookTime(int ticks) {
        if (ticks <= 0) {
            return DEFAULT_COOK_TIME;
        }
        return Math.min(ticks, MAX_SYNCED_SHORT);
    }

    public static int clampFePerTick(int fePerTick) {
        if (fePerTick < 0) {
            return DEFAULT_FE_PER_TICK;
        }
        return Math.min(fePerTick, ENERGY_MAX_RECEIVE_FE);
    }

    public static int clampProgress(int progress, int maxProgress) {
        return Math.max(0, Math.min(progress, clampCookTime(maxProgress)));
    }

    public static int clampBurnTime(int burnTime) {
        return Math.max(0, Math.min(burnTime, MAX_SYNCED_SHORT));
    }

    public static int clampBurnDuration(int burnDuration, int burnTime) {
        int safeBurn = clampBurnTime(burnTime);
        return Math.max(Math.max(0, Math.min(burnDuration, MAX_SYNCED_SHORT)), safeBurn);
    }

    public static float clampChance(float chance) {
        if (!Float.isFinite(chance)) {
            return 0.0F;
        }
        return Math.max(0.0F, Math.min(1.0F, chance));
    }

    public static float sanitizeExperience(float xp) {
        return Float.isFinite(xp) ? Math.max(0.0F, xp) : 0.0F;
    }

    public static boolean shouldConsumeFe(int burnTimeRemaining, int storedFe, int fePerTick) {
        return burnTimeRemaining <= 0 && fePerTick > 0 && storedFe >= fePerTick;
    }

    public static boolean canAcceptOutput(
            String currentId,
            int currentCount,
            int maxStackSize,
            String resultId,
            int resultCount
    ) {
        if (resultId == null || resultId.isEmpty() || resultCount <= 0 || maxStackSize <= 0) {
            return false;
        }
        if (currentId == null || currentId.isEmpty() || currentCount <= 0) {
            return resultCount <= maxStackSize;
        }
        return currentId.equals(resultId) && (currentCount + resultCount) <= maxStackSize;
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

    public static boolean isPreferredPrimaryInputId(String itemId, boolean ifCompatEnabled) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        if (ID_RAW_LATEX_BOTTLE.equals(itemId)
                || ID_LATEX_SHEET.equals(itemId)
                || ID_VULCANIZED_RUBBER.equals(itemId)
                || ID_VULCANIZER_RUBBER_SHEET.equals(itemId)
                || ID_BLACK_LATEX_BLOCK.equals(itemId)
                || ID_RUBBER_BLOCK.equals(itemId)
                || IndustrialForegoingCompat.OWN_LATEX_BUCKET_NAME.equals(itemId)
                || VulcanizerExtruderIds.ITEM_MOLTEN_LATEX_BUCKET.equals(itemId)
                || ModIdsV2.full(ModIdsV2.BLACK_LIQUID_LATEX_BUCKET).equals(itemId)
                || ModIdsV2.full(ModIdsV2.WHITE_LIQUID_LATEX_BUCKET).equals(itemId)
                || ModIdsV2.full(ModIdsV2.LIQUID_GOO_BUCKET).equals(itemId)) {
            return true;
        }
        return IndustrialForegoingCompat.isIfLatexBucketId(itemId, ifCompatEnabled)
                || IndustrialForegoingCompat.isIfRubberOrPlasticId(itemId, ifCompatEnabled);
    }

    public static boolean isKnownCatalystId(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        return CARBON_CATALYSTS.contains(itemId)
                || SULFUR_THERMAL_CATALYSTS.contains(itemId)
                || CRIMSON_CATALYSTS.contains(itemId)
                || METAL_REINFORCEMENT_CATALYSTS.contains(itemId)
                || ID_VULCANIZER_HARDENED_CORE.equals(itemId);
    }
}
