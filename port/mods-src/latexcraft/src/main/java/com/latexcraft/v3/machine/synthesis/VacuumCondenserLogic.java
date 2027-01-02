package com.latexcraft.v3.machine.synthesis;

import com.latexcraft.ModIds;
import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.v2.ModIdsV2;
import java.util.Optional;
import java.util.Set;

/**
 * Pure-Java environment harvesting, passive/powered overclocking, mode control, pearl condensation,
 * and Industrial Foregoing interoperability math for the
 * <strong>Vacuum Latex Condenser</strong> ({@code latexcraft:vacuum_latex_condenser}).
 *
 * <p>Operates passively (zero FE required) or at 3x overclock speed when supplied with FE:
 * <ul>
 *   <li>Harvests atmospheric latex mist automatically inside {@code latexcraft:latex_dimension}.</li>
 *   <li>Pumps adjacent Latex Trees (and vanilla logs at lower rate) for boosted yield.</li>
 *   <li>Siphons vapor cleanly from adjacent liquid latex / goo / IF latex pools without destroying source blocks.</li>
 *   <li>Auto-condenses surplus liquid latex into {@code vacuum_condenser_rubber_pearl} or fills
 *       buckets/bottles/mist canisters cleanly.</li>
 * </ul>
 */
public final class VacuumCondenserLogic {
    // Capacities & power tuning
    public static final int TANK_CAPACITY_MB = 16_000;
    public static final int ENERGY_CAPACITY_FE = 40_000;
    public static final int ENERGY_MAX_RECEIVE_FE = 400;
    public static final int FE_PER_TICK_OVERCLOCK = 25;
    public static final int OVERCLOCK_MULTIPLIER = 3;

    // Collection & condensation constants
    public static final int HARVEST_INTERVAL_TICKS = 20; // 1 harvest pulse per second
    public static final int DIM_MIST_BASE_MB_PER_SEC = 60;
    public static final int OVERWORLD_TRACE_FE_MB_PER_SEC = 10;
    public static final int LATEX_TREE_LOG_BONUS_MB_PER_SEC = 40;
    public static final int VANILLA_LOG_BONUS_MB_PER_SEC = 12;
    public static final int ADJACENT_LIQUID_BONUS_MB_PER_SEC = 55;
    public static final int MAX_COUNTED_TREES = 6;
    public static final int MAX_COUNTED_LIQUIDS = 6;
    public static final int PEARL_FLUID_COST_MB = 500;
    public static final int BALANCED_PEARL_RESERVE_MB = 2_000;
    public static final int PEARL_CYCLE_TICKS = 80;
    public static final int BOTTLE_LATEX_MB = IndustrialForegoingCompat.BOTTLE_LATEX_MB;
    public static final int BUCKET_LATEX_MB = IndustrialForegoingCompat.BUCKET_LATEX_MB;

    // Container slots (4)
    public static final int SLOT_CONTAINER_IN = 0;
    public static final int SLOT_FILTER = 1;
    public static final int SLOT_PEARL_OUT = 2;
    public static final int SLOT_CONTAINER_OUT = 3;
    public static final int SLOT_COUNT = 4;

    // ContainerData indices (15 slots; FE uses lossless 32-bit split)
    public static final int DATA_PEARL_PROGRESS = 0;
    public static final int DATA_PEARL_MAX_PROGRESS = 1;
    public static final int DATA_FLUID_AMOUNT = 2;
    public static final int DATA_FLUID_CAPACITY = 3;
    public static final int DATA_ENERGY_LO = 4;
    public static final int DATA_ENERGY_HI = 5;
    public static final int DATA_ENERGY_CAP_LO = 6;
    public static final int DATA_ENERGY_CAP_HI = 7;
    public static final int DATA_MODE = 8;
    public static final int DATA_RATE_MB_PER_SEC = 9;
    public static final int DATA_IN_LATEX_DIM = 10;
    public static final int DATA_TREE_COUNT = 11;
    public static final int DATA_LIQUID_COUNT = 12;
    public static final int DATA_OVERCLOCKED = 13;
    public static final int DATA_FILTER_ACTIVE = 14;
    public static final int DATA_COUNT = 15;

    /** Menu button ID for cycling {@link CondenserMode} from the client GUI. */
    public static final int BUTTON_CYCLE_MODE = 0;

    /** Operating mode governing fluid storage vs Condensed Rubber Pearl crystallization. */
    public enum CondenserMode {
        /** Fills the fluid tank and condenses surplus above {@link #BALANCED_PEARL_RESERVE_MB} into pearls. */
        BALANCED(0, "balanced"),
        /** Pure fluid collection; never converts liquid latex into pearls. */
        FLUID_ONLY(1, "fluid_only"),
        /** Aggressively condenses every 500 mB of liquid latex into Condensed Rubber Pearls. */
        PEARL_FOCUS(2, "pearl_focus");

        private final int id;
        private final String translationSuffix;

        CondenserMode(int id, String translationSuffix) {
            this.id = id;
            this.translationSuffix = translationSuffix;
        }

        public int id() {
            return id;
        }

        public String translationSuffix() {
            return translationSuffix;
        }

        public CondenserMode next() {
            CondenserMode[] values = values();
            return values[(ordinal() + 1) % values.length];
        }

        public static CondenserMode fromId(int id) {
            for (CondenserMode mode : values()) {
                if (mode.id == id) {
                    return mode;
                }
            }
            return BALANCED;
        }
    }

    /** Optional filter/catalyst items accepted in {@link #SLOT_FILTER} for +25% yield boost. */
    private static final Set<String> VALID_FILTER_IDS = Set.of(
            ModIds.full(ModIds.FILTER_CARTRIDGE),
            SynthesisIdsV3.full(SynthesisIdsV3.BIO_SYNTHESIZER_GEL),
            SynthesisIdsV3.full(SynthesisIdsV3.BIO_SYNTHESIZER_NEON_CORE),
            ModIdsV2.full(ModIdsV2.OBSIDIAN_LATEX_CRYSTAL)
    );

    /** Known LatexCraft tree log IDs yielding maximum adjacent pumping speed. */
    private static final Set<String> LATEX_TREE_LOG_IDS = Set.of(
            ModIdsV2.full(ModIdsV2.LATEX_TREE_LOG),
            ModIdsV2.full(ModIdsV2.CHROME_LATEX_LOG),
            ModIdsV2.full(ModIdsV2.CRIMSON_RESIN_LOG),
            ModIdsV2.full(ModIdsV2.AMETHYST_BARK_LOG)
    );

    private VacuumCondenserLogic() {}

    public static boolean isFilterItemId(String itemId) {
        return itemId != null && VALID_FILTER_IDS.contains(itemId);
    }

    public static boolean isLatexTreeLogId(String blockId) {
        if (blockId == null || blockId.isEmpty()) {
            return false;
        }
        return LATEX_TREE_LOG_IDS.contains(blockId)
                || (blockId.startsWith(ModIds.MOD_ID + ":") && blockId.endsWith("_log"));
    }

    /**
     * Computes harvested liquid latex volume (mB/second) from local environment conditions,
     * optional FE overclocking, and optional filter catalyst.
     */
    public static int computeHarvestRateMbPerSec(
            boolean inLatexDimension,
            int adjacentLatexLogs,
            int adjacentVanillaLogs,
            int adjacentLatexFluidSources,
            boolean feOverclocked,
            boolean filterBoost
    ) {
        int clampedLatexLogs = Math.max(0, Math.min(adjacentLatexLogs, MAX_COUNTED_TREES));
        int remainingLogBudget = Math.max(0, MAX_COUNTED_TREES - clampedLatexLogs);
        int clampedVanillaLogs = Math.max(0, Math.min(adjacentVanillaLogs, remainingLogBudget));
        int clampedFluids = Math.max(0, Math.min(adjacentLatexFluidSources, MAX_COUNTED_LIQUIDS));

        int base = 0;
        if (inLatexDimension) {
            base += DIM_MIST_BASE_MB_PER_SEC;
        }
        base += clampedLatexLogs * LATEX_TREE_LOG_BONUS_MB_PER_SEC;
        base += clampedVanillaLogs * VANILLA_LOG_BONUS_MB_PER_SEC;
        base += clampedFluids * ADJACENT_LIQUID_BONUS_MB_PER_SEC;

        if (base == 0 && feOverclocked) {
            base = OVERWORLD_TRACE_FE_MB_PER_SEC;
        }
        if (base <= 0) {
            return 0;
        }

        int scaled = feOverclocked ? base * OVERCLOCK_MULTIPLIER : base;
        if (filterBoost) {
            scaled = (scaled * 5) / 4; // +25%
        }
        return Math.min(scaled, SynthesisMath.MAX_SHORT_SYNC);
    }

    /** Returns true if the condenser should crystallize a {@code Condensed Rubber Pearl} given mode & fluid level. */
    public static boolean shouldCondensePearl(CondenserMode mode, int currentFluidMb) {
        if (mode == null || currentFluidMb < PEARL_FLUID_COST_MB) {
            return false;
        }
        return switch (mode) {
            case FLUID_ONLY -> false;
            case PEARL_FOCUS -> true;
            case BALANCED -> currentFluidMb >= BALANCED_PEARL_RESERVE_MB;
        };
    }

    /** Computes pearl crystallization cycle ticks (faster when FE overclocked). */
    public static int computePearlCycleTicks(boolean feOverclocked) {
        return feOverclocked ? Math.max(20, PEARL_CYCLE_TICKS / 2) : PEARL_CYCLE_TICKS;
    }

    /**
     * Resolves what item an empty container in {@link #SLOT_CONTAINER_IN} fills into, or {@code null}
     * if unsupported / insufficient fluid.
     */
    public static Optional<ContainerFillResult> resolveContainerFill(
            String containerItemId,
            int currentFluidMb,
            boolean inLatexDimension,
            boolean preferIfBucket
    ) {
        if (containerItemId == null || containerItemId.isEmpty()) {
            return Optional.empty();
        }
        if ("minecraft:bucket".equals(containerItemId) && currentFluidMb >= BUCKET_LATEX_MB) {
            String bucketOut = preferIfBucket
                    ? IndustrialForegoingCompat.IF_LATEX_BUCKET_NAME
                    : IndustrialForegoingCompat.OWN_LATEX_BUCKET_NAME;
            return Optional.of(new ContainerFillResult(bucketOut, BUCKET_LATEX_MB));
        }
        if ("minecraft:glass_bottle".equals(containerItemId) && currentFluidMb >= BOTTLE_LATEX_MB) {
            String bottleOut = inLatexDimension
                    ? SynthesisIdsV3.full(SynthesisIdsV3.VACUUM_CONDENSER_MIST_CANISTER)
                    : ModIds.full(ModIds.RAW_LATEX_BOTTLE);
            return Optional.of(new ContainerFillResult(bottleOut, BOTTLE_LATEX_MB));
        }
        return Optional.empty();
    }

    public record ContainerFillResult(String outputItemId, int fluidCostMb) {}

    /** Pure check for shift-click routing into {@link #SLOT_CONTAINER_IN}. */
    public static boolean isFillableContainerId(String itemId) {
        return "minecraft:bucket".equals(itemId) || "minecraft:glass_bottle".equals(itemId);
    }
}
