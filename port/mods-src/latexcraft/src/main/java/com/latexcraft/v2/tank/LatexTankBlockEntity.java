package com.latexcraft.v2.tank;

import com.latexcraft.fluid.FluidMath;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.LatexV2Contracts.TankLiquidType;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.HolderGetter;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.protocol.Packet;
import net.minecraft.network.protocol.game.ClientGamePacketListener;
import net.minecraft.network.protocol.game.ClientboundBlockEntityDataPacket;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import org.jspecify.annotations.Nullable;

/**
 * Block entity storing glossy liquid latex or liquid goo inside any v2 cylindrical glass tank
 * ({@code latex_tank_small}, {@code latex_tank_medium}, {@code latex_tank_large},
 * {@code latex_tank_giant}).
 *
 * <p>Exposes a clean public drain/query API ({@link #drainLiquid(int)}, {@link #getLiquidType()},
 * {@link #getFillAmount()}, {@link #findNearbyFilledTank(Level, BlockPos, int)}) for
 * {@code latex_shower} and other v2 machinery. When stacked vertically into a multi-block column,
 * all operations transparently delegate to the bottom-most controller block in the column.
 */
public class LatexTankBlockEntity extends BlockEntity {
    private static final String KEY_LIQUID_TYPE = "LiquidType";
    private static final String KEY_FILL_AMOUNT = "FillAmountMb";
    private static final int MAX_STACK_SEARCH = 8;

    private TankLiquidType liquidType = TankLiquidType.EMPTY;
    private int fillAmountMb = 0;
    private long lastSplashGameTime = Long.MIN_VALUE;
    private int lastComparatorSignal = -1;
    private int lastSyncedAmount = -1;
    private TankLiquidType lastSyncedLiquid = TankLiquidType.EMPTY;
    private long lastSyncGameTime = Long.MIN_VALUE;
    private @Nullable BlockPos cachedBelowPos;
    private @Nullable BlockPos cachedControllerPos;
    private int cachedControllerCheckCooldown;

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
     * Resolves the master controller block entity for a vertically stacked tank column (the lowest
     * contiguous same-tier tank block). Returns {@code this} when standalone or when level is null.
     */
    public LatexTankBlockEntity getController() {
        if (level == null) {
            return this;
        }
        Block expected = getBlockState().getBlock();
        BlockPos below = cachedBelowPos;
        if (below == null) {
            below = worldPosition.below();
            cachedBelowPos = below;
        }

        // Fast path: if cached controller is self, verify only the block immediately below (zero alloc).
        BlockPos cached = cachedControllerPos;
        if (cached != null && cached.equals(worldPosition)) {
            if (!level.getBlockState(below).is(expected)) {
                return this;
            }
            cachedControllerPos = null;
        } else if (cached != null) {
            if (cachedControllerCheckCooldown > 0) {
                cachedControllerCheckCooldown--;
            }
            if (level.getBlockEntity(cached) instanceof LatexTankBlockEntity master
                    && master.getBlockState().is(expected)
                    && (cachedControllerCheckCooldown > 0 || !level.getBlockState(cached.below()).is(expected))) {
                if (cachedControllerCheckCooldown == 0) {
                    cachedControllerCheckCooldown = 20;
                }
                return master;
            }
            cachedControllerPos = null;
        }

        int x = worldPosition.getX();
        int y = worldPosition.getY();
        int z = worldPosition.getZ();
        int lowestY = y;
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos(x, y, z);
        for (int i = 0; i < MAX_STACK_SEARCH; i++) {
            cursor.setY(lowestY - 1);
            if (level.getBlockState(cursor).is(expected)) {
                lowestY--;
            } else {
                break;
            }
        }
        if (lowestY != y) {
            cursor.setY(lowestY);
            if (level.getBlockEntity(cursor) instanceof LatexTankBlockEntity master) {
                cachedControllerPos = master.worldPosition;
                cachedControllerCheckCooldown = 20;
                return master;
            }
        }
        cachedControllerPos = worldPosition;
        return this;
    }

    /** Returns {@code true} if this block entity is the column controller. */
    public boolean isController() {
        return getController() == this;
    }

    /** Returns this block entity's own stored liquid type without walking the column. */
    public TankLiquidType getDirectLiquidType() {
        return fillAmountMb > 0 ? liquidType : TankLiquidType.EMPTY;
    }

    /** Returns this block entity's own stored liquid volume in mB without walking the column. */
    public int getDirectFillAmount() {
        return Math.max(0, fillAmountMb);
    }

    /** Returns the currently stored liquid type (delegating to the column controller). */
    public TankLiquidType getLiquidType() {
        LatexTankBlockEntity ctrl = getController();
        return ctrl.getDirectLiquidType();
    }

    /** Returns the stored liquid volume in millibuckets (delegating to the column controller). */
    public int getFillAmount() {
        LatexTankBlockEntity ctrl = getController();
        return ctrl.getDirectFillAmount();
    }

    /** Returns the tank's maximum capacity in millibuckets. */
    public int getCapacity() {
        return getTier().capacityMb();
    }

    /** Returns the normalized fill ratio in {@code [0.0f, 1.0f]}. */
    public float getFillRatio() {
        return getTier().fillRatio(getFillAmount());
    }

    /** Returns {@code true} when the tank holds no liquid. */
    public boolean isEmpty() {
        LatexTankBlockEntity ctrl = getController();
        return ctrl.fillAmountMb <= 0 || !ctrl.liquidType.isFilled();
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
        int accepted = getTier().computeInsert(fillAmountMb, amountMb);
        if (accepted <= 0) {
            return 0;
        }
        if (!simulate) {
            liquidType = incomingType;
            fillAmountMb = getTier().clampAmount(fillAmountMb + accepted);
            onContentsChanged();
        }
        return accepted;
    }

    /**
     * Drains up to {@code mB} millibuckets from this tank. Primary API for {@code latex_shower}
     * and bucket extraction.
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
        int drained = getTier().computeDrain(fillAmountMb, mB);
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
        return getTier().computeComparatorSignal(getFillAmount());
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
     * Helper for {@code latex_shower} (and pipes/pumps): locates the nearest filled
     * {@link LatexTankBlockEntity} within {@code radius} blocks of {@code origin} (checking direct
     * cardinal/vertical neighbors first).
     */
    public static @Nullable LatexTankBlockEntity findNearbyFilledTank(Level level, BlockPos origin, int radius) {
        if (level == null || origin == null || radius < 1) {
            return null;
        }
        // Fast path: direct 6-way neighbors
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (Direction dir : Direction.values()) {
            cursor.setWithOffset(origin, dir);
            if (level.getBlockEntity(cursor) instanceof LatexTankBlockEntity tank) {
                LatexTankBlockEntity ctrl = tank.getController();
                if (!ctrl.isEmptyDirect()) {
                    return ctrl;
                }
            }
        }
        // Scan only block entities inside already-loaded chunks within radius (avoids 17^3 world lookups).
        int r = Math.min(radius, 8);
        int rSq = r * r;
        int minChunkX = (origin.getX() - r) >> 4;
        int maxChunkX = (origin.getX() + r) >> 4;
        int minChunkZ = (origin.getZ() - r) >> 4;
        int maxChunkZ = (origin.getZ() + r) >> 4;
        LatexTankBlockEntity best = null;
        double bestDistSq = Double.MAX_VALUE;
        for (int cx = minChunkX; cx <= maxChunkX; cx++) {
            for (int cz = minChunkZ; cz <= maxChunkZ; cz++) {
                net.minecraft.world.level.chunk.LevelChunk chunk = level.getChunkSource().getChunkNow(cx, cz);
                if (chunk == null) {
                    continue;
                }
                for (BlockEntity be : chunk.getBlockEntities().values()) {
                    if (!(be instanceof LatexTankBlockEntity tank)) {
                        continue;
                    }
                    BlockPos pos = tank.getBlockPos();
                    int dx = pos.getX() - origin.getX();
                    int dy = pos.getY() - origin.getY();
                    int dz = pos.getZ() - origin.getZ();
                    if ((dx == 0 && dy == 0 && dz == 0)
                            || Math.abs(dx) > r || Math.abs(dy) > r || Math.abs(dz) > r) {
                        continue;
                    }
                    double dSq = (double) dx * dx + (double) dy * dy + (double) dz * dz;
                    if (dSq >= bestDistSq || dSq > rSq * 3.0) {
                        continue;
                    }
                    LatexTankBlockEntity ctrl = tank.getController();
                    if (!ctrl.isEmptyDirect()) {
                        bestDistSq = dSq;
                        best = ctrl;
                    }
                }
            }
        }
        return best;
    }

    /** Returns {@code true} when this block entity's own storage is empty without walking the column. */
    public boolean isEmptyDirect() {
        return fillAmountMb <= 0 || !liquidType.isFilled();
    }

    /**
     * Synchronizes blockstate {@code liquid} property across the vertical tank column (only when
     * the property actually changes) and throttles controller BE NBT client sync packets to match
     * {@link FluidMath#shouldSyncVat}, avoiding per-mB packet storms across stacked columns.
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

        BlockPos.MutableBlockPos cursor = worldPosition.mutable();
        for (int i = 0; i < MAX_STACK_SEARCH; i++) {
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

        long gameTime = level.getGameTime();
        long elapsed = lastSyncGameTime == Long.MIN_VALUE ? Long.MAX_VALUE : (gameTime - lastSyncGameTime);
        boolean liquidChanged = (effectiveLiquid != lastSyncedLiquid) || liquidPropChanged;
        if (FluidMath.shouldSyncVat(lastSyncedAmount, fillAmountMb, getCapacity(), liquidChanged, elapsed)) {
            lastSyncedAmount = fillAmountMb;
            lastSyncedLiquid = effectiveLiquid;
            lastSyncGameTime = gameTime;
            level.sendBlockUpdated(worldPosition, controllerOldState, controllerNewState, Block.UPDATE_ALL);
        }

        int nextComparator = getTier().computeComparatorSignal(Math.max(0, fillAmountMb));
        if (nextComparator != lastComparatorSignal) {
            lastComparatorSignal = nextComparator;
            level.updateNeighbourForOutputSignal(worldPosition, expected);
        }
    }

    @Override
    protected void saveAdditional(ValueOutput output) {
        super.saveAdditional(output);
        output.putString(KEY_LIQUID_TYPE, liquidType.serializedName());
        output.putInt(KEY_FILL_AMOUNT, fillAmountMb);
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        String rawType = input.getStringOr(KEY_LIQUID_TYPE, TankLiquidType.EMPTY.serializedName());
        int rawAmount = input.getIntOr(KEY_FILL_AMOUNT, 0);
        TankLiquidType parsed = TankLiquidType.fromName(rawType);
        int clamped = getTier().clampAmount(rawAmount);
        if (clamped <= 0 || !parsed.isFilled()) {
            this.liquidType = TankLiquidType.EMPTY;
            this.fillAmountMb = 0;
        } else {
            this.liquidType = parsed;
            this.fillAmountMb = clamped;
        }
        this.lastComparatorSignal = getTier().computeComparatorSignal(this.fillAmountMb);
        this.lastSyncedAmount = this.fillAmountMb;
        this.lastSyncedLiquid = this.liquidType;
        this.lastSyncGameTime = Long.MIN_VALUE;
    }

    @Override
    public CompoundTag getUpdateTag(HolderGetter.Provider registries) {
        return saveWithoutMetadata(registries);
    }

    @Override
    public @Nullable Packet<ClientGamePacketListener> getUpdatePacket() {
        return ClientboundBlockEntityDataPacket.create(this);
    }
}
