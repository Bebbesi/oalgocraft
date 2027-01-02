package com.latexcraft.v3.machine.refinery;

import java.util.List;
import java.util.Optional;

/**
 * Pure-Java mathematical, state, RPM spin-up, and fallback recipe helpers for the
 * Polymer Centrifuge &amp; Ore Refinery ({@code polymer_centrifuge}).
 *
 * <p>Deliberately free of Minecraft static registry initialization so JUnit 5 tests can directly
 * verify ore-doubling yields, fluid separation, RPM physics, byproduct chances, clamping, and GUI
 * scaling.
 */
public final class PolymerCentrifugeLogic {
    // Machine capacities & rates
    public static final int INPUT_TANK_CAPACITY_MB = 8_000;
    public static final int OUTPUT_TANK_CAPACITY_MB = 8_000;
    public static final int ENERGY_CAPACITY_FE = 40_000;
    public static final int ENERGY_MAX_RECEIVE_FE = 400;
    public static final int DEFAULT_FE_PER_TICK = 24;
    public static final int DEFAULT_PROCESS_TIME = 160;
    public static final int MAX_SYNCED_TICKS = Short.MAX_VALUE;

    // Centrifuge rotor RPM mechanics
    public static final int MAX_RPM = 12_000;
    public static final int OPERATING_RPM = 6_000;
    public static final int RPM_RAMP_PER_TICK = 120;
    public static final int RPM_COAST_DECAY_PER_TICK = 80;

    // Container slots
    public static final int SLOT_ITEM_INPUT = 0;
    public static final int SLOT_FUEL = 1;
    public static final int SLOT_PRIMARY_OUTPUT = 2;
    public static final int SLOT_BYPRODUCT_OUTPUT = 3;
    public static final int SLOT_FLUID_OUT_CONTAINER = 4;
    public static final int SLOT_COUNT = 5;

    // ContainerData indices (every value fits cleanly inside signed 16-bit short [0..32767])
    public static final int DATA_PROGRESS = 0;
    public static final int DATA_MAX_PROGRESS = 1;
    public static final int DATA_BURN_TIME = 2;
    public static final int DATA_BURN_DURATION = 3;
    public static final int DATA_RPM = 4;
    public static final int DATA_INPUT_FLUID_MB = 5;
    public static final int DATA_INPUT_FLUID_KIND = 6;
    public static final int DATA_OUTPUT_FLUID_MB = 7;
    public static final int DATA_OUTPUT_FLUID_KIND = 8;
    public static final int DATA_ENERGY_LOW = 9;
    public static final int DATA_ENERGY_HIGH = 10;
    public static final int DATA_COUNT = 11;

    /**
     * Pure-Java descriptor of a built-in fallback centrifuge recipe (used if datapack recipes are
     * unavailable and verified directly by unit tests).
     */
    public record BuiltinRecipeSpec(
            String id,
            String inputItemId,
            int inputCount,
            String inputFluidSpec,
            int inputFluidMb,
            String primaryOutputId,
            int primaryCount,
            String byproductOutputId,
            int byproductCount,
            float byproductChance,
            String outputFluidId,
            int outputFluidMb,
            int processTimeTicks,
            int fePerTick,
            float experience
    ) {
        public boolean consumesItem() {
            return inputItemId != null && !inputItemId.isBlank() && inputCount > 0;
        }

        public boolean hasByproduct() {
            return byproductOutputId != null && !byproductOutputId.isBlank() && byproductCount > 0 && byproductChance > 0.0F;
        }

        public boolean producesFluid() {
            return outputFluidId != null && !outputFluidId.isBlank() && outputFluidMb > 0;
        }

        public boolean matches(
                String itemId,
                int itemCount,
                String fluidId,
                int fluidKind,
                int fluidAmountMb,
                boolean isTaggedLatex
        ) {
            if (inputFluidMb > 0) {
                if (fluidAmountMb < inputFluidMb
                        || !RefineryIds.matchesFluidSpec(inputFluidSpec, fluidId, fluidKind, isTaggedLatex)) {
                    return false;
                }
            }
            if (consumesItem()) {
                return inputItemId.equals(itemId) && itemCount >= inputCount;
            }
            return itemId == null || itemId.isBlank() || itemCount <= 0;
        }
    }

    private static final List<BuiltinRecipeSpec> BUILTIN_FALLBACKS = List.of(
            new BuiltinRecipeSpec(
                    "centrifuge_raw_iron_ore_doubling",
                    "minecraft:raw_iron", 1,
                    "", 0,
                    "minecraft:iron_ingot", 2,
                    "latexcraft:vulcanized_rubber", 1, 0.35F,
                    "", 0,
                    160, 24, 0.50F
            ),
            new BuiltinRecipeSpec(
                    "centrifuge_raw_gold_ore_doubling",
                    "minecraft:raw_gold", 1,
                    "", 0,
                    "minecraft:gold_ingot", 2,
                    "minecraft:redstone", 2, 0.40F,
                    "", 0,
                    160, 24, 0.55F
            ),
            new BuiltinRecipeSpec(
                    "centrifuge_raw_copper_ore_doubling",
                    "minecraft:raw_copper", 1,
                    "", 0,
                    "minecraft:copper_ingot", 2,
                    "minecraft:coal", 1, 0.35F,
                    "", 0,
                    140, 20, 0.40F
            ),
            new BuiltinRecipeSpec(
                    "centrifuge_solid_goo_separation",
                    "latexcraft:solid_goo_block", 1,
                    "", 0,
                    "latexcraft:latex_goo_ball", 4,
                    "minecraft:glowstone_dust", 2, 0.65F,
                    RefineryIds.FLUID_LIQUID_GOO, 250,
                    160, 24, 0.50F
            ),
            new BuiltinRecipeSpec(
                    "centrifuge_liquid_latex_purification",
                    null, 0,
                    RefineryIds.SPEC_ANY_LATEX, 1000,
                    "latexcraft:latex_sheet", 3,
                    "latexcraft:vulcanized_rubber", 1, 0.50F,
                    RefineryIds.FLUID_WHITE_LATEX, 500,
                    180, 24, 0.45F
            ),
            new BuiltinRecipeSpec(
                    "centrifuge_liquid_goo_biopigment",
                    null, 0,
                    RefineryIds.SPEC_ANY_GOO, 1000,
                    "latexcraft:latex_goo_ball", 3,
                    "minecraft:glow_ink_sac", 1, 0.55F,
                    RefineryIds.FLUID_BLACK_LATEX, 500,
                    180, 24, 0.55F
            ),
            new BuiltinRecipeSpec(
                    "centrifuge_raw_latex_bottle_refine",
                    "latexcraft:raw_latex_bottle", 1,
                    "", 0,
                    "latexcraft:latex_sheet", 2,
                    "latexcraft:vulcanized_rubber", 1, 0.30F,
                    RefineryIds.FLUID_LIQUID_LATEX, 250,
                    120, 20, 0.30F
            )
    );

    private PolymerCentrifugeLogic() {}

    public static List<BuiltinRecipeSpec> getBuiltinFallbacks() {
        return BUILTIN_FALLBACKS;
    }

    public static Optional<BuiltinRecipeSpec> resolveBuiltinFallback(
            String itemId,
            int itemCount,
            String fluidId,
            int fluidKind,
            int fluidAmountMb,
            boolean isTaggedLatex
    ) {
        int safeFluid = Math.max(0, fluidAmountMb);
        for (BuiltinRecipeSpec spec : BUILTIN_FALLBACKS) {
            if (spec.matches(itemId, itemCount, fluidId, fluidKind, safeFluid, isTaggedLatex)) {
                return Optional.of(spec);
            }
        }
        return Optional.empty();
    }

    /**
     * Advances centrifuge RPM by one tick: accelerates smoothly when powered and running a valid
     * recipe, otherwise coasts down safely to {@code 0}.
     */
    public static int stepRpm(int currentRpm, boolean poweredAndWorking) {
        int clamped = clampRpm(currentRpm);
        if (poweredAndWorking) {
            return Math.min(MAX_RPM, clamped + RPM_RAMP_PER_TICK);
        }
        return Math.max(0, clamped - RPM_COAST_DECAY_PER_TICK);
    }

    /**
     * Computes processing progress increment per tick based on current rotor RPM.
     * Below {@link #OPERATING_RPM}, the centrifuge still builds spin slowly; at full RPM
     * ({@link #MAX_RPM}) it reaches {@code 1.25x} effective speed (2 progress every 4th tick via
     * integer accumulator, or clean 1-to-2 speed factor).
     */
    public static int progressStepForRpm(int currentRpm, long gameTick) {
        int rpm = clampRpm(currentRpm);
        if (rpm < OPERATING_RPM / 2) {
            return 0;
        }
        if (rpm < OPERATING_RPM) {
            return (gameTick & 1L) == 0L ? 1 : 0;
        }
        if (rpm >= MAX_RPM) {
            return (gameTick % 4L) == 0L ? 2 : 1;
        }
        return 1;
    }

    /**
     * Converts centrifuge RPM into visual rotor radians-per-tick for the 3D BER.
     */
    public static float rotorAngularSpeedRadPerTick(int rpm, boolean activeFallback) {
        int effective = clampRpm(rpm);
        if (effective <= 0 && activeFallback) {
            effective = OPERATING_RPM;
        }
        if (effective <= 0) {
            return 0.0F;
        }
        // 0.05 rad/tick at low RPM up to 0.65 rad/tick at 12,000 RPM (crisp readable spin without aliasing)
        return 0.05F + 0.60F * ((float) effective / (float) MAX_RPM);
    }

    public static boolean shouldGrantByproduct(float chance, float randomRoll01) {
        float c = clampChance(chance);
        if (c <= 0.0F) {
            return false;
        }
        if (c >= 1.0F) {
            return true;
        }
        return randomRoll01 < c;
    }

    public static boolean canAcceptItemStack(
            String currentId,
            int currentCount,
            int maxStackSize,
            String resultId,
            int resultCount
    ) {
        if (resultId == null || resultId.isBlank() || resultCount <= 0 || maxStackSize <= 0) {
            return true;
        }
        if (currentId == null || currentId.isBlank() || currentCount <= 0) {
            return resultCount <= maxStackSize;
        }
        return currentId.equals(resultId) && (currentCount + resultCount) <= maxStackSize;
    }

    public static boolean canAcceptOutputFluid(
            String currentFluidId,
            int currentAmountMb,
            int capacityMb,
            String producedFluidId,
            int producedAmountMb
    ) {
        if (producedFluidId == null || producedFluidId.isBlank() || producedAmountMb <= 0) {
            return true;
        }
        if (capacityMb <= 0 || producedAmountMb > capacityMb) {
            return false;
        }
        if (currentFluidId == null || currentFluidId.isBlank() || currentAmountMb <= 0) {
            return true;
        }
        return currentFluidId.equals(producedFluidId) && (currentAmountMb + producedAmountMb) <= capacityMb;
    }

    public static boolean shouldConsumeFe(int burnTimeRemaining, int storedEnergy, int fePerTick) {
        return burnTimeRemaining <= 0 && fePerTick > 0 && storedEnergy >= fePerTick;
    }

    public static int clampRpm(int rpm) {
        return Math.max(0, Math.min(rpm, MAX_RPM));
    }

    public static int clampFluid(int amountMb, int capacityMb) {
        return Math.max(0, Math.min(amountMb, Math.max(0, capacityMb)));
    }

    public static int clampEnergy(int energyFe) {
        return Math.max(0, Math.min(energyFe, ENERGY_CAPACITY_FE));
    }

    public static int clampProcessTime(int ticks) {
        if (ticks <= 0) {
            return DEFAULT_PROCESS_TIME;
        }
        return Math.min(ticks, MAX_SYNCED_TICKS);
    }

    public static int clampProgress(int progress, int maxProgress) {
        return Math.max(0, Math.min(progress, clampProcessTime(maxProgress)));
    }

    public static int clampBurnTime(int burnTime) {
        return Math.max(0, Math.min(burnTime, MAX_SYNCED_TICKS));
    }

    public static int clampBurnDuration(int burnDuration, int burnTime) {
        int safeBurn = clampBurnTime(burnTime);
        return Math.max(Math.max(0, Math.min(burnDuration, MAX_SYNCED_TICKS)), safeBurn);
    }

    public static int clampInputCount(int count) {
        return Math.max(1, Math.min(count, 64));
    }

    public static int clampFePerTick(int fePerTick) {
        return Math.max(0, Math.min(fePerTick, ENERGY_MAX_RECEIVE_FE));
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
