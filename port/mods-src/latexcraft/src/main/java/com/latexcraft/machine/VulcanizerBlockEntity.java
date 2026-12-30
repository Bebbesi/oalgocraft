package com.latexcraft.machine;

import com.latexcraft.ModConfig;
import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.fluid.FluidMath;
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
 * Block entity for the standalone Vulcanizer curing workstation.
 *
 * <p>Cures liquid latex (from internal tank or {@code raw_latex_bottle}) with optional catalysts
 * into {@code latex_sheet}, {@code vulcanized_rubber}, {@code rubber_steel_ingot},
 * {@code latex_goo_ball}, or any data-driven {@code latexcraft:vulcanizing} recipe.
 *
 * <p>Supports dual power (standard furnace fuel via {@link DataComponents#COOKING_FUEL} or soft
 * optional FE energy via {@link SimpleEnergyHandler}), NeoForge 26.4 Fluid/Energy/Item transfer
 * capabilities, seamless {@code c:latex} Industrial Foregoing fluid intake, MC 26.4
 * {@link ValueInput}/{@link ValueOutput} persistence, cached recipe resolution &amp; capability
 * wrappers, coalesced persistence updates, and automatic item drops on block break.
 */
public final class VulcanizerBlockEntity extends BaseContainerBlockEntity implements WorldlyContainer {
    private static final int[] SLOTS_TOP = new int[]{
            VulcanizerLogic.SLOT_LATEX_INPUT,
            VulcanizerLogic.SLOT_CATALYST
    };
    private static final int[] SLOTS_SIDES = new int[]{
            VulcanizerLogic.SLOT_FUEL,
            VulcanizerLogic.SLOT_LATEX_INPUT,
            VulcanizerLogic.SLOT_CATALYST
    };
    private static final int[] SLOTS_BOTTOM = new int[]{
            VulcanizerLogic.SLOT_OUTPUT
    };

    private static final int ENERGY_SAVE_DELTA_THRESHOLD = 400;
    private static final int DIRECTION_COUNT = Direction.values().length;
    private static final Comparator<RecipeHolder<VulcanizerRecipe>> BY_FLUID_AMOUNT =
            Comparator.comparingInt(h -> h.value().fluidAmount());

    private NonNullList<ItemStack> items = NonNullList.withSize(VulcanizerLogic.SLOT_COUNT, ItemStack.EMPTY);
    private int progress;
    private int maxProgress = VulcanizerLogic.DEFAULT_COOK_TIME;
    private int burnTime;
    private int burnDuration;
    private boolean poweredByEnergyLastTick;

    // Coalesced energy persistence state (avoids 20x/sec setChanged() spam when running on FE)
    private int lastSavedEnergy;
    private boolean energyDirty;

    // Cached recipe & slot-0 fluid-container state (zero per-tick recipe allocations)
    private @Nullable ResolvedRecipe cachedRecipe;
    private @Nullable Object lastRecipeAccess;
    private boolean recipeCacheDirty = true;
    private boolean slot0ContainerCheckDirty = true;

    // Lazily cached Transfer API item handlers (zero allocation per capability query)
    private @Nullable ResourceHandler<ItemResource> unsidedItemHandler;
    private final @Nullable ResourceHandler<ItemResource>[] sidedItemHandlers = createSidedHandlerArray();

    private final FluidStacksResourceHandler fluidTank = new FluidStacksResourceHandler(1, VulcanizerLogic.TANK_CAPACITY_MB) {
        @Override
        public boolean isValid(int index, FluidResource resource) {
            return IndustrialForegoingCompat.isLatexFluid(resource);
        }

        @Override
        public boolean matches(FluidStack stack, FluidResource resource) {
            if (super.matches(stack, resource)) {
                return true;
            }
            return IndustrialForegoingCompat.isLatexFluid(stack) && IndustrialForegoingCompat.isLatexFluid(resource);
        }

        @Override
        protected void onContentsChanged(int index, FluidStack previousContents) {
            recipeCacheDirty = true;
            slot0ContainerCheckDirty = true;
            setChanged();
            if (level != null && !level.isClientSide()) {
                BlockState state = getBlockState();
                level.sendBlockUpdated(worldPosition, state, state, Block.UPDATE_CLIENTS);
            }
        }
    };

    private final SimpleEnergyHandler energyStorage = new SimpleEnergyHandler(
            VulcanizerLogic.ENERGY_CAPACITY_FE,
            VulcanizerLogic.ENERGY_MAX_RECEIVE_FE,
            0
    ) {
        @Override
        protected void onEnergyChanged(int previousEnergy) {
            int current = getAmountAsInt();
            boolean boundary = (current == 0 && previousEnergy > 0)
                    || (current == VulcanizerLogic.ENERGY_CAPACITY_FE && previousEnergy < VulcanizerLogic.ENERGY_CAPACITY_FE)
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
                case VulcanizerLogic.DATA_PROGRESS -> progress;
                case VulcanizerLogic.DATA_MAX_PROGRESS -> maxProgress;
                case VulcanizerLogic.DATA_BURN_TIME -> burnTime;
                case VulcanizerLogic.DATA_BURN_DURATION -> burnDuration;
                case VulcanizerLogic.DATA_FLUID_AMOUNT -> getFluidAmountMb();
                case VulcanizerLogic.DATA_FLUID_CAPACITY -> VulcanizerLogic.TANK_CAPACITY_MB;
                case VulcanizerLogic.DATA_ENERGY -> energyStorage.getAmountAsInt();
                case VulcanizerLogic.DATA_ENERGY_CAPACITY -> energyStorage.getCapacityAsInt();
                default -> 0;
            };
        }

        @Override
        public void set(int index, int value) {
            switch (index) {
                case VulcanizerLogic.DATA_MAX_PROGRESS -> maxProgress = VulcanizerLogic.clampCookTime(value);
                case VulcanizerLogic.DATA_PROGRESS -> progress = VulcanizerLogic.clampProgress(value, maxProgress);
                case VulcanizerLogic.DATA_BURN_TIME -> burnTime = VulcanizerLogic.clampBurnTime(value);
                case VulcanizerLogic.DATA_BURN_DURATION -> burnDuration = VulcanizerLogic.clampBurnDuration(value, burnTime);
                case VulcanizerLogic.DATA_ENERGY -> energyStorage.set(
                        VulcanizerLogic.clampEnergy(value, VulcanizerLogic.ENERGY_CAPACITY_FE));
                default -> {}
            }
        }

        @Override
        public int getCount() {
            return VulcanizerLogic.DATA_COUNT;
        }
    };

    public VulcanizerBlockEntity(BlockPos pos, BlockState state) {
        super(MachineRegistry.VULCANIZER_BE.get(), pos, state);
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

    public ContainerData getDataAccess() {
        return dataAccess;
    }

    private void invalidateSlotCache(int slot) {
        if (slot == VulcanizerLogic.SLOT_LATEX_INPUT) {
            recipeCacheDirty = true;
            slot0ContainerCheckDirty = true;
        } else if (slot == VulcanizerLogic.SLOT_CATALYST) {
            recipeCacheDirty = true;
        }
    }

    /**
     * Inserts 250 mB of preferred liquid latex into the internal tank (used by right-click bottle).
     */
    public boolean tryInsertBottleLatex() {
        Optional<Fluid> latexFluid = IndustrialForegoingCompat.getPreferredLatexFluid();
        if (latexFluid.isEmpty()) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int inserted = fluidTank.insert(0, FluidResource.of(latexFluid.get()), VulcanizerLogic.BOTTLE_LATEX_MB, tx);
            if (inserted == VulcanizerLogic.BOTTLE_LATEX_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    /**
     * Extracts 250 mB of liquid latex from the internal tank (used by empty glass bottle right-click).
     */
    public boolean tryExtractBottleLatex() {
        FluidResource current = fluidTank.getResource(0);
        if (current.isEmpty() || getFluidAmountMb() < VulcanizerLogic.BOTTLE_LATEX_MB) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int extracted = fluidTank.extract(0, current, VulcanizerLogic.BOTTLE_LATEX_MB, tx);
            if (extracted == VulcanizerLogic.BOTTLE_LATEX_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    private boolean tryDrainFluidContainerInInputSlot() {
        ItemStack input = items.get(VulcanizerLogic.SLOT_LATEX_INPUT);
        if (input.isEmpty() || input.getCount() != 1) {
            return false;
        }
        int freeSpace = VulcanizerLogic.TANK_CAPACITY_MB - getFluidAmountMb();
        if (freeSpace <= 0) {
            return false;
        }

        // 1. Drain via NeoForge 26.4 Capabilities.Fluid.ITEM inside a single Transaction so
        //    modded portable tanks/drums/cells drain in place without ever being destroyed.
        ItemAccess slotAccess = ItemAccess.forHandlerIndex(
                getItemHandler(null), VulcanizerLogic.SLOT_LATEX_INPUT);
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

        // 2. Fallback strictly restricted to BucketItem (never converts portable tanks to buckets!)
        if (!(input.getItem() instanceof BucketItem bucketItem)) {
            return false;
        }
        Fluid content = bucketItem.getContent();
        if (!IndustrialForegoingCompat.isLatexFluid(content) || freeSpace < FluidMath.BUCKET_VOLUME_MB) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int inserted = fluidTank.insert(0, FluidResource.of(content), FluidMath.BUCKET_VOLUME_MB, tx);
            if (inserted == FluidMath.BUCKET_VOLUME_MB) {
                tx.commit();
                ItemStackTemplate remainder = input.getCraftingRemainder();
                items.set(
                        VulcanizerLogic.SLOT_LATEX_INPUT,
                        remainder != null ? remainder.create() : new ItemStack(Items.BUCKET)
                );
                recipeCacheDirty = true;
                return true;
            }
        }
        return false;
    }

    private record ResolvedRecipe(
            ItemStack output,
            boolean consumePrimary,
            boolean consumeCatalyst,
            int fluidCostMb,
            int cookTimeTicks
    ) {}

    private @Nullable ResolvedRecipe getOrResolveActiveRecipe(ServerLevel level) {
        Object currentRecipeAccess = level.recipeAccess();
        if (!recipeCacheDirty && lastRecipeAccess == currentRecipeAccess) {
            return cachedRecipe;
        }
        lastRecipeAccess = currentRecipeAccess;
        recipeCacheDirty = false;
        cachedRecipe = resolveActiveRecipeUncached(level);
        return cachedRecipe;
    }

    private @Nullable ResolvedRecipe resolveActiveRecipeUncached(ServerLevel level) {
        ItemStack primary = items.get(VulcanizerLogic.SLOT_LATEX_INPUT);
        ItemStack catalyst = items.get(VulcanizerLogic.SLOT_CATALYST);
        int fluidMb = getFluidAmountMb();
        if (primary.isEmpty() && catalyst.isEmpty() && fluidMb <= 0) {
            return null;
        }

        FluidStack fluid = fluidMb > 0 ? getFluidStack() : FluidStack.EMPTY;

        // 1. Check data-driven JSON recipes first (latexcraft:vulcanizing),
        // preferring higher fluid-cost recipes when both fluid-boosted and dry variants match.
        VulcanizerRecipeInput recipeInput = new VulcanizerRecipeInput(primary, catalyst, fluid);
        Optional<RecipeHolder<VulcanizerRecipe>> jsonMatch = level.recipeAccess()
                .recipeMap()
                .getRecipesFor(MachineRegistry.VULCANIZER_RECIPE_TYPE.get(), recipeInput, level)
                .max(BY_FLUID_AMOUNT);
        if (jsonMatch.isPresent()) {
            VulcanizerRecipe recipe = jsonMatch.get().value();
            ItemStack assembled = recipe.assemble(recipeInput);
            if (!assembled.isEmpty()) {
                return new ResolvedRecipe(
                        assembled,
                        recipe.primary().isPresent(),
                        recipe.catalyst().isPresent(),
                        recipe.fluidAmount(),
                        VulcanizerLogic.computeEffectiveCookTime(recipe.cookingTime())
                );
            }
        }

        // 2. Built-in standalone & IF-compat curing fallback table
        String primaryId = primary.isEmpty() ? null : BuiltInRegistries.ITEM.getKey(primary.getItem()).toString();
        String catalystId = catalyst.isEmpty() ? null : BuiltInRegistries.ITEM.getKey(catalyst.getItem()).toString();
        int validFluidMb = fluid.isEmpty() || !IndustrialForegoingCompat.isLatexFluid(fluid) ? 0 : fluid.getAmount();

        Optional<VulcanizerLogic.RecipeSpec> builtin = VulcanizerLogic.resolveBuiltinRecipe(
                primaryId,
                catalystId,
                validFluidMb,
                IndustrialForegoingCompat.isLoaded()
        );
        if (builtin.isPresent()) {
            VulcanizerLogic.RecipeSpec spec = builtin.get();
            Optional<Item> outputItem = BuiltInRegistries.ITEM.getOptional(Identifier.parse(spec.outputId()));
            if (outputItem.isPresent()) {
                return new ResolvedRecipe(
                        new ItemStack(outputItem.get(), spec.outputCount()),
                        spec.consumesPrimary(),
                        spec.consumesCatalyst(),
                        spec.fluidCostMb(),
                        VulcanizerLogic.computeEffectiveCookTime(spec.cookTimeTicks())
                );
            }
        }

        return null;
    }

    private boolean canAcceptOutput(ItemStack result) {
        if (result.isEmpty()) {
            return false;
        }
        ItemStack current = items.get(VulcanizerLogic.SLOT_OUTPUT);
        if (current.isEmpty()) {
            return result.getCount() <= Math.min(getMaxStackSize(), result.getMaxStackSize());
        }
        if (!ItemStack.isSameItemSameComponents(current, result)) {
            return false;
        }
        int limit = Math.min(getMaxStackSize(), current.getMaxStackSize());
        return current.getCount() + result.getCount() <= limit;
    }

    private void completeCraft(ServerLevel level, BlockPos pos, ResolvedRecipe recipe) {
        if (recipe.consumePrimary()) {
            ItemStack primary = items.get(VulcanizerLogic.SLOT_LATEX_INPUT);
            ItemStackTemplate remainder = primary.getCraftingRemainder();
            primary.shrink(1);
            if (remainder != null) {
                ItemStack remStack = remainder.create();
                if (primary.isEmpty()) {
                    items.set(VulcanizerLogic.SLOT_LATEX_INPUT, remStack);
                } else {
                    Containers.dropItemStack(level, pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5, remStack);
                }
            }
            slot0ContainerCheckDirty = true;
        }

        if (recipe.consumeCatalyst()) {
            items.get(VulcanizerLogic.SLOT_CATALYST).shrink(1);
        }

        if (recipe.fluidCostMb() > 0) {
            FluidResource current = fluidTank.getResource(0);
            if (!current.isEmpty()) {
                try (Transaction tx = Transaction.openRoot()) {
                    fluidTank.extract(0, current, recipe.fluidCostMb(), tx);
                    tx.commit();
                }
            }
        }

        ItemStack outSlot = items.get(VulcanizerLogic.SLOT_OUTPUT);
        if (outSlot.isEmpty()) {
            items.set(VulcanizerLogic.SLOT_OUTPUT, recipe.output().copy());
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

    private void consumeFuelItem(ServerLevel level, BlockPos pos, ItemStack fuel) {
        ItemStackTemplate remainder = fuel.getCraftingRemainder();
        fuel.shrink(1);
        if (remainder != null) {
            ItemStack remStack = remainder.create();
            if (fuel.isEmpty()) {
                items.set(VulcanizerLogic.SLOT_FUEL, remStack);
            } else {
                Containers.dropItemStack(level, pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5, remStack);
            }
        }
    }

    public static void serverTick(ServerLevel level, BlockPos pos, BlockState state, VulcanizerBlockEntity be) {
        boolean blockLit = state.getValue(VulcanizerBlock.LIT);
        // Zero-allocation idle fast-path: skip all work when idle and cached recipe is resolved as null
        if (be.burnTime <= 0
                && be.progress <= 0
                && !be.poweredByEnergyLastTick
                && !blockLit
                && !be.recipeCacheDirty
                && !be.slot0ContainerCheckDirty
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

        if (be.slot0ContainerCheckDirty) {
            be.slot0ContainerCheckDirty = false;
            if (be.tryDrainFluidContainerInInputSlot()) {
                dirtyForSave = true;
            }
        }

        if (be.burnTime > 0) {
            be.burnTime--;
            if (be.burnTime == 0 || (be.burnTime % 20) == 0) {
                dirtyForSave = true;
            }
        }

        ResolvedRecipe recipe = be.getOrResolveActiveRecipe(level);
        if (recipe != null && be.canAcceptOutput(recipe.output())) {
            if (be.maxProgress != recipe.cookTimeTicks()) {
                be.maxProgress = recipe.cookTimeTicks();
                dirtyForSave = true;
            }

            boolean powered = be.burnTime > 0;
            if (!powered) {
                int fePerTick = ModConfig.vulcanizerFePerTick();
                int storedFe = be.energyStorage.getAmountAsInt();
                if (VulcanizerLogic.shouldConsumeFe(be.burnTime, storedFe, fePerTick)) {
                    be.energyStorage.set(storedFe - fePerTick);
                    be.poweredByEnergyLastTick = true;
                    powered = true;
                } else {
                    ItemStack fuel = be.items.get(VulcanizerLogic.SLOT_FUEL);
                    int duration = VulcanizerLogic.clampBurnTime(be.getBurnDuration(level, fuel));
                    if (duration > 0) {
                        be.burnTime = duration;
                        be.burnDuration = duration;
                        be.consumeFuelItem(level, pos, fuel);
                        powered = true;
                        dirtyForSave = true;
                    }
                }
            }

            if (powered) {
                be.progress++;
                if (be.progress >= be.maxProgress) {
                    be.completeCraft(level, pos, recipe);
                    be.progress = 0;
                    dirtyForSave = true;
                } else if ((be.progress % 20) == 0) {
                    dirtyForSave = true;
                }
            } else if (be.progress > 0) {
                be.progress = Math.max(0, be.progress - 2);
                if (be.progress == 0) {
                    dirtyForSave = true;
                }
            }
        } else if (be.progress > 0) {
            be.progress = 0;
            dirtyForSave = true;
        }

        boolean isLit = be.burnTime > 0 || be.poweredByEnergyLastTick;
        BlockState currentState = state;
        if (wasLit != isLit || blockLit != isLit) {
            currentState = state.setValue(VulcanizerBlock.LIT, isLit);
            level.setBlock(pos, currentState, Block.UPDATE_ALL);
            dirtyForSave = true;
        }

        // Coalesce pending FE energy dirty flag on craft finish, idle transition, or 20-tick checkpoint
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
        this.fluidTank.serialize(output.child("fluid_tank"));
        this.energyStorage.serialize(output.child("energy"));
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        this.items = NonNullList.withSize(this.getContainerSize(), ItemStack.EMPTY);
        ContainerHelper.loadAllItems(input, this.items);

        this.maxProgress = VulcanizerLogic.clampCookTime(
                input.getIntOr("max_progress", VulcanizerLogic.DEFAULT_COOK_TIME));
        this.progress = VulcanizerLogic.clampProgress(input.getIntOr("progress", 0), this.maxProgress);
        this.burnTime = VulcanizerLogic.clampBurnTime(input.getIntOr("burn_time", 0));
        this.burnDuration = VulcanizerLogic.clampBurnDuration(
                input.getIntOr("burn_duration", 0), this.burnTime);

        // Reset fluid tank if tag missing; otherwise deserialize & sanitize non-latex / oversized fluid
        Optional<ValueInput> fluidInput = input.child("fluid_tank");
        if (fluidInput.isPresent()) {
            this.fluidTank.deserialize(fluidInput.get());
            FluidResource stored = this.fluidTank.getResource(0);
            int amount = this.fluidTank.getAmountAsInt(0);
            int clamped = VulcanizerLogic.clampFluid(amount, VulcanizerLogic.TANK_CAPACITY_MB);
            if (stored.isEmpty() || clamped <= 0 || !IndustrialForegoingCompat.isLatexFluid(stored)) {
                this.fluidTank.set(0, FluidResource.EMPTY, 0);
            } else if (clamped != amount) {
                this.fluidTank.set(0, stored, clamped);
            }
        } else {
            this.fluidTank.set(0, FluidResource.EMPTY, 0);
        }

        // Reset energy if tag missing; otherwise deserialize & clamp to [0, ENERGY_CAPACITY_FE]
        Optional<ValueInput> energyInput = input.child("energy");
        if (energyInput.isPresent()) {
            this.energyStorage.deserialize(energyInput.get());
            int rawEnergy = this.energyStorage.getAmountAsInt();
            int clampedEnergy = VulcanizerLogic.clampEnergy(rawEnergy, VulcanizerLogic.ENERGY_CAPACITY_FE);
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
        this.slot0ContainerCheckDirty = true;
    }

    @Override
    protected Component getDefaultName() {
        return Component.translatable("container.latexcraft.vulcanizer");
    }

    @Override
    protected NonNullList<ItemStack> getItems() {
        return this.items;
    }

    @Override
    protected void setItems(NonNullList<ItemStack> items) {
        this.items = items;
        this.recipeCacheDirty = true;
        this.slot0ContainerCheckDirty = true;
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
        this.slot0ContainerCheckDirty = true;
    }

    @Override
    public int getContainerSize() {
        return VulcanizerLogic.SLOT_COUNT;
    }

    @Override
    public boolean canPlaceItem(int slot, ItemStack stack) {
        return switch (slot) {
            case VulcanizerLogic.SLOT_OUTPUT -> false;
            case VulcanizerLogic.SLOT_FUEL -> stack.has(DataComponents.COOKING_FUEL);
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
        return index == VulcanizerLogic.SLOT_OUTPUT
                || (index == VulcanizerLogic.SLOT_FUEL && stack.is(Items.BUCKET))
                || (index == VulcanizerLogic.SLOT_LATEX_INPUT && (stack.is(Items.BUCKET) || stack.is(Items.GLASS_BOTTLE)));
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
        return new VulcanizerMenu(containerId, playerInventory, this, this.dataAccess);
    }
}
