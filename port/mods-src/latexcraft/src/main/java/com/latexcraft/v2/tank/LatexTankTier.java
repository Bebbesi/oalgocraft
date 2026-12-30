package com.latexcraft.v2.tank;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModIdsV2;
import java.util.Locale;

/**
 * Pure-Java tier definitions and deterministic multi-block tank math for the four v2 cylindrical
 * glass latex tanks:
 * <ul>
 *   <li>{@code latex_tank_small}: {@code 1x1x2} ({@code 16,000 mB})</li>
 *   <li>{@code latex_tank_medium}: {@code 2x2x2} ({@code 64,000 mB})</li>
 *   <li>{@code latex_tank_large}: {@code 2x2x3} ({@code 128,000 mB})</li>
 *   <li>{@code latex_tank_giant}: {@code 3x3x4} ({@code 512,000 mB})</li>
 * </ul>
 *
 * <p>Free of Minecraft registry static initialization so unit tests can exercise capacities,
 * multi-block placement offsets, fall-in bounds, bucket I/O, comparator scaling, and viscous
 * buoyancy directly. Retains legacy single-block contract methods for backward compatibility with
 * {@code V2PureMathTest}.
 */
public enum LatexTankTier {
    SMALL(
            ModIdsV2.LATEX_TANK_SMALL,
            LatexV2Contracts.TANK_CAPACITY_SMALL_MB,
            16_000,
            1, 2,
            0.32f, 0.125f, 0.92f
    ),
    MEDIUM(
            ModIdsV2.LATEX_TANK_MEDIUM,
            LatexV2Contracts.TANK_CAPACITY_MEDIUM_MB,
            64_000,
            2, 2,
            0.35f, 0.10f, 0.94f
    ),
    LARGE(
            ModIdsV2.LATEX_TANK_LARGE,
            LatexV2Contracts.TANK_CAPACITY_LARGE_MB,
            128_000,
            2, 3,
            0.37f, 0.08f, 0.95f
    ),
    GIANT(
            ModIdsV2.LATEX_TANK_GIANT,
            LatexV2Contracts.TANK_CAPACITY_GIANT_MB,
            512_000,
            3, 4,
            0.39f, 0.08f, 0.96f
    );

    /** Canonical assembled multi-block capacities (mB). */
    public static final int MULTIBLOCK_CAPACITY_SMALL_MB = 16_000;
    public static final int MULTIBLOCK_CAPACITY_MEDIUM_MB = 64_000;
    public static final int MULTIBLOCK_CAPACITY_LARGE_MB = 128_000;
    public static final int MULTIBLOCK_CAPACITY_GIANT_MB = 512_000;
    /** Volume transferred by a single {@code raw_latex_bottle} right-click fill or drain (mB). */
    public static final int BOTTLE_VOLUME_MB = 250;

    /** Liquid interior radius as a fraction of full multi-block footprint width ({@code W * 0.42}). */
    public static final float MULTIBLOCK_INNER_RADIUS_RATIO = 0.42f;
    /** Outer cylindrical steel-and-glass shell radius as a fraction of footprint width. */
    public static final float MULTIBLOCK_OUTER_RADIUS_RATIO = 0.485f;
    /** Base steel plinth thickness (blocks) beneath the liquid column. */
    public static final float MULTIBLOCK_BASE_FLOOR_Y = 0.125f;
    /** Top clearance beneath the open steel catwalk rim (blocks). */
    public static final float MULTIBLOCK_TOP_RIM_MARGIN_Y = 0.14f;
    /** Generous horizontal BER frustum margin (blocks) covering catwalk collar & access ladder. */
    public static final double RENDER_BOUNDS_XZ_MARGIN = 0.75;
    /** Bottom BER frustum margin (blocks). */
    public static final double RENDER_BOUNDS_Y_BOTTOM_MARGIN = 0.25;
    /** Top BER frustum margin (blocks) covering raised ladder handrails & meniscus splashes. */
    public static final double RENDER_BOUNDS_Y_TOP_MARGIN = 0.75;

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
    private final int multiblockCapacityMb;
    private final int footprintWidth;
    private final int maxHeight;
    private final float innerRadiusBlocks;
    private final float minLiquidY;
    private final float maxLiquidY;

    LatexTankTier(
            String blockId,
            int capacityMb,
            int multiblockCapacityMb,
            int footprintWidth,
            int maxHeight,
            float innerRadiusBlocks,
            float minLiquidY,
            float maxLiquidY
    ) {
        this.blockId = blockId;
        this.capacityMb = capacityMb;
        this.multiblockCapacityMb = multiblockCapacityMb;
        this.footprintWidth = footprintWidth;
        this.maxHeight = maxHeight;
        this.innerRadiusBlocks = innerRadiusBlocks;
        this.minLiquidY = minLiquidY;
        this.maxLiquidY = maxLiquidY;
    }

    public String blockId() {
        return blockId;
    }

    /** Legacy single-block contract capacity retained for {@code LatexV2Contracts} parity. */
    public int capacityMb() {
        return capacityMb;
    }

    /** True assembled multi-block capacity in millibuckets ({@code 16k / 64k / 128k / 512k mB}). */
    public int multiblockCapacityMb() {
        return Math.max(multiblockCapacityMb, capacityMb);
    }

    /** Horizontal footprint width in blocks ({@code 1 / 2 / 2 / 3}). */
    public int footprintWidth() {
        return footprintWidth;
    }

    /** Alias for {@link #footprintWidth()}. */
    public int widthBlocks() {
        return footprintWidth;
    }

    /** Full assembled height in blocks ({@code 2 / 2 / 3 / 4}). */
    public int maxHeight() {
        return maxHeight;
    }

    /** Alias for {@link #maxHeight()}. */
    public int heightBlocks() {
        return maxHeight;
    }

    /** Total number of blocks occupied by the assembled {@code W x H x W} multi-block tank. */
    public int totalBlocks() {
        return footprintWidth * footprintWidth * maxHeight;
    }

    /** Legacy per-block inner radius retained for single-block contract math. */
    public float innerRadiusBlocks() {
        return innerRadiusBlocks;
    }

    /** Full multi-block cylindrical liquid radius ({@code W * 0.42} blocks). */
    public float multiblockInnerRadiusBlocks() {
        return footprintWidth * MULTIBLOCK_INNER_RADIUS_RATIO;
    }

    /** Full multi-block cylindrical exterior shell radius ({@code W * 0.485} blocks). */
    public float multiblockOuterRadiusBlocks() {
        return footprintWidth * MULTIBLOCK_OUTER_RADIUS_RATIO;
    }

    /** X and Z center offset (blocks) from the canonical {@code (0,0,0)} min-corner controller. */
    public float multiblockCenterXZ() {
        return footprintWidth * 0.5f;
    }

    /** Legacy single-block floor height. */
    public float minLiquidY() {
        return minLiquidY;
    }

    /** Legacy single-block top liquid height. */
    public float maxLiquidY() {
        return maxLiquidY;
    }

    /** Multi-block liquid column floor Y (blocks above controller origin). */
    public float multiblockMinLiquidY() {
        return MULTIBLOCK_BASE_FLOOR_Y;
    }

    /** Multi-block liquid column maximum surface Y (blocks above controller origin). */
    public float multiblockMaxLiquidY() {
        return maxHeight - MULTIBLOCK_TOP_RIM_MARGIN_Y;
    }

    /** Whether this tier includes a full climbable exterior steel access ladder. */
    public boolean hasAccessLadder() {
        return this != SMALL;
    }

    /** Whether this tier includes an elevated top catwalk flange &amp; caution trim collar. */
    public boolean hasCatwalkCollar() {
        return this == LARGE || this == GIANT;
    }

    /** Number of vertical structural steel stanchions around the cylinder exterior. */
    public int stanchionCount() {
        return switch (this) {
            case SMALL -> 4;
            case MEDIUM -> 6;
            case LARGE -> 8;
            case GIANT -> 8;
        };
    }

    /** Ambient pressurized liquid hum volume scaled cleanly by tank size. */
    public float ambientHumVolume() {
        return switch (this) {
            case SMALL -> 0.16F;
            case MEDIUM -> 0.20F;
            case LARGE -> 0.24F;
            case GIANT -> 0.30F;
        };
    }

    /** Ambient pressurized liquid hum pitch (deeper resonance on larger industrial vats). */
    public float ambientHumPitch() {
        return switch (this) {
            case SMALL -> 1.06F;
            case MEDIUM -> 1.00F;
            case LARGE -> 0.96F;
            case GIANT -> 0.92F;
        };
    }

    /** Number of rising viscous bubbles emitted per client animateTick burst. */
    public int bubbleBurstCount() {
        return switch (this) {
            case SMALL -> 1;
            case MEDIUM -> 2;
            case LARGE -> 2;
            case GIANT -> 3;
        };
    }

    /** Zero-allocation scalar BER render-bound accessors for {@code getRenderBoundingBox}. */
    public double renderMinX(int originX) {
        return originX - RENDER_BOUNDS_XZ_MARGIN;
    }

    public double renderMinY(int originY) {
        return originY - RENDER_BOUNDS_Y_BOTTOM_MARGIN;
    }

    public double renderMinZ(int originZ) {
        return originZ - RENDER_BOUNDS_XZ_MARGIN;
    }

    public double renderMaxX(int originX) {
        return originX + footprintWidth + RENDER_BOUNDS_XZ_MARGIN;
    }

    public double renderMaxY(int originY) {
        return originY + maxHeight + RENDER_BOUNDS_Y_TOP_MARGIN;
    }

    public double renderMaxZ(int originZ) {
        return originZ + footprintWidth + RENDER_BOUNDS_XZ_MARGIN;
    }

    /**
     * Computes world-space BER render bounding box {@code [minX, minY, minZ, maxX, maxY, maxZ]}
     * for a controller at {@code (originX, originY, originZ)} enclosing the full {@code W x H x W}
     * footprint plus generous catwalk/ladder frustum margins so large tanks never pop out at screen
     * edges.
     */
    public double[] computeRenderBounds(int originX, int originY, int originZ) {
        return new double[]{
                renderMinX(originX),
                renderMinY(originY),
                renderMinZ(originZ),
                renderMaxX(originX),
                renderMaxY(originY),
                renderMaxZ(originZ)
        };
    }

    /** Returns {@code true} if {@code (lx, ly, lz)} lies strictly inside {@code [0..W-1]x[0..H-1]x[0..W-1]}. */
    public boolean isValidLocalCoord(int lx, int ly, int lz) {
        return lx >= 0 && lx < footprintWidth
                && ly >= 0 && ly < maxHeight
                && lz >= 0 && lz < footprintWidth;
    }

    /**
     * Validates that a multiblock part's {@code (masterOffsetX/Y/Z)} is consistent with its local
     * coordinate {@code (lx, ly, lz)} and lies within this tier's {@code W x H x W} bounds.
     */
    public boolean isValidMasterOffset(int masterOffsetX, int masterOffsetY, int masterOffsetZ, int lx, int ly, int lz) {
        return isValidLocalCoord(lx, ly, lz)
                && masterOffsetX == -lx
                && masterOffsetY == -ly
                && masterOffsetZ == -lz;
    }

    /** Resolves the canonical master coordinates {@code [mx, my, mz]} from any slave block position. */
    public static int[] resolveMasterCoord(
            int posX, int posY, int posZ,
            int masterOffsetX, int masterOffsetY, int masterOffsetZ
    ) {
        return new int[]{posX + masterOffsetX, posY + masterOffsetY, posZ + masterOffsetZ};
    }

    /** Pure-Java snapshot of validated NBT tank state produced by {@link #sanitizeNbtState}. */
    public record SanitizedTankState(
            LatexV2Contracts.TankLiquidType liquidType,
            int fillAmountMb,
            boolean assembled,
            int masterOffsetX,
            int masterOffsetY,
            int masterOffsetZ,
            int localX,
            int localY,
            int localZ
    ) {}

    /**
     * Sanitizes persisted NBT fields on chunk reload or client sync so corrupt/oversized volumes,
     * unknown liquid names, or out-of-range slave offsets never cause desync or out-of-bounds reads.
     */
    public SanitizedTankState sanitizeNbtState(
            String rawLiquidType,
            int rawFillAmountMb,
            boolean rawAssembled,
            int rawMasterOffsetX,
            int rawMasterOffsetY,
            int rawMasterOffsetZ,
            int rawLocalX,
            int rawLocalY,
            int rawLocalZ
    ) {
        LatexV2Contracts.TankLiquidType parsed = LatexV2Contracts.TankLiquidType.fromName(rawLiquidType);
        int clampedAmount = clampMultiblockAmount(rawFillAmountMb);
        LatexV2Contracts.TankLiquidType effectiveLiquid;
        if (clampedAmount <= 0 || !parsed.isFilled()) {
            effectiveLiquid = LatexV2Contracts.TankLiquidType.EMPTY;
            clampedAmount = 0;
        } else {
            effectiveLiquid = parsed;
        }

        if (rawAssembled && isValidMasterOffset(
                rawMasterOffsetX, rawMasterOffsetY, rawMasterOffsetZ, rawLocalX, rawLocalY, rawLocalZ)) {
            return new SanitizedTankState(
                    effectiveLiquid, clampedAmount, true,
                    rawMasterOffsetX, rawMasterOffsetY, rawMasterOffsetZ,
                    rawLocalX, rawLocalY, rawLocalZ
            );
        }
        return new SanitizedTankState(effectiveLiquid, clampedAmount, false, 0, 0, 0, 0, 0, 0);
    }

    // -------------------------------------------------------------------------
    // Multi-block Placement & Local Coordinate Geometry
    // -------------------------------------------------------------------------

    /**
     * Computes {@code [dxOrigin, dzOrigin]} from the clicked placement position so the canonical
     * {@code (minX, minY, minZ)} controller origin defines a {@code W x H x W} footprint that
     * always contains the clicked block and extends cleanly away from the placing player.
     */
    public int[] computeOriginOffset(int playerStepX, int playerStepZ) {
        int w = footprintWidth;
        if (w <= 1) {
            return new int[]{0, 0};
        }
        int centerShift = -((w - 1) / 2);
        if (playerStepZ < 0) {
            // Player looking NORTH (-Z): extend north, center X
            return new int[]{centerShift, -(w - 1)};
        }
        if (playerStepZ > 0) {
            // Player looking SOUTH (+Z): extend south, center X
            return new int[]{centerShift, 0};
        }
        if (playerStepX > 0) {
            // Player looking EAST (+X): extend east, center Z
            return new int[]{0, centerShift};
        }
        // Player looking WEST (-X): extend west, center Z
        return new int[]{-(w - 1), centerShift};
    }

    /** Returns {@code true} if {@code (localX, localZ)} is a strictly interior column (center of 3x3). */
    public boolean isInteriorColumn(int localX, int localZ) {
        return localX > 0 && localX < footprintWidth - 1
                && localZ > 0 && localZ < footprintWidth - 1;
    }

    /**
     * Returns {@code true} if {@code (localX, localZ)} lies on the front-center ladder column
     * matching the tank's {@code FACING} direction ({@code facingStepX, facingStepZ}).
     */
    public boolean isFrontLadderColumn(int localX, int localZ, int facingStepX, int facingStepZ) {
        if (!hasAccessLadder()) {
            return false;
        }
        int mid = footprintWidth / 2;
        if (facingStepZ < 0) {
            return localZ == 0 && localX == mid;
        }
        if (facingStepZ > 0) {
            return localZ == footprintWidth - 1 && localX == mid;
        }
        if (facingStepX > 0) {
            return localX == footprintWidth - 1 && localZ == mid;
        }
        return localX == 0 && localZ == mid;
    }

    // -------------------------------------------------------------------------
    // Multi-block Volume, Fill Ratio, Liquid Surface, Bucket I/O & Comparator
    // -------------------------------------------------------------------------

    /** Clamps a millibucket amount into {@code [0, multiblockCapacityMb()]}. */
    public int clampMultiblockAmount(int amountMb) {
        return Math.max(0, Math.min(multiblockCapacityMb(), amountMb));
    }

    /** Returns normalized multi-block fill ratio in {@code [0.0f, 1.0f]}. */
    public float multiblockFillRatio(int storedMb) {
        return LatexV2Contracts.tankFillFraction(storedMb, multiblockCapacityMb());
    }

    /** Returns discrete 0..4 visual fill stage for the assembled multi-block tank. */
    public int multiblockFillStage4(int storedMb) {
        return LatexV2Contracts.tankFillStage4(storedMb, multiblockCapacityMb());
    }

    /**
     * Returns the Y height (blocks above the controller origin) of the liquid surface across the
     * full {@code H}-block multi-block tank, or {@code 0.0} when empty.
     */
    public double multiblockLiquidSurfaceY(int storedMb) {
        float ratio = multiblockFillRatio(storedMb);
        if (ratio <= 0.0f) {
            return 0.0;
        }
        float minY = multiblockMinLiquidY();
        float maxY = multiblockMaxLiquidY();
        return minY + ratio * (maxY - minY);
    }

    /**
     * Returns {@code true} when a point in multi-block-relative coordinates
     * ({@code entityPos - masterOriginPos}) lies inside the cylindrical liquid volume.
     */
    public boolean isInsideMultiblockLiquid(double relX, double relY, double relZ, int storedMb) {
        if (storedMb <= 0) {
            return false;
        }
        double surfaceY = multiblockLiquidSurfaceY(storedMb);
        if (relY < 0.0 || relY > surfaceY + 0.18) {
            return false;
        }
        double center = multiblockCenterXZ();
        double dx = relX - center;
        double dz = relZ - center;
        double effectiveRadius = multiblockInnerRadiusBlocks() + FALL_IN_RADIUS_MARGIN;
        return (dx * dx + dz * dz) <= (effectiveRadius * effectiveRadius);
    }

    /** Computes how many millibuckets can be inserted into the multi-block tank. */
    public int computeMultiblockInsert(int currentMb, int requestedMb) {
        if (requestedMb <= 0) {
            return 0;
        }
        int clampedCurrent = clampMultiblockAmount(currentMb);
        return Math.min(multiblockCapacityMb() - clampedCurrent, requestedMb);
    }

    /** Computes how many millibuckets can be drained from the multi-block tank. */
    public int computeMultiblockDrain(int currentMb, int requestedMb) {
        if (requestedMb <= 0) {
            return 0;
        }
        return Math.min(clampMultiblockAmount(currentMb), requestedMb);
    }

    /** Returns {@code true} if a full 1,000 mB bucket can be poured into the multi-block tank. */
    public boolean canAcceptBucketMultiblock(
            LatexV2Contracts.TankLiquidType currentType,
            int currentMb,
            LatexV2Contracts.TankLiquidType incomingType
    ) {
        if (incomingType == null || !incomingType.isFilled()) {
            return false;
        }
        boolean compatible = currentType == null || !currentType.isFilled() || currentMb <= 0 || currentType == incomingType;
        return compatible && computeMultiblockInsert(currentMb, LatexV2Contracts.BUCKET_VOLUME_MB) >= LatexV2Contracts.BUCKET_VOLUME_MB;
    }

    /** Returns {@code true} if an empty bucket can scoop 1,000 mB from the multi-block tank. */
    public boolean canFillEmptyBucketMultiblock(LatexV2Contracts.TankLiquidType currentType, int currentMb) {
        return currentType != null
                && currentType.isFilled()
                && computeMultiblockDrain(currentMb, LatexV2Contracts.BUCKET_VOLUME_MB) >= LatexV2Contracts.BUCKET_VOLUME_MB;
    }

    /** Returns {@code true} if a 250 mB bottle of {@code incomingType} can be poured into the tank. */
    public boolean canAcceptBottleMultiblock(
            LatexV2Contracts.TankLiquidType currentType,
            int currentMb,
            LatexV2Contracts.TankLiquidType incomingType
    ) {
        if (incomingType == null || !incomingType.isFilled()) {
            return false;
        }
        boolean compatible = currentType == null || !currentType.isFilled() || currentMb <= 0 || currentType == incomingType;
        return compatible && computeMultiblockInsert(currentMb, BOTTLE_VOLUME_MB) >= BOTTLE_VOLUME_MB;
    }

    /**
     * Returns {@code true} if an empty glass bottle can scoop {@value #BOTTLE_VOLUME_MB} mB of
     * bottlable liquid latex ({@link LatexV2Contracts.TankLiquidType#BLACK_LATEX}) from the tank.
     */
    public boolean canFillEmptyBottleMultiblock(LatexV2Contracts.TankLiquidType currentType, int currentMb) {
        return currentType == LatexV2Contracts.TankLiquidType.BLACK_LATEX
                && computeMultiblockDrain(currentMb, BOTTLE_VOLUME_MB) >= BOTTLE_VOLUME_MB;
    }

    /**
     * Computes exact monotonic redstone comparator signal in {@code [0..15]} for the multi-block
     * capacity ({@code 0} when empty, {@code 1} at {@code 1 mB}, {@code 8} at exact half,
     * {@code 14} at {@code capacity - 1 mB}, {@code 15} only when completely full).
     */
    public int computeMultiblockComparatorSignal(int storedMb) {
        int clamped = clampMultiblockAmount(storedMb);
        if (clamped <= 0) {
            return 0;
        }
        int cap = multiblockCapacityMb();
        return Math.max(1, Math.min(15, 1 + (int) ((14L * clamped) / cap)));
    }

    // -------------------------------------------------------------------------
    // Legacy Single-Block Contract Math (Preserved for V2PureMathTest Parity)
    // -------------------------------------------------------------------------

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

    /** Computes exact monotonic redstone comparator output in {@code [0..15]}. */
    public int computeComparatorSignal(int storedMb) {
        int clamped = clampAmount(storedMb);
        if (clamped <= 0) {
            return 0;
        }
        return Math.max(1, Math.min(15, 1 + (int) ((14L * clamped) / capacityMb)));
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
