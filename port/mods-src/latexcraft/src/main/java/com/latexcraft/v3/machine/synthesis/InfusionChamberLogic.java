package com.latexcraft.v3.machine.synthesis;

import com.latexcraft.ModIds;
import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Optional;

/**
 * Pure-Java mathematical, chamber-pressure, and built-in recipe logic for the
 * <strong>Latex-Steel Infusion Chamber</strong> ({@code latexcraft:latex_steel_infuser}).
 *
 * <p>Pressurizes liquid latex streams ({@code 0..1000 kPa}) to bond weapon blanks, boss cores,
 * coils, and aether-elastomer into ultimate weapons, relic matrices, and endgame forging cores.
 */
public final class InfusionChamberLogic {
    // Capacities & power tuning
    public static final int TANK_CAPACITY_MB = 12_000;
    public static final int ENERGY_CAPACITY_FE = 80_000;
    public static final int ENERGY_MAX_RECEIVE_FE = 800;
    public static final int FE_PER_TICK = 60;
    public static final int DEFAULT_PROCESSING_TIME = 260;
    public static final int BOTTLE_LATEX_MB = IndustrialForegoingCompat.BOTTLE_LATEX_MB;
    public static final int BUCKET_LATEX_MB = IndustrialForegoingCompat.BUCKET_LATEX_MB;

    // Chamber pressurization model (kPa)
    public static final int MAX_PRESSURE_KPA = 1_000;
    public static final int HIGH_PRESSURE_THRESHOLD_KPA = 500;
    public static final int PRESSURE_GAIN_PER_TICK = 4;
    public static final int PRESSURE_DECAY_PER_TICK = 2;

    // Container slots (6)
    public static final int SLOT_BASE = 0;
    public static final int SLOT_CORE = 1;
    public static final int SLOT_CATALYST = 2;
    public static final int SLOT_FUEL = 3;
    public static final int SLOT_OUTPUT = 4;
    public static final int SLOT_RESIDUE = 5;
    public static final int SLOT_COUNT = 6;

    // ContainerData indices (12 slots; FE uses lossless 32-bit split)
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
    public static final int DATA_PRESSURE = 10;
    public static final int DATA_MAX_PRESSURE = 11;
    public static final int DATA_COUNT = 12;

    // Canonical IDs
    private static final String ID_WEAPON_BLANK = SynthesisIdsV3.full(SynthesisIdsV3.INFUSION_CHAMBER_WEAPON_BLANK);
    private static final String ID_RELIC_MATRIX = SynthesisIdsV3.full(SynthesisIdsV3.INFUSION_CHAMBER_RELIC_MATRIX);
    private static final String ID_AETHER_CORE = SynthesisIdsV3.full(SynthesisIdsV3.INFUSION_CHAMBER_AETHER_CORE);
    private static final String ID_COIL_CELL = SynthesisIdsV3.full(SynthesisIdsV3.INFUSION_CHAMBER_COIL_CELL);
    private static final String ID_NEON_CORE = SynthesisIdsV3.full(SynthesisIdsV3.BIO_SYNTHESIZER_NEON_CORE);
    private static final String ID_LIGHT_MODULE = SynthesisIdsV3.full(SynthesisIdsV3.BIO_SYNTHESIZER_LIGHT_MODULE);
    private static final String ID_PEARL = SynthesisIdsV3.full(SynthesisIdsV3.VACUUM_CONDENSER_RUBBER_PEARL);
    private static final String ID_MIST = SynthesisIdsV3.full(SynthesisIdsV3.VACUUM_CONDENSER_MIST_CANISTER);

    /**
     * Pure-Java specification of a built-in {@code latexcraft:latex_infusion} recipe.
     */
    public record RecipeSpec(
            String id,
            String baseId,
            String coreId,
            String catalystId,
            int fluidCostMb,
            int minPressureKpa,
            String outputId,
            int outputCount,
            int processingTimeTicks,
            float experience
    ) {
        public boolean requiresCatalyst() {
            return catalystId != null && !catalystId.isEmpty();
        }

        public boolean matches(
                String inBaseId,
                String inCoreId,
                String inCatalystId,
                int fluidMb,
                int pressureKpa
        ) {
            if (fluidMb < fluidCostMb || pressureKpa < minPressureKpa) {
                return false;
            }
            if (baseId == null || !baseId.equals(inBaseId)) {
                return false;
            }
            if (coreId == null || !coreId.equals(inCoreId)) {
                return false;
            }
            boolean hasCat = inCatalystId != null && !inCatalystId.isEmpty();
            if (requiresCatalyst()) {
                return hasCat && catalystId.equals(inCatalystId);
            }
            return !hasCat;
        }
    }

    /** 16 canonical built-in pressurized latex-steel infusion recipes (mirrored 1:1 by JSON recipes). */
    private static final List<RecipeSpec> BUILTIN_RECIPES = List.of(
            // Core intermediates for Wave 2 ultimate weapons & relics
            new RecipeSpec(
                    "infusion_chamber_weapon_blank",
                    ModIds.full(ModIds.RUBBER_STEEL_INGOT),
                    ModIds.full(ModIds.VULCANIZED_RUBBER),
                    ModIds.full(ModIds.STEEL_RING),
                    500, 0,
                    ID_WEAPON_BLANK, 1,
                    200, 0.70F
            ),
            new RecipeSpec(
                    "infusion_chamber_weapon_blank_pearl",
                    ModIds.full(ModIds.RUBBER_STEEL_INGOT),
                    ID_PEARL,
                    null,
                    500, 200,
                    ID_WEAPON_BLANK, 2,
                    180, 0.80F
            ),
            new RecipeSpec(
                    "infusion_chamber_coil_cell",
                    ID_NEON_CORE,
                    ModIds.full(ModIds.RUBBER_STEEL_INGOT),
                    "minecraft:copper_ingot",
                    750, 250,
                    ID_COIL_CELL, 2,
                    220, 0.90F
            ),
            new RecipeSpec(
                    "infusion_chamber_relic_matrix",
                    ModIdsV2.full(ModIdsV2.OBSIDIAN_LATEX_CRYSTAL),
                    ID_NEON_CORE,
                    ID_COIL_CELL,
                    1000, 400,
                    ID_RELIC_MATRIX, 1,
                    280, 1.25F
            ),
            new RecipeSpec(
                    "infusion_chamber_aether_core",
                    ID_RELIC_MATRIX,
                    ModIdsV2.full(ModIdsV2.AMETHYST_LATEX_GEODE_CORE),
                    ID_MIST,
                    1500, 600,
                    ID_AETHER_CORE, 1,
                    320, 1.60F
            ),
            // Industrial rubber-steel weapon forging
            new RecipeSpec(
                    "infusion_chamber_blade_from_blank",
                    ID_WEAPON_BLANK,
                    ModIdsV2.full(ModIdsV2.CHROME_MINERAL_CLUSTER),
                    ModIds.full(ModIds.LATEX_STRAP),
                    750, 200,
                    ModIds.full(ModIds.RUBBER_STEEL_BLADE), 1,
                    220, 0.85F
            ),
            new RecipeSpec(
                    "infusion_chamber_maul_from_blank",
                    ID_WEAPON_BLANK,
                    ModIds.full(ModIds.RUBBER_STEEL_BLOCK),
                    ModIds.full(ModIds.VULCANIZED_RUBBER),
                    1000, 300,
                    ModIds.full(ModIds.RUBBER_STEEL_MAUL), 1,
                    240, 0.95F
            ),
            // Boss-core relic weapon infusions (Sovereign / Broodmother / Architect / Seraph / Empress / Colossus / Behemoth / Matriarch / Archon)
            new RecipeSpec(
                    "infusion_chamber_sovereign_whip",
                    ID_WEAPON_BLANK,
                    ModIdsV2.full(ModIdsV2.SOVEREIGN_ABYSSAL_CROWN),
                    ID_AETHER_CORE,
                    2000, 600,
                    ModIdsV2.full(ModIdsV2.SOVEREIGN_ABYSSAL_WHIP), 1,
                    360, 2.00F
            ),
            new RecipeSpec(
                    "infusion_chamber_broodmother_fang",
                    ID_WEAPON_BLANK,
                    ModIdsV2.full(ModIdsV2.BROODMOTHER_CRYSTAL_HEART),
                    ID_AETHER_CORE,
                    2000, 600,
                    ModIdsV2.full(ModIdsV2.BROODMOTHER_CRYSTAL_FANG), 1,
                    360, 2.00F
            ),
            new RecipeSpec(
                    "infusion_chamber_architect_lance",
                    ID_WEAPON_BLANK,
                    ModIdsV2.full(ModIdsV2.ARCHITECT_PRIME_CORE),
                    ID_COIL_CELL,
                    2000, 650,
                    ModIdsV2.full(ModIdsV2.ARCHITECT_ARC_LANCE), 1,
                    380, 2.20F
            ),
            new RecipeSpec(
                    "infusion_chamber_seraph_glaive",
                    ID_WEAPON_BLANK,
                    ModIdsV2.full(ModIdsV2.CRIMSON_SERAPH_HALO),
                    ID_AETHER_CORE,
                    2000, 650,
                    ModIdsV2.full(ModIdsV2.SERAPH_CRIMSON_GLAIVE), 1,
                    380, 2.20F
            ),
            new RecipeSpec(
                    "infusion_chamber_empress_scepter",
                    ID_WEAPON_BLANK,
                    ModIdsV2.full(ModIdsV2.EMPRESS_OBSIDIAN_DIADEM),
                    ID_RELIC_MATRIX,
                    2500, 700,
                    ModIdsV2.full(ModIdsV2.EMPRESS_OBSIDIAN_SCEPTER), 1,
                    400, 2.50F
            ),
            new RecipeSpec(
                    "infusion_chamber_colossus_hammer",
                    ID_WEAPON_BLANK,
                    ModIdsV2.full(ModIdsV2.COLOSSUS_VULCAN_HEART),
                    ID_RELIC_MATRIX,
                    2500, 700,
                    ModIdsV2.full(ModIdsV2.COLOSSUS_VULCAN_HAMMER), 1,
                    400, 2.50F
            ),
            new RecipeSpec(
                    "infusion_chamber_behemoth_trident",
                    ID_WEAPON_BLANK,
                    ModIdsV2.full(ModIdsV2.BEHEMOTH_ABYSSAL_FANG),
                    ID_LIGHT_MODULE,
                    2500, 750,
                    ModIdsV2.full(ModIdsV2.BEHEMOTH_ABYSSAL_TRIDENT), 1,
                    420, 2.75F
            ),
            new RecipeSpec(
                    "infusion_chamber_matriarch_staff",
                    ID_WEAPON_BLANK,
                    ModIdsV2.full(ModIdsV2.MATRIARCH_PRISMATIC_CROWN),
                    ID_NEON_CORE,
                    2500, 750,
                    ModIdsV2.full(ModIdsV2.MATRIARCH_PRISMATIC_STAFF), 1,
                    420, 2.75F
            ),
            new RecipeSpec(
                    "infusion_chamber_archon_scythe",
                    ID_WEAPON_BLANK,
                    ModIdsV2.full(ModIdsV2.ARCHON_ECLIPSE_HALO),
                    ID_AETHER_CORE,
                    3000, 800,
                    ModIdsV2.full(ModIdsV2.ARCHON_ECLIPSE_SCYTHE), 1,
                    460, 3.00F
            ),
            // Wave 1 V3 Mineral-integrated recipes (aether_elastomer, ferro_polymer, chrome_ferrite, abyssal_latexite)
            new RecipeSpec(
                    "infusion_chamber_weapon_blank_ferro",
                    "latexcraft:ferro_polymer_plate",
                    "latexcraft:chrome_ferrite_plate",
                    "latexcraft:elastium_sheet",
                    500, 150,
                    ID_WEAPON_BLANK, 3,
                    180, 0.90F
            ),
            new RecipeSpec(
                    "infusion_chamber_aether_core_direct",
                    ID_RELIC_MATRIX,
                    "latexcraft:aether_elastomer_ingot",
                    "latexcraft:prismatic_amber_gem",
                    1500, 650,
                    ID_AETHER_CORE, 2,
                    300, 1.85F
            ),
            new RecipeSpec(
                    "infusion_chamber_relic_matrix_abyssal",
                    "latexcraft:abyssal_latexite_ingot",
                    "latexcraft:polished_obsidian_quartz",
                    "latexcraft:aether_elastomer_shard",
                    1000, 450,
                    ID_RELIC_MATRIX, 2,
                    260, 1.40F
            ),
            new RecipeSpec(
                    "infusion_chamber_hydra_glaive",
                    ID_WEAPON_BLANK,
                    ModIdsV2.full(ModIdsV2.HYDRA_VELVET_CROWN),
                    "latexcraft:aether_elastomer_ingot",
                    3000, 800,
                    ModIdsV2.full(ModIdsV2.HYDRA_VELVET_GLAIVE), 1,
                    460, 3.00F
            )
    );

    private InfusionChamberLogic() {}

    public static List<RecipeSpec> getBuiltinRecipes() {
        return BUILTIN_RECIPES;
    }

    public static Optional<RecipeSpec> resolveBuiltinRecipe(
            String baseItemId,
            String coreItemId,
            String catalystItemId,
            int fluidMb,
            int pressureKpa
    ) {
        int safeFluid = Math.max(0, fluidMb);
        int safePressure = SynthesisMath.clampPressure(pressureKpa, MAX_PRESSURE_KPA);
        for (RecipeSpec spec : BUILTIN_RECIPES) {
            if (spec.matches(baseItemId, coreItemId, catalystItemId, safeFluid, safePressure)) {
                return Optional.of(spec);
            }
        }
        return Optional.empty();
    }

    /**
     * Advances chamber pressure by one server tick: builds when powered AND pressurized fluid is
     * available, otherwise gently depressurizes toward {@code 0 kPa}.
     */
    public static int stepPressureKpa(int currentPressureKpa, boolean powered, int fluidMb) {
        int safe = SynthesisMath.clampPressure(currentPressureKpa, MAX_PRESSURE_KPA);
        if (powered && fluidMb >= BOTTLE_LATEX_MB) {
            return Math.min(MAX_PRESSURE_KPA, safe + PRESSURE_GAIN_PER_TICK);
        }
        return Math.max(0, safe - PRESSURE_DECAY_PER_TICK);
    }

    /**
     * Computes progress ticks gained per active tick from current chamber pressure:
     * {@code 1} below 500 kPa, {@code 2} at peak pressure ({@code >= 850 kPa}).
     */
    public static int computeProgressStep(int pressureKpa) {
        int safe = SynthesisMath.clampPressure(pressureKpa, MAX_PRESSURE_KPA);
        return safe >= 850 ? 2 : 1;
    }

    /** Computes continuous speed multiplier in {@code [1.0, 1.5]} for UI display. */
    public static float computePressureSpeedMultiplier(int pressureKpa) {
        int safe = SynthesisMath.clampPressure(pressureKpa, MAX_PRESSURE_KPA);
        if (safe < HIGH_PRESSURE_THRESHOLD_KPA) {
            return 1.0F;
        }
        float excess = (float) (safe - HIGH_PRESSURE_THRESHOLD_KPA)
                / (float) (MAX_PRESSURE_KPA - HIGH_PRESSURE_THRESHOLD_KPA);
        return 1.0F + 0.5F * Math.min(1.0F, Math.max(0.0F, excess));
    }

    /** Returns true when a high-fluid infusion (>= 1500 mB) yields a condensed rubber pearl residue. */
    public static boolean yieldsResiduePearl(int fluidCostMb) {
        return fluidCostMb >= 1500;
    }

    public static boolean isPreferredBaseId(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        for (RecipeSpec spec : BUILTIN_RECIPES) {
            if (itemId.equals(spec.baseId())) {
                return true;
            }
        }
        return false;
    }

    public static boolean isPreferredCoreId(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        for (RecipeSpec spec : BUILTIN_RECIPES) {
            if (itemId.equals(spec.coreId())) {
                return true;
            }
        }
        return false;
    }

    public static boolean isPreferredCatalystId(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        for (RecipeSpec spec : BUILTIN_RECIPES) {
            if (spec.requiresCatalyst() && itemId.equals(spec.catalystId())) {
                return true;
            }
        }
        return false;
    }
}
