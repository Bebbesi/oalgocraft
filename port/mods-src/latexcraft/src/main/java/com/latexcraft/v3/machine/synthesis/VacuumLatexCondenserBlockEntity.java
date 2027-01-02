package com.latexcraft.v3.machine.synthesis;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.v2.dimension.ModDimensionV2;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.HolderGetter;
import net.minecraft.core.NonNullList;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.Packet;
import net.minecraft.network.protocol.game.ClientGamePacketListener;
import net.minecraft.network.protocol.game.ClientboundBlockEntityDataPacket;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.ContainerHelper;
import net.minecraft.world.WorldlyContainer;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ContainerData;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.entity.BaseContainerBlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.fluids.FluidStack;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.energy.EnergyHandler;
import net.neoforged.neoforge.transfer.energy.SimpleEnergyHandler;
import net.neoforged.neoforge.transfer.fluid.FluidResource;
import net.neoforged.neoforge.transfer.fluid.FluidStacksResourceHandler;
import net.neoforged.neoforge.transfer.fluid.FluidUtil;
import net.neoforged.neoforge.transfer.item.ItemResource;
import net.neoforged.neoforge.transfer.item.VanillaContainerWrapper;
import net.neoforged.neoforge.transfer.item.WorldlyContainerWrapper;
import net.neoforged.neoforge.transfer.transaction.Transaction;
import org.jspecify.annotations.Nullable;

/**
 * Block entity for the <strong>Vacuum Latex Condenser</strong>
 * ({@code latexcraft:vacuum_latex_condenser}).
 *
 * <p>Passively (or at 3x FE overclock) harvests atmospheric latex mist inside
 * {@code latexcraft:latex_dimension}, pumps adjacent Latex Trees &amp; liquid latex pools
 * (including Industrial Foregoing {@code industrialforegoing:latex} via {@code #c:latex}),
 * auto-pushes fluid into handlers below, fills buckets/bottles/mist canisters, and crystallizes
 * surplus latex into {@code vacuum_condenser_rubber_pearl}.
 */
public final class VacuumLatexCondenserBlockEntity extends BaseContainerBlockEntity implements WorldlyContainer {
    private static final int[] SLOTS_TOP = new int[]{
            VacuumCondenserLogic.SLOT_CONTAINER_IN,
            VacuumCondenserLogic.SLOT_FILTER
    };
    private static final int[] SLOTS_SIDES = new int[]{
            VacuumCondenserLogic.SLOT_CONTAINER_IN,
            VacuumCondenserLogic.SLOT_FILTER
    };
    private static final int[] SLOTS_BOTTOM = new int[]{
            VacuumCondenserLogic.SLOT_PEARL_OUT,
            VacuumCondenserLogic.SLOT_CONTAINER_OUT
    };

    private static final int ENERGY_SAVE_DELTA = 600;
    private static final int DIRECTION_COUNT = Direction.values().length;

    private NonNullList<ItemStack> items = NonNullList.withSize(VacuumCondenserLogic.SLOT_COUNT, ItemStack.EMPTY);
    private final BlockPos.MutableBlockPos scratchPos = new BlockPos.MutableBlockPos();
    private @Nullable ItemStack cachedPearlTemplate;

    private int tickCounter;
    private int pearlProgress;
    private int pearlMaxProgress = VacuumCondenserLogic.PEARL_CYCLE_TICKS;
    private VacuumCondenserLogic.CondenserMode mode = VacuumCondenserLogic.CondenserMode.BALANCED;

    // Live telemetry refreshed every HARVEST_INTERVAL_TICKS (20t = 1s)
    private int currentRateMbPerSec;
    private boolean inLatexDimension;
    private int detectedTreeCount;
    private int detectedLiquidCount;
    private boolean overclockedLastTick;
    private boolean filterActive;

    private int lastSavedEnergy;
    private boolean energyDirty;

    private @Nullable ResourceHandler<ItemResource> unsidedItemHandler;
    private final @Nullable ResourceHandler<ItemResource>[] sidedItemHandlers = createSidedArray();

    private final FluidStacksResourceHandler fluidTank =
            new FluidStacksResourceHandler(1, VacuumCondenserLogic.TANK_CAPACITY_MB) {
                @Override
                public boolean isValid(int index, FluidResource resource) {
                    return IndustrialForegoingCompat.isLatexFluid(resource);
                }

                @Override
                public boolean matches(FluidStack stack, FluidResource resource) {
                    if (super.matches(stack, resource)) {
                        return true;
                    }
                    return IndustrialForegoingCompat.isLatexFluid(stack)
                            && IndustrialForegoingCompat.isLatexFluid(resource);
                }

                @Override
                protected void onContentsChanged(int index, FluidStack previousContents) {
                    setChanged();
                    if (level != null && !level.isClientSide()) {
                        BlockState state = getBlockState();
                        level.sendBlockUpdated(worldPosition, state, state, Block.UPDATE_CLIENTS);
                    }
                }
            };

    private final SimpleEnergyHandler energyStorage = new SimpleEnergyHandler(
            VacuumCondenserLogic.ENERGY_CAPACITY_FE,
            VacuumCondenserLogic.ENERGY_MAX_RECEIVE_FE,
            0
    ) {
        @Override
        protected void onEnergyChanged(int previousEnergy) {
            int current = getAmountAsInt();
            boolean boundary = (current == 0 && previousEnergy > 0)
                    || (current == VacuumCondenserLogic.ENERGY_CAPACITY_FE
                            && previousEnergy < VacuumCondenserLogic.ENERGY_CAPACITY_FE)
                    || (previousEnergy == 0 && current > 0);
            if (boundary || Math.abs(current - lastSavedEnergy) >= ENERGY_SAVE_DELTA) {
                lastSavedEnergy = current;
                energyDirty = false;
                setChanged();
            } else {
                energyDirty = true;
            }
        }
    };

    private final ContainerData dataAccess = new ContainerData() {
        @Override
        public int get(int index) {
            return switch (index) {
                case VacuumCondenserLogic.DATA_PEARL_PROGRESS -> pearlProgress;
                case VacuumCondenserLogic.DATA_PEARL_MAX_PROGRESS -> pearlMaxProgress;
                case VacuumCondenserLogic.DATA_FLUID_AMOUNT -> getFluidAmountMb();
                case VacuumCondenserLogic.DATA_FLUID_CAPACITY -> VacuumCondenserLogic.TANK_CAPACITY_MB;
                case VacuumCondenserLogic.DATA_ENERGY_LO -> SynthesisMath.packLow16(energyStorage.getAmountAsInt());
                case VacuumCondenserLogic.DATA_ENERGY_HI -> SynthesisMath.packHigh16(energyStorage.getAmountAsInt());
                case VacuumCondenserLogic.DATA_ENERGY_CAP_LO ->
                        SynthesisMath.packLow16(energyStorage.getCapacityAsInt());
                case VacuumCondenserLogic.DATA_ENERGY_CAP_HI ->
                        SynthesisMath.packHigh16(energyStorage.getCapacityAsInt());
                case VacuumCondenserLogic.DATA_MODE -> mode.id();
                case VacuumCondenserLogic.DATA_RATE_MB_PER_SEC -> currentRateMbPerSec;
                case VacuumCondenserLogic.DATA_IN_LATEX_DIM -> inLatexDimension ? 1 : 0;
                case VacuumCondenserLogic.DATA_TREE_COUNT -> detectedTreeCount;
                case VacuumCondenserLogic.DATA_LIQUID_COUNT -> detectedLiquidCount;
                case VacuumCondenserLogic.DATA_OVERCLOCKED -> overclockedLastTick ? 1 : 0;
                case VacuumCondenserLogic.DATA_FILTER_ACTIVE -> filterActive ? 1 : 0;
                default -> 0;
            };
        }

        @Override
        public void set(int index, int value) {
            switch (index) {
                case VacuumCondenserLogic.DATA_PEARL_MAX_PROGRESS ->
                        pearlMaxProgress = SynthesisMath.clampTicks(value, VacuumCondenserLogic.PEARL_CYCLE_TICKS);
                case VacuumCondenserLogic.DATA_PEARL_PROGRESS ->
                        pearlProgress = SynthesisMath.clampProgress(value, pearlMaxProgress);
                case VacuumCondenserLogic.DATA_MODE -> mode = VacuumCondenserLogic.CondenserMode.fromId(value);
                default -> {}
            }
        }

        @Override
        public int getCount() {
            return VacuumCondenserLogic.DATA_COUNT;
        }
    };

    public VacuumLatexCondenserBlockEntity(BlockPos pos, BlockState state) {
        super(ModSynthesisMachinesV3.VACUUM_LATEX_CONDENSER_BE.get(), pos, state);
    }

    @SuppressWarnings("unchecked")
    private static @Nullable ResourceHandler<ItemResource>[] createSidedArray() {
        return (ResourceHandler<ItemResource>[]) new ResourceHandler<?>[DIRECTION_COUNT];
    }

    public ResourceHandler<FluidResource> getFluidTank() {
        return fluidTank;
    }

    public EnergyHandler getEnergyStorage() {
        return energyStorage;
    }

    public ResourceHandler<ItemResource> getItemHandler(@Nullable Direction side) {
        if (side == null) {
            if (unsidedItemHandler == null) {
                unsidedItemHandler = VanillaContainerWrapper.of(this);
            }
            return unsidedItemHandler;
        }
        int ord = side.ordinal();
        ResourceHandler<ItemResource> handler = sidedItemHandlers[ord];
        if (handler == null) {
            handler = new WorldlyContainerWrapper(this, side);
            sidedItemHandlers[ord] = handler;
        }
        return handler;
    }

    public FluidStack getFluidStack() {
        return FluidUtil.getStack(fluidTank, 0);
    }

    public int getFluidAmountMb() {
        return fluidTank.getAmountAsInt(0);
    }

    public boolean isInLatexDimension() {
        return inLatexDimension;
    }

    public VacuumCondenserLogic.CondenserMode getMode() {
        return mode;
    }

    public void cycleMode() {
        this.mode = this.mode.next();
        setChanged();
    }

    public boolean tryExtractBottleLatex() {
        FluidResource current = fluidTank.getResource(0);
        if (current.isEmpty() || getFluidAmountMb() < VacuumCondenserLogic.BOTTLE_LATEX_MB) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int extracted = fluidTank.extract(0, current, VacuumCondenserLogic.BOTTLE_LATEX_MB, tx);
            if (extracted == VacuumCondenserLogic.BOTTLE_LATEX_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    private boolean canAcceptStack(int slot, ItemStack stack) {
        if (stack.isEmpty()) {
            return false;
        }
        ItemStack current = items.get(slot);
        if (current.isEmpty()) {
            return stack.getCount() <= Math.min(getMaxStackSize(), stack.getMaxStackSize());
        }
        if (!ItemStack.isSameItemSameComponents(current, stack)) {
            return false;
        }
        int limit = Math.min(getMaxStackSize(), current.getMaxStackSize());
        return current.getCount() + stack.getCount() <= limit;
    }

    private void addToSlot(int slot, ItemStack stack) {
        ItemStack current = items.get(slot);
        if (current.isEmpty()) {
            items.set(slot, stack.copy());
        } else {
            current.grow(stack.getCount());
        }
    }

    private Optional<FluidResource> resolveOutputFluidResource() {
        FluidResource existing = fluidTank.getResource(0);
        if (!existing.isEmpty() && IndustrialForegoingCompat.isLatexFluid(existing)) {
            return Optional.of(existing);
        }
        return IndustrialForegoingCompat.getPreferredLatexFluid().map(FluidResource::of);
    }

    private boolean isStoredFluidIfLatex() {
        FluidResource existing = fluidTank.getResource(0);
        if (existing.isEmpty() || !IndustrialForegoingCompat.isLoaded()) {
            return false;
        }
        Identifier key = BuiltInRegistries.FLUID.getKey(existing.getFluid());
        return IndustrialForegoingCompat.MOD_ID.equals(key.getNamespace());
    }

    private void scanEnvironmentAndHarvest(ServerLevel level, BlockPos pos, boolean overclocked) {
        this.inLatexDimension = level.dimension().equals(ModDimensionV2.LATEX_DIMENSION_KEY);

        int latexLogs = 0;
        int vanillaLogs = 0;
        int latexFluids = 0;

        for (int dx = -2; dx <= 2; dx++) {
            for (int dy = -1; dy <= 2; dy++) {
                for (int dz = -2; dz <= 2; dz++) {
                    if (dx == 0 && dy == 0 && dz == 0) {
                        continue;
                    }
                    scratchPos.set(pos.getX() + dx, pos.getY() + dy, pos.getZ() + dz);
                    if (!level.isLoaded(scratchPos)) {
                        continue;
                    }
                    BlockState neighbor = level.getBlockState(scratchPos);
                    if (neighbor.isAir()) {
                        continue;
                    }
                    FluidState fs = neighbor.getFluidState();
                    if (!fs.isEmpty() && IndustrialForegoingCompat.isLatexFluid(fs.getType())) {
                        if (latexFluids < VacuumCondenserLogic.MAX_COUNTED_LIQUIDS) {
                            latexFluids++;
                        }
                        continue;
                    }
                    if (neighbor.is(BlockTags.LOGS)) {
                        String blockId = BuiltInRegistries.BLOCK.getKey(neighbor.getBlock()).toString();
                        if (VacuumCondenserLogic.isLatexTreeLogId(blockId)) {
                            if (latexLogs < VacuumCondenserLogic.MAX_COUNTED_TREES) {
                                latexLogs++;
                            }
                        } else if (vanillaLogs < VacuumCondenserLogic.MAX_COUNTED_TREES) {
                            vanillaLogs++;
                        }
                    }
                }
            }
        }

        ItemStack filter = items.get(VacuumCondenserLogic.SLOT_FILTER);
        this.filterActive = !filter.isEmpty()
                && VacuumCondenserLogic.isFilterItemId(BuiltInRegistries.ITEM.getKey(filter.getItem()).toString());
        this.detectedTreeCount = Math.min(VacuumCondenserLogic.MAX_COUNTED_TREES, latexLogs + vanillaLogs);
        this.detectedLiquidCount = latexFluids;

        this.currentRateMbPerSec = VacuumCondenserLogic.computeHarvestRateMbPerSec(
                this.inLatexDimension,
                latexLogs,
                vanillaLogs,
                latexFluids,
                overclocked,
                this.filterActive
        );

        if (this.currentRateMbPerSec > 0) {
            Optional<FluidResource> fluidRes = resolveOutputFluidResource();
            if (fluidRes.isPresent()) {
                try (Transaction tx = Transaction.openRoot()) {
                    int inserted = fluidTank.insert(0, fluidRes.get(), this.currentRateMbPerSec, tx);
                    if (inserted > 0) {
                        tx.commit();
                    }
                }
            }
        }

        // Auto-push liquid latex into any fluid tank/pipe directly below when not in PEARL_FOCUS mode
        if (this.mode != VacuumCondenserLogic.CondenserMode.PEARL_FOCUS && getFluidAmountMb() > 0) {
            scratchPos.set(pos.getX(), pos.getY() - 1, pos.getZ());
            if (level.isLoaded(scratchPos)) {
                ResourceHandler<FluidResource> belowCap =
                        level.getCapability(Capabilities.Fluid.BLOCK, scratchPos, Direction.UP);
                if (belowCap != null) {
                    FluidResource stored = fluidTank.getResource(0);
                    int toPush = Math.min(getFluidAmountMb(), 1_000);
                    if (!stored.isEmpty() && toPush > 0) {
                        try (Transaction tx = Transaction.openRoot()) {
                            int accepted = belowCap.insert(stored, toPush, tx);
                            if (accepted > 0) {
                                int drained = fluidTank.extract(0, stored, accepted, tx);
                                if (drained == accepted) {
                                    tx.commit();
                                }
                            }
                        }
                    }
                }
            }
        }

        // Auto-fill empty bucket or glass bottle in container slot
        tryFillInputContainer();
    }

    private void tryFillInputContainer() {
        ItemStack inSlot = items.get(VacuumCondenserLogic.SLOT_CONTAINER_IN);
        if (inSlot.isEmpty()) {
            return;
        }
        String inId = BuiltInRegistries.ITEM.getKey(inSlot.getItem()).toString();
        boolean preferIfBucket = isStoredFluidIfLatex()
                && BuiltInRegistries.ITEM.containsKey(IndustrialForegoingCompat.ifLatexBucketId());
        Optional<VacuumCondenserLogic.ContainerFillResult> fillResult = VacuumCondenserLogic.resolveContainerFill(
                inId, getFluidAmountMb(), this.inLatexDimension, preferIfBucket);
        if (fillResult.isEmpty()) {
            return;
        }
        VacuumCondenserLogic.ContainerFillResult res = fillResult.get();
        Optional<Item> outItem = BuiltInRegistries.ITEM.getOptional(Identifier.parse(res.outputItemId()));
        if (outItem.isEmpty()) {
            return;
        }
        ItemStack outStack = new ItemStack(outItem.get(), 1);
        if (!canAcceptStack(VacuumCondenserLogic.SLOT_CONTAINER_OUT, outStack)) {
            return;
        }
        FluidResource stored = fluidTank.getResource(0);
        if (stored.isEmpty()) {
            return;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int drained = fluidTank.extract(0, stored, res.fluidCostMb(), tx);
            if (drained == res.fluidCostMb()) {
                tx.commit();
                inSlot.shrink(1);
                addToSlot(VacuumCondenserLogic.SLOT_CONTAINER_OUT, outStack);
                setChanged();
            }
        }
    }

    public static void serverTick(
            ServerLevel level, BlockPos pos, BlockState state, VacuumLatexCondenserBlockEntity be
    ) {
        be.tickCounter++;
        boolean dirty = false;

        int storedFe = be.energyStorage.getAmountAsInt();
        boolean hasRoomOrPearlWork = be.getFluidAmountMb() < VacuumCondenserLogic.TANK_CAPACITY_MB
                || VacuumCondenserLogic.shouldCondensePearl(be.mode, be.getFluidAmountMb());
        boolean overclocked = hasRoomOrPearlWork && storedFe >= VacuumCondenserLogic.FE_PER_TICK_OVERCLOCK;
        if (overclocked) {
            be.energyStorage.set(storedFe - VacuumCondenserLogic.FE_PER_TICK_OVERCLOCK);
        }
        be.overclockedLastTick = overclocked;

        // Throttled environment scan & harvest every 20 ticks (1s)
        if ((be.tickCounter % VacuumCondenserLogic.HARVEST_INTERVAL_TICKS) == 0) {
            be.scanEnvironmentAndHarvest(level, pos, overclocked);
            dirty = true;
        }

        // Pearl condensation loop (zero per-tick ItemStack allocation via cached template)
        int targetPearlTicks = VacuumCondenserLogic.computePearlCycleTicks(overclocked);
        if (be.pearlMaxProgress != targetPearlTicks) {
            be.pearlMaxProgress = targetPearlTicks;
        }
        ItemStack pearlTemplate = ItemStack.EMPTY;
        if (VacuumCondenserLogic.shouldCondensePearl(be.mode, be.getFluidAmountMb())
                && ModSynthesisMachinesV3.VACUUM_CONDENSER_RUBBER_PEARL.isBound()) {
            if (be.cachedPearlTemplate == null || be.cachedPearlTemplate.isEmpty()) {
                be.cachedPearlTemplate = new ItemStack(ModSynthesisMachinesV3.VACUUM_CONDENSER_RUBBER_PEARL.get(), 1);
            }
            pearlTemplate = be.cachedPearlTemplate;
        }

        if (!pearlTemplate.isEmpty()
                && be.canAcceptStack(VacuumCondenserLogic.SLOT_PEARL_OUT, pearlTemplate)) {
            be.pearlProgress++;
            if (be.pearlProgress >= be.pearlMaxProgress) {
                FluidResource stored = be.fluidTank.getResource(0);
                if (!stored.isEmpty()) {
                    try (Transaction tx = Transaction.openRoot()) {
                        int drained = be.fluidTank.extract(0, stored, VacuumCondenserLogic.PEARL_FLUID_COST_MB, tx);
                        if (drained == VacuumCondenserLogic.PEARL_FLUID_COST_MB) {
                            tx.commit();
                            be.addToSlot(VacuumCondenserLogic.SLOT_PEARL_OUT, pearlTemplate);
                            be.pearlProgress = 0;
                            dirty = true;
                        }
                    }
                }
            }
        } else if (be.pearlProgress > 0) {
            be.pearlProgress = 0;
            dirty = true;
        }

        boolean shouldBeLit = be.currentRateMbPerSec > 0 || be.pearlProgress > 0 || overclocked;
        BlockState currentState = state;
        if (state.getValue(VacuumLatexCondenserBlock.LIT) != shouldBeLit) {
            currentState = state.setValue(VacuumLatexCondenserBlock.LIT, shouldBeLit);
            level.setBlock(pos, currentState, Block.UPDATE_ALL);
            dirty = true;
        }

        if (be.energyDirty && (dirty || !shouldBeLit)) {
            dirty = true;
        }
        if (dirty) {
            be.lastSavedEnergy = be.energyStorage.getAmountAsInt();
            be.energyDirty = false;
            setChanged(level, pos, currentState);
        }
    }

    @Override
    protected void saveAdditional(ValueOutput output) {
        super.saveAdditional(output);
        ContainerHelper.saveAllItems(output, this.items);
        output.putInt("pearl_progress", this.pearlProgress);
        output.putInt("pearl_max_progress", this.pearlMaxProgress);
        output.putInt("condenser_mode", this.mode.id());
        this.fluidTank.serialize(output.child("fluid_tank"));
        this.energyStorage.serialize(output.child("energy"));
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        this.items = NonNullList.withSize(this.getContainerSize(), ItemStack.EMPTY);
        ContainerHelper.loadAllItems(input, this.items);

        this.pearlMaxProgress = SynthesisMath.clampTicks(
                input.getIntOr("pearl_max_progress", VacuumCondenserLogic.PEARL_CYCLE_TICKS),
                VacuumCondenserLogic.PEARL_CYCLE_TICKS
        );
        this.pearlProgress = SynthesisMath.clampProgress(input.getIntOr("pearl_progress", 0), this.pearlMaxProgress);
        this.mode = VacuumCondenserLogic.CondenserMode.fromId(input.getIntOr("condenser_mode", 0));

        Optional<ValueInput> fluidInput = input.child("fluid_tank");
        if (fluidInput.isPresent()) {
            this.fluidTank.deserialize(fluidInput.get());
            FluidResource stored = this.fluidTank.getResource(0);
            int amount = this.fluidTank.getAmountAsInt(0);
            int clamped = SynthesisMath.clampFluid(amount, VacuumCondenserLogic.TANK_CAPACITY_MB);
            if (stored.isEmpty() || clamped <= 0 || !IndustrialForegoingCompat.isLatexFluid(stored)) {
                this.fluidTank.set(0, FluidResource.EMPTY, 0);
            } else if (clamped != amount) {
                this.fluidTank.set(0, stored, clamped);
            }
        } else {
            this.fluidTank.set(0, FluidResource.EMPTY, 0);
        }

        Optional<ValueInput> energyInput = input.child("energy");
        if (energyInput.isPresent()) {
            this.energyStorage.deserialize(energyInput.get());
            int raw = this.energyStorage.getAmountAsInt();
            int clamped = SynthesisMath.clampEnergy(raw, VacuumCondenserLogic.ENERGY_CAPACITY_FE);
            if (clamped != raw) {
                this.energyStorage.set(clamped);
            }
        } else {
            this.energyStorage.set(0);
        }

        this.lastSavedEnergy = this.energyStorage.getAmountAsInt();
        this.energyDirty = false;
        this.overclockedLastTick = false;
    }

    @Override
    protected Component getDefaultName() {
        return Component.translatable("container.latexcraft.vacuum_latex_condenser");
    }

    @Override
    protected NonNullList<ItemStack> getItems() {
        return this.items;
    }

    @Override
    protected void setItems(NonNullList<ItemStack> items) {
        this.items = items;
    }

    @Override
    public int getContainerSize() {
        return VacuumCondenserLogic.SLOT_COUNT;
    }

    @Override
    public boolean canPlaceItem(int slot, ItemStack stack) {
        if (stack.isEmpty()) {
            return false;
        }
        String id = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
        return switch (slot) {
            case VacuumCondenserLogic.SLOT_CONTAINER_IN -> VacuumCondenserLogic.isFillableContainerId(id);
            case VacuumCondenserLogic.SLOT_FILTER -> VacuumCondenserLogic.isFilterItemId(id);
            default -> false;
        };
    }

    @Override
    public int[] getSlotsForFace(Direction side) {
        return switch (side) {
            case UP -> SLOTS_TOP;
            case DOWN -> SLOTS_BOTTOM;
            default -> SLOTS_SIDES;
        };
    }

    @Override
    public boolean canPlaceItemThroughFace(int index, ItemStack stack, @Nullable Direction direction) {
        return canPlaceItem(index, stack);
    }

    @Override
    public boolean canTakeItemThroughFace(int index, ItemStack stack, Direction direction) {
        return index == VacuumCondenserLogic.SLOT_PEARL_OUT || index == VacuumCondenserLogic.SLOT_CONTAINER_OUT;
    }

    @Override
    public CompoundTag getUpdateTag(HolderGetter.Provider registries) {
        return saveWithoutMetadata(registries);
    }

    @Override
    public @Nullable Packet<ClientGamePacketListener> getUpdatePacket() {
        return ClientboundBlockEntityDataPacket.create(this);
    }

    @Override
    protected AbstractContainerMenu createMenu(int containerId, Inventory playerInventory) {
        return new VacuumLatexCondenserMenu(containerId, playerInventory, this, this.dataAccess);
    }
}
