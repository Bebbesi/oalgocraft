package com.latexcraft.v2.tank;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModIdsV2;
import java.util.Locale;

/**
 * Pure-Java tier definitions and deterministic tank math for the four v2 cylindrical glass latex
 * tanks: {@code latex_tank_small}, {@code latex_tank_medium}, {@code latex_tank_large}, and
 * {@code latex_tank_giant}.
 *
 * <p>Free of Minecraft registry static initialization so unit tests can exercise capacities,
 * fill ratios, fall-in bounds, bucket I/O, comparator scaling, and viscous buoyancy directly.
 */
public enum LatexTankTier {
    SMALL(
            ModIdsV2.LATEX_TANK_SMALL,
            LatexV2Contracts.TANK_CAPACITY_SMALL_MB,
            1, 2,
            0.32f, 0.125f, 0.92f
    ),
    MEDIUM(
            ModIdsV2.LATEX_TANK_MEDIUM,
            LatexV2Contracts.TANK_CAPACITY_MEDIUM_MB,
            1, 3,
            0.35f, 0.10f, 0.94f
    ),
    LARGE(
            ModIdsV2.LATEX_TANK_LARGE,
            LatexV2Contracts.TANK_CAPACITY_LARGE_MB,
            2, 3,
            0.37f, 0.08f, 0.95f
    ),
    GIANT(
            ModIdsV2.LATEX_TANK_GIANT,
            LatexV2Contracts.TANK_CAPACITY_GIANT_MB,
            3, 4,
            0.39f, 0.08f, 0.96f
    );

    /** Horizontal movement damping multiplier when wading/submerged inside a filled tank. */
    public static final double VISCOUS_HORIZONTAL_DAMPING = 0.52;
    /** Vertical movement damping multiplier when wading/submerged inside a filled tank. */
    public static final double VISCOUS_VERTICAL_DAMPING = 0.72;
    /** Upward viscous buoyancy impulse applied per tick when submerged. */
    public static final double VISCOUS_BUOYANCY_ACCEL = 0.028;
    /** Maximum downward sink speed inside thick liquid latex. */
    public static final double MAX_SINK_SPEED = -0.08;
    /** Maximum upward float speed inside thick liquid latex. */
    public static final double MAX_FLOAT_SPEED = 0.12;
    /** Margin added to inner radius when checking whether an entity's center is inside the liquid. */
    public static final double FALL_IN_RADIUS_MARGIN = 0.12;

    private final String blockId;
    private final int capacityMb;
    private final int footprintWidth;
    private final int maxHeight;
    private final float innerRadiusBlocks;
    private final float minLiquidY;
    private final float maxLiquidY;

    LatexTankTier(
            String blockId,
            int capacityMb,
            int footprintWidth,
            int maxHeight,
            float innerRadiusBlocks,
            float minLiquidY,
            float maxLiquidY
    ) {
        this.blockId = blockId;
        this.capacityMb = capacityMb;
        this.footprintWidth = footprintWidth;
        this.maxHeight = maxHeight;
        this.innerRadiusBlocks = innerRadiusBlocks;
        this.minLiquidY = minLiquidY;
        this.maxLiquidY = maxLiquidY;
    }

    public String blockId() {
        return blockId;
    }

    public int capacityMb() {
        return capacityMb;
    }

    public int footprintWidth() {
        return footprintWidth;
    }

    public int maxHeight() {
        return maxHeight;
    }

    public float innerRadiusBlocks() {
        return innerRadiusBlocks;
    }

    public float minLiquidY() {
        return minLiquidY;
    }

    public float maxLiquidY() {
        return maxLiquidY;
    }

    /** Clamps a raw millibucket value into {@code [0, capacityMb]}. */
    public int clampAmount(int amountMb) {
        return Math.max(0, Math.min(capacityMb, amountMb));
    }

    /** Returns normalized fill ratio in {@code [0.0f, 1.0f]}. */
    public float fillRatio(int storedMb) {
        return LatexV2Contracts.tankFillFraction(storedMb, capacityMb);
    }

    /** Returns discrete 0..4 visual fill stage. */
    public int fillStage4(int storedMb) {
        return LatexV2Contracts.tankFillStage4(storedMb, capacityMb);
    }

    /**
     * Returns the local Y height (in blocks, {@code 0.0..1.0}) of the liquid surface inside a tank
     * block, or {@code 0.0} when empty.
     */
    public double liquidSurfaceY(int storedMb) {
        float ratio = fillRatio(storedMb);
        if (ratio <= 0.0f) {
            return 0.0;
        }
        return minLiquidY + ratio * (maxLiquidY - minLiquidY);
    }

    /**
     * Returns {@code true} when a point in block-local coordinates {@code [0..1]^3} lies inside the
     * cylindrical liquid volume of this tank.
     */
    public boolean isInsideLiquidColumn(double localX, double localY, double localZ, int storedMb) {
        if (storedMb <= 0) {
            return false;
        }
        double surfaceY = liquidSurfaceY(storedMb);
        if (localY < 0.0 || localY > surfaceY + 0.15) {
            return false;
        }
        double dx = localX - 0.5;
        double dz = localZ - 0.5;
        double effectiveRadius = innerRadiusBlocks + FALL_IN_RADIUS_MARGIN;
        return (dx * dx + dz * dz) <= (effectiveRadius * effectiveRadius);
    }

    /** Computes how many millibuckets can be inserted given current fill and requested volume. */
    public int computeInsert(int currentMb, int requestedMb) {
        if (requestedMb <= 0) {
            return 0;
        }
        int clampedCurrent = clampAmount(currentMb);
        int freeSpace = capacityMb - clampedCurrent;
        return Math.min(freeSpace, requestedMb);
    }

    /** Computes how many millibuckets can be drained given current fill and requested volume. */
    public int computeDrain(int currentMb, int requestedMb) {
        if (requestedMb <= 0) {
            return 0;
        }
        int clampedCurrent = clampAmount(currentMb);
        return Math.min(clampedCurrent, requestedMb);
    }

    /** Returns {@code true} if a full 1,000 mB bucket of {@code incomingType} can be poured in. */
    public boolean canAcceptBucket(
            LatexV2Contracts.TankLiquidType currentType,
            int currentMb,
            LatexV2Contracts.TankLiquidType incomingType
    ) {
        if (incomingType == null || !incomingType.isFilled()) {
            return false;
        }
        boolean compatible = currentType == null || !currentType.isFilled() || currentMb <= 0 || currentType == incomingType;
        return compatible && computeInsert(currentMb, LatexV2Contracts.BUCKET_VOLUME_MB) >= LatexV2Contracts.BUCKET_VOLUME_MB;
    }

    /** Returns {@code true} if an empty bucket can scoop 1,000 mB out of this tank. */
    public boolean canFillEmptyBucket(LatexV2Contracts.TankLiquidType currentType, int currentMb) {
        return currentType != null
                && currentType.isFilled()
                && computeDrain(currentMb, LatexV2Contracts.BUCKET_VOLUME_MB) >= LatexV2Contracts.BUCKET_VOLUME_MB;
    }

    /** Computes redstone comparator output in {@code [0..15]}. */
    public int computeComparatorSignal(int storedMb) {
        int clamped = clampAmount(storedMb);
        if (clamped <= 0) {
            return 0;
        }
        return Math.max(1, Math.min(15, (int) Math.floor(fillRatio(clamped) * 14.0f) + 1));
    }

    /**
     * Computes damped/buoyant vertical velocity for an entity submerged in viscous liquid latex.
     */
    public static double applyViscousBuoyancyY(double currentVy, boolean submerged) {
        if (!submerged) {
            return currentVy;
        }
        double next = currentVy * VISCOUS_VERTICAL_DAMPING + VISCOUS_BUOYANCY_ACCEL;
        return Math.max(MAX_SINK_SPEED, Math.min(MAX_FLOAT_SPEED, next));
    }

    /** Looks up a tier by its canonical block ID or enum name, defaulting to {@link #SMALL}. */
    public static LatexTankTier fromBlockId(String id) {
        if (id == null) {
            return SMALL;
        }
        String norm = id.toLowerCase(Locale.ROOT);
        for (LatexTankTier tier : values()) {
            if (tier.blockId.equals(norm) || tier.name().equalsIgnoreCase(norm)) {
                return tier;
            }
        }
        return SMALL;
    }
}
