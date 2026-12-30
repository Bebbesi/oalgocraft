package com.latexcraft.fluid;

import com.latexcraft.ModConfig;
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
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.fluid.FluidResource;
import net.neoforged.neoforge.transfer.transaction.Transaction;
import org.jspecify.annotations.Nullable;

/**
 * Block entity for {@link LatexTapBlock} ({@code latexcraft:latex_tap}).
 *
 * <p>Ticks on the server at {@link ModConfig#tapDripIntervalTicks()}, producing
 * {@link ModConfig#tapDripAmountMb()} mB of {@code latexcraft:liquid_latex} per drip. Pushes
 * directly into a {@link LatexVatBlockEntity} (or NeoForge {@link Capabilities.Fluid#BLOCK}
 * receiver) below, and otherwise accumulates up to {@link FluidMath#TAP_INTERNAL_BUFFER_MB} (250 mB)
 * ready for collection with an empty glass bottle.
 */
public class LatexTapBlockEntity extends BlockEntity {
    /** Throttled neighbor/log scan cadence (20 ticks = once per second) to avoid per-tick overhead. */
    public static final int CHECK_CADENCE_TICKS = 20;

    private static final String KEY_TICK_COUNTER = "TickCounter";
    private static final String KEY_BUFFER_MB = "BufferMb";

    private int tickCounter;
    private int bufferMb;
    private final BlockPos.MutableBlockPos scratchPos = new BlockPos.MutableBlockPos();

    public LatexTapBlockEntity(BlockPos pos, BlockState state) {
        super(FluidRegistry.LATEX_TAP_BE.get(), pos, state);
    }

    public static void serverTick(Level level, BlockPos pos, BlockState state, LatexTapBlockEntity tap) {
        int interval = Math.max(FluidMath.MIN_TAP_INTERVAL_TICKS, ModConfig.tapDripIntervalTicks());
        if (tap.tickCounter < 0 || tap.tickCounter > interval) {
            tap.tickCounter = FluidMath.clampTapTickCounter(tap.tickCounter, interval);
        }
        tap.tickCounter++;

        // Throttled fast path: only inspect neighbors/logs once per second or when a drip is due.
        boolean dripDue = tap.tickCounter >= interval;
        if (!dripDue && (tap.tickCounter % CHECK_CADENCE_TICKS) != 0) {
            return;
        }

        Direction facing = state.getValue(LatexTapBlock.FACING);
        Direction logDir = facing.getOpposite();
        BlockPos.MutableBlockPos logPos = tap.scratchPos.set(
                pos.getX() + logDir.getStepX(),
                pos.getY() + logDir.getStepY(),
                pos.getZ() + logDir.getStepZ()
        );
        if (!level.isLoaded(logPos)) {
            return;
        }
        BlockState logState = level.getBlockState(logPos);
        boolean attachedToLog = LatexTapBlock.isValidLog(logState);

        if (!attachedToLog) {
            tap.tickCounter = 0;
            tap.syncBlockState(level, pos, state, 0, false);
            return;
        }

        int previousBuffer = tap.bufferMb;
        boolean pushedAny = false;
        boolean receiverHasRoom = false;

        // If a vat/receiver is placed under an already-buffered tap, flush buffered latex cleanly.
        if (tap.bufferMb > 0 && !dripDue) {
            int flushed = tap.tryPushBelow(level, pos, tap.bufferMb, false);
            if (flushed > 0) {
                receiverHasRoom = flushed >= tap.bufferMb;
                tap.bufferMb = FluidMath.clampVatAmount(tap.bufferMb - flushed, FluidMath.TAP_INTERNAL_BUFFER_MB);
                pushedAny = true;
            }
        }

        if (dripDue) {
            int dripAmount = Math.max(1, ModConfig.tapDripAmountMb())
                    * com.latexcraft.v2.tree.LatexTreeConstants.getTapYieldMultiplier(logState);
            int produced = FluidMath.computeTapProductionMb(tap.tickCounter, interval, dripAmount);
            tap.tickCounter = FluidMath.computeTapRemainderTicks(tap.tickCounter, interval);

            if (produced > 0) {
                int totalAvailable = tap.bufferMb + produced;
                int pushed = tap.tryPushBelow(level, pos, totalAvailable, false);
                int remaining = totalAvailable - pushed;
                tap.bufferMb = FluidMath.clampVatAmount(remaining, FluidMath.TAP_INTERNAL_BUFFER_MB);
                pushedAny = pushed > 0;
                // If everything pushed cleanly into receiver, skip redundant probe+tx lookup.
                receiverHasRoom = (remaining == 0 && pushed > 0);
            }
        }

        if (!receiverHasRoom && tap.bufferMb < FluidMath.TAP_INTERNAL_BUFFER_MB) {
            receiverHasRoom = tap.hasAvailableReceiverBelow(level, pos);
        }
        int visualFill = FluidMath.computeTapFillStage(tap.bufferMb, FluidMath.TAP_INTERNAL_BUFFER_MB);
        if (visualFill == 0 && receiverHasRoom) {
            // Show active wet-spout stage while streaming steadily into a vat below.
            visualFill = 1;
        }
        boolean dripping = receiverHasRoom || tap.bufferMb < FluidMath.TAP_INTERNAL_BUFFER_MB;

        if (tap.bufferMb != previousBuffer || pushedAny) {
            tap.setChanged();
            if (tap.bufferMb != previousBuffer) {
                level.updateNeighbourForOutputSignal(pos, state.getBlock());
            }
        }
        tap.syncBlockState(level, pos, state, visualFill, dripping);
    }

    /** Checks whether a vat or fluid capability below can accept latex without duplicate world lookups. */
    private boolean hasAvailableReceiverBelow(Level level, BlockPos pos) {
        BlockPos.MutableBlockPos belowPos = scratchPos.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (!level.isLoaded(belowPos)) {
            return false;
        }
        if (level.getBlockEntity(belowPos) instanceof LatexVatBlockEntity vat) {
            return !vat.isFull();
        }
        if (level.getBlockState(belowPos).isAir()) {
            belowPos.setY(pos.getY() - 2);
            return level.isLoaded(belowPos)
                    && level.getBlockEntity(belowPos) instanceof LatexVatBlockEntity vatBelowAir
                    && !vatBelowAir.isFull();
        }
        ResourceHandler<FluidResource> belowCap =
                level.getCapability(Capabilities.Fluid.BLOCK, belowPos, Direction.UP);
        if (belowCap == null) {
            return false;
        }
        FluidResource latex = FluidRegistry.getLiquidLatexResource();
        try (Transaction tx = Transaction.openRoot()) {
            return belowCap.insert(latex, 1, tx) > 0;
        }
    }

    /**
     * Attempts to push up to {@code amountMb} of liquid latex into a vat directly below (or 1 air
     * block below for hanging tap setups), or into any NeoForge fluid capability directly below.
     */
    private int tryPushBelow(Level level, BlockPos pos, int amountMb, boolean simulate) {
        if (amountMb <= 0) {
            return 0;
        }

        BlockPos.MutableBlockPos belowPos = scratchPos.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (!level.isLoaded(belowPos)) {
            return 0;
        }
        if (level.getBlockEntity(belowPos) instanceof LatexVatBlockEntity vat) {
            return vat.insertLatex(amountMb, simulate);
        }

        if (level.getBlockState(belowPos).isAir()) {
            belowPos.setY(pos.getY() - 2);
            if (level.isLoaded(belowPos)
                    && level.getBlockEntity(belowPos) instanceof LatexVatBlockEntity vatBelowAir) {
                return vatBelowAir.insertLatex(amountMb, simulate);
            }
            return 0;
        }

        ResourceHandler<FluidResource> belowCap =
                level.getCapability(Capabilities.Fluid.BLOCK, belowPos, Direction.UP);
        if (belowCap != null) {
            FluidResource latex = FluidRegistry.getLiquidLatexResource();
            try (Transaction tx = Transaction.openRoot()) {
                int inserted = belowCap.insert(latex, amountMb, tx);
                if (!simulate && inserted > 0) {
                    tx.commit();
                }
                return inserted;
            }
        }

        return 0;
    }

    private void syncBlockState(Level level, BlockPos pos, BlockState state, int fill, boolean dripping) {
        int clampedFill = Math.max(0, Math.min(FluidMath.MAX_TAP_FILL_STAGE, fill));
        if (state.getValue(LatexTapBlock.FILL) != clampedFill
                || state.getValue(LatexTapBlock.DRIPPING) != dripping) {
            BlockState updated = state
                    .setValue(LatexTapBlock.FILL, clampedFill)
                    .setValue(LatexTapBlock.DRIPPING, dripping);
            level.setBlock(pos, updated, Block.UPDATE_ALL);
        }
    }

    public int getBufferMb() {
        return bufferMb;
    }

    public boolean canFillBottle() {
        return FluidMath.canFillBottle(bufferMb);
    }

    public int extractFromBuffer(int requestedMb, boolean simulate) {
        int drained = FluidMath.computeExtractedAmount(bufferMb, requestedMb);
        if (drained > 0 && !simulate) {
            bufferMb = FluidMath.clampVatAmount(bufferMb - drained, FluidMath.TAP_INTERNAL_BUFFER_MB);
            setChanged();
            if (level != null && !level.isClientSide()) {
                BlockState state = getBlockState();
                int fill = FluidMath.computeTapFillStage(bufferMb, FluidMath.TAP_INTERNAL_BUFFER_MB);
                boolean dripping = state.getValue(LatexTapBlock.DRIPPING)
                        || bufferMb < FluidMath.TAP_INTERNAL_BUFFER_MB;
                syncBlockState(level, worldPosition, state, fill, dripping);
                level.updateNeighbourForOutputSignal(worldPosition, state.getBlock());
            }
        }
        return drained;
    }

    public int getComparatorSignal() {
        return FluidMath.computeComparatorSignal(bufferMb, FluidMath.TAP_INTERNAL_BUFFER_MB);
    }

    @Override
    protected void saveAdditional(ValueOutput output) {
        super.saveAdditional(output);
        output.putInt(KEY_TICK_COUNTER, tickCounter);
        output.putInt(KEY_BUFFER_MB, bufferMb);
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        int interval = Math.max(FluidMath.MIN_TAP_INTERVAL_TICKS, ModConfig.tapDripIntervalTicks());
        tickCounter = FluidMath.clampTapTickCounter(input.getIntOr(KEY_TICK_COUNTER, 0), interval);
        bufferMb = FluidMath.clampVatAmount(
                input.getIntOr(KEY_BUFFER_MB, 0),
                FluidMath.TAP_INTERNAL_BUFFER_MB
        );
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
