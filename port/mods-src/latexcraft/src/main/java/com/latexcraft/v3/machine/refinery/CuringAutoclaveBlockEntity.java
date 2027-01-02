package com.latexcraft.v3.machine.refinery;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.fluid.FluidMath;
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
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.ContainerHelper;
import net.minecraft.world.Containers;
import net.minecraft.world.WorldlyContainer;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ContainerData;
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
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.level.storage.loot.providers.number.ints.ResolvableInt;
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
 * Block entity for the Pressurized Curing Autoclave ({@code curing_autoclave}).
 *
 * <p>Pressurizes an armored thermal chamber up to {@code 1000 kPa} ({@code 10.0 bar}) using FE or
 * furnace fuel, infusing armor, weapons, silicone-crystal cores, and boss reagents with molten
 * black latex, bioluminescent liquid goo, or purified liquid latex while preserving player
 * enchantments &amp; custom names on upgrade recipes.
 */
public final class CuringAutoclaveBlockEntity extends BaseContainerBlockEntity implements WorldlyContainer {
    private static final int[] SLOTS_TOP = new int[]{
            CuringAutoclaveLogic.SLOT_PRIMARY,
            CuringAutoclaveLogic.SLOT_REAGENT
    };
    private static final int[] SLOTS_SIDES = new int[]{
            CuringAutoclaveLogic.SLOT_PRIMARY,
            CuringAutoclaveLogic.SLOT_REAGENT,
            CuringAutoclaveLogic.SLOT_FUEL
    };
    private static final int[] SLOTS_BOTTOM = new int[]{
            CuringAutoclaveLogic.SLOT_OUTPUT
    };

    private static final int ENERGY_SAVE_DELTA_THRESHOLD = 600;
    private static final int PRESSURE_SYNC_BUCKET = 100;
    private static final int DIRECTION_COUNT = Direction.values().length;
    private static final Comparator<RecipeHolder<AutoclaveRecipe>> BY_PRESSURE_AND_FLUID =
            Comparator.comparingInt((RecipeHolder<AutoclaveRecipe> h) ->
                    h.value().requiredPressure() * 10 + h.value().fluidAmount());

    private NonNullList<ItemStack> items = NonNullList.withSize(CuringAutoclaveLogic.SLOT_COUNT, ItemStack.EMPTY);
    private int progress;
    private int maxProgress = CuringAutoclaveLogic.DEFAULT_CURING_TIME;
    private int burnTime;
    private int burnDuration;
    private int pressureKpa;
    private int targetPressureKpa;
    private int lastSyncedPressureBucket;
    private boolean poweredByEnergyLastTick;

    private int lastSavedEnergy;
    private boolean energyDirty;

    private @Nullable ResolvedAutoclaveRecipe cachedRecipe;
    private @Nullable Object lastRecipeAccess;
    private boolean recipeCacheDirty = true;

    private @Nullable ResourceHandler<ItemResource> unsidedItemHandler;
    private final @Nullable ResourceHandler<ItemResource>[] sidedItemHandlers = createSidedHandlerArray();

    private final FluidStacksResourceHandler fluidTank =
            new FluidStacksResourceHandler(1, CuringAutoclaveLogic.TANK_CAPACITY_MB) {
                @Override
                public boolean isValid(int index, FluidResource resource) {
                    return resource != null && !resource.isEmpty() && isAcceptedAutoclaveFluid(resource.getFluid());
                }

                @Override
                protected void onContentsChanged(int index, FluidStack previousContents) {
                    recipeCacheDirty = true;
                    setChanged();
                    syncToClients();
                }
            };

    private final SimpleEnergyHandler energyStorage = new SimpleEnergyHandler(
            CuringAutoclaveLogic.ENERGY_CAPACITY_FE,
            CuringAutoclaveLogic.ENERGY_MAX_RECEIVE_FE,
            0
    ) {
        @Override
        protected void onEnergyChanged(int previousEnergy) {
            int current = getAmountAsInt();
            boolean boundary = (current == 0 && previousEnergy > 0)
                    || (current == CuringAutoclaveLogic.ENERGY_CAPACITY_FE
                            && previousEnergy < CuringAutoclaveLogic.ENERGY_CAPACITY_FE)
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
                case CuringAutoclaveLogic.DATA_PROGRESS -> progress;
                case CuringAutoclaveLogic.DATA_MAX_PROGRESS -> maxProgress;
                case CuringAutoclaveLogic.DATA_BURN_TIME -> burnTime;
                case CuringAutoclaveLogic.DATA_BURN_DURATION -> burnDuration;
                case CuringAutoclaveLogic.DATA_PRESSURE_KPA -> pressureKpa;
                case CuringAutoclaveLogic.DATA_TARGET_PRESSURE_KPA -> targetPressureKpa;
                case CuringAutoclaveLogic.DATA_FLUID_MB -> getFluidAmountMb();
                case CuringAutoclaveLogic.DATA_FLUID_KIND -> getFluidKind();
                case CuringAutoclaveLogic.DATA_ENERGY_LOW ->
                        RefineryIds.packEnergyLow(energyStorage.getAmountAsInt());
                case CuringAutoclaveLogic.DATA_ENERGY_HIGH ->
                        RefineryIds.packEnergyHigh(energyStorage.getAmountAsInt());
                default -> 0;
            };
        }

        @Override
        public void set(int index, int value) {
            switch (index) {
                case CuringAutoclaveLogic.DATA_MAX_PROGRESS ->
                        maxProgress = CuringAutoclaveLogic.clampCuringTime(value);
                case CuringAutoclaveLogic.DATA_PROGRESS ->
                        progress = CuringAutoclaveLogic.clampProgress(value, maxProgress);
                case CuringAutoclaveLogic.DATA_BURN_TIME ->
                        burnTime = CuringAutoclaveLogic.clampBurnTime(value);
                case CuringAutoclaveLogic.DATA_BURN_DURATION ->
                        burnDuration = CuringAutoclaveLogic.clampBurnDuration(value, burnTime);
                case CuringAutoclaveLogic.DATA_PRESSURE_KPA ->
                        pressureKpa = CuringAutoclaveLogic.clampPressure(value);
                case CuringAutoclaveLogic.DATA_TARGET_PRESSURE_KPA ->
                        targetPressureKpa = CuringAutoclaveLogic.clampPressure(value);
                default -> {}
            }
        }

        @Override
        public int getCount() {
            return CuringAutoclaveLogic.DATA_COUNT;
        }
    };

    public CuringAutoclaveBlockEntity(BlockPos pos, BlockState state) {
        super(RefineryMachinesV3.CURING_AUTOCLAVE_BE.get(), pos, state);
    }

    @SuppressWarnings("unchecked")
    private static @Nullable ResourceHandler<ItemResource>[] createSidedHandlerArray() {
        return (ResourceHandler<ItemResource>[]) new ResourceHandler<?>[DIRECTION_COUNT];
    }

    public static boolean isAcceptedAutoclaveFluid(@Nullable Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY) {
            return false;
        }
        int kind = classifyFluid(fluid);
        return kind == RefineryIds.FLUID_KIND_MOLTEN_LATEX
                || kind == RefineryIds.FLUID_KIND_LIQUID_GOO
                || kind == RefineryIds.FLUID_KIND_LIQUID_LATEX
                || kind == RefineryIds.FLUID_KIND_BLACK_LATEX
                || kind == RefineryIds.FLUID_KIND_WHITE_LATEX;
    }

    public static int classifyFluid(@Nullable Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY) {
            return RefineryIds.FLUID_KIND_EMPTY;
        }
        String key = BuiltInRegistries.FLUID.getKey(fluid).toString();
        return RefineryIds.classifyFluidId(key, IndustrialForegoingCompat.isLatexFluid(fluid));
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

    public int getFluidKind() {
        FluidResource res = fluidTank.getResource(0);
        return res.isEmpty() ? RefineryIds.FLUID_KIND_EMPTY : classifyFluid(res.getFluid());
    }

    public int getPressureKpa() {
        return pressureKpa;
    }

    public int getTargetPressureKpa() {
        return targetPressureKpa;
    }

    public int getEnergyStored() {
        return energyStorage.getAmountAsInt();
    }

    private void syncToClients() {
        if (level != null && !level.isClientSide()) {
            BlockState state = getBlockState();
            level.sendBlockUpdated(worldPosition, state, state, Block.UPDATE_CLIENTS);
        }
    }

    // --- Direct right-click fluid I/O ---

    public boolean tryInsertLatexBottle() {
        Optional<Fluid> latexFluid = IndustrialForegoingCompat.getPreferredLatexFluid();
        if (latexFluid.isEmpty()) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int inserted = fluidTank.insert(0, FluidResource.of(latexFluid.get()), FluidMath.BOTTLE_VOLUME_MB, tx);
            if (inserted == FluidMath.BOTTLE_VOLUME_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    public boolean canExtractLatexBottle() {
        FluidResource res = fluidTank.getResource(0);
        return !res.isEmpty()
                && getFluidAmountMb() >= FluidMath.BOTTLE_VOLUME_MB
                && IndustrialForegoingCompat.isLatexFluid(res.getFluid());
    }

    public boolean tryExtractLatexBottle() {
        if (!canExtractLatexBottle()) {
            return false;
        }
        FluidResource res = fluidTank.getResource(0);
        try (Transaction tx = Transaction.openRoot()) {
            int extracted = fluidTank.extract(0, res, FluidMath.BOTTLE_VOLUME_MB, tx);
            if (extracted == FluidMath.BOTTLE_VOLUME_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    public boolean tryInsertBucket(Fluid fluid) {
        if (!isAcceptedAutoclaveFluid(fluid)) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int inserted = fluidTank.insert(0, FluidResource.of(fluid), FluidMath.BUCKET_VOLUME_MB, tx);
            if (inserted == FluidMath.BUCKET_VOLUME_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    private static Item resolveBucketItem(Fluid fluid) {
        ResourceKey<Item> key = fluid.getBucket();
        if (key == null) {
            return Items.AIR;
        }
        return BuiltInRegistries.ITEM.getOptional(key).orElse(Items.AIR);
    }

    public boolean canExtractBucket() {
        FluidResource res = fluidTank.getResource(0);
        return !res.isEmpty()
                && getFluidAmountMb() >= FluidMath.BUCKET_VOLUME_MB
                && resolveBucketItem(res.getFluid()) != Items.AIR;
    }

    public ItemStack tryExtractBucket() {
        if (!canExtractBucket()) {
            return ItemStack.EMPTY;
        }
        FluidResource res = fluidTank.getResource(0);
        Item bucket = resolveBucketItem(res.getFluid());
        if (bucket == Items.AIR) {
            return ItemStack.EMPTY;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int extracted = fluidTank.extract(0, res, FluidMath.BUCKET_VOLUME_MB, tx);
            if (extracted == FluidMath.BUCKET_VOLUME_MB) {
                tx.commit();
                return new ItemStack(bucket);
            }
        }
        return ItemStack.EMPTY;
    }

    // --- Recipe resolution & crafting ---

    private record ResolvedAutoclaveRecipe(
            ItemStack output,
            boolean consumesReagent,
            int fluidCostMb,
            int requiredPressureKpa,
            int curingTimeTicks,
            int fePerTick
    ) {}

    private @Nullable ResolvedAutoclaveRecipe getOrResolveRecipe(ServerLevel level) {
        Object currentAccess = level.recipeAccess();
        if (!recipeCacheDirty && lastRecipeAccess == currentAccess) {
            return cachedRecipe;
        }
        lastRecipeAccess = currentAccess;
        recipeCacheDirty = false;
        cachedRecipe = resolveRecipeUncached(level);
        return cachedRecipe;
    }

    private @Nullable ResolvedAutoclaveRecipe resolveRecipeUncached(ServerLevel level) {
        ItemStack primary = items.get(CuringAutoclaveLogic.SLOT_PRIMARY);
        if (primary.isEmpty()) {
            return null;
        }
        ItemStack reagent = items.get(CuringAutoclaveLogic.SLOT_REAGENT);
        int fluidMb = getFluidAmountMb();
        FluidStack fluidStack = fluidMb > 0 ? getFluidStack() : FluidStack.EMPTY;

        AutoclaveRecipeInput recipeInput = new AutoclaveRecipeInput(primary, reagent, fluidStack, pressureKpa);
        Optional<RecipeHolder<AutoclaveRecipe>> jsonMatch = level.recipeAccess()
                .recipeMap()
                .getRecipesFor(RefineryMachinesV3.AUTOCLAVING_RECIPE_TYPE.get(), recipeInput, level)
                .max(BY_PRESSURE_AND_FLUID);
        if (jsonMatch.isPresent()) {
            AutoclaveRecipe recipe = jsonMatch.get().value();
            ItemStack assembled = recipe.assemble(recipeInput);
            if (!assembled.isEmpty()) {
                return new ResolvedAutoclaveRecipe(
                        assembled,
                        recipe.reagent().isPresent(),
                        recipe.fluidAmount(),
                        recipe.requiredPressure(),
                        recipe.curingTime(),
                        recipe.fePerTick()
                );
            }
        }

        // Built-in fallback table
        String primaryId = BuiltInRegistries.ITEM.getKey(primary.getItem()).toString();
        String reagentId = reagent.isEmpty() ? null : BuiltInRegistries.ITEM.getKey(reagent.getItem()).toString();
        Fluid fl = fluidStack.isEmpty() ? Fluids.EMPTY : fluidStack.getFluid();
        String flId = fl == Fluids.EMPTY ? "" : BuiltInRegistries.FLUID.getKey(fl).toString();
        boolean taggedLatex = IndustrialForegoingCompat.isLatexFluid(fl);
        int flKind = RefineryIds.classifyFluidId(flId, taggedLatex);

        Optional<CuringAutoclaveLogic.BuiltinRecipeSpec> fallback =
                CuringAutoclaveLogic.resolveBuiltinFallback(
                        primaryId, reagentId, flId, flKind, fluidMb, taggedLatex);
        if (fallback.isPresent()) {
            CuringAutoclaveLogic.BuiltinRecipeSpec spec = fallback.get();
            Optional<Item> outItem = BuiltInRegistries.ITEM.getOptional(Identifier.parse(spec.outputId()));
            if (outItem.isPresent()) {
                ItemStack assembled = new ItemStack(outItem.get(), spec.outputCount());
                if (spec.preserveComponents()) {
                    AutoclaveRecipe.copyPreservedComponents(primary, assembled);
                }
                return new ResolvedAutoclaveRecipe(
                        assembled,
                        spec.consumesReagent(),
                        spec.fluidMb(),
                        spec.requiredPressureKpa(),
                        spec.curingTimeTicks(),
                        spec.fePerTick()
                );
            }
        }
        return null;
    }

    private boolean canAcceptOutput(ItemStack result) {
        if (result.isEmpty()) {
            return false;
        }
        ItemStack current = items.get(CuringAutoclaveLogic.SLOT_OUTPUT);
        if (current.isEmpty()) {
            return result.getCount() <= Math.min(getMaxStackSize(), result.getMaxStackSize());
        }
        if (!ItemStack.isSameItemSameComponents(current, result)) {
            return false;
        }
        return current.getCount() + result.getCount() <= Math.min(getMaxStackSize(), current.getMaxStackSize());
    }

    private void completeCraft(ServerLevel level, BlockPos pos, ResolvedAutoclaveRecipe recipe) {
        ItemStack primary = items.get(CuringAutoclaveLogic.SLOT_PRIMARY);
        ItemStackTemplate primaryRem = primary.getCraftingRemainder();
        primary.shrink(1);
        if (primaryRem != null) {
            ItemStack remStack = primaryRem.create();
            if (primary.isEmpty()) {
                items.set(CuringAutoclaveLogic.SLOT_PRIMARY, remStack);
            } else {
                Containers.dropItemStack(level, pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5, remStack);
            }
        }

        if (recipe.consumesReagent()) {
            ItemStack reagent = items.get(CuringAutoclaveLogic.SLOT_REAGENT);
            ItemStackTemplate reagentRem = reagent.getCraftingRemainder();
            reagent.shrink(1);
            if (reagentRem != null) {
                ItemStack remStack = reagentRem.create();
                if (reagent.isEmpty()) {
                    items.set(CuringAutoclaveLogic.SLOT_REAGENT, remStack);
                } else {
                    Containers.dropItemStack(level, pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5, remStack);
                }
            }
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

        ItemStack outSlot = items.get(CuringAutoclaveLogic.SLOT_OUTPUT);
        if (outSlot.isEmpty()) {
            items.set(CuringAutoclaveLogic.SLOT_OUTPUT, recipe.output().copy());
        } else {
            outSlot.grow(recipe.output().getCount());
        }

        recipeCacheDirty = true;
    }

    private int getBurnDuration(ServerLevel level, ItemStack fuelStack) {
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
        ItemStackTemplate rem = fuel.getCraftingRemainder();
        fuel.shrink(1);
        if (rem != null) {
            ItemStack remStack = rem.create();
            if (fuel.isEmpty()) {
                items.set(CuringAutoclaveLogic.SLOT_FUEL, remStack);
            } else {
                Containers.dropItemStack(level, pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5, remStack);
            }
        }
    }

    public static void serverTick(ServerLevel level, BlockPos pos, BlockState state, CuringAutoclaveBlockEntity be) {
        boolean blockActive = state.getValue(CuringAutoclaveBlock.ACTIVE);

        // Zero-allocation idle fast-path
        if (be.burnTime <= 0
                && be.progress <= 0
                && be.pressureKpa <= 0
                && !be.poweredByEnergyLastTick
                && !blockActive
                && !be.recipeCacheDirty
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
        be.poweredByEnergyLastTick = false;

        if (be.burnTime > 0) {
            be.burnTime--;
            if (be.burnTime == 0 || (be.burnTime % 20) == 0) {
                dirtyForSave = true;
            }
        }

        ResolvedAutoclaveRecipe recipe = be.getOrResolveRecipe(level);
        boolean activelyPressurizing = false;
        int fluidKind = be.getFluidKind();

        if (recipe != null && be.canAcceptOutput(recipe.output())) {
            be.targetPressureKpa = recipe.requiredPressureKpa();
            if (be.maxProgress != recipe.curingTimeTicks()) {
                be.maxProgress = recipe.curingTimeTicks();
                dirtyForSave = true;
            }

            boolean powered = be.burnTime > 0;
            if (!powered) {
                int feCost = recipe.fePerTick();
                int storedFe = be.energyStorage.getAmountAsInt();
                if (CuringAutoclaveLogic.shouldConsumeFe(be.burnTime, storedFe, feCost)) {
                    be.energyStorage.set(storedFe - feCost);
                    be.poweredByEnergyLastTick = true;
                    powered = true;
                } else {
                    ItemStack fuel = be.items.get(CuringAutoclaveLogic.SLOT_FUEL);
                    int duration = CuringAutoclaveLogic.clampBurnTime(be.getBurnDuration(level, fuel));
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
                activelyPressurizing = true;
                be.pressureKpa = CuringAutoclaveLogic.stepPressureKpa(
                        be.pressureKpa, be.targetPressureKpa, true, fluidKind);

                if (CuringAutoclaveLogic.isPressurizedFor(be.pressureKpa, recipe.requiredPressureKpa())) {
                    be.progress++;
                    if (be.progress >= be.maxProgress) {
                        be.completeCraft(level, pos, recipe);
                        be.progress = 0;
                        dirtyForSave = true;
                    } else if ((be.progress % 20) == 0) {
                        dirtyForSave = true;
                    }
                }
            } else {
                be.pressureKpa = CuringAutoclaveLogic.stepPressureKpa(be.pressureKpa, 0, false, fluidKind);
                if (be.progress > 0) {
                    be.progress = Math.max(0, be.progress - 2);
                    if (be.progress == 0) {
                        dirtyForSave = true;
                    }
                }
            }
        } else {
            be.targetPressureKpa = 0;
            be.pressureKpa = CuringAutoclaveLogic.stepPressureKpa(be.pressureKpa, 0, false, fluidKind);
            if (be.progress > 0) {
                be.progress = 0;
                dirtyForSave = true;
            }
        }

        boolean isActive = activelyPressurizing || (be.pressureKpa >= 200 && be.burnTime > 0);
        BlockState currentState = state;
        if (blockActive != isActive) {
            currentState = state.setValue(CuringAutoclaveBlock.ACTIVE, isActive);
            level.setBlock(pos, currentState, Block.UPDATE_ALL);
            dirtyForSave = true;
        }

        int pressureBucket = be.pressureKpa / PRESSURE_SYNC_BUCKET;
        if (pressureBucket != be.lastSyncedPressureBucket) {
            be.lastSyncedPressureBucket = pressureBucket;
            be.syncToClients();
        }

        if (be.energyDirty && (dirtyForSave || !isActive)) {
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
        output.putInt("pressure_kpa", this.pressureKpa);
        output.putInt("target_pressure_kpa", this.targetPressureKpa);
        this.fluidTank.serialize(output.child("fluid_tank"));
        this.energyStorage.serialize(output.child("energy"));
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        this.items = NonNullList.withSize(this.getContainerSize(), ItemStack.EMPTY);
        ContainerHelper.loadAllItems(input, this.items);

        this.maxProgress = CuringAutoclaveLogic.clampCuringTime(
                input.getIntOr("max_progress", CuringAutoclaveLogic.DEFAULT_CURING_TIME));
        this.progress = CuringAutoclaveLogic.clampProgress(input.getIntOr("progress", 0), this.maxProgress);
        this.burnTime = CuringAutoclaveLogic.clampBurnTime(input.getIntOr("burn_time", 0));
        this.burnDuration = CuringAutoclaveLogic.clampBurnDuration(
                input.getIntOr("burn_duration", 0), this.burnTime);
        this.pressureKpa = CuringAutoclaveLogic.clampPressure(input.getIntOr("pressure_kpa", 0));
        this.targetPressureKpa = CuringAutoclaveLogic.clampPressure(input.getIntOr("target_pressure_kpa", 0));
        this.lastSyncedPressureBucket = this.pressureKpa / PRESSURE_SYNC_BUCKET;

        Optional<ValueInput> fluidIn = input.child("fluid_tank");
        if (fluidIn.isPresent()) {
            this.fluidTank.deserialize(fluidIn.get());
            FluidResource stored = this.fluidTank.getResource(0);
            int amount = this.fluidTank.getAmountAsInt(0);
            int clamped = CuringAutoclaveLogic.clampFluid(amount);
            if (stored.isEmpty() || clamped <= 0 || !isAcceptedAutoclaveFluid(stored.getFluid())) {
                this.fluidTank.set(0, FluidResource.EMPTY, 0);
            } else if (clamped != amount) {
                this.fluidTank.set(0, stored, clamped);
            }
        } else {
            this.fluidTank.set(0, FluidResource.EMPTY, 0);
        }

        Optional<ValueInput> energyIn = input.child("energy");
        if (energyIn.isPresent()) {
            this.energyStorage.deserialize(energyIn.get());
            int clamped = CuringAutoclaveLogic.clampEnergy(this.energyStorage.getAmountAsInt());
            if (clamped != this.energyStorage.getAmountAsInt()) {
                this.energyStorage.set(clamped);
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
    }

    private void invalidateSlotCache(int slot) {
        if (slot == CuringAutoclaveLogic.SLOT_PRIMARY || slot == CuringAutoclaveLogic.SLOT_REAGENT) {
            recipeCacheDirty = true;
        }
    }

    @Override
    protected Component getDefaultName() {
        return Component.translatable("container.latexcraft.curing_autoclave");
    }

    @Override
    protected NonNullList<ItemStack> getItems() {
        return this.items;
    }

    @Override
    protected void setItems(NonNullList<ItemStack> items) {
        this.items = items;
        this.recipeCacheDirty = true;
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
    }

    @Override
    public int getContainerSize() {
        return CuringAutoclaveLogic.SLOT_COUNT;
    }

    @Override
    public boolean canPlaceItem(int slot, ItemStack stack) {
        return switch (slot) {
            case CuringAutoclaveLogic.SLOT_OUTPUT -> false;
            case CuringAutoclaveLogic.SLOT_FUEL -> stack.has(DataComponents.COOKING_FUEL);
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
        return index == CuringAutoclaveLogic.SLOT_OUTPUT
                || (index == CuringAutoclaveLogic.SLOT_FUEL && stack.is(Items.BUCKET));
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
        return new CuringAutoclaveMenu(containerId, playerInventory, this, this.dataAccess);
    }
}
