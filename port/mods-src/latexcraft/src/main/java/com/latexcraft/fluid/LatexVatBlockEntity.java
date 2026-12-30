package com.latexcraft.fluid;

import com.latexcraft.ModConfig;
import net.minecraft.core.BlockPos;
import net.minecraft.core.HolderGetter;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.protocol.Packet;
import net.minecraft.network.protocol.game.ClientGamePacketListener;
import net.minecraft.network.protocol.game.ClientboundBlockEntityDataPacket;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.neoforged.neoforge.fluids.FluidStack;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.fluid.FluidResource;
import net.neoforged.neoforge.transfer.fluid.FluidStacksResourceHandler;
import net.neoforged.neoforge.transfer.fluid.FluidUtil;
import net.neoforged.neoforge.transfer.transaction.Transaction;
import org.jspecify.annotations.Nullable;

/**
 * Fluid-storing block entity for {@link LatexVatBlock} ({@code latexcraft:latex_vat}).
 *
 * <p>Backed by NeoForge 26.4's {@link FluidStacksResourceHandler} ({@link ResourceHandler}{@code <}
 * {@link FluidResource}{@code >}), exposed via {@code Capabilities.Fluid.BLOCK} in
 * {@link FluidRegistry#registerCapabilities}. Accepts {@code latexcraft:liquid_latex} and any
 * fluid tagged in {@code #c:latex} (e.g. {@code industrialforegoing:latex}).
 */
public class LatexVatBlockEntity extends BlockEntity {
    private static final String KEY_TANK = "Tank";

    private int lastComparatorSignal = -1;
    private int lastSyncedAmount = -1;
    private long lastSyncGameTime = Long.MIN_VALUE;

    private final FluidStacksResourceHandler tank = new FluidStacksResourceHandler(1, ModConfig.vatCapacityMb()) {
        @Override
        public boolean isValid(int index, FluidResource resource) {
            return FluidRegistry.isLatexFluid(resource);
        }

        @Override
        public boolean matches(FluidStack stack, FluidResource resource) {
            if (super.matches(stack, resource)) {
                return true;
            }
            return !stack.isEmpty()
                    && !resource.isEmpty()
                    && FluidRegistry.isLatexFluid(stack.getFluid())
                    && FluidRegistry.isLatexFluid(resource);
        }

        @Override
        protected int getCapacity(int index, FluidResource resource) {
            return Math.max(FluidMath.BUCKET_VOLUME_MB, ModConfig.vatCapacityMb());
        }

        @Override
        protected void onContentsChanged(int index, FluidStack previousContents) {
            onTankChanged();
        }
    };

    public LatexVatBlockEntity(BlockPos pos, BlockState state) {
        super(FluidRegistry.LATEX_VAT_BE.get(), pos, state);
    }

    /** Exposes the NeoForge 26.4 fluid {@link ResourceHandler} for {@code Capabilities.Fluid.BLOCK}. */
    public ResourceHandler<FluidResource> getFluidHandler() {
        return tank;
    }

    public FluidStack getFluidStack() {
        return FluidUtil.getStack(tank, 0);
    }

    public int getFluidAmount() {
        return tank.getAmountAsInt(0);
    }

    public int getCapacity() {
        return Math.max(FluidMath.BUCKET_VOLUME_MB, ModConfig.vatCapacityMb());
    }

    public boolean isEmpty() {
        return getFluidAmount() <= 0;
    }

    public boolean isFull() {
        return getFluidAmount() >= getCapacity();
    }

    /**
     * Inserts up to {@code amountMb} of liquid latex into the vat.
     *
     * <p>If the vat already contains another compatible {@code #c:latex} fluid (such as
     * {@code industrialforegoing:latex}), merges into that stored resource cleanly instead of
     * deadlocking.
     */
    public int insertLatex(int amountMb, boolean simulate) {
        if (amountMb <= 0) {
            return 0;
        }
        FluidResource existing = tank.getResource(0);
        FluidResource toInsert = (!existing.isEmpty() && FluidRegistry.isLatexFluid(existing))
                ? existing
                : FluidRegistry.getLiquidLatexResource();
        return insertValidated(toInsert, amountMb, simulate);
    }

    /** Inserts up to {@code amountMb} of a specific {@link FluidResource} if allowed by the vat. */
    public int insertFluid(FluidResource resource, int amountMb, boolean simulate) {
        if (resource.isEmpty() || amountMb <= 0 || !FluidRegistry.isLatexFluid(resource)) {
            return 0;
        }
        FluidResource existing = tank.getResource(0);
        FluidResource effective = (!existing.isEmpty() && FluidRegistry.isLatexFluid(existing))
                ? existing
                : resource;
        return insertValidated(effective, amountMb, simulate);
    }

    private int insertValidated(FluidResource effective, int amountMb, boolean simulate) {
        try (Transaction tx = Transaction.openRoot()) {
            int inserted = tank.insert(0, effective, amountMb, tx);
            if (!simulate && inserted > 0) {
                tx.commit();
            }
            return inserted;
        }
    }

    /** Extracts up to {@code amountMb} of whatever latex fluid is currently stored in the vat. */
    public FluidStack extractFluid(int amountMb, boolean simulate) {
        FluidResource existing = tank.getResource(0);
        int drained = extractAmountInternal(existing, amountMb, simulate);
        return drained > 0 ? existing.toStack(drained) : FluidStack.EMPTY;
    }

    /** Convenience extractor returning only the drained millibuckets (zero FluidStack allocation). */
    public int extractLatex(int amountMb, boolean simulate) {
        return extractAmountInternal(tank.getResource(0), amountMb, simulate);
    }

    private int extractAmountInternal(FluidResource existing, int amountMb, boolean simulate) {
        if (amountMb <= 0 || existing.isEmpty()) {
            return 0;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int drained = tank.extract(0, existing, amountMb, tx);
            if (drained > 0 && !simulate) {
                tx.commit();
            }
            return drained;
        }
    }

    public int getFillStage() {
        return FluidMath.computeVatFillStage(getFluidAmount(), getCapacity());
    }

    public int getComparatorSignal() {
        return FluidMath.computeComparatorSignal(getFluidAmount(), getCapacity());
    }

    private void onTankChanged() {
        setChanged();
        if (level == null || level.isClientSide()) {
            return;
        }

        int currentAmount = getFluidAmount();
        int capacity = getCapacity();
        BlockState oldState = getBlockState();
        int nextFill = FluidMath.computeVatFillStage(currentAmount, capacity);
        boolean fillChanged = oldState.hasProperty(LatexVatBlock.FILL)
                && oldState.getValue(LatexVatBlock.FILL) != nextFill;
        BlockState newState = oldState;
        if (fillChanged) {
            newState = oldState.setValue(LatexVatBlock.FILL, nextFill);
            level.setBlock(worldPosition, newState, Block.UPDATE_ALL);
        }

        long gameTime = level.getGameTime();
        long elapsed = lastSyncGameTime == Long.MIN_VALUE ? Long.MAX_VALUE : (gameTime - lastSyncGameTime);
        if (FluidMath.shouldSyncVat(lastSyncedAmount, currentAmount, capacity, fillChanged, elapsed)) {
            lastSyncedAmount = currentAmount;
            lastSyncGameTime = gameTime;
            level.sendBlockUpdated(worldPosition, oldState, newState, Block.UPDATE_ALL);
        }

        int nextComparator = FluidMath.computeComparatorSignal(currentAmount, capacity);
        if (nextComparator != lastComparatorSignal) {
            lastComparatorSignal = nextComparator;
            level.updateNeighbourForOutputSignal(worldPosition, newState.getBlock());
        }
    }

    @Override
    protected void saveAdditional(ValueOutput output) {
        super.saveAdditional(output);
        tank.serialize(output.child(KEY_TANK));
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        input.child(KEY_TANK).ifPresentOrElse(
                tank::deserialize,
                () -> tank.set(0, FluidResource.EMPTY, 0)
        );
        // Defensively clear missing/corrupt/non-latex payloads and clamp amount into [0, capacity].
        FluidResource stored = tank.getResource(0);
        int amount = tank.getAmountAsInt(0);
        if (stored.isEmpty() || amount <= 0 || !FluidRegistry.isLatexFluid(stored)) {
            if (!stored.isEmpty() || amount != 0) {
                tank.set(0, FluidResource.EMPTY, 0);
            }
            amount = 0;
        } else {
            int clamped = FluidMath.clampVatAmount(amount, getCapacity());
            if (clamped != amount) {
                tank.set(0, stored, clamped);
                amount = clamped;
            }
        }
        lastSyncedAmount = amount;
        lastComparatorSignal = FluidMath.computeComparatorSignal(amount, getCapacity());
        lastSyncGameTime = Long.MIN_VALUE;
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
