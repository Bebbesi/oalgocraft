package com.latexcraft.v3.machine.synthesis;

import com.latexcraft.ModIds;
import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Map;
import java.util.Optional;

/**
 * Pure-Java mathematical, state, glowing-fuel, and built-in recipe logic for the
 * <strong>Bioluminescent Resin Synthesizer</strong> ({@code latexcraft:bio_resin_synthesizer}).
 *
 * <p>Processes glowing kelp/flora, luminous amber, phosphor crystals, and liquid latex into
 * Bioluminescent Gel, Luminous Polymer Resin, Neon Conduit Cores, and Aquatic Light Modules.
 */
public final class BioSynthesizerLogic {
    // Capacities & power tuning
    public static final int TANK_CAPACITY_MB = 8_000;
    public static final int ENERGY_CAPACITY_FE = 40_000;
    public static final int ENERGY_MAX_RECEIVE_FE = 400;
    public static final int FE_PER_TICK = 30;
    public static final int DEFAULT_PROCESSING_TIME = 180;
    public static final int BOTTLE_LATEX_MB = IndustrialForegoingCompat.BOTTLE_LATEX_MB;
    public static final int BUCKET_LATEX_MB = IndustrialForegoingCompat.BUCKET_LATEX_MB;

    // Container slots (5)
    public static final int SLOT_PRIMARY = 0;
    public static final int SLOT_SECONDARY = 1;
    public static final int SLOT_FUEL = 2;
    public static final int SLOT_OUTPUT = 3;
    public static final int SLOT_BYPRODUCT = 4;
    public static final int SLOT_COUNT = 5;

    // ContainerData indices (10 slots; FE uses lossless 32-bit split)
    public static final int DATA_PROGRESS = 0;
    public static final int DATA_MAX_PROGRESS = 1;
    public static final int DATA_BURN_TIME = 2;
    public static final int DATA_BURN_DURATION = 3;
    public static final int DATA_FLUID_AMOUNT = 4;
    public static final int DATA_FLUID_CAPACITY = 5;
    public static final int DATA_ENERGY_LO = 6;
    public static final int DATA_ENERGY_HI = 7;
    public static final int DATA_ENERGY_CAP_LO = 8;
    public static final int DATA_ENERGY_CAP_HI = 9;
    public static final int DATA_COUNT = 10;

    // Canonical output IDs
    private static final String ID_GEL = SynthesisIdsV3.full(SynthesisIdsV3.BIO_SYNTHESIZER_GEL);
    private static final String ID_RESIN = SynthesisIdsV3.full(SynthesisIdsV3.BIO_SYNTHESIZER_LUMINOUS_RESIN);
    private static final String ID_NEON_CORE = SynthesisIdsV3.full(SynthesisIdsV3.BIO_SYNTHESIZER_NEON_CORE);
    private static final String ID_LIGHT_MODULE = SynthesisIdsV3.full(SynthesisIdsV3.BIO_SYNTHESIZER_LIGHT_MODULE);
    private static final String ID_PEARL = SynthesisIdsV3.full(SynthesisIdsV3.VACUUM_CONDENSER_RUBBER_PEARL);
    private static final String ID_MIST = SynthesisIdsV3.full(SynthesisIdsV3.VACUUM_CONDENSER_MIST_CANISTER);

    /** Supplemental bioluminescent fuel burn durations (ticks) accepted in addition to vanilla furnace fuels. */
    private static final Map<String, Integer> BIO_CATALYST_FUELS = Map.of(
            "minecraft:glowstone_dust", 400,
            "minecraft:glow_ink_sac", 500,
            "minecraft:glow_berries", 200,
            "minecraft:prismarine_crystals", 600,
            "minecraft:blaze_powder", 1200,
            "latexcraft:phosphor_dust", 900,
            "latexcraft:phosphor_crystal", 1400,
            "latexcraft:prismatic_amber_dust", 1200,
            ID_GEL, 800,
            ID_RESIN, 1600
    );

    /**
     * Pure-Java specification of a built-in {@code latexcraft:bio_synthesis} recipe.
     */
    public record RecipeSpec(
            String id,
            String primaryId,
            String secondaryId,
            int fluidCostMb,
            String outputId,
            int outputCount,
            String byproductId,
            int byproductCount,
            float byproductChance,
            int processingTimeTicks,
            float experience
    ) {
        public boolean requiresSecondary() {
            return secondaryId != null && !secondaryId.isEmpty();
        }

        public boolean hasByproduct() {
            return byproductId != null && !byproductId.isEmpty() && byproductCount > 0 && byproductChance > 0.0F;
        }

        public boolean matches(String inPrimaryId, String inSecondaryId, int fluidMb) {
            if (fluidMb < fluidCostMb) {
                return false;
            }
            if (primaryId == null || !primaryId.equals(inPrimaryId)) {
                return false;
            }
            boolean hasSec = inSecondaryId != null && !inSecondaryId.isEmpty();
            if (requiresSecondary()) {
                return hasSec && secondaryId.equals(inSecondaryId);
            }
            return !hasSec;
        }
    }

    /** 16 canonical built-in bioluminescent synthesis recipes (mirrored 1:1 by JSON datapack recipes). */
    private static final List<RecipeSpec> BUILTIN_RECIPES = List.of(
            new RecipeSpec(
                    "bio_synthesizer_gel_from_kelp",
                    ModIdsV2.full(ModIdsV2.ABYSSAL_KELP_FROND),
                    "minecraft:glow_ink_sac",
                    250,
                    ID_GEL, 2,
                    ID_GEL, 1, 0.25F,
                    160, 0.45F
            ),
            new RecipeSpec(
                    "bio_synthesizer_gel_from_coral",
                    ModIdsV2.full(ModIdsV2.GLOWING_LATEX_CORAL_FAN),
                    "minecraft:glowstone_dust",
                    250,
                    ID_GEL, 3,
                    ID_GEL, 1, 0.30F,
                    160, 0.50F
            ),
            new RecipeSpec(
                    "bio_synthesizer_gel_from_anemone",
                    ModIdsV2.full(ModIdsV2.BIOLUMINESCENT_SEA_ANEMONE),
                    null,
                    250,
                    ID_GEL, 2,
                    "minecraft:glow_ink_sac", 1, 0.20F,
                    150, 0.40F
            ),
            new RecipeSpec(
                    "bio_synthesizer_gel_from_shelf_fungus",
                    ModIdsV2.full(ModIdsV2.BIOLUMINESCENT_SHELF_FUNGUS),
                    null,
                    250,
                    ID_GEL, 2,
                    ID_RESIN, 1, 0.15F,
                    160, 0.45F
            ),
            new RecipeSpec(
                    "bio_synthesizer_gel_from_vanilla_kelp",
                    "minecraft:kelp",
                    "minecraft:glow_berries",
                    500,
                    ID_GEL, 2,
                    "minecraft:glow_ink_sac", 1, 0.15F,
                    180, 0.35F
            ),
            new RecipeSpec(
                    "bio_synthesizer_gel_from_bulb_plant",
                    ModIdsV2.full(ModIdsV2.LATEX_BULB_PLANT),
                    "minecraft:prismarine_crystals",
                    250,
                    ID_GEL, 3,
                    ID_RESIN, 1, 0.20F,
                    160, 0.50F
            ),
            new RecipeSpec(
                    "bio_synthesizer_luminous_resin_from_amber",
                    ModIdsV2.full(ModIdsV2.CURED_RESIN_AMBER_BLOCK),
                    ID_GEL,
                    500,
                    ID_RESIN, 3,
                    ID_GEL, 1, 0.25F,
                    200, 0.65F
            ),
            new RecipeSpec(
                    "bio_synthesizer_luminous_resin_from_stalagmite",
                    ModIdsV2.full(ModIdsV2.LUMINOUS_AMBER_STALAGMITE),
                    ID_GEL,
                    500,
                    ID_RESIN, 2,
                    "minecraft:glowstone_dust", 1, 0.25F,
                    180, 0.60F
            ),
            new RecipeSpec(
                    "bio_synthesizer_luminous_resin_from_bush",
                    ModIdsV2.full(ModIdsV2.GLOWING_RESIN_BUSH),
                    ModIdsV2.full(ModIdsV2.CANDIED_RESIN_AMBER),
                    250,
                    ID_RESIN, 2,
                    ID_GEL, 1, 0.20F,
                    170, 0.55F
            ),
            new RecipeSpec(
                    "bio_synthesizer_luminous_resin_from_geode",
                    ModIdsV2.full(ModIdsV2.GLOWING_RESIN_GEODE_BUD),
                    "minecraft:amethyst_shard",
                    500,
                    ID_RESIN, 3,
                    ID_GEL, 1, 0.30F,
                    200, 0.70F
            ),
            new RecipeSpec(
                    "bio_synthesizer_neon_core_from_resin",
                    ID_RESIN,
                    ModIdsV2.full(ModIdsV2.OBSIDIAN_LATEX_CRYSTAL),
                    750,
                    ID_NEON_CORE, 1,
                    ID_GEL, 1, 0.35F,
                    240, 0.90F
            ),
            new RecipeSpec(
                    "bio_synthesizer_neon_core_from_prismarine",
                    ID_GEL,
                    "minecraft:heart_of_the_sea",
                    1000,
                    ID_NEON_CORE, 3,
                    ID_LIGHT_MODULE, 1, 0.40F,
                    260, 1.20F
            ),
            new RecipeSpec(
                    "bio_synthesizer_neon_core_from_mist",
                    ID_MIST,
                    ID_RESIN,
                    500,
                    ID_NEON_CORE, 2,
                    ID_GEL, 1, 0.30F,
                    220, 0.95F
            ),
            new RecipeSpec(
                    "bio_synthesizer_light_module_from_gel",
                    ID_GEL,
                    "minecraft:sea_lantern",
                    500,
                    ID_LIGHT_MODULE, 2,
                    "minecraft:prismarine_crystals", 1, 0.25F,
                    200, 0.75F
            ),
            new RecipeSpec(
                    "bio_synthesizer_light_module_from_lotus",
                    ModIdsV2.full(ModIdsV2.FLOATING_LOTUS_LANTERN),
                    ID_NEON_CORE,
                    500,
                    ID_LIGHT_MODULE, 3,
                    ID_GEL, 1, 0.30F,
                    210, 0.85F
            ),
            new RecipeSpec(
                    "bio_synthesizer_light_module_from_pearls",
                    ID_PEARL,
                    ModIdsV2.full(ModIdsV2.BIOLUMINESCENT_LILY_PAD),
                    500,
                    ID_LIGHT_MODULE, 2,
                    ID_RESIN, 1, 0.20F,
                    190, 0.70F
            ),
            // Wave 1 V3 Mineral-integrated recipes (phosphor_latexite, prismatic_amber, silicone_beryl)
            new RecipeSpec(
                    "bio_synthesizer_gel_from_phosphor",
                    "latexcraft:phosphor_crystal",
                    ModIdsV2.full(ModIdsV2.ABYSSAL_KELP_FROND),
                    250,
                    ID_GEL, 4,
                    "latexcraft:phosphor_dust", 1, 0.35F,
                    150, 0.65F
            ),
            new RecipeSpec(
                    "bio_synthesizer_resin_from_prismatic_amber",
                    "latexcraft:prismatic_amber_gem",
                    "latexcraft:phosphor_dust",
                    500,
                    ID_RESIN, 4,
                    ID_GEL, 2, 0.30F,
                    180, 0.85F
            ),
            new RecipeSpec(
                    "bio_synthesizer_neon_core_from_phosphor_amber",
                    "latexcraft:phosphor_crystal",
                    "latexcraft:prismatic_amber_gem",
                    750,
                    ID_NEON_CORE, 2,
                    ID_RESIN, 1, 0.40F,
                    220, 1.10F
            ),
            new RecipeSpec(
                    "bio_synthesizer_light_module_from_silicone",
                    "latexcraft:refined_silicone",
                    "latexcraft:phosphor_crystal",
                    500,
                    ID_LIGHT_MODULE, 3,
                    ID_GEL, 1, 0.30F,
                    190, 0.90F
            )
    );

    private BioSynthesizerLogic() {}

    public static List<RecipeSpec> getBuiltinRecipes() {
        return BUILTIN_RECIPES;
    }

    public static Optional<RecipeSpec> resolveBuiltinRecipe(
            String primaryItemId,
            String secondaryItemId,
            int fluidMb
    ) {
        int safeFluid = Math.max(0, fluidMb);
        for (RecipeSpec spec : BUILTIN_RECIPES) {
            if (spec.matches(primaryItemId, secondaryItemId, safeFluid)) {
                return Optional.of(spec);
            }
        }
        return Optional.empty();
    }

    /** Returns bonus bioluminescent fuel burn duration in ticks, or {@code 0} if not a bio fuel. */
    public static int getBioFuelDuration(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return 0;
        }
        return BIO_CATALYST_FUELS.getOrDefault(itemId, 0);
    }

    public static boolean isBioCatalystFuelId(String itemId) {
        return getBioFuelDuration(itemId) > 0;
    }

    /** Evaluates whether a byproduct roll succeeds for a uniform {@code roll in [0.0, 1.0)}. */
    public static boolean rollByproduct(float chance, float roll) {
        float safeChance = SynthesisMath.sanitizeChance(chance);
        if (safeChance <= 0.0F) {
            return false;
        }
        if (safeChance >= 1.0F) {
            return true;
        }
        return Float.isFinite(roll) && roll >= 0.0F && roll < safeChance;
    }

    /** Pure check for shift-click routing into the primary reactor slot. */
    public static boolean isPreferredPrimaryId(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        if (ModIds.full(ModIds.RAW_LATEX_BOTTLE).equals(itemId)
                || IndustrialForegoingCompat.OWN_LATEX_BUCKET_NAME.equals(itemId)) {
            return true;
        }
        for (RecipeSpec spec : BUILTIN_RECIPES) {
            if (itemId.equals(spec.primaryId())) {
                return true;
            }
        }
        return false;
    }

    /** Pure check for shift-click routing into the secondary catalyst/amber slot. */
    public static boolean isPreferredSecondaryId(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        for (RecipeSpec spec : BUILTIN_RECIPES) {
            if (spec.requiresSecondary() && itemId.equals(spec.secondaryId())) {
                return true;
            }
        }
        return false;
    }
}
