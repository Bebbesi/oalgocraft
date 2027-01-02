package com.latexcraft.v3.machine.refinery;

import java.util.List;
import java.util.Locale;
import java.util.Optional;

/**
 * Pure-Java mathematical, pressure-chamber physics, and fallback recipe helpers for the
 * Pressurized Curing Autoclave ({@code curing_autoclave}).
 *
 * <p>Deliberately free of Minecraft static registry initialization so JUnit 5 tests can verify
 * pressurization curves, molten-latex thermal boost, venting, clamping, bar formatting, and
 * fallback recipe resolution directly.
 */
public final class CuringAutoclaveLogic {
    // Machine capacities & rates
    public static final int TANK_CAPACITY_MB = 10_000;
    public static final int ENERGY_CAPACITY_FE = 60_000;
    public static final int ENERGY_MAX_RECEIVE_FE = 600;
    public static final int DEFAULT_FE_PER_TICK = 32;
    public static final int DEFAULT_CURING_TIME = 220;
    public static final int MAX_SYNCED_TICKS = Short.MAX_VALUE;

    // Pressurization chamber parameters (0..1000 kPa = 0.0..10.0 bar)
    public static final int MAX_PRESSURE_KPA = 1_000;
    public static final int DEFAULT_REQUIRED_PRESSURE_KPA = 500;
    public static final int PRESSURIZE_RATE_KPA_PER_TICK = 16;
    public static final int MOLTEN_PRESSURIZE_RATE_KPA_PER_TICK = 20;
    public static final int VENT_RATE_KPA_PER_TICK = 6;

    // Container slots
    public static final int SLOT_PRIMARY = 0;
    public static final int SLOT_REAGENT = 1;
    public static final int SLOT_FUEL = 2;
    public static final int SLOT_OUTPUT = 3;
    public static final int SLOT_COUNT = 4;

    // ContainerData indices (every value fits inside signed 16-bit short [0..32767])
    public static final int DATA_PROGRESS = 0;
    public static final int DATA_MAX_PROGRESS = 1;
    public static final int DATA_BURN_TIME = 2;
    public static final int DATA_BURN_DURATION = 3;
    public static final int DATA_PRESSURE_KPA = 4;
    public static final int DATA_TARGET_PRESSURE_KPA = 5;
    public static final int DATA_FLUID_MB = 6;
    public static final int DATA_FLUID_KIND = 7;
    public static final int DATA_ENERGY_LOW = 8;
    public static final int DATA_ENERGY_HIGH = 9;
    public static final int DATA_COUNT = 10;

    /**
     * Pure-Java descriptor of a built-in fallback autoclave recipe.
     */
    public record BuiltinRecipeSpec(
            String id,
            String primaryId,
            String reagentId,
            String fluidSpec,
            int fluidMb,
            int requiredPressureKpa,
            String outputId,
            int outputCount,
            int curingTimeTicks,
            int fePerTick,
            float experience,
            boolean preserveComponents
    ) {
        public boolean consumesReagent() {
            return reagentId != null && !reagentId.isBlank();
        }

        public boolean matches(
                String inputPrimaryId,
                String inputReagentId,
                String fluidId,
                int fluidKind,
                int fluidAmountMb,
                boolean isTaggedLatex
        ) {
            if (!primaryId.equals(inputPrimaryId)) {
                return false;
            }
            if (consumesReagent()) {
                if (!reagentId.equals(inputReagentId)) {
                    return false;
                }
            } else if (inputReagentId != null && !inputReagentId.isBlank()) {
                return false;
            }
            if (fluidMb > 0) {
                return fluidAmountMb >= fluidMb
                        && RefineryIds.matchesFluidSpec(fluidSpec, fluidId, fluidKind, isTaggedLatex);
            }
            return true;
        }
    }

    private static final List<BuiltinRecipeSpec> BUILTIN_FALLBACKS = List.of(
            new BuiltinRecipeSpec(
                    "autoclave_rubber_steel_block_from_ingots",
                    "latexcraft:rubber_steel_ingot",
                    "latexcraft:vulcanized_rubber",
                    RefineryIds.SPEC_ANY_LATEX, 500,
                    500,
                    "latexcraft:rubber_steel_ingot", 2,
                    200, 32, 0.80F,
                    false
            ),
            new BuiltinRecipeSpec(
                    "autoclave_processed_latex_orb",
                    "latexcraft:vulcanized_rubber",
                    "latexcraft:latex_goo_ball",
                    RefineryIds.SPEC_ANY_GOO, 500,
                    600,
                    "latexcraft:processed_latex_orb", 2,
                    220, 32, 0.90F,
                    false
            ),
            new BuiltinRecipeSpec(
                    "autoclave_tactical_gas_mask_upgrade",
                    "latexcraft:gas_mask",
                    "latexcraft:rubber_steel_ingot",
                    RefineryIds.SPEC_ANY_LATEX, 750,
                    700,
                    "latexcraft:tactical_gas_mask", 1,
                    260, 40, 1.50F,
                    true
            ),
            new BuiltinRecipeSpec(
                    "autoclave_reinforced_collar_upgrade",
                    "latexcraft:latex_collar",
                    "latexcraft:rubber_steel_ingot",
                    RefineryIds.SPEC_ANY_LATEX, 500,
                    550,
                    "latexcraft:reinforced_collar", 1,
                    200, 32, 1.00F,
                    true
            ),
            new BuiltinRecipeSpec(
                    "autoclave_filter_cartridge_batch",
                    "minecraft:charcoal",
                    "latexcraft:latex_sheet",
                    RefineryIds.SPEC_ANY_LATEX, 250,
                    400,
                    "latexcraft:filter_cartridge", 3,
                    160, 24, 0.50F,
                    false
            )
    );

    private CuringAutoclaveLogic() {}

    public static List<BuiltinRecipeSpec> getBuiltinFallbacks() {
        return BUILTIN_FALLBACKS;
    }

    public static Optional<BuiltinRecipeSpec> resolveBuiltinFallback(
            String primaryId,
            String reagentId,
            String fluidId,
            int fluidKind,
            int fluidAmountMb,
            boolean isTaggedLatex
    ) {
        int safeFluid = Math.max(0, fluidAmountMb);
        for (BuiltinRecipeSpec spec : BUILTIN_FALLBACKS) {
            if (spec.matches(primaryId, reagentId, fluidId, fluidKind, safeFluid, isTaggedLatex)) {
                return Optional.of(spec);
            }
        }
        return Optional.empty();
    }

    /**
     * Steps autoclave chamber pressure by one tick: pressurizes toward target when powered with an
     * active recipe (receiving a thermal speed boost when charged with molten black latex), or
     * safely vents back to ambient {@code 0 kPa} when idle/unpowered.
     */
    public static int stepPressureKpa(
            int currentPressureKpa,
            int targetPressureKpa,
            boolean poweredAndWorking,
            int fluidKind
    ) {
        int cur = clampPressure(currentPressureKpa);
        int target = clampPressure(targetPressureKpa);
        if (poweredAndWorking && target > 0) {
            int rate = (fluidKind == RefineryIds.FLUID_KIND_MOLTEN_LATEX)
                    ? MOLTEN_PRESSURIZE_RATE_KPA_PER_TICK
                    : PRESSURIZE_RATE_KPA_PER_TICK;
            if (cur < target) {
                return Math.min(target, cur + rate);
            }
            if (cur > target) {
                return Math.max(target, cur - VENT_RATE_KPA_PER_TICK);
            }
            return cur;
        }
        return Math.max(0, cur - VENT_RATE_KPA_PER_TICK);
    }

    public static boolean isPressurizedFor(int currentPressureKpa, int requiredPressureKpa) {
        return clampPressure(currentPressureKpa) >= clampPressure(requiredPressureKpa);
    }

    /** Formats pressure in kilopascals as industrial bars (e.g., {@code 750 -> "7.5 bar"}). */
    public static String formatPressureBar(int pressureKpa) {
        int clamped = clampPressure(pressureKpa);
        return String.format(Locale.ROOT, "%.1f bar", clamped / 100.0);
    }

    /**
     * Returns a smooth normalized gauge needle angle in radians {@code [-2.2, +2.2]} for the 3D
     * autoclave pressure dial BER.
     */
    public static float pressureDialNeedleRadians(int pressureKpa) {
        float ratio = computeRatio(clampPressure(pressureKpa), MAX_PRESSURE_KPA);
        return -2.2F + ratio * 4.4F;
    }

    public static boolean canAcceptOutput(
            String currentId,
            int currentCount,
            int maxStackSize,
            String resultId,
            int resultCount
    ) {
        if (resultId == null || resultId.isBlank() || resultCount <= 0 || maxStackSize <= 0) {
            return false;
        }
        if (currentId == null || currentId.isBlank() || currentCount <= 0) {
            return resultCount <= maxStackSize;
        }
        return currentId.equals(resultId) && (currentCount + resultCount) <= maxStackSize;
    }

    public static boolean shouldConsumeFe(int burnTimeRemaining, int storedEnergy, int fePerTick) {
        return burnTimeRemaining <= 0 && fePerTick > 0 && storedEnergy >= fePerTick;
    }

    public static int clampPressure(int kpa) {
        return Math.max(0, Math.min(kpa, MAX_PRESSURE_KPA));
    }

    public static int clampFluid(int amountMb) {
        return Math.max(0, Math.min(amountMb, TANK_CAPACITY_MB));
    }

    public static int clampEnergy(int energyFe) {
        return Math.max(0, Math.min(energyFe, ENERGY_CAPACITY_FE));
    }

    public static int clampCuringTime(int ticks) {
        if (ticks <= 0) {
            return DEFAULT_CURING_TIME;
        }
        return Math.min(ticks, MAX_SYNCED_TICKS);
    }

    public static int clampProgress(int progress, int maxProgress) {
        return Math.max(0, Math.min(progress, clampCuringTime(maxProgress)));
    }

    public static int clampBurnTime(int burnTime) {
        return Math.max(0, Math.min(burnTime, MAX_SYNCED_TICKS));
    }

    public static int clampBurnDuration(int burnDuration, int burnTime) {
        int safeBurn = clampBurnTime(burnTime);
        return Math.max(Math.max(0, Math.min(burnDuration, MAX_SYNCED_TICKS)), safeBurn);
    }

    public static int clampFePerTick(int fePerTick) {
        return Math.max(0, Math.min(fePerTick, ENERGY_MAX_RECEIVE_FE));
    }

    public static float sanitizeExperience(float xp) {
        return Float.isFinite(xp) ? Math.max(0.0F, xp) : 0.0F;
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

    public static float computeRatio(int value, int max) {
        if (value <= 0 || max <= 0) {
            return 0.0F;
        }
        return Math.min(1.0F, (float) value / (float) max);
    }
}
