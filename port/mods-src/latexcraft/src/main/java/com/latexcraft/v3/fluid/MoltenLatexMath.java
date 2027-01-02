package com.latexcraft.v3.fluid;

import org.jspecify.annotations.Nullable;

/**
 * Pure-Java deterministic math helpers for Molten Black Latex Lava physics, vulcanizing armor
 * mitigation, fluid cooling reactions, fuel energy metrics, and non-spammy sound throttling.
 *
 * <p>Intentionally free of Minecraft registry bootstrap so JUnit 5 tests can verify all fluid
 * drag, movement speed, armor mitigation, reaction table, and debounce invariants directly.
 */
public final class MoltenLatexMath {
    /** Approximate vanilla Minecraft ground walking speed in blocks/tick (~4.317 blocks/sec). */
    public static final double VANILLA_WALK_SPEED_BPT = 0.220;

    /** Standard furnace ticks required to smelt one item. */
    public static final int TICKS_PER_SMELT_ITEM = 200;

    /** Number of armor slots in a full 4-piece armor set. */
    public static final int FULL_ARMOR_SET_PIECES = 4;

    private MoltenLatexMath() {}

    /**
     * Computes steady-state horizontal movement speed (blocks/tick) for a {@code BaseFlowingFluid#move}
     * loop applying {@code moveRelative(swimAccel)} followed by {@code v *= horizontalDamping}.
     */
    public static double computeSteadyStateSpeed(double swimAccel, double horizontalDamping) {
        if (!Double.isFinite(swimAccel) || !Double.isFinite(horizontalDamping)) {
            return 0.0;
        }
        double safeAccel = Math.max(0.0, swimAccel);
        double safeDamping = Math.max(0.0, Math.min(0.99, horizontalDamping));
        return safeAccel / (1.0 - safeDamping);
    }

    /**
     * Returns steady-state fluid wading speed as a fraction of vanilla walking speed
     * ({@link #VANILLA_WALK_SPEED_BPT}), e.g. {@code 0.78} = 78% normal speed.
     */
    public static double computeRelativeWalkSpeed(double swimAccel, double horizontalDamping) {
        return computeSteadyStateSpeed(swimAccel, horizontalDamping) / VANILLA_WALK_SPEED_BPT;
    }

    /** Allocation-free horizontal velocity damping inside Molten Black Latex Lava. */
    public static double computeMoltenHorizontal(double velocity) {
        return Double.isFinite(velocity) ? velocity * MoltenLatexFluidType.HORIZONTAL_DAMPING : 0.0;
    }

    /** Allocation-free vertical velocity + gentle volcanic buoyancy solver inside molten latex. */
    public static double computeMoltenVertical(double vy, double gravity, boolean jumping, boolean sneaking) {
        double safeVy = Double.isFinite(vy) ? vy : 0.0;
        double safeGravity = Double.isFinite(gravity) ? Math.max(0.0, gravity) : 0.08;
        double nextVy = safeVy * MoltenLatexFluidType.VERTICAL_DAMPING;

        if (jumping) {
            nextVy += MoltenLatexFluidType.SWIM_UP_ACCEL;
        } else if (sneaking) {
            nextVy -= safeGravity * 0.45;
        } else {
            nextVy += MoltenLatexFluidType.BUOYANCY_UPWARD_ACCEL - (safeGravity * 0.30);
        }
        return Math.max(-0.18, Math.min(0.22, nextVy));
    }

    /**
     * Pure-Java motion solver returning {@code [vx, vy, vz]} for entities wading in molten latex.
     */
    public static double[] computeMoltenMotion(
            double vx,
            double vy,
            double vz,
            double gravity,
            boolean jumping,
            boolean sneaking
    ) {
        return new double[]{
                computeMoltenHorizontal(vx),
                computeMoltenVertical(vy, gravity, jumping, sneaking),
                computeMoltenHorizontal(vz)
        };
    }

    /**
     * Computes vulcanizing molten-latex damage multiplier in {@code [0.0, 1.0]} accounting for
     * Rubber-Steel Armor, Latex Sovereign Abyssal Armor, Fire Resistance, and fire immunity.
     */
    public static float computeVulcanizingDamageMultiplier(
            int rubberSteelPieces,
            int sovereignPieces,
            boolean hasFireResistance,
            boolean isFireImmune
    ) {
        if (isFireImmune || hasFireResistance) {
            return 0.0f;
        }
        int safeRubberSteel = Math.max(0, Math.min(FULL_ARMOR_SET_PIECES, rubberSteelPieces));
        int safeSovereign = Math.max(0, Math.min(FULL_ARMOR_SET_PIECES, sovereignPieces));

        float reduction = safeRubberSteel * MoltenLatexFluidType.RUBBER_STEEL_REDUCTION_PER_PIECE
                + safeSovereign * MoltenLatexFluidType.SOVEREIGN_REDUCTION_PER_PIECE;
        if (safeRubberSteel >= FULL_ARMOR_SET_PIECES) {
            reduction += MoltenLatexFluidType.RUBBER_STEEL_FULL_SET_BONUS;
        }
        if (safeSovereign >= FULL_ARMOR_SET_PIECES) {
            reduction += MoltenLatexFluidType.SOVEREIGN_FULL_SET_BONUS;
        }
        float raw = 1.0f - reduction;
        return Math.max(MoltenLatexFluidType.MIN_ARMOR_DAMAGE_MULTIPLIER, Math.min(1.0f, raw));
    }

    /** Computes actual vulcanizing molten-latex damage dealt per hazard tick. */
    public static float computeVulcanizingDamage(
            float baseDamage,
            int rubberSteelPieces,
            int sovereignPieces,
            boolean hasFireResistance,
            boolean isFireImmune
    ) {
        if (!Float.isFinite(baseDamage) || baseDamage <= 0.0f) {
            return 0.0f;
        }
        return baseDamage * computeVulcanizingDamageMultiplier(
                rubberSteelPieces, sovereignPieces, hasFireResistance, isFireImmune);
    }

    /**
     * Computes fire ignition duration (seconds) upon touching molten latex. Full Latex Sovereign
     * Armor ({@code 4} pieces), Fire Resistance, or fire immunity completely prevent ignition.
     */
    public static float computeIgniteSeconds(
            int rubberSteelPieces,
            int sovereignPieces,
            boolean hasFireResistance,
            boolean isFireImmune
    ) {
        if (isFireImmune || hasFireResistance || sovereignPieces >= FULL_ARMOR_SET_PIECES) {
            return 0.0f;
        }
        float mult = computeVulcanizingDamageMultiplier(
                rubberSteelPieces, sovereignPieces, false, false);
        return Math.max(1.0f, MoltenLatexFluidType.IGNITE_SECONDS_UNARMORED * mult);
    }

    /** Fluid categories that cool and vulcanize Molten Black Latex Lava upon contact. */
    public enum FluidContactKind {
        WATER,
        LIQUID_LATEX,
        LIQUID_GOO,
        OTHER
    }

    /** Solidified obsidian-rubber / vulcanized stone result of a molten latex cooling reaction. */
    public enum ReactionOutcome {
        /** Dense obsidian-rubber volcanic stone ({@code latexcraft:vulcanized_basalt}). */
        VULCANIZED_BASALT,
        /** Rough vulcanized stone ({@code latexcraft:vulcanized_cobble}). */
        VULCANIZED_COBBLE,
        /** Glowing vulcanized resin-obsidian ({@code latexcraft:crimson_resin_stone}). */
        CRIMSON_RESIN_STONE,
        /** No block solidification reaction. */
        NONE
    }

    /**
     * Resolves the cooled block produced when Molten Black Latex Lava contacts water, liquid latex,
     * or liquid goo (zero vanilla grey stone/cobble is ever produced).
     */
    public static ReactionOutcome resolveFluidReaction(boolean moltenIsSource, FluidContactKind contactKind) {
        if (contactKind == null || contactKind == FluidContactKind.OTHER) {
            return ReactionOutcome.NONE;
        }
        return switch (contactKind) {
            case WATER, LIQUID_LATEX -> moltenIsSource
                    ? ReactionOutcome.VULCANIZED_BASALT
                    : ReactionOutcome.VULCANIZED_COBBLE;
            case LIQUID_GOO -> moltenIsSource
                    ? ReactionOutcome.CRIMSON_RESIN_STONE
                    : ReactionOutcome.VULCANIZED_COBBLE;
            case OTHER -> ReactionOutcome.NONE;
        };
    }

    /** Returns {@code true} if an event debounced by {@code debounceTicks} may fire on {@code currentTick}. */
    public static boolean shouldTriggerDebounced(@Nullable Long lastTick, long currentTick, long debounceTicks) {
        if (lastTick == null) {
            return true;
        }
        long safeDebounce = Math.max(1L, debounceTicks);
        return currentTick < lastTick || (currentTick - lastTick) >= safeDebounce;
    }

    /**
     * Returns {@code true} when enough wall-clock milliseconds have elapsed since the previous
     * client ambient molten bubble sound (prevents sound spam near large caldera lakes).
     */
    public static boolean shouldPlayAmbientSound(long lastPlayedMs, long nowMs, long minIntervalMs) {
        if (lastPlayedMs == Long.MIN_VALUE || nowMs < lastPlayedMs) {
            return true;
        }
        return (nowMs - lastPlayedMs) >= Math.max(1L, minIntervalMs);
    }

    /** Computes how many standard furnace items a bucket fuel duration smelts. */
    public static int computeFuelSmeltItems(int burnTimeTicks) {
        if (burnTimeTicks <= 0) {
            return 0;
        }
        return burnTimeTicks / TICKS_PER_SMELT_ITEM;
    }
}
