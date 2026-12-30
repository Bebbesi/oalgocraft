package com.latexcraft.v2.tank;

import com.latexcraft.fluid.FluidMath;
import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.v2.LatexV2Contracts.TankLiquidType;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.HolderGetter;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.protocol.Packet;
import net.minecraft.network.protocol.game.ClientGamePacketListener;
import net.minecraft.network.protocol.game.ClientboundBlockEntityDataPacket;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.fluid.FluidResource;
import net.neoforged.neoforge.transfer.transaction.SnapshotJournal;
import net.neoforged.neoforge.transfer.transaction.TransactionContext;
import org.jspecify.annotations.Nullable;

/**
 * Block entity storing glossy liquid latex or liquid goo inside any v2 multi-block cylindrical
 * glass tank ({@code 1x1x2} Small, {@code 2x2x2} Medium, {@code 2x2x3} Large, {@code 3x3x4} Giant).
 *
 * <p>Every block in an assembled {@code W x H x W} multiblock stores its exact controller offset
 * ({@code masterOffsetX/Y/Z}) and local grid coordinate ({@code localX/Y/Z}). All bucket, pipe
 * ({@link ResourceHandler}{@code <FluidResource>}), redstone comparator, shower drain, and splash
 * operations on ANY block of the tank transparently delegate in O(1) to the {@code (0,0,0)}
 * controller block entity.
 */
public class LatexTankBlockEntity extends BlockEntity {
    private static final String KEY_LIQUID_TYPE = "LiquidType";
    private static final String KEY_FILL_AMOUNT = "FillAmountMb";
    private static final String KEY_ASSEMBLED = "Assembled";
    private static final String KEY_MASTER_DX = "MasterOffsetX";
    private static final String KEY_MASTER_DY = "MasterOffsetY";
    private static final String KEY_MASTER_DZ = "MasterOffsetZ";
    private static final String KEY_LOCAL_X = "LocalX";
    private static final String KEY_LOCAL_Y = "LocalY";
    private static final String KEY_LOCAL_Z = "LocalZ";

    private static final int MAX_LEGACY_STACK_SEARCH = 8;
    private static final Direction[] DIRECTIONS = Direction.values();

    private static final Identifier BLACK_FLUID_ID = ModIdsV2.id(ModIdsV2.BLACK_LIQUID_LATEX);
    private static final Identifier BLACK_FLOWING_ID = ModIdsV2.id(ModIdsV2.BLACK_LIQUID_LATEX_FLOWING);
    private static final Identifier WHITE_FLUID_ID = ModIdsV2.id(ModIdsV2.WHITE_LIQUID_LATEX);
    private static final Identifier WHITE_FLOWING_ID = ModIdsV2.id(ModIdsV2.WHITE_LIQUID_LATEX_FLOWING);
    private static final Identifier GOO_FLUID_ID = ModIdsV2.id(ModIdsV2.LIQUID_GOO);
    private static final Identifier GOO_FLOWING_ID = ModIdsV2.id(ModIdsV2.LIQUID_GOO_FLOWING);

    private TankLiquidType liquidType = TankLiquidType.EMPTY;
    private int fillAmountMb = 0;

    private boolean assembled = false;
    private int masterOffsetX = 0;
    private int masterOffsetY = 0;
    private int masterOffsetZ = 0;
    private int localX = 0;
    private int localY = 0;
    private int localZ = 0;

    // Transient runtime caches (zero per-frame AABB / per-tick BlockPos allocations)
    private @Nullable BlockPos cachedMasterPos = null;
    private @Nullable AABB cachedRenderBounds = null;
    private boolean cachedRenderBoundsAssembled = false;
    private boolean cachedRenderBoundsController = false;

    private long lastSplashGameTime = Long.MIN_VALUE;
    private long lastDiveSplashGameTime = Long.MIN_VALUE;
    private long lastAmbientHumGameTime = Long.MIN_VALUE;
    private int lastComparatorSignal = -1;
    private int lastSyncedAmount = -1;
    private TankLiquidType lastSyncedLiquid = TankLiquidType.EMPTY;
    private long lastSyncGameTime = Long.MIN_VALUE;

    private final TankFluidHandler fluidHandler = new TankFluidHandler();

    public LatexTankBlockEntity(BlockPos pos, BlockState state) {
        super(ModTanksV2.LATEX_TANK_BE.get(), pos, state);
    }

    /** Returns the {@link LatexTankTier} of this tank block. */
    public LatexTankTier getTier() {
        BlockState state = getBlockState();
        if (state.getBlock() instanceof LatexTankBlock tankBlock) {
            return tankBlock.getTier();
        }
        return LatexTankTier.SMALL;
    }

    /**
     * Records this block entity's exact multiblock origin offset and local coordinates
     * ({@code dx in [0..W-1], dy in [0..H-1], dz in [0..W-1]}) during placement.
     */
    public void configureMultiblockPart(BlockPos origin, int dx, int dy, int dz) {
        int offX = origin.getX() - worldPosition.getX();
        int offY = origin.getY() - worldPosition.getY();
        int offZ = origin.getZ() - worldPosition.getZ();
        if (!getTier().isValidMasterOffset(offX, offY, offZ, dx, dy, dz)) {
            this.assembled = false;
            this.masterOffsetX = 0;
            this.masterOffsetY = 0;
            this.masterOffsetZ = 0;
            this.localX = 0;
            this.localY = 0;
            this.localZ = 0;
            this.cachedMasterPos = null;
            this.cachedRenderBounds = null;
            return;
        }
        this.assembled = true;
        this.masterOffsetX = offX;
        this.masterOffsetY = offY;
        this.masterOffsetZ = offZ;
        this.localX = dx;
        this.localY = dy;
        this.localZ = dz;
        this.cachedMasterPos = (offX == 0 && offY == 0 && offZ == 0) ? worldPosition : origin.immutable();
        this.cachedRenderBounds = null;
        setChanged();
        if (level != null && !level.isClientSide()) {
            level.invalidateCapabilities(worldPosition);
            BlockState state = getBlockState();
            level.sendBlockUpdated(worldPosition, state, state, Block.UPDATE_ALL);
        }
    }

    @Override
    public void onLoad() {
        super.onLoad();
        if (level != null && !level.isClientSide()) {
            level.invalidateCapabilities(worldPosition);
        }
    }

    /** Returns {@code true} if this block entity belongs to an assembled {@code W x H x W} multiblock. */
    public boolean isAssembled() {
        return assembled;
    }

    /** Local X index inside {@code [0..W-1]}. */
    public int getLocalX() {
        return localX;
    }

    /** Local Y index inside {@code [0..H-1]}. */
    public int getLocalY() {
        return localY;
    }

    /** Local Z index inside {@code [0..W-1]}. */
    public int getLocalZ() {
        return localZ;
    }

    /** Returns the cached BER frustum bounding box if still valid for the current multiblock state. */
    public @Nullable AABB getCachedRenderBounds(boolean isAssembledNow, boolean isControllerNow) {
        AABB cached = this.cachedRenderBounds;
        if (cached != null
                && this.cachedRenderBoundsAssembled == isAssembledNow
                && this.cachedRenderBoundsController == isControllerNow) {
            return cached;
        }
        return null;
    }

    /** Stores the computed BER frustum bounding box for zero-allocation per-frame reuse. */
    public void cacheRenderBounds(AABB bounds, boolean isAssembledNow, boolean isControllerNow) {
        this.cachedRenderBounds = bounds;
        this.cachedRenderBoundsAssembled = isAssembledNow;
        this.cachedRenderBoundsController = isControllerNow;
    }

    private BlockPos getOrComputeAssembledMasterPos() {
        if (masterOffsetX == 0 && masterOffsetY == 0 && masterOffsetZ == 0) {
            return worldPosition;
        }
        BlockPos cached = this.cachedMasterPos;
        if (cached != null) {
            return cached;
        }
        BlockPos resolved = worldPosition.offset(masterOffsetX, masterOffsetY, masterOffsetZ);
        this.cachedMasterPos = resolved;
        return resolved;
    }

    /** Returns the world position of the canonical {@code (0,0,0)} multiblock controller. */
    public BlockPos getMasterPos() {
        if (assembled) {
            return getOrComputeAssembledMasterPos();
        }
        return findLegacyColumnBottomPos();
    }

    private BlockPos findLegacyColumnBottomPos() {
        if (level == null) {
            return worldPosition;
        }
        Block expected = getBlockState().getBlock();
        int x = worldPosition.getX();
        int y = worldPosition.getY();
        int z = worldPosition.getZ();
        int lowestY = y;
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos(x, y, z);
        for (int i = 0; i < MAX_LEGACY_STACK_SEARCH; i++) {
            cursor.setY(lowestY - 1);
            if (level.getBlockState(cursor).is(expected)) {
                lowestY--;
            } else {
                break;
            }
        }
        return (lowestY == y) ? worldPosition : new BlockPos(x, lowestY, z);
    }

    /**
     * Resolves the active, loaded, non-removed controller for this tank block, or returns
     * {@code null} if this block is removed, unformed/corrupt, or its master block is unloaded or
     * broken (used by NeoForge {@code Capabilities.Fluid.BLOCK} so pipes never hit NPEs or pump
     * into orphaned slave blocks).
     */
    public @Nullable LatexTankBlockEntity resolveValidController() {
        if (isRemoved()) {
            return null;
        }
        if (assembled) {
            if (!getTier().isValidMasterOffset(masterOffsetX, masterOffsetY, masterOffsetZ, localX, localY, localZ)) {
                return null;
            }
            if (masterOffsetX == 0 && masterOffsetY == 0 && masterOffsetZ == 0) {
                return this;
            }
            if (level == null) {
                return null;
            }
            BlockPos masterPos = getOrComputeAssembledMasterPos();
            if (!level.isLoaded(masterPos)) {
                return null;
            }
            if (level.getBlockEntity(masterPos) instanceof LatexTankBlockEntity master
                    && !master.isRemoved()
                    && master.isAssembled()
                    && master.isController()
                    && master.getBlockState().is(getBlockState().getBlock())) {
                return master;
            }
            return null;
        }
        if (level == null) {
            return this;
        }
        BlockPos bottomPos = findLegacyColumnBottomPos();
        if (bottomPos.equals(worldPosition)) {
            return this;
        }
        if (!level.isLoaded(bottomPos)) {
            return null;
        }
        if (level.getBlockEntity(bottomPos) instanceof LatexTankBlockEntity master && !master.isRemoved()) {
            return master;
        }
        return null;
    }

    /**
     * Resolves the master controller block entity for this multiblock tank in O(1) when assembled,
     * falling back safely to {@code this} for non-null gameplay callers if unloaded.
     */
    public LatexTankBlockEntity getController() {
        LatexTankBlockEntity valid = resolveValidController();
        return valid != null ? valid : this;
    }

    /** Returns {@code true} if this block entity is the tank controller. */
    public boolean isController() {
        if (assembled) {
            return masterOffsetX == 0 && masterOffsetY == 0 && masterOffsetZ == 0;
        }
        return getController() == this;
    }

    /**
     * Exposes the NeoForge 26.4 {@link ResourceHandler}{@code <FluidResource>} for
     * {@code Capabilities.Fluid.BLOCK}, always resolving cleanly to the controller from EVERY
     * slave position (bottom, sides, top) or returning {@code null} when unformed/broken/unloaded.
     */
    public @Nullable ResourceHandler<FluidResource> getFluidHandler() {
        LatexTankBlockEntity ctrl = resolveValidController();
        return (ctrl != null && !ctrl.isRemoved()) ? ctrl.fluidHandler : null;
    }

    /** Returns this block entity's own stored liquid type without walking to controller. */
    public TankLiquidType getDirectLiquidType() {
        return fillAmountMb > 0 ? liquidType : TankLiquidType.EMPTY;
    }

    /** Returns this block entity's own stored liquid volume in mB without walking to controller. */
    public int getDirectFillAmount() {
        return Math.max(0, fillAmountMb);
    }

    /** Returns the currently stored liquid type (delegating to the controller). */
    public TankLiquidType getLiquidType() {
        LatexTankBlockEntity ctrl = getController();
        return ctrl.getDirectLiquidType();
    }

    /** Returns the stored liquid volume in millibuckets (delegating to the controller). */
    public int getFillAmount() {
        LatexTankBlockEntity ctrl = getController();
        return ctrl.getDirectFillAmount();
    }

    /** Returns the tank's maximum multi-block capacity in millibuckets ({@code 16k/64k/128k/512k}). */
    public int getCapacity() {
        return getTier().multiblockCapacityMb();
    }

    /** Returns the normalized fill ratio in {@code [0.0f, 1.0f]}. */
    public float getFillRatio() {
        return getTier().multiblockFillRatio(getFillAmount());
    }

    /** Returns {@code true} when the tank holds no liquid. */
    public boolean isEmpty() {
        return getController().isEmptyDirect();
    }

    /** Returns {@code true} when this controller holds no liquid without re-resolving the controller. */
    public boolean isEmptyDirect() {
        return fillAmountMb <= 0 || !liquidType.isFilled();
    }

    /** Returns {@code true} when the tank is completely full. */
    public boolean isFull() {
        return getFillAmount() >= getCapacity();
    }

    /**
     * Inserts up to {@code amountMb} of {@code incomingType} into the tank.
     *
     * @return actual millibuckets inserted, or {@code 0} if incompatible or full
     */
    public int fillLiquid(TankLiquidType incomingType, int amountMb) {
        return fillLiquid(incomingType, amountMb, false);
    }

    /**
     * Inserts up to {@code amountMb} of {@code incomingType}, optionally simulating without mutation.
     */
    public int fillLiquid(TankLiquidType incomingType, int amountMb, boolean simulate) {
        LatexTankBlockEntity ctrl = getController();
        if (ctrl != this) {
            return ctrl.fillLiquid(incomingType, amountMb, simulate);
        }
        if (incomingType == null || !incomingType.isFilled() || amountMb <= 0) {
            return 0;
        }
        if (fillAmountMb > 0 && liquidType != TankLiquidType.EMPTY && liquidType != incomingType) {
            return 0;
        }
        int accepted = getTier().computeMultiblockInsert(fillAmountMb, amountMb);
        if (accepted <= 0) {
            return 0;
        }
        if (!simulate) {
            liquidType = incomingType;
            fillAmountMb = getTier().clampMultiblockAmount(fillAmountMb + accepted);
            onContentsChanged();
        }
        return accepted;
    }

    /**
     * Drains up to {@code mB} millibuckets from this tank. Primary API for {@code latex_shower},
     * pipes, and bucket extraction.
     *
     * @param mB requested volume in millibuckets
     * @return actual millibuckets drained ({@code 0} if empty)
     */
    public int drainLiquid(int mB) {
        return drainLiquid(mB, false);
    }

    /**
     * Drains up to {@code mB} millibuckets from this tank, optionally simulating without mutation.
     */
    public int drainLiquid(int mB, boolean simulate) {
        LatexTankBlockEntity ctrl = getController();
        if (ctrl != this) {
            return ctrl.drainLiquid(mB, simulate);
        }
        if (mB <= 0 || fillAmountMb <= 0 || !liquidType.isFilled()) {
            return 0;
        }
        int drained = getTier().computeMultiblockDrain(fillAmountMb, mB);
        if (drained <= 0) {
            return 0;
        }
        if (!simulate) {
            fillAmountMb = Math.max(0, fillAmountMb - drained);
            if (fillAmountMb == 0) {
                liquidType = TankLiquidType.EMPTY;
            }
            onContentsChanged();
        }
        return drained;
    }

    /** Returns redstone comparator output in {@code [0..15]}. */
    public int getComparatorSignal() {
        return getTier().computeMultiblockComparatorSignal(getFillAmount());
    }

    /**
     * Rate-limits tank splash audio/particles so wading inside a tank plays dramatic splashes
     * without spamming every single tick.
     */
    public boolean tryConsumeSplashCooldown(long gameTime, int cooldownTicks) {
        if (lastSplashGameTime != Long.MIN_VALUE && (gameTime - lastSplashGameTime) < cooldownTicks) {
            return false;
        }
        lastSplashGameTime = gameTime;
        return true;
    }

    /**
     * Rate-limits dramatic {@code TANK_DIVE_SPLASH} plunge audio when entities fall or dive into
     * a hollow multi-block tank.
     */
    public boolean tryConsumeDiveSplashCooldown(long gameTime, int cooldownTicks) {
        if (lastDiveSplashGameTime != Long.MIN_VALUE && (gameTime - lastDiveSplashGameTime) < cooldownTicks) {
            return false;
        }
        lastDiveSplashGameTime = gameTime;
        return true;
    }

    /**
     * Rate-limits client-side ambient {@code TANK_HUM} playback so the 3.20s loop breathes cleanly
     * beside active filled tanks without overlapping.
     */
    public boolean tryConsumeAmbientHumCooldown(long gameTime, int cooldownTicks) {
        if (lastAmbientHumGameTime != Long.MIN_VALUE && (gameTime - lastAmbientHumGameTime) < cooldownTicks) {
            return false;
        }
        lastAmbientHumGameTime = gameTime;
        return true;
    }

    /**
     * Helper for {@code latex_shower} (and pipes/pumps): locates the nearest filled
     * {@link LatexTankBlockEntity} within {@code radius} blocks of {@code origin} (checking direct
     * cardinal/vertical neighbors first).
     */
    public static @Nullable LatexTankBlockEntity findNearbyFilledTank(Level level, BlockPos origin, int radius) {
        if (level == null || origin == null || radius < 1) {
            return null;
        }
        int ox = origin.getX();
        int oy = origin.getY();
        int oz = origin.getZ();
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (Direction dir : DIRECTIONS) {
            cursor.set(ox + dir.getStepX(), oy + dir.getStepY(), oz + dir.getStepZ());
            if (level.isLoaded(cursor) && level.getBlockEntity(cursor) instanceof LatexTankBlockEntity tank && !tank.isEmpty()) {
                return tank.getController();
            }
        }
        int r = Math.min(radius, 8);
        LatexTankBlockEntity best = null;
        double bestDistSq = Double.MAX_VALUE;
        for (int dx = -r; dx <= r; dx++) {
            for (int dy = -r; dy <= r; dy++) {
                for (int dz = -r; dz <= r; dz++) {
                    if (dx == 0 && dy == 0 && dz == 0) {
                        continue;
                    }
                    cursor.set(ox + dx, oy + dy, oz + dz);
                    if (!level.isLoaded(cursor)) {
                        continue;
                    }
                    if (level.getBlockEntity(cursor) instanceof LatexTankBlockEntity tank && !tank.isEmpty()) {
                        double dSq = (double) dx * dx + (double) dy * dy + (double) dz * dz;
                        if (dSq < bestDistSq) {
                            bestDistSq = dSq;
                            best = tank.getController();
                        }
                    }
                }
            }
        }
        return best;
    }

    @Override
    public void preRemoveSideEffects(BlockPos pos, BlockState state) {
        super.preRemoveSideEffects(pos, state);
        if (level != null && !level.isClientSide()) {
            level.invalidateCapabilities(pos);
            if (assembled) {
                LatexTankBlock.dismantleMultiblockFromPart(level, pos, getMasterPos(), getTier(), state.getBlock());
            }
        }
    }

    /**
     * Synchronizes blockstate {@code liquid} property across all blocks of the {@code W x H x W}
     * multiblock (only when the property actually changes) and throttles controller BE NBT client
     * sync packets to match {@link FluidMath#shouldSyncVat}.
     */
    private void onContentsChanged() {
        setChanged();
        if (level == null || level.isClientSide()) {
            return;
        }
        TankLiquidType effectiveLiquid = fillAmountMb > 0 ? liquidType : TankLiquidType.EMPTY;
        LatexTankBlock.TankLiquidProperty prop = LatexTankBlock.TankLiquidProperty.fromContract(effectiveLiquid);
        Block expected = getBlockState().getBlock();

        BlockState controllerOldState = getBlockState();
        BlockState controllerNewState = controllerOldState;
        boolean liquidPropChanged = false;

        if (assembled) {
            LatexTankTier tier = getTier();
            int w = tier.widthBlocks();
            int h = tier.heightBlocks();
            BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
            for (int dy = 0; dy < h; dy++) {
                for (int dx = 0; dx < w; dx++) {
                    for (int dz = 0; dz < w; dz++) {
                        cursor.set(worldPosition.getX() + dx, worldPosition.getY() + dy, worldPosition.getZ() + dz);
                        if ((dx != 0 || dy != 0 || dz != 0) && !level.isLoaded(cursor)) {
                            continue;
                        }
                        BlockState curState = (dx == 0 && dy == 0 && dz == 0)
                                ? controllerOldState
                                : level.getBlockState(cursor);
                        if (!curState.is(expected)) {
                            continue;
                        }
                        if (curState.hasProperty(LatexTankBlock.LIQUID)
                                && curState.getValue(LatexTankBlock.LIQUID) != prop) {
                            BlockState nextState = curState.setValue(LatexTankBlock.LIQUID, prop);
                            level.setBlock(cursor, nextState, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
                            liquidPropChanged = true;
                            if (dx == 0 && dy == 0 && dz == 0) {
                                controllerNewState = nextState;
                            }
                        }
                    }
                }
            }
        } else {
            BlockPos.MutableBlockPos cursor = worldPosition.mutable();
            for (int i = 0; i < MAX_LEGACY_STACK_SEARCH; i++) {
                BlockState curState = (i == 0) ? controllerOldState : level.getBlockState(cursor);
                if (!curState.is(expected)) {
                    break;
                }
                if (curState.hasProperty(LatexTankBlock.LIQUID) && curState.getValue(LatexTankBlock.LIQUID) != prop) {
                    BlockState nextState = curState.setValue(LatexTankBlock.LIQUID, prop);
                    level.setBlock(cursor, nextState, Block.UPDATE_ALL);
                    liquidPropChanged = true;
                    if (i == 0) {
                        controllerNewState = nextState;
                    }
                }
                cursor.move(Direction.UP);
            }
        }

        long gameTime = level.getGameTime();
        long elapsed = lastSyncGameTime == Long.MIN_VALUE ? Long.MAX_VALUE : (gameTime - lastSyncGameTime);
        boolean liquidChanged = (effectiveLiquid != lastSyncedLiquid) || liquidPropChanged;
        if (FluidMath.shouldSyncVat(lastSyncedAmount, fillAmountMb, getCapacity(), liquidChanged, elapsed)) {
            lastSyncedAmount = fillAmountMb;
            lastSyncedLiquid = effectiveLiquid;
            lastSyncGameTime = gameTime;
            level.sendBlockUpdated(worldPosition, controllerOldState, controllerNewState, Block.UPDATE_ALL);
        }

        int nextComparator = getTier().computeMultiblockComparatorSignal(Math.max(0, fillAmountMb));
        if (nextComparator != lastComparatorSignal) {
            lastComparatorSignal = nextComparator;
            if (assembled) {
                LatexTankTier tier = getTier();
                int w = tier.widthBlocks();
                int h = tier.heightBlocks();
                BlockPos.MutableBlockPos notifyCursor = new BlockPos.MutableBlockPos();
                for (int dy = 0; dy < h; dy++) {
                    for (int dx = 0; dx < w; dx++) {
                        for (int dz = 0; dz < w; dz++) {
                            if (tier.isInteriorColumn(dx, dz)) {
                                continue;
                            }
                            notifyCursor.set(worldPosition.getX() + dx, worldPosition.getY() + dy, worldPosition.getZ() + dz);
                            if (level.isLoaded(notifyCursor)) {
                                level.updateNeighbourForOutputSignal(notifyCursor, expected);
                            }
                        }
                    }
                }
            } else {
                level.updateNeighbourForOutputSignal(worldPosition, expected);
            }
        }
    }

    @Override
    protected void saveAdditional(ValueOutput output) {
        super.saveAdditional(output);
        output.putString(KEY_LIQUID_TYPE, liquidType.serializedName());
        output.putInt(KEY_FILL_AMOUNT, fillAmountMb);
        output.putBoolean(KEY_ASSEMBLED, assembled);
        if (assembled) {
            output.putInt(KEY_MASTER_DX, masterOffsetX);
            output.putInt(KEY_MASTER_DY, masterOffsetY);
            output.putInt(KEY_MASTER_DZ, masterOffsetZ);
            output.putInt(KEY_LOCAL_X, localX);
            output.putInt(KEY_LOCAL_Y, localY);
            output.putInt(KEY_LOCAL_Z, localZ);
        }
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        String rawType = input.getStringOr(KEY_LIQUID_TYPE, TankLiquidType.EMPTY.serializedName());
        int rawAmount = input.getIntOr(KEY_FILL_AMOUNT, 0);
        boolean rawAssembled = input.getBooleanOr(KEY_ASSEMBLED, false);
        int rawDx = input.getIntOr(KEY_MASTER_DX, 0);
        int rawDy = input.getIntOr(KEY_MASTER_DY, 0);
        int rawDz = input.getIntOr(KEY_MASTER_DZ, 0);
        int rawLx = input.getIntOr(KEY_LOCAL_X, 0);
        int rawLy = input.getIntOr(KEY_LOCAL_Y, 0);
        int rawLz = input.getIntOr(KEY_LOCAL_Z, 0);

        LatexTankTier tier = getTier();
        LatexTankTier.SanitizedTankState clean = tier.sanitizeNbtState(
                rawType, rawAmount, rawAssembled, rawDx, rawDy, rawDz, rawLx, rawLy, rawLz
        );
        this.liquidType = clean.liquidType();
        this.fillAmountMb = clean.fillAmountMb();
        this.assembled = clean.assembled();
        this.masterOffsetX = clean.masterOffsetX();
        this.masterOffsetY = clean.masterOffsetY();
        this.masterOffsetZ = clean.masterOffsetZ();
        this.localX = clean.localX();
        this.localY = clean.localY();
        this.localZ = clean.localZ();
        this.cachedMasterPos = null;
        this.cachedRenderBounds = null;

        this.lastComparatorSignal = tier.computeMultiblockComparatorSignal(this.fillAmountMb);
        this.lastSyncedAmount = this.fillAmountMb;
        this.lastSyncedLiquid = this.liquidType;
        this.lastSyncGameTime = Long.MIN_VALUE;
    }

    @Override
    public void handleUpdateTag(ValueInput input) {
        loadAdditional(input);
    }

    @Override
    public CompoundTag getUpdateTag(HolderGetter.Provider registries) {
        return saveWithoutMetadata(registries);
    }

    @Override
    public @Nullable Packet<ClientGamePacketListener> getUpdatePacket() {
        return ClientboundBlockEntityDataPacket.create(this);
    }

    // -------------------------------------------------------------------------
    // NeoForge 26.4 Transactional Fluid ResourceHandler Adapter (Pipes & Automation)
    // -------------------------------------------------------------------------

    private static TankLiquidType resolveFluidToTankLiquid(FluidResource resource) {
        if (resource == null || resource.isEmpty()) {
            return TankLiquidType.EMPTY;
        }
        Fluid fluid = resource.getFluid();
        Identifier id = BuiltInRegistries.FLUID.getKey(fluid);
        if (BLACK_FLUID_ID.equals(id) || BLACK_FLOWING_ID.equals(id)) {
            return TankLiquidType.BLACK_LATEX;
        }
        if (WHITE_FLUID_ID.equals(id) || WHITE_FLOWING_ID.equals(id)) {
            return TankLiquidType.WHITE_LATEX;
        }
        if (GOO_FLUID_ID.equals(id) || GOO_FLOWING_ID.equals(id)) {
            return TankLiquidType.GOO;
        }
        if (FluidRegistry.isLatexFluid(fluid)) {
            return TankLiquidType.BLACK_LATEX;
        }
        return TankLiquidType.EMPTY;
    }

    private static FluidResource resolveTankLiquidToFluid(TankLiquidType type) {
        if (type == null || !type.isFilled()) {
            return FluidResource.EMPTY;
        }
        return switch (type) {
            case BLACK_LATEX -> ModFluidsV2.BLACK_LIQUID_LATEX.isBound()
                    ? FluidResource.of(ModFluidsV2.BLACK_LIQUID_LATEX.get())
                    : FluidRegistry.getLiquidLatexResource();
            case WHITE_LATEX -> ModFluidsV2.WHITE_LIQUID_LATEX.isBound()
                    ? FluidResource.of(ModFluidsV2.WHITE_LIQUID_LATEX.get())
                    : FluidResource.EMPTY;
            case GOO -> ModFluidsV2.LIQUID_GOO.isBound()
                    ? FluidResource.of(ModFluidsV2.LIQUID_GOO.get())
                    : FluidResource.EMPTY;
            case EMPTY -> FluidResource.EMPTY;
        };
    }

    private record FluidSnapshot(TankLiquidType type, int amountMb) {}

    private final class TankFluidHandler extends SnapshotJournal<FluidSnapshot>
            implements ResourceHandler<FluidResource> {

        @Override
        protected FluidSnapshot createSnapshot() {
            return new FluidSnapshot(liquidType, fillAmountMb);
        }

        @Override
        protected void revertToSnapshot(FluidSnapshot snapshot) {
            liquidType = snapshot.type();
            fillAmountMb = snapshot.amountMb();
        }

        @Override
        protected void onRootCommit(FluidSnapshot originalState) {
            if (originalState.type() != liquidType || originalState.amountMb() != fillAmountMb) {
                onContentsChanged();
            }
        }

        @Override
        public int size() {
            return 1;
        }

        @Override
        public FluidResource getResource(int index) {
            if (index != 0 || fillAmountMb <= 0 || !liquidType.isFilled()) {
                return FluidResource.EMPTY;
            }
            return resolveTankLiquidToFluid(liquidType);
        }

        @Override
        public long getAmountAsLong(int index) {
            return index == 0 ? Math.max(0, fillAmountMb) : 0L;
        }

        @Override
        public long getCapacityAsLong(int index, FluidResource resource) {
            return index == 0 ? getCapacity() : 0L;
        }

        @Override
        public boolean isValid(int index, FluidResource resource) {
            return index == 0 && resolveFluidToTankLiquid(resource).isFilled();
        }

        @Override
        public int insert(int index, FluidResource resource, int amount, TransactionContext transaction) {
            if (index != 0 || amount <= 0 || resource == null || resource.isEmpty()) {
                return 0;
            }
            TankLiquidType incoming = resolveFluidToTankLiquid(resource);
            if (!incoming.isFilled()) {
                return 0;
            }
            if (fillAmountMb > 0 && liquidType.isFilled() && liquidType != incoming) {
                return 0;
            }
            int accepted = getTier().computeMultiblockInsert(fillAmountMb, amount);
            if (accepted <= 0) {
                return 0;
            }
            updateSnapshots(transaction);
            liquidType = incoming;
            fillAmountMb = getTier().clampMultiblockAmount(fillAmountMb + accepted);
            return accepted;
        }

        @Override
        public int extract(int index, FluidResource resource, int amount, TransactionContext transaction) {
            if (index != 0 || amount <= 0 || fillAmountMb <= 0 || !liquidType.isFilled()) {
                return 0;
            }
            if (resource != null && !resource.isEmpty()) {
                TankLiquidType requested = resolveFluidToTankLiquid(resource);
                if (requested != liquidType) {
                    return 0;
                }
            }
            int drained = getTier().computeMultiblockDrain(fillAmountMb, amount);
            if (drained <= 0) {
                return 0;
            }
            updateSnapshots(transaction);
            fillAmountMb = Math.max(0, fillAmountMb - drained);
            if (fillAmountMb == 0) {
                liquidType = TankLiquidType.EMPTY;
            }
            return drained;
        }
    }
}
