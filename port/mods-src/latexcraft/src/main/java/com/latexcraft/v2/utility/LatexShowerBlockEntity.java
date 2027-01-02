package com.latexcraft.v2.utility;

import com.latexcraft.fluid.LatexVatBlockEntity;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v2.tank.LatexTankBlockEntity;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.HolderGetter;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.protocol.Packet;
import net.minecraft.network.protocol.game.ClientGamePacketListener;
import net.minecraft.network.protocol.game.ClientboundBlockEntityDataPacket;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.neoforged.neoforge.fluids.FluidStack;
import org.jspecify.annotations.Nullable;

/**
 * Block entity for {@link LatexShowerBlock} ({@code latexcraft:latex_shower}).
 *
 * <p>Searches up to 4 blocks orthogonally/vertically for any non-empty v2
 * {@link LatexTankBlockEntity} or v1 {@link LatexVatBlockEntity}, drains small mB/tick while
 * enabled (user right-click toggle OR redstone power), plays {@code shower_spray} periodically,
 * and applies gentle healing ({@code goo_heal_pulse}), matching latex coating
 * ({@code goo_coated_black} / {@code goo_coated_white}), and the {@code rubberscreen} boost to
 * players and mobs standing beneath the active nozzle curtain.
 */
public class LatexShowerBlockEntity extends BlockEntity {

    private static final String KEY_TOGGLED_ON = "ToggledOn";
    private static final String KEY_ACTIVE_TICKS = "ActiveTicks";
    /** Batch drain interval in ticks (matches {@link ShowerBowlLogic#SHOWER_EFFECT_REFRESH_TICKS}). */
    private static final int SHOWER_DRAIN_BATCH_TICKS = ShowerBowlLogic.SHOWER_EFFECT_REFRESH_TICKS;
    /** Millibuckets drained per batch (4 mB/tick * 10 ticks = 40 mB every 10 ticks). */
    private static final int SHOWER_DRAIN_BATCH_MB =
            ShowerBowlLogic.SHOWER_DRAIN_MB_PER_TICK * SHOWER_DRAIN_BATCH_TICKS;
    /** Cooldown in ticks between full 24-offset supply re-scans when no tank/vat is found. */
    private static final long SUPPLY_RESCAN_INTERVAL_TICKS = 20L;
    /** TTL for cached downward floor surface Y scans (cuts per-frame BER & particle block/shape lookups). */
    private static final long FLOOR_Y_CACHE_TTL_CLIENT_TICKS = 10L;
    private static final long FLOOR_Y_CACHE_TTL_SERVER_TICKS = 20L;

    private boolean toggledOn = false;
    private long activeTicks = 0L;

    // Transient runtime caches (avoid 24-offset BE scans, per-tick tank drain spam, and per-frame AABB allocs)
    private @Nullable BlockPos cachedSupplyPos = null;
    private long nextSupplyScanGameTime = Long.MIN_VALUE;
    private ShowerBowlLogic.ShowerLiquidType cachedLiquid = ShowerBowlLogic.ShowerLiquidType.EMPTY;
    private @Nullable AABB cachedSprayZone = null;
    private double cachedSprayMinY = Double.NaN;
    private @Nullable AABB cachedRenderBounds = null;
    private double cachedFloorWorldY = Double.NaN;
    private long cachedFloorYGameTime = Long.MIN_VALUE;
    private final BlockPos.MutableBlockPos scratchSupplyCursor = new BlockPos.MutableBlockPos();

    public LatexShowerBlockEntity(BlockPos pos, BlockState state) {
        super(ModUtilityV2.LATEX_SHOWER_BE.get(), pos, state);
    }

    /** Returns the cached BER frustum bounding box, or {@code null} before first render. */
    public @Nullable AABB getCachedRenderBounds() {
        return cachedRenderBounds;
    }

    /** Stores the computed BER frustum bounding box for zero-allocation per-frame reuse. */
    public void setCachedRenderBounds(AABB bounds) {
        this.cachedRenderBounds = bounds;
    }

    /** Invalidates the cached downward floor surface Y (called on toggle/redstone/neighbor change). */
    public void invalidateFloorSurfaceCache() {
        this.cachedFloorWorldY = Double.NaN;
        this.cachedFloorYGameTime = Long.MIN_VALUE;
    }

    /**
     * Returns a cached downward floor surface Y when fresh (10t client / 20t server), avoiding
     * up to 6 {@code getBlockState} + {@code getCollisionShape} lookups every rendered frame.
     */
    public double resolveCachedFloorSurfaceY(
            Level level,
            BlockPos pos,
            double nozzleWorldY,
            BlockPos.MutableBlockPos cursor
    ) {
        if (level == null) {
            return LatexShowerBlock.resolveFloorSurfaceY(null, pos, nozzleWorldY, cursor);
        }
        long gameTime = level.getGameTime();
        long ttl = level.isClientSide() ? FLOOR_Y_CACHE_TTL_CLIENT_TICKS : FLOOR_Y_CACHE_TTL_SERVER_TICKS;
        double cached = this.cachedFloorWorldY;
        long lastTick = this.cachedFloorYGameTime;
        if (Double.isFinite(cached) && lastTick != Long.MIN_VALUE && gameTime >= lastTick && (gameTime - lastTick) < ttl) {
            return cached;
        }
        double resolved = LatexShowerBlock.resolveFloorSurfaceY(level, pos, nozzleWorldY, cursor);
        this.cachedFloorWorldY = resolved;
        this.cachedFloorYGameTime = gameTime;
        return resolved;
    }

    public boolean isToggledOn() {
        return toggledOn;
    }

    public boolean toggleUserSwitch() {
        toggledOn = !toggledOn;
        if (!toggledOn) {
            activeTicks = 0L;
            cachedLiquid = ShowerBowlLogic.ShowerLiquidType.EMPTY;
        }
        nextSupplyScanGameTime = Long.MIN_VALUE;
        invalidateFloorSurfaceCache();
        setChanged();
        return toggledOn;
    }

    public long getActiveTicks() {
        return activeTicks;
    }

    /** Immediately synchronizes blockstate after right-click toggle or redstone neighbor update. */
    public void refreshImmediate(Level level, BlockPos pos, BlockState state) {
        if (level.isClientSide()) {
            return;
        }
        nextSupplyScanGameTime = Long.MIN_VALUE;
        invalidateFloorSurfaceCache();
        boolean enabled = ShowerBowlLogic.isShowerEnabled(toggledOn, level.hasNeighborSignal(pos));
        if (!enabled) {
            activeTicks = 0L;
            cachedLiquid = ShowerBowlLogic.ShowerLiquidType.EMPTY;
            updateBlockState(level, pos, state, false, LatexShowerBlock.ShowerLiquid.EMPTY);
            return;
        }
        ShowerBowlLogic.ShowerLiquidType available = peekSupplyLiquid(level, pos, this);
        boolean spraying = ShowerBowlLogic.isActivelySpraying(true, available);
        updateBlockState(level, pos, state, spraying, LatexShowerBlock.ShowerLiquid.fromLogic(available));
    }

    public static void clientTick(Level level, BlockPos pos, BlockState state, LatexShowerBlockEntity shower) {
        if (!state.getValue(LatexShowerBlock.ACTIVE)) {
            return;
        }
        LatexShowerBlock.ShowerLiquid liquid = state.getValue(LatexShowerBlock.LIQUID);
        if (liquid == LatexShowerBlock.ShowerLiquid.EMPTY) {
            return;
        }
        if ((level.getGameTime() & 3L) == 0L) {
            double nozzleY = pos.getY() + (ShowerBowlLogic.NOZZLE_STREAM_TOP_PX_Y / 16.0);
            double floorY = shower.resolveCachedFloorSurfaceY(level, pos, nozzleY, shower.scratchSupplyCursor);
            LatexShowerBlock.spawnCurtainParticlesAtFloor(
                    level,
                    pos,
                    state.getValue(LatexShowerBlock.FACING),
                    liquid,
                    floorY,
                    level.getRandom(),
                    3
            );
        }
    }

    public static void serverTick(Level level, BlockPos pos, BlockState state, LatexShowerBlockEntity shower) {
        boolean enabled = shower.toggledOn || level.hasNeighborSignal(pos);
        if (!enabled) {
            if (shower.activeTicks != 0L || shower.cachedLiquid.hasLiquid() || state.getValue(LatexShowerBlock.ACTIVE)) {
                shower.activeTicks = 0L;
                shower.cachedLiquid = ShowerBowlLogic.ShowerLiquidType.EMPTY;
                shower.setChanged();
                updateBlockState(level, pos, state, false, LatexShowerBlock.ShowerLiquid.EMPTY);
            }
            return;
        }

        long tick = shower.activeTicks;
        ShowerBowlLogic.ShowerLiquidType activeLiquid = shower.cachedLiquid;
        if (!activeLiquid.hasLiquid() || (tick % SHOWER_DRAIN_BATCH_TICKS) == 0L) {
            activeLiquid = drainFromCachedOrNearbySupply(level, pos, shower, SHOWER_DRAIN_BATCH_MB);
            shower.cachedLiquid = activeLiquid;
        }

        if (!activeLiquid.hasLiquid()) {
            if (shower.activeTicks != 0L || state.getValue(LatexShowerBlock.ACTIVE)
                    || state.getValue(LatexShowerBlock.LIQUID) != LatexShowerBlock.ShowerLiquid.EMPTY) {
                shower.activeTicks = 0L;
                shower.setChanged();
                updateBlockState(level, pos, state, false, LatexShowerBlock.ShowerLiquid.EMPTY);
            }
            return;
        }

        LatexShowerBlock.ShowerLiquid stateLiquid = LatexShowerBlock.ShowerLiquid.fromLogic(activeLiquid);
        updateBlockState(level, pos, state, true, stateLiquid);

        if (ShowerBowlLogic.shouldPlaySpraySound(tick)
                && LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                        level, pos, 3, LatexSoundThrottle.CHANNEL_SHOWER_SPRAY, LatexSoundThrottle.SHOWER_SPRAY_COOLDOWN_TICKS)) {
            level.playSound(
                    null,
                    pos,
                    ModSoundsV2.SHOWER_SPRAY.get(),
                    SoundSource.BLOCKS,
                    0.35f,
                    0.95f + level.getRandom().nextFloat() * 0.12f
            );
        }

        boolean refreshEffects = ShowerBowlLogic.shouldRefreshEffects(tick);
        boolean healPulse = ShowerBowlLogic.shouldPulseHeal(tick);
        if (refreshEffects || healPulse) {
            applySprayToEntitiesUnderneath(level, pos, shower, activeLiquid, refreshEffects, healPulse);
        }

        shower.activeTicks = tick + 1L;
    }

    private static void applySprayToEntitiesUnderneath(
            Level level,
            BlockPos pos,
            LatexShowerBlockEntity shower,
            ShowerBowlLogic.ShowerLiquidType liquid,
            boolean refreshEffects,
            boolean healPulse
    ) {
        double nozzleY = pos.getY() + 1.0;
        double floorY = shower.resolveCachedFloorSurfaceY(level, pos, nozzleY, shower.scratchSupplyCursor);
        double clampedMinY = Math.max(pos.getY() - ShowerBowlLogic.SHOWER_SPRAY_DEPTH_BLOCKS, floorY);
        AABB sprayZone = shower.cachedSprayZone;
        if (sprayZone == null || !Double.isFinite(shower.cachedSprayMinY)
                || Math.abs(clampedMinY - shower.cachedSprayMinY) > 1.0e-4) {
            sprayZone = new AABB(
                    pos.getX() + 0.05,
                    clampedMinY,
                    pos.getZ() + 0.05,
                    pos.getX() + 0.95,
                    nozzleY,
                    pos.getZ() + 0.95
            );
            shower.cachedSprayZone = sprayZone;
            shower.cachedSprayMinY = clampedMinY;
        }
        List<LivingEntity> targets = level.getEntitiesOfClass(
                LivingEntity.class, sprayZone, LivingEntity::isAlive);
        if (targets.isEmpty()) {
            return;
        }

        boolean healedAny = false;
        boolean whiteCoating = ShowerBowlLogic.usesWhiteCoating(liquid);

        for (LivingEntity target : targets) {
            if (refreshEffects) {
                if (whiteCoating) {
                    ModEffectsV2.applyWhiteGooCoating(target, ShowerBowlLogic.SHOWER_COATING_DURATION_TICKS, 0);
                } else {
                    ModEffectsV2.applyBlackGooCoating(target, ShowerBowlLogic.SHOWER_COATING_DURATION_TICKS, 0);
                }
                ModEffectsV2.applyRubberscreen(target, ShowerBowlLogic.SHOWER_RUBBERSCREEN_DURATION_TICKS, 0);
            }
            if (healPulse && target.getHealth() < target.getMaxHealth()) {
                target.heal(ShowerBowlLogic.SHOWER_HEAL_AMOUNT);
                healedAny = true;
            }
        }

        if (healedAny
                && LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                        level, pos, 3, LatexSoundThrottle.CHANNEL_SHOWER_HEAL, LatexSoundThrottle.SHOWER_HEAL_COOLDOWN_TICKS)) {
            level.playSound(
                    null,
                    pos,
                    ModSoundsV2.GOO_HEAL_PULSE.get(),
                    SoundSource.BLOCKS,
                    0.32f,
                    1.05f
            );
        }
    }

    /** Peeks at the cached or nearest connected tank/vat without draining. */
    private static ShowerBowlLogic.ShowerLiquidType peekSupplyLiquid(
            Level level, BlockPos origin, LatexShowerBlockEntity shower) {
        BlockPos cached = shower.cachedSupplyPos;
        if (cached != null) {
            ShowerBowlLogic.ShowerLiquidType fromCached = peekSupplyAt(level, cached);
            if (fromCached.hasLiquid()) {
                return fromCached;
            }
            shower.cachedSupplyPos = null;
        }
        BlockPos.MutableBlockPos cursor = shower.scratchSupplyCursor;
        for (ShowerBowlLogic.IntOffset off : ShowerBowlLogic.defaultTankSearchOffsets()) {
            cursor.set(origin.getX() + off.dx(), origin.getY() + off.dy(), origin.getZ() + off.dz());
            ShowerBowlLogic.ShowerLiquidType found = peekSupplyAt(level, cursor);
            if (found.hasLiquid()) {
                shower.cachedSupplyPos = cursor.immutable();
                return found;
            }
        }
        return ShowerBowlLogic.ShowerLiquidType.EMPTY;
    }

    private static ShowerBowlLogic.ShowerLiquidType peekSupplyAt(Level level, BlockPos check) {
        if (!level.isLoaded(check)) {
            return ShowerBowlLogic.ShowerLiquidType.EMPTY;
        }
        BlockEntity be = level.getBlockEntity(check);
        if (be instanceof LatexTankBlockEntity tank && !tank.isEmpty()) {
            return ShowerBowlLogic.ShowerLiquidType.fromTankLiquid(tank.getLiquidType());
        }
        if (be instanceof LatexVatBlockEntity vat && !vat.isEmpty()) {
            return classifyVatFluid(vat.getFluidStack());
        }
        return ShowerBowlLogic.ShowerLiquidType.EMPTY;
    }

    /**
     * Drains up to {@code amountMb} from the cached supply tank/vat, falling back to a 24-offset
     * scan only on cache miss (throttled to once every {@value #SUPPLY_RESCAN_INTERVAL_TICKS} ticks
     * when disconnected or dry).
     */
    private static ShowerBowlLogic.ShowerLiquidType drainFromCachedOrNearbySupply(
            Level level, BlockPos origin, LatexShowerBlockEntity shower, int amountMb) {
        BlockPos cached = shower.cachedSupplyPos;
        if (cached != null) {
            ShowerBowlLogic.ShowerLiquidType fromCached = tryDrainSupplyAt(level, cached, amountMb);
            if (fromCached.hasLiquid()) {
                return fromCached;
            }
            shower.cachedSupplyPos = null;
        }

        long gameTime = level.getGameTime();
        if (shower.nextSupplyScanGameTime != Long.MIN_VALUE && gameTime < shower.nextSupplyScanGameTime) {
            return ShowerBowlLogic.ShowerLiquidType.EMPTY;
        }

        BlockPos.MutableBlockPos cursor = shower.scratchSupplyCursor;
        for (ShowerBowlLogic.IntOffset off : ShowerBowlLogic.defaultTankSearchOffsets()) {
            cursor.set(origin.getX() + off.dx(), origin.getY() + off.dy(), origin.getZ() + off.dz());
            ShowerBowlLogic.ShowerLiquidType drained = tryDrainSupplyAt(level, cursor, amountMb);
            if (drained.hasLiquid()) {
                shower.cachedSupplyPos = cursor.immutable();
                shower.nextSupplyScanGameTime = Long.MIN_VALUE;
                return drained;
            }
        }
        shower.nextSupplyScanGameTime = gameTime + SUPPLY_RESCAN_INTERVAL_TICKS;
        return ShowerBowlLogic.ShowerLiquidType.EMPTY;
    }

    private static ShowerBowlLogic.ShowerLiquidType tryDrainSupplyAt(Level level, BlockPos check, int amountMb) {
        if (!level.isLoaded(check)) {
            return ShowerBowlLogic.ShowerLiquidType.EMPTY;
        }
        BlockEntity be = level.getBlockEntity(check);
        if (be instanceof LatexTankBlockEntity tank) {
            LatexTankBlockEntity ctrl = tank.getController();
            if (!ctrl.isEmptyDirect()) {
                ShowerBowlLogic.ShowerLiquidType type =
                        ShowerBowlLogic.ShowerLiquidType.fromTankLiquid(ctrl.getDirectLiquidType());
                int drained = ctrl.drainLiquid(amountMb);
                if (drained > 0 && type.hasLiquid()) {
                    return type;
                }
            }
        } else if (be instanceof LatexVatBlockEntity vat && !vat.isEmpty()) {
            FluidStack drained = vat.extractFluid(amountMb, false);
            if (!drained.isEmpty() && drained.getAmount() > 0) {
                return classifyVatFluid(drained);
            }
        }
        return ShowerBowlLogic.ShowerLiquidType.EMPTY;
    }

    private static ShowerBowlLogic.ShowerLiquidType classifyVatFluid(FluidStack stack) {
        if (stack == null || stack.isEmpty()) {
            return ShowerBowlLogic.ShowerLiquidType.EMPTY;
        }
        Fluid fluid = stack.getFluid();
        if (ModFluidsV2.isBlackLatexFluid(fluid)) {
            return ShowerBowlLogic.ShowerLiquidType.BLACK;
        }
        if (ModFluidsV2.isLiquidGooFluid(fluid)) {
            return ShowerBowlLogic.ShowerLiquidType.GOO;
        }
        // v1 creamy liquid latex and v2 white liquid latex both map to glossy white coating
        return ShowerBowlLogic.ShowerLiquidType.WHITE;
    }

    private static void updateBlockState(
            Level level,
            BlockPos pos,
            BlockState current,
            boolean active,
            LatexShowerBlock.ShowerLiquid liquid
    ) {
        if (!current.hasProperty(LatexShowerBlock.ACTIVE) || !current.hasProperty(LatexShowerBlock.LIQUID)) {
            return;
        }
        if (current.getValue(LatexShowerBlock.ACTIVE) == active
                && current.getValue(LatexShowerBlock.LIQUID) == liquid) {
            return;
        }
        BlockState next = current
                .setValue(LatexShowerBlock.ACTIVE, active)
                .setValue(LatexShowerBlock.LIQUID, liquid);
        level.setBlock(pos, next, Block.UPDATE_ALL);
    }

    @Override
    protected void saveAdditional(ValueOutput output) {
        super.saveAdditional(output);
        output.putBoolean(KEY_TOGGLED_ON, toggledOn);
        output.putLong(KEY_ACTIVE_TICKS, activeTicks);
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        this.toggledOn = input.getBooleanOr(KEY_TOGGLED_ON, false);
        this.activeTicks = Math.max(0L, input.getLongOr(KEY_ACTIVE_TICKS, 0L));
    }

    @Override
    public CompoundTag getUpdateTag(HolderGetter.Provider registries) {
        return saveWithoutMetadata(registries);
    }

    @Nullable
    @Override
    public Packet<ClientGamePacketListener> getUpdatePacket() {
        return ClientboundBlockEntityDataPacket.create(this);
    }
}
