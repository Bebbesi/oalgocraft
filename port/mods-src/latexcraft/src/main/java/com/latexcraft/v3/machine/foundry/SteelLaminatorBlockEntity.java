package com.latexcraft.v3.machine.foundry;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.machine.MachineRegistry;
import java.util.Comparator;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.HolderGetter;
import net.minecraft.core.NonNullList;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.Packet;
import net.minecraft.network.protocol.game.ClientGamePacketListener;
import net.minecraft.network.protocol.game.ClientboundBlockEntityDataPacket;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.ContainerHelper;
import net.minecraft.world.Containers;
import net.minecraft.world.WorldlyContainer;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ContainerData;
import net.minecraft.world.item.BucketItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemStackTemplate;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.component.CookingFuel;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.entity.BaseContainerBlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.level.storage.loot.providers.number.ints.ResolvableInt;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.fluids.FluidStack;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.ResourceHandlerUtil;
import net.neoforged.neoforge.transfer.access.ItemAccess;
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
 * Block entity for the <strong>Steel-Rubber Laminator</strong>
 * ({@code latexcraft:steel_rubber_laminator}).
 *
 * <p>Bonds structural steel/ferro-polymer plates with vulcanized latex &amp; elastomer layers under
 * high hydraulic pressure (0..1000 Bar), optionally injecting liquid latex bonding adhesive from an
 * internal 4,000 mB tank. Powered by FE energy ({@code 30,000 FE}, {@code 30 FE/t}) or auxiliary
 * thermal-hydraulic furnace fuel ({@link DataComponents#COOKING_FUEL}).
 */
public final class SteelLaminatorBlockEntity extends BaseContainerBlockEntity implements WorldlyContainer {
    private static final int[] SLOTS_TOP = new int[]{
            SteelLaminatorLogic.SLOT_BASE_PLATE,
            SteelLaminatorLogic.SLOT_LATEX_LAYER
    };
    private static final int[] SLOTS_SIDES = new int[]{
            SteelLaminatorLogic.SLOT_FUEL,
            SteelLaminatorLogic.SLOT_BASE_PLATE,
            SteelLaminatorLogic.SLOT_LATEX_LAYER
    };
    private static final int[] SLOTS_BOTTOM = new int[]{
            SteelLaminatorLogic.SLOT_OUTPUT,
            SteelLaminatorLogic.SLOT_FUEL
    };

    private static final int ENERGY_SAVE_DELTA_THRESHOLD = 400;
    private static final int DIRECTION_COUNT = Direction.values().length;
    private static final Comparator<RecipeHolder<LaminatingRecipe>> BY_FLUID_AMOUNT =
            Comparator.comparingInt(h -> h.value().fluidAmount());

    private NonNullList<ItemStack> items = NonNullList.withSize(SteelLaminatorLogic.SLOT_COUNT, ItemStack.EMPTY);
    private int progress;
    private int maxProgress = SteelLaminatorLogic.DEFAULT_PRESS_TIME;
    private int burnTime;
    private int burnDuration;
    private int pressure;
    private boolean poweredByEnergyLastTick;

    private int lastSavedEnergy;
    private boolean energyDirty;

    private @Nullable ResolvedLaminateRecipe cachedRecipe;
    private @Nullable Object lastRecipeAccess;
    private boolean recipeCacheDirty = true;
    private boolean fuelContainerCheckDirty = true;

    private @Nullable ResourceHandler<ItemResource> unsidedItemHandler;
    private final @Nullable ResourceHandler<ItemResource>[] sidedItemHandlers = createSidedHandlerArray();

    private final FluidStacksResourceHandler fluidTank =
            new FluidStacksResourceHandler(1, SteelLaminatorLogic.TANK_CAPACITY_MB) {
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
                    recipeCacheDirty = true;
                    fuelContainerCheckDirty = true;
                    setChanged();
                    if (level != null && !level.isClientSide()) {
                        BlockState state = getBlockState();
                        level.sendBlockUpdated(worldPosition, state, state, Block.UPDATE_CLIENTS);
                    }
                }
            };

    private final SimpleEnergyHandler energyStorage = new SimpleEnergyHandler(
            SteelLaminatorLogic.ENERGY_CAPACITY_FE,
            SteelLaminatorLogic.ENERGY_MAX_RECEIVE_FE,
            0
    ) {
        @Override
        protected void onEnergyChanged(int previousEnergy) {
            int current = getAmountAsInt();
            boolean boundary = (current == 0 && previousEnergy > 0)
                    || (current == SteelLaminatorLogic.ENERGY_CAPACITY_FE && previousEnergy < SteelLaminatorLogic.ENERGY_CAPACITY_FE)
                    || (previousEnergy == 0 && current > 0);
            if (boundary || Math.abs(current - lastSavedEnergy) >= ENERGY_SAVE_DELTA_THRESHOLD) {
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
                case SteelLaminatorLogic.DATA_PROGRESS -> progress;
                case SteelLaminatorLogic.DATA_MAX_PROGRESS -> maxProgress;
                case SteelLaminatorLogic.DATA_BURN_TIME -> burnTime;
                case SteelLaminatorLogic.DATA_BURN_DURATION -> burnDuration;
                case SteelLaminatorLogic.DATA_FLUID_AMOUNT -> getFluidAmountMb();
                case SteelLaminatorLogic.DATA_FLUID_CAPACITY -> SteelLaminatorLogic.TANK_CAPACITY_MB;
                case SteelLaminatorLogic.DATA_ENERGY -> energyStorage.getAmountAsInt();
                case SteelLaminatorLogic.DATA_ENERGY_CAPACITY -> energyStorage.getCapacityAsInt();
                case SteelLaminatorLogic.DATA_PRESSURE -> pressure;
                case SteelLaminatorLogic.DATA_MAX_PRESSURE -> SteelLaminatorLogic.MAX_PRESSURE;
                default -> 0;
            };
        }

        @Override
        public void set(int index, int value) {
            switch (index) {
                case SteelLaminatorLogic.DATA_MAX_PROGRESS -> maxProgress = SteelLaminatorLogic.clampPressTime(value);
                case SteelLaminatorLogic.DATA_PROGRESS -> progress = SteelLaminatorLogic.clampProgress(value, maxProgress);
                case SteelLaminatorLogic.DATA_BURN_TIME -> burnTime = SteelLaminatorLogic.clampBurnTime(value);
                case SteelLaminatorLogic.DATA_BURN_DURATION -> burnDuration = SteelLaminatorLogic.clampBurnDuration(value, burnTime);
                case SteelLaminatorLogic.DATA_ENERGY -> energyStorage.set(
                        SteelLaminatorLogic.clampEnergy(value, SteelLaminatorLogic.ENERGY_CAPACITY_FE));
                case SteelLaminatorLogic.DATA_PRESSURE -> pressure = SteelLaminatorLogic.clampPressure(value);
                default -> {}
            }
        }

        @Override
        public int getCount() {
            return SteelLaminatorLogic.DATA_COUNT;
        }
    };

    public SteelLaminatorBlockEntity(BlockPos pos, BlockState state) {
        super(ModFoundryLaminatorV3.STEEL_RUBBER_LAMINATOR_BE.get(), pos, state);
    }

    @SuppressWarnings("unchecked")
    private static @Nullable ResourceHandler<ItemResource>[] createSidedHandlerArray() {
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
        int ordinal = side.ordinal();
        ResourceHandler<ItemResource> handler = sidedItemHandlers[ordinal];
        if (handler == null) {
            handler = new WorldlyContainerWrapper(this, side);
            sidedItemHandlers[ordinal] = handler;
        }
        return handler;
    }

    public FluidStack getFluidStack() {
        return FluidUtil.getStack(fluidTank, 0);
    }

    public int getFluidAmountMb() {
        return fluidTank.getAmountAsInt(0);
    }

    public int getEnergyStored() {
        return energyStorage.getAmountAsInt();
    }

    public int getHydraulicPressure() {
        return pressure;
    }

    public ContainerData getDataAccess() {
        return dataAccess;
    }

    private void invalidateSlotCache(int slot) {
        if (slot == SteelLaminatorLogic.SLOT_BASE_PLATE || slot == SteelLaminatorLogic.SLOT_LATEX_LAYER) {
            recipeCacheDirty = true;
        } else if (slot == SteelLaminatorLogic.SLOT_FUEL) {
            fuelContainerCheckDirty = true;
        }
    }

    public boolean tryInsertBottleLatex() {
        Optional<Fluid> latexFluid = IndustrialForegoingCompat.getPreferredLatexFluid();
        if (latexFluid.isEmpty()) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int inserted = fluidTank.insert(0, FluidResource.of(latexFluid.get()), SteelLaminatorLogic.BOTTLE_LATEX_MB, tx);
            if (inserted == SteelLaminatorLogic.BOTTLE_LATEX_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    public boolean tryExtractBottleLatex() {
        FluidResource current = fluidTank.getResource(0);
        if (current.isEmpty() || getFluidAmountMb() < SteelLaminatorLogic.BOTTLE_LATEX_MB) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int extracted = fluidTank.extract(0, current, SteelLaminatorLogic.BOTTLE_LATEX_MB, tx);
            if (extracted == SteelLaminatorLogic.BOTTLE_LATEX_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    private boolean tryDrainLatexContainerInFuelSlot(ServerLevel level, BlockPos pos) {
        ItemStack fuel = items.get(SteelLaminatorLogic.SLOT_FUEL);
        if (fuel.isEmpty()) {
            return false;
        }
        int freeSpace = SteelLaminatorLogic.TANK_CAPACITY_MB - getFluidAmountMb();
        if (freeSpace <= 0) {
            return false;
        }

        // Direct raw_latex_bottle intake (+250 mB)
        if (fuel.is(MachineRegistry.RAW_LATEX_BOTTLE.get()) && freeSpace >= SteelLaminatorLogic.BOTTLE_LATEX_MB) {
            if (tryInsertBottleLatex()) {
                shrinkSlotPreservingRemainder(level, pos, SteelLaminatorLogic.SLOT_FUEL);
                recipeCacheDirty = true;
                return true;
            }
            return false;
        }

        if (fuel.getCount() != 1) {
            return false;
        }

        // NeoForge 26.4 Fluid Item capability (portable drums/tanks drain cleanly in place)
        ItemAccess slotAccess = ItemAccess.forHandlerIndex(getItemHandler(null), SteelLaminatorLogic.SLOT_FUEL);
        ResourceHandler<FluidResource> itemFluids = slotAccess.getCapability(Capabilities.Fluid.ITEM);
        if (itemFluids != null) {
            try (Transaction tx = Transaction.openRoot()) {
                int moved = ResourceHandlerUtil.move(
                        itemFluids,
                        fluidTank,
                        IndustrialForegoingCompat::isLatexFluid,
                        freeSpace,
                        tx
                );
                if (moved > 0) {
                    tx.commit();
                    recipeCacheDirty = true;
                    return true;
                }
            }
            return false;
        }

        // Fallback for liquid latex BucketItem
        if (!(fuel.getItem() instanceof BucketItem bucketItem)) {
            return false;
        }
        Fluid content = bucketItem.getContent();
        if (!IndustrialForegoingCompat.isLatexFluid(content) || freeSpace < SteelLaminatorLogic.BUCKET_VOLUME_MB) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int inserted = fluidTank.insert(0, FluidResource.of(content), SteelLaminatorLogic.BUCKET_VOLUME_MB, tx);
            if (inserted == SteelLaminatorLogic.BUCKET_VOLUME_MB) {
                tx.commit();
                ItemStackTemplate remainder = fuel.getCraftingRemainder();
                items.set(
                        SteelLaminatorLogic.SLOT_FUEL,
                        remainder != null ? remainder.create() : new ItemStack(Items.BUCKET)
                );
                recipeCacheDirty = true;
                return true;
            }
        }
        return false;
    }

    private record ResolvedLaminateRecipe(
            ItemStack output,
            int fluidCostMb,
            int pressTimeTicks
    ) {}

    private @Nullable ResolvedLaminateRecipe getOrResolveActiveRecipe(ServerLevel level) {
        Object currentRecipeAccess = level.recipeAccess();
        if (!recipeCacheDirty && lastRecipeAccess == currentRecipeAccess) {
            return cachedRecipe;
        }
        lastRecipeAccess = currentRecipeAccess;
        recipeCacheDirty = false;
        cachedRecipe = resolveActiveRecipeUncached(level);
        return cachedRecipe;
    }

    private @Nullable ResolvedLaminateRecipe resolveActiveRecipeUncached(ServerLevel level) {
        ItemStack s0 = items.get(SteelLaminatorLogic.SLOT_BASE_PLATE);
        ItemStack s1 = items.get(SteelLaminatorLogic.SLOT_LATEX_LAYER);
        if (s0.isEmpty() || s1.isEmpty()) {
            return null;
        }
        int fluidMb = getFluidAmountMb();
        FluidStack fluid = fluidMb > 0 ? getFluidStack() : FluidStack.EMPTY;

        // 1. Data-driven latexcraft:laminating JSON recipes first
        LaminatingRecipeInput input = new LaminatingRecipeInput(s0, s1, fluid);
        Optional<RecipeHolder<LaminatingRecipe>> jsonMatch = level.recipeAccess()
                .recipeMap()
                .getRecipesFor(ModFoundryLaminatorV3.LAMINATING_RECIPE_TYPE.get(), input, level)
                .max(BY_FLUID_AMOUNT);
        if (jsonMatch.isPresent()) {
            LaminatingRecipe recipe = jsonMatch.get().value();
            ItemStack assembled = recipe.assemble(input);
            if (!assembled.isEmpty()) {
                return new ResolvedLaminateRecipe(
                        assembled,
                        recipe.fluidAmount(),
                        recipe.pressingTime()
                );
            }
        }

        // 2. Built-in fallback table
        String id0 = BuiltInRegistries.ITEM.getKey(s0.getItem()).toString();
        String id1 = BuiltInRegistries.ITEM.getKey(s1.getItem()).toString();
        int validMb = fluid.isEmpty() || !IndustrialForegoingCompat.isLatexFluid(fluid) ? 0 : fluid.getAmount();

        Optional<SteelLaminatorLogic.LaminateRecipeSpec> builtin =
                SteelLaminatorLogic.resolveBuiltinRecipe(id0, id1, validMb);
        if (builtin.isPresent()) {
            SteelLaminatorLogic.LaminateRecipeSpec spec = builtin.get();
            Optional<Item> outItem = BuiltInRegistries.ITEM.getOptional(Identifier.parse(spec.outputId()));
            if (outItem.isPresent()) {
                return new ResolvedLaminateRecipe(
                        new ItemStack(outItem.get(), spec.outputCount()),
                        spec.fluidCostMb(),
                        SteelLaminatorLogic.clampPressTime(spec.pressTimeTicks())
                );
            }
        }

        return null;
    }

    private boolean canAcceptOutput(ItemStack result) {
        if (result.isEmpty()) {
            return false;
        }
        ItemStack current = items.get(SteelLaminatorLogic.SLOT_OUTPUT);
        if (current.isEmpty()) {
            return result.getCount() <= Math.min(getMaxStackSize(), result.getMaxStackSize());
        }
        if (!ItemStack.isSameItemSameComponents(current, result)) {
            return false;
        }
        int limit = Math.min(getMaxStackSize(), current.getMaxStackSize());
        return current.getCount() + result.getCount() <= limit;
    }

    private void shrinkSlotPreservingRemainder(ServerLevel level, BlockPos pos, int slotIndex) {
        ItemStack stack = items.get(slotIndex);
        if (stack.isEmpty()) {
            return;
        }
        ItemStackTemplate remainder = stack.getCraftingRemainder();
        stack.shrink(1);
        if (remainder != null) {
            ItemStack remStack = remainder.create();
            if (stack.isEmpty()) {
                items.set(slotIndex, remStack);
            } else {
                Containers.dropItemStack(level, pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5, remStack);
            }
        }
    }

    private void completeCraft(ServerLevel level, BlockPos pos, ResolvedLaminateRecipe recipe) {
        shrinkSlotPreservingRemainder(level, pos, SteelLaminatorLogic.SLOT_BASE_PLATE);
        shrinkSlotPreservingRemainder(level, pos, SteelLaminatorLogic.SLOT_LATEX_LAYER);

        if (recipe.fluidCostMb() > 0) {
            FluidResource current = fluidTank.getResource(0);
            if (!current.isEmpty()) {
                try (Transaction tx = Transaction.openRoot()) {
                    fluidTank.extract(0, current, recipe.fluidCostMb(), tx);
                    tx.commit();
                }
            }
        }

        ItemStack outSlot = items.get(SteelLaminatorLogic.SLOT_OUTPUT);
        if (outSlot.isEmpty()) {
            items.set(SteelLaminatorLogic.SLOT_OUTPUT, recipe.output().copy());
        } else {
            outSlot.grow(recipe.output().getCount());
        }
        recipeCacheDirty = true;
    }

    protected int getBurnDuration(ServerLevel level, ItemStack fuelStack) {
        if (fuelStack.isEmpty()) {
            return 0;
        }
        return ResolvableInt.getFromItem(
                fuelStack,
                DataComponents.COOKING_FUEL,
                CookingFuel::burnTime,
                this.getLootContext(level, fuelStack),
                0
        );
    }

    public static void serverTick(ServerLevel level, BlockPos pos, BlockState state, SteelLaminatorBlockEntity be) {
        boolean blockLit = state.getValue(SteelLaminatorBlock.LIT);
        // Zero-allocation idle fast-path
        if (be.burnTime <= 0
                && be.progress <= 0
                && be.pressure <= SteelLaminatorLogic.MIN_PRESSURE
                && !be.poweredByEnergyLastTick
                && !blockLit
                && !be.recipeCacheDirty
                && !be.fuelContainerCheckDirty
                && be.cachedRecipe == null
                && be.lastRecipeAccess == level.recipeAccess()) {
            if (be.energyDirty) {
                be.lastSavedEnergy = be.energyStorage.getAmountAsInt();
                be.energyDirty = false;
                setChanged(level, pos, state);
            }
            return;
        }

        boolean dirtyForSave = false;
        boolean wasLit = be.burnTime > 0 || be.poweredByEnergyLastTick;
        be.poweredByEnergyLastTick = false;

        if (be.fuelContainerCheckDirty) {
            be.fuelContainerCheckDirty = false;
            if (be.tryDrainLatexContainerInFuelSlot(level, pos)) {
                dirtyForSave = true;
            }
        }

        if (be.burnTime > 0) {
            be.burnTime--;
            if (be.burnTime == 0 || (be.burnTime % 20) == 0) {
                dirtyForSave = true;
            }
        }

        ResolvedLaminateRecipe recipe = be.getOrResolveActiveRecipe(level);
        boolean canWork = recipe != null && be.canAcceptOutput(recipe.output());
        boolean powered = be.burnTime > 0;

        if (canWork) {
            if (be.maxProgress != recipe.pressTimeTicks()) {
                be.maxProgress = recipe.pressTimeTicks();
                dirtyForSave = true;
            }
            if (!powered) {
                int storedFe = be.energyStorage.getAmountAsInt();
                if (SteelLaminatorLogic.shouldConsumeFe(be.burnTime, storedFe, SteelLaminatorLogic.DEFAULT_FE_PER_TICK)) {
                    be.energyStorage.set(storedFe - SteelLaminatorLogic.DEFAULT_FE_PER_TICK);
                    be.poweredByEnergyLastTick = true;
                    powered = true;
                } else {
                    ItemStack fuel = be.items.get(SteelLaminatorLogic.SLOT_FUEL);
                    int duration = SteelLaminatorLogic.clampBurnTime(be.getBurnDuration(level, fuel));
                    if (duration > 0) {
                        be.burnTime = duration;
                        be.burnDuration = duration;
                        be.shrinkSlotPreservingRemainder(level, pos, SteelLaminatorLogic.SLOT_FUEL);
                        powered = true;
                        dirtyForSave = true;
                    }
                }
            }
        }

        int prevPressure = be.pressure;
        be.pressure = SteelLaminatorLogic.stepPressure(be.pressure, canWork && powered);
        if (be.pressure != prevPressure && (be.pressure == 0
                || be.pressure == SteelLaminatorLogic.MAX_PRESSURE
                || (be.pressure % 50) == 0)) {
            dirtyForSave = true;
        }

        if (canWork && powered && SteelLaminatorLogic.isPressurizedForBonding(be.pressure)) {
            int step = SteelLaminatorLogic.computePressSpeedStep(be.pressure);
            be.progress = Math.min(be.maxProgress, be.progress + step);
            if (be.progress >= be.maxProgress) {
                be.completeCraft(level, pos, recipe);
                be.progress = 0;
                dirtyForSave = true;
            } else if ((be.progress % 20) == 0) {
                dirtyForSave = true;
            }
        } else if (!canWork && be.progress > 0) {
            be.progress = 0;
            dirtyForSave = true;
        } else if (canWork && !powered && be.progress > 0) {
            be.progress = Math.max(0, be.progress - 2);
            if (be.progress == 0) {
                dirtyForSave = true;
            }
        }

        boolean isLit = powered && (canWork || be.pressure >= SteelLaminatorLogic.PRESS_WORK_THRESHOLD);
        BlockState currentState = state;
        if (wasLit != isLit || blockLit != isLit) {
            currentState = state.setValue(SteelLaminatorBlock.LIT, isLit);
            level.setBlock(pos, currentState, Block.UPDATE_ALL);
            dirtyForSave = true;
        }

        if (be.energyDirty && (dirtyForSave || !isLit)) {
            dirtyForSave = true;
        }

        if (dirtyForSave) {
            be.lastSavedEnergy = be.energyStorage.getAmountAsInt();
            be.energyDirty = false;
            setChanged(level, pos, currentState);
        }
    }

    @Override
    protected void saveAdditional(ValueOutput output) {
        super.saveAdditional(output);
        ContainerHelper.saveAllItems(output, this.items);
        output.putInt("progress", this.progress);
        output.putInt("max_progress", this.maxProgress);
        output.putInt("burn_time", this.burnTime);
        output.putInt("burn_duration", this.burnDuration);
        output.putInt("hydraulic_pressure", this.pressure);
        this.fluidTank.serialize(output.child("fluid_tank"));
        this.energyStorage.serialize(output.child("energy"));
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        this.items = NonNullList.withSize(this.getContainerSize(), ItemStack.EMPTY);
        ContainerHelper.loadAllItems(input, this.items);

        this.maxProgress = SteelLaminatorLogic.clampPressTime(
                input.getIntOr("max_progress", SteelLaminatorLogic.DEFAULT_PRESS_TIME));
        this.progress = SteelLaminatorLogic.clampProgress(input.getIntOr("progress", 0), this.maxProgress);
        this.burnTime = SteelLaminatorLogic.clampBurnTime(input.getIntOr("burn_time", 0));
        this.burnDuration = SteelLaminatorLogic.clampBurnDuration(
                input.getIntOr("burn_duration", 0), this.burnTime);
        this.pressure = SteelLaminatorLogic.clampPressure(input.getIntOr("hydraulic_pressure", 0));

        Optional<ValueInput> fluidInput = input.child("fluid_tank");
        if (fluidInput.isPresent()) {
            this.fluidTank.deserialize(fluidInput.get());
            FluidResource stored = this.fluidTank.getResource(0);
            int amount = this.fluidTank.getAmountAsInt(0);
            int clamped = SteelLaminatorLogic.clampFluid(amount, SteelLaminatorLogic.TANK_CAPACITY_MB);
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
            int rawEnergy = this.energyStorage.getAmountAsInt();
            int clampedEnergy = SteelLaminatorLogic.clampEnergy(rawEnergy, SteelLaminatorLogic.ENERGY_CAPACITY_FE);
            if (clampedEnergy != rawEnergy) {
                this.energyStorage.set(clampedEnergy);
            }
        } else {
            this.energyStorage.set(0);
        }

        this.lastSavedEnergy = this.energyStorage.getAmountAsInt();
        this.energyDirty = false;
        this.poweredByEnergyLastTick = false;
        this.cachedRecipe = null;
        this.lastRecipeAccess = null;
        this.recipeCacheDirty = true;
        this.fuelContainerCheckDirty = true;
    }

    @Override
    protected Component getDefaultName() {
        return Component.translatable("container.latexcraft.steel_rubber_laminator");
    }

    @Override
    protected NonNullList<ItemStack> getItems() {
        return this.items;
    }

    @Override
    protected void setItems(NonNullList<ItemStack> items) {
        this.items = items;
        this.recipeCacheDirty = true;
        this.fuelContainerCheckDirty = true;
    }

    @Override
    public ItemStack removeItem(int slot, int count) {
        ItemStack removed = super.removeItem(slot, count);
        if (!removed.isEmpty()) {
            invalidateSlotCache(slot);
        }
        return removed;
    }

    @Override
    public ItemStack removeItemNoUpdate(int slot) {
        ItemStack removed = super.removeItemNoUpdate(slot);
        if (!removed.isEmpty()) {
            invalidateSlotCache(slot);
        }
        return removed;
    }

    @Override
    public void setItem(int slot, ItemStack stack, boolean insideTransaction) {
        super.setItem(slot, stack, insideTransaction);
        invalidateSlotCache(slot);
    }

    @Override
    public void clearContent() {
        super.clearContent();
        this.recipeCacheDirty = true;
        this.fuelContainerCheckDirty = true;
    }

    @Override
    public int getContainerSize() {
        return SteelLaminatorLogic.SLOT_COUNT;
    }

    @Override
    public boolean canPlaceItem(int slot, ItemStack stack) {
        return switch (slot) {
            case SteelLaminatorLogic.SLOT_OUTPUT -> false;
            case SteelLaminatorLogic.SLOT_FUEL -> SteelLaminatorMenu.isFuelOrLatexContainer(stack);
            default -> true;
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
        return index == SteelLaminatorLogic.SLOT_OUTPUT
                || (index == SteelLaminatorLogic.SLOT_FUEL && (stack.is(Items.BUCKET) || stack.is(Items.GLASS_BOTTLE)));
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
        return new SteelLaminatorMenu(containerId, playerInventory, this, this.dataAccess);
    }
}
