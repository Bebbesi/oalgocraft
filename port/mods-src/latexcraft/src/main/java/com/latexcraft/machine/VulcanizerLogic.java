package com.latexcraft.machine;

import com.latexcraft.ModConfig;
import com.latexcraft.ModIds;
import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import java.util.List;
import java.util.Optional;
import java.util.Set;

/**
 * Pure-Java mathematical, state, and recipe-resolution helpers for the Vulcanizer workstation.
 *
 * <p>Deliberately free of Minecraft static registry initialization so JUnit 5 tests can directly
 * verify recipe resolution, clamping, power switching, output stacking, and GUI bar scaling.
 */
public final class VulcanizerLogic {
    // Machine capacities and rates
    public static final int TANK_CAPACITY_MB = ModConfig.DEFAULT_VAT_CAPACITY_MB;
    public static final int ENERGY_CAPACITY_FE = 20_000;
    public static final int ENERGY_MAX_RECEIVE_FE = 200;
    public static final int BOTTLE_LATEX_MB = IndustrialForegoingCompat.BOTTLE_LATEX_MB;
    public static final int BUCKET_LATEX_MB = IndustrialForegoingCompat.BUCKET_LATEX_MB;
    public static final int DEFAULT_COOK_TIME = ModConfig.DEFAULT_VULCANIZER_BASE_TICKS;
    public static final int DEFAULT_FE_PER_TICK = ModConfig.DEFAULT_VULCANIZER_FE_PER_TICK;
    public static final int MAX_SYNCED_TICKS = Short.MAX_VALUE;

    // Container slots
    public static final int SLOT_LATEX_INPUT = 0;
    public static final int SLOT_CATALYST = 1;
    public static final int SLOT_FUEL = 2;
    public static final int SLOT_OUTPUT = 3;
    public static final int SLOT_COUNT = 4;

    // ContainerData indices (synced as signed 16-bit shorts — all max values <= 32767)
    public static final int DATA_PROGRESS = 0;
    public static final int DATA_MAX_PROGRESS = 1;
    public static final int DATA_BURN_TIME = 2;
    public static final int DATA_BURN_DURATION = 3;
    public static final int DATA_FLUID_AMOUNT = 4;
    public static final int DATA_FLUID_CAPACITY = 5;
    public static final int DATA_ENERGY = 6;
    public static final int DATA_ENERGY_CAPACITY = 7;
    public static final int DATA_COUNT = 8;

    private static final String ID_RAW_LATEX_BOTTLE = ModIds.full(ModIds.RAW_LATEX_BOTTLE);
    private static final String ID_LATEX_SHEET = ModIds.full(ModIds.LATEX_SHEET);
    private static final String ID_VULCANIZED_RUBBER = ModIds.full(ModIds.VULCANIZED_RUBBER);
    private static final String ID_RUBBER_STEEL_INGOT = ModIds.full(ModIds.RUBBER_STEEL_INGOT);
    private static final String ID_LATEX_GOO_BALL = ModIds.full(ModIds.LATEX_GOO_BALL);

    private static final Set<String> VULCANIZING_CATALYSTS = Set.of(
            "minecraft:coal",
            "minecraft:charcoal",
            "minecraft:gunpowder",
            "minecraft:glowstone_dust",
            "minecraft:blaze_powder"
    );

    private static final Set<String> GOO_CATALYSTS = Set.of(
            "minecraft:slime_ball",
            "minecraft:magma_cream"
    );

    private static final Set<String> STEEL_CATALYSTS = Set.of(
            "minecraft:iron_ingot"
    );

    /**
     * Pure-Java descriptor of a built-in curing recipe.
     *
     * @param id                  canonical recipe path identifier
     * @param requiredPrimaryId   optional primary item ID in slot 0 ({@code null} if fluid-only)
     * @param allowedCatalystIds  set of accepted catalyst item IDs in slot 1 (empty means slot 1 must be empty)
     * @param fluidCostMb         required liquid latex in mB from the internal tank ({@code 0} if solid-only)
     * @param outputId            canonical output item ID
     * @param outputCount         stack size produced per cycle
     * @param cookTimeTicks       duration in ticks
     * @param experience          XP awarded per craft
     * @param requiresIfCompat    true if this recipe is gated behind Industrial Foregoing compat
     */
    public record RecipeSpec(
            String id,
            String requiredPrimaryId,
            Set<String> allowedCatalystIds,
            int fluidCostMb,
            String outputId,
            int outputCount,
            int cookTimeTicks,
            float experience,
            boolean requiresIfCompat
    ) {
        public boolean consumesPrimary() {
            return requiredPrimaryId != null && !requiredPrimaryId.isEmpty();
        }

        public boolean consumesCatalyst() {
            return allowedCatalystIds != null && !allowedCatalystIds.isEmpty();
        }

        public boolean matches(String primaryItemId, String catalystItemId, int fluidMb, boolean ifCompatEnabled) {
            if (requiresIfCompat && !ifCompatEnabled) {
                return false;
            }
            if (fluidMb < fluidCostMb) {
                return false;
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
            } else {
                return !hasCatalyst;
            }
        }
    }

    /**
     * Built-in standalone and IF-compat Vulcanizer curing recipes (checked when no JSON datapack
     * recipe overrides them, and directly verifiable via JUnit 5).
     */
    private static final List<RecipeSpec> BUILTIN_RECIPES = List.of(
            // Tank fluid + catalyst recipes (highest efficiency)
            new RecipeSpec(
                    "vulcanize_rubber_steel_from_fluid",
                    null,
                    STEEL_CATALYSTS,
                    500,
                    ID_RUBBER_STEEL_INGOT,
                    1,
                    240,
                    0.70F,
                    false
            ),
            new RecipeSpec(
                    "vulcanize_rubber_from_fluid",
                    null,
                    VULCANIZING_CATALYSTS,
                    500,
                    ID_VULCANIZED_RUBBER,
                    2,
                    200,
                    0.45F,
                    false
            ),
            new RecipeSpec(
                    "vulcanize_goo_ball_from_fluid",
                    null,
                    GOO_CATALYSTS,
                    500,
                    ID_LATEX_GOO_BALL,
                    2,
                    180,
                    0.40F,
                    false
            ),
            new RecipeSpec(
                    "vulcanize_latex_sheet_from_fluid",
                    null,
                    Set.of(),
                    250,
                    ID_LATEX_SHEET,
                    2,
                    160,
                    0.25F,
                    false
            ),
            // Direct raw_latex_bottle curing recipes (standalone bottle workflow without piping)
            new RecipeSpec(
                    "vulcanize_rubber_steel_from_bottle",
                    ID_RAW_LATEX_BOTTLE,
                    STEEL_CATALYSTS,
                    0,
                    ID_RUBBER_STEEL_INGOT,
                    1,
                    240,
                    0.70F,
                    false
            ),
            new RecipeSpec(
                    "vulcanize_rubber_from_bottle",
                    ID_RAW_LATEX_BOTTLE,
                    VULCANIZING_CATALYSTS,
                    0,
                    ID_VULCANIZED_RUBBER,
                    1,
                    200,
                    0.40F,
                    false
            ),
            new RecipeSpec(
                    "vulcanize_goo_ball_from_bottle",
                    ID_RAW_LATEX_BOTTLE,
                    GOO_CATALYSTS,
                    0,
                    ID_LATEX_GOO_BALL,
                    1,
                    180,
                    0.35F,
                    false
            ),
            new RecipeSpec(
                    "vulcanize_latex_sheet_from_bottle",
                    ID_RAW_LATEX_BOTTLE,
                    Set.of(),
                    0,
                    ID_LATEX_SHEET,
                    2,
                    160,
                    0.25F,
                    false
            ),
            // Secondary solid upgrade curing chains
            new RecipeSpec(
                    "vulcanize_rubber_from_sheet",
                    ID_LATEX_SHEET,
                    VULCANIZING_CATALYSTS,
                    0,
                    ID_VULCANIZED_RUBBER,
                    1,
                    160,
                    0.35F,
                    false
            ),
            new RecipeSpec(
                    "vulcanize_rubber_steel_from_rubber",
                    ID_VULCANIZED_RUBBER,
                    STEEL_CATALYSTS,
                    0,
                    ID_RUBBER_STEEL_INGOT,
                    1,
                    200,
                    0.60F,
                    false
            ),
            // Industrial Foregoing optional interoperability recipes
            new RecipeSpec(
                    "vulcanize_latex_sheet_from_if_dryrubber",
                    IndustrialForegoingCompat.IF_DRY_RUBBER_NAME,
                    Set.of(),
                    0,
                    ID_LATEX_SHEET,
                    1,
                    120,
                    0.25F,
                    true
            ),
            new RecipeSpec(
                    "vulcanize_rubber_from_if_plastic",
                    IndustrialForegoingCompat.IF_PLASTIC_NAME,
                    VULCANIZING_CATALYSTS,
                    0,
                    ID_VULCANIZED_RUBBER,
                    1,
                    160,
                    0.40F,
                    true
            )
    );

    private VulcanizerLogic() {}

    public static List<RecipeSpec> getBuiltinRecipes() {
        return BUILTIN_RECIPES;
    }

    /**
     * Resolves the first matching built-in curing recipe for the given primary item ID,
     * catalyst item ID, internal tank fluid level (mB), and IF compat status.
     */
    public static Optional<RecipeSpec> resolveBuiltinRecipe(
            String primaryItemId,
            String catalystItemId,
            int fluidMb,
            boolean ifCompatEnabled
    ) {
        int safeFluid = Math.max(0, fluidMb);
        for (RecipeSpec spec : BUILTIN_RECIPES) {
            if (spec.matches(primaryItemId, catalystItemId, safeFluid, ifCompatEnabled)) {
                return Optional.of(spec);
            }
        }
        return Optional.empty();
    }

    /**
     * Clamps fluid volume cleanly into {@code [0, max(0, capacityMb)]}.
     */
    public static int clampFluid(int amountMb, int capacityMb) {
        int safeCap = Math.max(0, capacityMb);
        return Math.max(0, Math.min(amountMb, safeCap));
    }

    /**
     * Clamps FE energy storage cleanly into {@code [0, max(0, capacityFe)]}.
     */
    public static int clampEnergy(int energyFe, int capacityFe) {
        int safeCap = Math.max(0, capacityFe);
        return Math.max(0, Math.min(energyFe, safeCap));
    }

    /**
     * Computes normalized progress in {@code [0.0f, 1.0f]}.
     */
    public static float computeProgressRatio(int progress, int maxProgress) {
        if (maxProgress <= 0 || progress <= 0) {
            return 0.0F;
        }
        return Math.min(1.0F, (float) progress / (float) maxProgress);
    }

    /**
     * Computes a pixel-scaled bar fill in {@code [0, maxPixels]} for GUI gauges.
     */
    public static int computeScaledPixels(int value, int max, int maxPixels) {
        if (value <= 0 || max <= 0 || maxPixels <= 0) {
            return 0;
        }
        if (value >= max) {
            return maxPixels;
        }
        return Math.max(1, (int) Math.ceil((double) value * maxPixels / (double) max));
    }

    /**
     * Returns whether the output slot can accept {@code recipeOutputCount} of {@code recipeOutputId}.
     */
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

    /**
     * Returns {@code true} when the Vulcanizer should draw optional FE energy instead of burning
     * furnace fuel on the current tick.
     */
    public static boolean shouldConsumeFe(int burnTimeRemaining, int storedEnergy, int fePerTick) {
        return burnTimeRemaining <= 0 && fePerTick > 0 && storedEnergy >= fePerTick;
    }

    /**
     * Resolves an effective cook duration clamped into {@code [1, 32767]} (16-bit ContainerData safe),
     * falling back to {@link ModConfig#vulcanizerBaseTicks()} when a recipe specifies {@code <= 0}.
     */
    public static int computeEffectiveCookTime(int recipeCookTime) {
        if (recipeCookTime > 0) {
            return Math.min(recipeCookTime, MAX_SYNCED_TICKS);
        }
        int fallback = DEFAULT_COOK_TIME;
        try {
            fallback = ModConfig.vulcanizerBaseTicks();
        } catch (Throwable ignored) {
            // Headless pure-Java test fallback
        }
        return clampCookTime(fallback);
    }

    /**
     * Clamps a recipe or BE cook duration cleanly into {@code [1, 32767]}.
     */
    public static int clampCookTime(int ticks) {
        if (ticks <= 0) {
            return DEFAULT_COOK_TIME;
        }
        return Math.min(ticks, MAX_SYNCED_TICKS);
    }

    /**
     * Clamps loaded or active progress cleanly into {@code [0, clampCookTime(maxProgress)]}.
     */
    public static int clampProgress(int progress, int maxProgress) {
        int safeMax = clampCookTime(maxProgress);
        return Math.max(0, Math.min(progress, safeMax));
    }

    /**
     * Clamps furnace burn time cleanly into {@code [0, 32767]} for 16-bit ContainerData safety.
     */
    public static int clampBurnTime(int burnTime) {
        return Math.max(0, Math.min(burnTime, MAX_SYNCED_TICKS));
    }

    /**
     * Clamps furnace burn duration into {@code [clampBurnTime(burnTime), 32767]}.
     */
    public static int clampBurnDuration(int burnDuration, int burnTime) {
        int safeBurn = clampBurnTime(burnTime);
        int clamped = Math.max(0, Math.min(burnDuration, MAX_SYNCED_TICKS));
        return Math.max(clamped, safeBurn);
    }

    /**
     * Sanitizes recipe XP, rejecting {@link Float#NaN}, infinities, and negative values.
     */
    public static float sanitizeExperience(float experience) {
        return Float.isFinite(experience) ? Math.max(0.0F, experience) : 0.0F;
    }

    /**
     * Pure check for whether an item ID is a preferred primary input for slot 0 (shift-click routing).
     */
    public static boolean isPreferredLatexInputId(String itemId, boolean ifCompatEnabled) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        if (ID_RAW_LATEX_BOTTLE.equals(itemId)
                || ID_LATEX_SHEET.equals(itemId)
                || ID_VULCANIZED_RUBBER.equals(itemId)
                || IndustrialForegoingCompat.OWN_LATEX_BUCKET_NAME.equals(itemId)) {
            return true;
        }
        return IndustrialForegoingCompat.isIfLatexBucketId(itemId, ifCompatEnabled)
                || IndustrialForegoingCompat.isIfRubberOrPlasticId(itemId, ifCompatEnabled);
    }
}
