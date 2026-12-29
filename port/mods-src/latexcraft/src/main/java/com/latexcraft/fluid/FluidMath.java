package com.latexcraft.fluid;

import com.latexcraft.ModConfig;

/**
 * Pure-Java math and clamping utilities for liquid latex extraction, tapping, vat storage,
 * redstone comparator output, and viscous movement physics.
 *
 * <p>Intentionally free of Minecraft registry/bootstrap dependencies so JUnit 5 tests can verify
 * all fluid invariants directly without starting a Minecraft server or client.
 */
public final class FluidMath {
    /** Millibuckets contained in a single {@code raw_latex_bottle}. */
    public static final int BOTTLE_VOLUME_MB = 250;

    /** Millibuckets contained in a single {@code liquid_latex_bucket}. */
    public static final int BUCKET_VOLUME_MB = 1000;

    /** Default maximum storage of a {@link LatexVatBlockEntity} in millibuckets. */
    public static final int DEFAULT_VAT_CAPACITY_MB = ModConfig.DEFAULT_VAT_CAPACITY_MB;

    /** Internal drip reservoir capacity of a {@link LatexTapBlockEntity} (one bottle). */
    public static final int TAP_INTERNAL_BUFFER_MB = BOTTLE_VOLUME_MB;

    /** Maximum visual blockstate fill stage for {@link LatexTapBlock} ({@code 0..3}). */
    public static final int MAX_TAP_FILL_STAGE = 3;

    /** Maximum visual blockstate fill stage for {@link LatexVatBlock} ({@code 0..4}). */
    public static final int MAX_VAT_FILL_STAGE = 4;

    /** Minimum allowed drip interval in ticks to prevent divide-by-zero or runaway ticking. */
    public static final int MIN_TAP_INTERVAL_TICKS = 1;

    private FluidMath() {}

    /** Clamps a vat fluid amount into {@code [0, DEFAULT_VAT_CAPACITY_MB]} ({@code 0..4000 mB}). */
    public static int clampVatAmount(int amountMb) {
        return clampVatAmount(amountMb, DEFAULT_VAT_CAPACITY_MB);
    }

    /** Clamps a vat fluid amount into {@code [0, max(0, capacityMb)]}. */
    public static int clampVatAmount(int amountMb, int capacityMb) {
        int safeCap = Math.max(0, capacityMb);
        if (amountMb <= 0) {
            return 0;
        }
        return Math.min(amountMb, safeCap);
    }

    /**
     * Computes the new clamped fluid amount in a vat after applying {@code deltaMb} (positive to
     * fill, negative to drain), safely avoiding 32-bit integer overflow.
     */
    public static int computeVatFill(int currentMb, int deltaMb, int capacityMb) {
        int safeCap = Math.max(0, capacityMb);
        long safeCurrent = clampVatAmount(currentMb, safeCap);
        long next = safeCurrent + (long) deltaMb;
        if (next <= 0L) {
            return 0;
        }
        if (next >= safeCap) {
            return safeCap;
        }
        return (int) next;
    }

    /** Returns how many millibuckets of {@code requestedMb} can be inserted without exceeding {@code capacityMb}. */
    public static int computeAcceptedInsert(int currentMb, int requestedMb, int capacityMb) {
        if (requestedMb <= 0 || capacityMb <= 0) {
            return 0;
        }
        int safeCurrent = clampVatAmount(currentMb, capacityMb);
        int freeSpace = capacityMb - safeCurrent;
        return Math.min(freeSpace, requestedMb);
    }

    /** Returns how many millibuckets of {@code requestedMb} can be extracted from {@code currentMb}. */
    public static int computeExtractedAmount(int currentMb, int requestedMb) {
        if (currentMb <= 0 || requestedMb <= 0) {
            return 0;
        }
        return Math.min(currentMb, requestedMb);
    }

    /**
     * Clamps a tap's tick counter into {@code [0, max(MIN_TAP_INTERVAL_TICKS, intervalTicks)]} so
     * corrupt or negative NBT values can never overflow {@code tickCounter++} or burst-produce.
     */
    public static int clampTapTickCounter(int tickCounter, int intervalTicks) {
        int safeInterval = Math.max(MIN_TAP_INTERVAL_TICKS, intervalTicks);
        if (tickCounter <= 0) {
            return 0;
        }
        return Math.min(tickCounter, safeInterval);
    }

    /**
     * Returns how many complete drip events occur over {@code elapsedTicks} for a given
     * {@code intervalTicks}.
     */
    public static int computeTapDripCount(int elapsedTicks, int intervalTicks) {
        if (elapsedTicks <= 0) {
            return 0;
        }
        int safeInterval = Math.max(MIN_TAP_INTERVAL_TICKS, intervalTicks);
        return elapsedTicks / safeInterval;
    }

    /**
     * Returns the remaining tick counter after consuming all complete drip intervals from
     * {@code elapsedTicks}.
     */
    public static int computeTapRemainderTicks(int elapsedTicks, int intervalTicks) {
        if (elapsedTicks <= 0) {
            return 0;
        }
        int safeInterval = Math.max(MIN_TAP_INTERVAL_TICKS, intervalTicks);
        return elapsedTicks % safeInterval;
    }

    /**
     * Returns total millibuckets produced by a log-mounted tap over {@code elapsedTicks} given
     * {@code intervalTicks} and {@code dripAmountMb} per drip.
     */
    public static int computeTapProductionMb(int elapsedTicks, int intervalTicks, int dripAmountMb) {
        if (dripAmountMb <= 0) {
            return 0;
        }
        long drips = computeTapDripCount(elapsedTicks, intervalTicks);
        long total = drips * (long) dripAmountMb;
        return total > Integer.MAX_VALUE ? Integer.MAX_VALUE : (int) total;
    }

    /** Accumulates a drip into a tap's internal buffer, clamped to {@code [0, maxBufferMb]}. */
    public static int computeTapAccumulation(int currentBufferMb, int dripAmountMb, int maxBufferMb) {
        if (dripAmountMb <= 0) {
            return clampVatAmount(currentBufferMb, maxBufferMb);
        }
        return computeVatFill(currentBufferMb, dripAmountMb, maxBufferMb);
    }

    /**
     * Maps a tap's buffered latex ({@code 0..maxBufferMb}) to its visual blockstate stage
     * ({@code 0..3}): {@code 0} when empty, {@code 3} when full enough to bottle, and {@code 1..2}
     * for intermediate fill levels.
     */
    public static int computeTapFillStage(int bufferMb, int maxBufferMb) {
        if (bufferMb <= 0 || maxBufferMb <= 0) {
            return 0;
        }
        if (bufferMb >= maxBufferMb) {
            return MAX_TAP_FILL_STAGE;
        }
        int scaled = (int) Math.ceil((double) bufferMb * (MAX_TAP_FILL_STAGE - 1) / (double) maxBufferMb);
        return Math.max(1, Math.min(MAX_TAP_FILL_STAGE - 1, scaled));
    }

    /**
     * Maps a vat's stored latex ({@code 0..capacityMb}) to its visual blockstate stage
     * ({@code 0..4}): {@code 0} when empty, {@code 4} when full, and {@code 1..3} for partial fill.
     */
    public static int computeVatFillStage(int amountMb, int capacityMb) {
        if (amountMb <= 0 || capacityMb <= 0) {
            return 0;
        }
        if (amountMb >= capacityMb) {
            return MAX_VAT_FILL_STAGE;
        }
        int scaled = (int) Math.ceil((double) amountMb * (MAX_VAT_FILL_STAGE - 1) / (double) capacityMb);
        return Math.max(1, Math.min(MAX_VAT_FILL_STAGE - 1, scaled));
    }

    /**
     * Computes a vanilla-style redstone comparator signal ({@code 0..15}): {@code 0} when empty,
     * {@code 1..15} proportionally when non-empty.
     */
    public static int computeComparatorSignal(int amountMb, int capacityMb) {
        if (amountMb <= 0 || capacityMb <= 0) {
            return 0;
        }
        int clamped = clampVatAmount(amountMb, capacityMb);
        return 1 + (int) Math.floor(14.0 * clamped / (double) capacityMb);
    }

    /** Returns {@code true} if {@code availableMb} is enough to fill one {@code raw_latex_bottle}. */
    public static boolean canFillBottle(int availableMb) {
        return availableMb >= BOTTLE_VOLUME_MB;
    }

    /** Returns {@code true} if {@code availableMb} is enough to fill one {@code liquid_latex_bucket}. */
    public static boolean canFillBucket(int availableMb) {
        return availableMb >= BUCKET_VOLUME_MB;
    }

    /** Returns {@code true} if a vat at {@code currentMb} can accept a full bottle ({@code 250 mB}). */
    public static boolean canAcceptBottle(int currentMb, int capacityMb) {
        return computeAcceptedInsert(currentMb, BOTTLE_VOLUME_MB, capacityMb) == BOTTLE_VOLUME_MB;
    }

    /** Returns {@code true} if a vat at {@code currentMb} can accept a full bucket ({@code 1000 mB}). */
    public static boolean canAcceptBucket(int currentMb, int capacityMb) {
        return computeAcceptedInsert(currentMb, BUCKET_VOLUME_MB, capacityMb) == BUCKET_VOLUME_MB;
    }

    /**
     * Determines whether a {@link LatexVatBlockEntity} should emit a client sync packet after a
     * tank change, preventing BE packet spam under continuous pipe/tap inflow while guaranteeing
     * immediate client updates at empty/bottle/bucket/full thresholds or every 20 ticks.
     */
    public static boolean shouldSyncVat(
            int lastSyncedAmount,
            int currentAmount,
            int capacityMb,
            boolean fillStageChanged,
            long ticksSinceLastSync
    ) {
        if (fillStageChanged || lastSyncedAmount < 0) {
            return true;
        }
        if (Math.abs(currentAmount - lastSyncedAmount) >= BOTTLE_VOLUME_MB) {
            return true;
        }
        if (ticksSinceLastSync >= 20L) {
            return true;
        }
        // Always sync immediately when crossing empty, bottle (250 mB), bucket (1000 mB), or full boundaries.
        if ((lastSyncedAmount == 0) != (currentAmount == 0)) {
            return true;
        }
        if ((lastSyncedAmount >= BOTTLE_VOLUME_MB) != (currentAmount >= BOTTLE_VOLUME_MB)) {
            return true;
        }
        if ((lastSyncedAmount >= BUCKET_VOLUME_MB) != (currentAmount >= BUCKET_VOLUME_MB)) {
            return true;
        }
        int safeCap = Math.max(0, capacityMb);
        return (lastSyncedAmount >= safeCap) != (currentAmount >= safeCap);
    }

    /** Allocation-free horizontal viscous velocity damping for entities in liquid latex. */
    public static double computeViscousHorizontal(double velocity) {
        return Double.isFinite(velocity) ? velocity * LiquidLatexFluidType.HORIZONTAL_DAMPING : 0.0;
    }

    /** Allocation-free vertical viscous velocity + slight buoyancy solver for liquid latex. */
    public static double computeViscousVertical(double vy, double gravity, boolean jumping, boolean sneaking) {
        double safeVy = Double.isFinite(vy) ? vy : 0.0;
        double safeGravity = Double.isFinite(gravity) ? Math.max(0.0, gravity) : 0.08;
        double nextVy = safeVy * LiquidLatexFluidType.VERTICAL_DAMPING;

        if (jumping) {
            nextVy += LiquidLatexFluidType.SWIM_UP_ACCEL;
        } else if (sneaking) {
            nextVy -= safeGravity * 0.45;
        } else {
            // Slight buoyancy opposes most of gravity so entities sink very slowly or gently hover.
            nextVy += LiquidLatexFluidType.BUOYANCY_UPWARD_ACCEL - (safeGravity * 0.25);
        }

        // Clamp terminal vertical speed inside thick liquid latex.
        return Math.max(-0.18, Math.min(0.22, nextVy));
    }

    /**
     * Pure-Java viscous motion solver for entities inside liquid latex.
     *
     * <p>Applies heavy viscous drag horizontally and vertically, plus a slight upward buoyancy
     * counteracting part of gravity so entities sink very slowly and can bob/swim upward gently.
     *
     * @return 3-element array {@code [vx, vy, vz]} with finite damped velocities
     */
    public static double[] computeViscousMotion(
            double vx,
            double vy,
            double vz,
            double gravity,
            boolean jumping,
            boolean sneaking
    ) {
        return new double[]{
                computeViscousHorizontal(vx),
                computeViscousVertical(vy, gravity, jumping, sneaking),
                computeViscousHorizontal(vz)
        };
    }
}
