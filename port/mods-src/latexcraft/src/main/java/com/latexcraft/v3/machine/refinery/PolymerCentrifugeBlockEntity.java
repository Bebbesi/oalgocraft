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
import net.minecraft.world.level.material.Fluids;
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
 * Block entity for the Polymer Centrifuge &amp; Ore Refinery ({@code polymer_centrifuge}).
 *
 * <p>Features dual fluid tanks (input + separated output), primary + probabilistic byproduct item
 * outputs, RPM spin-up mechanics, dual FE/furnace-fuel power, NeoForge 26.4 Transfer capabilities,
 * slot-4 automatic output fluid bottling/bucketing, recipe caching, and MC 26.4
 * {@link ValueInput}/{@link ValueOutput} persistence.
 */
public final class PolymerCentrifugeBlockEntity extends BaseContainerBlockEntity implements WorldlyContainer {
    private static final int[] SLOTS_TOP = new int[]{
            PolymerCentrifugeLogic.SLOT_ITEM_INPUT
    };
    private static final int[] SLOTS_SIDES = new int[]{
            PolymerCentrifugeLogic.SLOT_ITEM_INPUT,
            PolymerCentrifugeLogic.SLOT_FUEL,
            PolymerCentrifugeLogic.SLOT_FLUID_OUT_CONTAINER
    };
    private static final int[] SLOTS_BOTTOM = new int[]{
            PolymerCentrifugeLogic.SLOT_PRIMARY_OUTPUT,
            PolymerCentrifugeLogic.SLOT_BYPRODUCT_OUTPUT,
            PolymerCentrifugeLogic.SLOT_FLUID_OUT_CONTAINER
    };

    private static final int ENERGY_SAVE_DELTA_THRESHOLD = 600;
    private static final int RPM_SYNC_BUCKET = 2_000;
    private static final int DIRECTION_COUNT = Direction.values().length;
    private static final Comparator<RecipeHolder<CentrifugeRecipe>> BY_SPECIFICITY =
            Comparator.comparingInt((RecipeHolder<CentrifugeRecipe> h) ->
                    (h.value().input().isPresent() ? 10_000 : 0) + h.value().inputFluidAmount());

    private NonNullList<ItemStack> items = NonNullList.withSize(PolymerCentrifugeLogic.SLOT_COUNT, ItemStack.EMPTY);
    private int progress;
    private int maxProgress = PolymerCentrifugeLogic.DEFAULT_PROCESS_TIME;
    private int burnTime;
    private int burnDuration;
    private int rpm;
    private int lastSyncedRpmBucket;
    private boolean poweredByEnergyLastTick;

    private int lastSavedEnergy;
    private boolean energyDirty;

    private @Nullable ResolvedCentrifugeRecipe cachedRecipe;
    private @Nullable Object lastRecipeAccess;
    private boolean recipeCacheDirty = true;
    private boolean fluidContainerCheckDirty = true;

    private @Nullable ResourceHandler<ItemResource> unsidedItemHandler;
    private final @Nullable ResourceHandler<ItemResource>[] sidedItemHandlers = createSidedHandlerArray();

    private final FluidStacksResourceHandler inputTank =
            new FluidStacksResourceHandler(1, PolymerCentrifugeLogic.INPUT_TANK_CAPACITY_MB) {
                @Override
                public boolean isValid(int index, FluidResource resource) {
                    return resource != null && !resource.isEmpty() && isAcceptedInputFluid(resource.getFluid());
                }

                @Override
                protected void onContentsChanged(int index, FluidStack previousContents) {
                    recipeCacheDirty = true;
                    fluidContainerCheckDirty = true;
                    setChanged();
                    syncToClients();
                }
            };

    private final FluidStacksResourceHandler outputTank =
            new FluidStacksResourceHandler(1, PolymerCentrifugeLogic.OUTPUT_TANK_CAPACITY_MB) {
                @Override
                public boolean isValid(int index, FluidResource resource) {
                    return resource != null && !resource.isEmpty() && isAcceptedInputFluid(resource.getFluid());
                }

                @Override
                protected void onContentsChanged(int index, FluidStack previousContents) {
                    fluidContainerCheckDirty = true;
                    setChanged();
                    syncToClients();
                }
            };

    private final DualFluidResourceHandler dualFluidHandler = new DualFluidResourceHandler(inputTank, outputTank);

    private final SimpleEnergyHandler energyStorage = new SimpleEnergyHandler(
            PolymerCentrifugeLogic.ENERGY_CAPACITY_FE,
            PolymerCentrifugeLogic.ENERGY_MAX_RECEIVE_FE,
            0
    ) {
        @Override
        protected void onEnergyChanged(int previousEnergy) {
            int current = getAmountAsInt();
            boolean boundary = (current == 0 && previousEnergy > 0)
                    || (current == PolymerCentrifugeLogic.ENERGY_CAPACITY_FE
                            && previousEnergy < PolymerCentrifugeLogic.ENERGY_CAPACITY_FE)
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
                case PolymerCentrifugeLogic.DATA_PROGRESS -> progress;
                case PolymerCentrifugeLogic.DATA_MAX_PROGRESS -> maxProgress;
                case PolymerCentrifugeLogic.DATA_BURN_TIME -> burnTime;
                case PolymerCentrifugeLogic.DATA_BURN_DURATION -> burnDuration;
                case PolymerCentrifugeLogic.DATA_RPM -> rpm;
                case PolymerCentrifugeLogic.DATA_INPUT_FLUID_MB -> getInputFluidAmountMb();
                case PolymerCentrifugeLogic.DATA_INPUT_FLUID_KIND -> getInputFluidKind();
                case PolymerCentrifugeLogic.DATA_OUTPUT_FLUID_MB -> getOutputFluidAmountMb();
                case PolymerCentrifugeLogic.DATA_OUTPUT_FLUID_KIND -> getOutputFluidKind();
                case PolymerCentrifugeLogic.DATA_ENERGY_LOW ->
                        RefineryIds.packEnergyLow(energyStorage.getAmountAsInt());
                case PolymerCentrifugeLogic.DATA_ENERGY_HIGH ->
                        RefineryIds.packEnergyHigh(energyStorage.getAmountAsInt());
                default -> 0;
            };
        }

        @Override
        public void set(int index, int value) {
            switch (index) {
                case PolymerCentrifugeLogic.DATA_MAX_PROGRESS ->
                        maxProgress = PolymerCentrifugeLogic.clampProcessTime(value);
                case PolymerCentrifugeLogic.DATA_PROGRESS ->
                        progress = PolymerCentrifugeLogic.clampProgress(value, maxProgress);
                case PolymerCentrifugeLogic.DATA_BURN_TIME ->
                        burnTime = PolymerCentrifugeLogic.clampBurnTime(value);
                case PolymerCentrifugeLogic.DATA_BURN_DURATION ->
                        burnDuration = PolymerCentrifugeLogic.clampBurnDuration(value, burnTime);
                case PolymerCentrifugeLogic.DATA_RPM ->
                        rpm = PolymerCentrifugeLogic.clampRpm(value);
                default -> {}
            }
        }

        @Override
        public int getCount() {
            return PolymerCentrifugeLogic.DATA_COUNT;
        }
    };

    public PolymerCentrifugeBlockEntity(BlockPos pos, BlockState state) {
        super(RefineryMachinesV3.POLYMER_CENTRIFUGE_BE.get(), pos, state);
    }

    @SuppressWarnings("unchecked")
    private static @Nullable ResourceHandler<ItemResource>[] createSidedHandlerArray() {
        return (ResourceHandler<ItemResource>[]) new ResourceHandler<?>[DIRECTION_COUNT];
    }

    public static boolean isAcceptedInputFluid(@Nullable Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY) {
            return false;
        }
        String key = BuiltInRegistries.FLUID.getKey(fluid).toString();
        return RefineryIds.classifyFluidId(key, IndustrialForegoingCompat.isLatexFluid(fluid))
                != RefineryIds.FLUID_KIND_EMPTY;
    }

    public static int classifyFluid(@Nullable Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY) {
            return RefineryIds.FLUID_KIND_EMPTY;
        }
        String key = BuiltInRegistries.FLUID.getKey(fluid).toString();
        return RefineryIds.classifyFluidId(key, IndustrialForegoingCompat.isLatexFluid(fluid));
    }

    public ResourceHandler<FluidResource> getFluidHandler(@Nullable Direction side) {
        return dualFluidHandler;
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

    public FluidStack getInputFluidStack() {
        return FluidUtil.getStack(inputTank, 0);
    }

    public FluidStack getOutputFluidStack() {
        return FluidUtil.getStack(outputTank, 0);
    }

    public int getInputFluidAmountMb() {
        return inputTank.getAmountAsInt(0);
    }

    public int getOutputFluidAmountMb() {
        return outputTank.getAmountAsInt(0);
    }

    public int getInputFluidKind() {
        FluidResource res = inputTank.getResource(0);
        return res.isEmpty() ? RefineryIds.FLUID_KIND_EMPTY : classifyFluid(res.getFluid());
    }

    public int getOutputFluidKind() {
        FluidResource res = outputTank.getResource(0);
        return res.isEmpty() ? RefineryIds.FLUID_KIND_EMPTY : classifyFluid(res.getFluid());
    }

    public int getRpm() {
        return rpm;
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

    // --- Direct right-click fluid container helpers ---

    public boolean tryInsertLatexBottle() {
        Optional<Fluid> latexFluid = IndustrialForegoingCompat.getPreferredLatexFluid();
        if (latexFluid.isEmpty()) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int inserted = inputTank.insert(0, FluidResource.of(latexFluid.get()), FluidMath.BOTTLE_VOLUME_MB, tx);
            if (inserted == FluidMath.BOTTLE_VOLUME_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    public boolean canExtractLatexBottle() {
        return canExtractBottleFrom(outputTank) || canExtractBottleFrom(inputTank);
    }

    public boolean tryExtractLatexBottle() {
        return tryExtractBottleFrom(outputTank) || tryExtractBottleFrom(inputTank);
    }

    private static boolean canExtractBottleFrom(FluidStacksResourceHandler tank) {
        FluidResource res = tank.getResource(0);
        return !res.isEmpty()
                && tank.getAmountAsInt(0) >= FluidMath.BOTTLE_VOLUME_MB
                && IndustrialForegoingCompat.isLatexFluid(res.getFluid());
    }

    private static boolean tryExtractBottleFrom(FluidStacksResourceHandler tank) {
        if (!canExtractBottleFrom(tank)) {
            return false;
        }
        FluidResource res = tank.getResource(0);
        try (Transaction tx = Transaction.openRoot()) {
            int extracted = tank.extract(0, res, FluidMath.BOTTLE_VOLUME_MB, tx);
            if (extracted == FluidMath.BOTTLE_VOLUME_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    public boolean tryInsertBucket(Fluid fluid) {
        if (!isAcceptedInputFluid(fluid)) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int inserted = inputTank.insert(0, FluidResource.of(fluid), FluidMath.BUCKET_VOLUME_MB, tx);
            if (inserted == FluidMath.BUCKET_VOLUME_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    public boolean canExtractAnyBucket() {
        return canExtractBucketFrom(outputTank) || canExtractBucketFrom(inputTank);
    }

    public ItemStack tryExtractBucket() {
        ItemStack fromOut = tryExtractBucketFrom(outputTank);
        return !fromOut.isEmpty() ? fromOut : tryExtractBucketFrom(inputTank);
    }

    private static Item resolveBucketItem(Fluid fluid) {
        ResourceKey<Item> key = fluid.getBucket();
        if (key == null) {
            return Items.AIR;
        }
        return BuiltInRegistries.ITEM.getOptional(key).orElse(Items.AIR);
    }

    private static boolean canExtractBucketFrom(FluidStacksResourceHandler tank) {
        FluidResource res = tank.getResource(0);
        return !res.isEmpty()
                && tank.getAmountAsInt(0) >= FluidMath.BUCKET_VOLUME_MB
                && resolveBucketItem(res.getFluid()) != Items.AIR;
    }

    private static ItemStack tryExtractBucketFrom(FluidStacksResourceHandler tank) {
        if (!canExtractBucketFrom(tank)) {
            return ItemStack.EMPTY;
        }
        FluidResource res = tank.getResource(0);
        Item bucketItem = resolveBucketItem(res.getFluid());
        if (bucketItem == Items.AIR) {
            return ItemStack.EMPTY;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int extracted = tank.extract(0, res, FluidMath.BUCKET_VOLUME_MB, tx);
            if (extracted == FluidMath.BUCKET_VOLUME_MB) {
                tx.commit();
                return new ItemStack(bucketItem);
            }
        }
        return ItemStack.EMPTY;
    }

    private boolean tryProcessInternalFluidContainers() {
        boolean changed = false;

        // 1. Drain filled fluid containers placed in SLOT_ITEM_INPUT into inputTank
        ItemStack input = items.get(PolymerCentrifugeLogic.SLOT_ITEM_INPUT);
        int freeIn = PolymerCentrifugeLogic.INPUT_TANK_CAPACITY_MB - getInputFluidAmountMb();
        if (!input.isEmpty() && input.getCount() == 1 && freeIn > 0) {
            if (input.getItem() instanceof BucketItem bucketItem && isAcceptedInputFluid(bucketItem.getContent())) {
                if (freeIn >= FluidMath.BUCKET_VOLUME_MB && tryInsertBucket(bucketItem.getContent())) {
                    ItemStackTemplate rem = input.getCraftingRemainder();
                    items.set(
                            PolymerCentrifugeLogic.SLOT_ITEM_INPUT,
                            rem != null ? rem.create() : new ItemStack(Items.BUCKET)
                    );
                    recipeCacheDirty = true;
                    changed = true;
                }
            } else {
                ItemAccess slotAccess = ItemAccess.forHandlerIndex(
                        getItemHandler(null), PolymerCentrifugeLogic.SLOT_ITEM_INPUT);
                ResourceHandler<FluidResource> itemFluids = slotAccess.getCapability(Capabilities.Fluid.ITEM);
                if (itemFluids != null) {
                    try (Transaction tx = Transaction.openRoot()) {
                        int moved = ResourceHandlerUtil.move(
                                itemFluids,
                                inputTank,
                                r -> r != null && !r.isEmpty() && isAcceptedInputFluid(r.getFluid()),
                                freeIn,
                                tx
                        );
                        if (moved > 0) {
                            tx.commit();
                            recipeCacheDirty = true;
                            changed = true;
                        }
                    }
                }
            }
        }

        // 2. Fill empty bucket or glass bottle placed in SLOT_FLUID_OUT_CONTAINER from outputTank
        ItemStack outContainer = items.get(PolymerCentrifugeLogic.SLOT_FLUID_OUT_CONTAINER);
        if (!outContainer.isEmpty() && outContainer.getCount() == 1 && getOutputFluidAmountMb() > 0) {
            if (outContainer.is(Items.BUCKET)) {
                ItemStack filled = tryExtractBucketFrom(outputTank);
                if (!filled.isEmpty()) {
                    items.set(PolymerCentrifugeLogic.SLOT_FLUID_OUT_CONTAINER, filled);
                    changed = true;
                }
            } else if (outContainer.is(Items.GLASS_BOTTLE) && tryExtractBottleFrom(outputTank)) {
                items.set(
                        PolymerCentrifugeLogic.SLOT_FLUID_OUT_CONTAINER,
                        new ItemStack(MachineRegistry.RAW_LATEX_BOTTLE.get())
                );
                changed = true;
            }
        }

        return changed;
    }

    // --- Recipe resolution & crafting ---

    private record ResolvedCentrifugeRecipe(
            int consumeInputCount,
            int inputFluidCostMb,
            ItemStack primaryOutput,
            ItemStack byproductOutput,
            float byproductChance,
            @Nullable Fluid outputFluid,
            int outputFluidMb,
            int processTimeTicks,
            int fePerTick
    ) {}

    private @Nullable ResolvedCentrifugeRecipe getOrResolveRecipe(ServerLevel level) {
        Object currentAccess = level.recipeAccess();
        if (!recipeCacheDirty && lastRecipeAccess == currentAccess) {
            return cachedRecipe;
        }
        lastRecipeAccess = currentAccess;
        recipeCacheDirty = false;
        cachedRecipe = resolveRecipeUncached(level);
        return cachedRecipe;
    }

    private @Nullable ResolvedCentrifugeRecipe resolveRecipeUncached(ServerLevel level) {
        ItemStack inputItem = items.get(PolymerCentrifugeLogic.SLOT_ITEM_INPUT);
        int inFluidMb = getInputFluidAmountMb();
        if (inputItem.isEmpty() && inFluidMb <= 0) {
            return null;
        }

        FluidStack fluidStack = inFluidMb > 0 ? getInputFluidStack() : FluidStack.EMPTY;
        CentrifugeRecipeInput recipeInput = new CentrifugeRecipeInput(inputItem, fluidStack);

        Optional<RecipeHolder<CentrifugeRecipe>> jsonMatch = level.recipeAccess()
                .recipeMap()
                .getRecipesFor(RefineryMachinesV3.CENTRIFUGING_RECIPE_TYPE.get(), recipeInput, level)
                .max(BY_SPECIFICITY);
        if (jsonMatch.isPresent()) {
            CentrifugeRecipe recipe = jsonMatch.get().value();
            ItemStack primary = recipe.assemble(recipeInput);
            if (!primary.isEmpty()) {
                return new ResolvedCentrifugeRecipe(
                        recipe.input().isPresent() ? recipe.inputCount() : 0,
                        recipe.inputFluidAmount(),
                        primary,
                        recipe.assembleByproduct(),
                        recipe.byproductChance(),
                        recipe.resolveOutputFluid().orElse(null),
                        recipe.outputFluidAmount(),
                        recipe.processTime(),
                        recipe.fePerTick()
                );
            }
        }

        // Built-in fallback table
        String itemId = inputItem.isEmpty() ? null : BuiltInRegistries.ITEM.getKey(inputItem.getItem()).toString();
        Fluid fl = fluidStack.isEmpty() ? Fluids.EMPTY : fluidStack.getFluid();
        String flId = fl == Fluids.EMPTY ? "" : BuiltInRegistries.FLUID.getKey(fl).toString();
        boolean taggedLatex = IndustrialForegoingCompat.isLatexFluid(fl);
        int flKind = RefineryIds.classifyFluidId(flId, taggedLatex);

        Optional<PolymerCentrifugeLogic.BuiltinRecipeSpec> fallback =
                PolymerCentrifugeLogic.resolveBuiltinFallback(
                        itemId, inputItem.getCount(), flId, flKind, inFluidMb, taggedLatex);
        if (fallback.isPresent()) {
            PolymerCentrifugeLogic.BuiltinRecipeSpec spec = fallback.get();
            Optional<Item> primaryItem = BuiltInRegistries.ITEM.getOptional(Identifier.parse(spec.primaryOutputId()));
            if (primaryItem.isPresent()) {
                ItemStack byproduct = ItemStack.EMPTY;
                if (spec.hasByproduct()) {
                    Optional<Item> bpItem = BuiltInRegistries.ITEM.getOptional(Identifier.parse(spec.byproductOutputId()));
                    if (bpItem.isPresent()) {
                        byproduct = new ItemStack(bpItem.get(), spec.byproductCount());
                    }
                }
                Fluid outFl = null;
                if (spec.producesFluid()) {
                    outFl = BuiltInRegistries.FLUID.getOptional(Identifier.parse(spec.outputFluidId()))
                            .filter(f -> f != Fluids.EMPTY)
                            .orElse(null);
                }
                return new ResolvedCentrifugeRecipe(
                        spec.consumesItem() ? spec.inputCount() : 0,
                        spec.inputFluidMb(),
                        new ItemStack(primaryItem.get(), spec.primaryCount()),
                        byproduct,
                        spec.byproductChance(),
                        outFl,
                        outFl != null ? spec.outputFluidMb() : 0,
                        spec.processTimeTicks(),
                        spec.fePerTick()
                );
            }
        }
        return null;
    }

    private boolean canAcceptAllOutputs(ResolvedCentrifugeRecipe recipe) {
        if (!canAcceptStackInSlot(PolymerCentrifugeLogic.SLOT_PRIMARY_OUTPUT, recipe.primaryOutput())) {
            return false;
        }
        if (!recipe.byproductOutput().isEmpty()
                && !canAcceptStackInSlot(PolymerCentrifugeLogic.SLOT_BYPRODUCT_OUTPUT, recipe.byproductOutput())) {
            return false;
        }
        if (recipe.outputFluid() != null && recipe.outputFluidMb() > 0) {
            FluidResource existing = outputTank.getResource(0);
            int curAmount = outputTank.getAmountAsInt(0);
            if (!existing.isEmpty() && existing.getFluid() != recipe.outputFluid()) {
                return false;
            }
            if (curAmount + recipe.outputFluidMb() > PolymerCentrifugeLogic.OUTPUT_TANK_CAPACITY_MB) {
                return false;
            }
        }
        return true;
    }

    private boolean canAcceptStackInSlot(int slot, ItemStack result) {
        if (result.isEmpty()) {
            return true;
        }
        ItemStack current = items.get(slot);
        if (current.isEmpty()) {
            return result.getCount() <= Math.min(getMaxStackSize(), result.getMaxStackSize());
        }
        if (!ItemStack.isSameItemSameComponents(current, result)) {
            return false;
        }
        return current.getCount() + result.getCount() <= Math.min(getMaxStackSize(), current.getMaxStackSize());
    }

    private void completeCraft(ServerLevel level, BlockPos pos, ResolvedCentrifugeRecipe recipe) {
        if (recipe.consumeInputCount() > 0) {
            ItemStack in = items.get(PolymerCentrifugeLogic.SLOT_ITEM_INPUT);
            ItemStackTemplate rem = in.getCraftingRemainder();
            in.shrink(recipe.consumeInputCount());
            if (rem != null) {
                ItemStack remStack = rem.create();
                if (in.isEmpty()) {
                    items.set(PolymerCentrifugeLogic.SLOT_ITEM_INPUT, remStack);
                } else {
                    Containers.dropItemStack(level, pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5, remStack);
                }
            }
            fluidContainerCheckDirty = true;
        }

        if (recipe.inputFluidCostMb() > 0) {
            FluidResource res = inputTank.getResource(0);
            if (!res.isEmpty()) {
                try (Transaction tx = Transaction.openRoot()) {
                    inputTank.extract(0, res, recipe.inputFluidCostMb(), tx);
                    tx.commit();
                }
            }
        }

        insertIntoSlot(PolymerCentrifugeLogic.SLOT_PRIMARY_OUTPUT, recipe.primaryOutput());

        if (!recipe.byproductOutput().isEmpty()
                && PolymerCentrifugeLogic.shouldGrantByproduct(recipe.byproductChance(), level.getRandom().nextFloat())) {
            insertIntoSlot(PolymerCentrifugeLogic.SLOT_BYPRODUCT_OUTPUT, recipe.byproductOutput());
        }

        if (recipe.outputFluid() != null && recipe.outputFluidMb() > 0) {
            try (Transaction tx = Transaction.openRoot()) {
                outputTank.insert(0, FluidResource.of(recipe.outputFluid()), recipe.outputFluidMb(), tx);
                tx.commit();
            }
        }

        recipeCacheDirty = true;
    }

    private void insertIntoSlot(int slot, ItemStack produced) {
        if (produced.isEmpty()) {
            return;
        }
        ItemStack existing = items.get(slot);
        if (existing.isEmpty()) {
            items.set(slot, produced.copy());
        } else {
            existing.grow(produced.getCount());
        }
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
                items.set(PolymerCentrifugeLogic.SLOT_FUEL, remStack);
            } else {
                Containers.dropItemStack(level, pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5, remStack);
            }
        }
    }

    public static void serverTick(ServerLevel level, BlockPos pos, BlockState state, PolymerCentrifugeBlockEntity be) {
        boolean blockActive = state.getValue(PolymerCentrifugeBlock.ACTIVE);

        // Zero-allocation idle fast-path
        if (be.burnTime <= 0
                && be.progress <= 0
                && be.rpm <= 0
                && !be.poweredByEnergyLastTick
                && !blockActive
                && !be.recipeCacheDirty
                && !be.fluidContainerCheckDirty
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

        if (be.fluidContainerCheckDirty) {
            be.fluidContainerCheckDirty = false;
            if (be.tryProcessInternalFluidContainers()) {
                dirtyForSave = true;
            }
        }

        if (be.burnTime > 0) {
            be.burnTime--;
            if (be.burnTime == 0 || (be.burnTime % 20) == 0) {
                dirtyForSave = true;
            }
        }

        ResolvedCentrifugeRecipe recipe = be.getOrResolveRecipe(level);
        boolean activelyWorking = false;

        if (recipe != null && be.canAcceptAllOutputs(recipe)) {
            if (be.maxProgress != recipe.processTimeTicks()) {
                be.maxProgress = recipe.processTimeTicks();
                dirtyForSave = true;
            }

            boolean powered = be.burnTime > 0;
            if (!powered) {
                int feCost = recipe.fePerTick();
                int storedFe = be.energyStorage.getAmountAsInt();
                if (PolymerCentrifugeLogic.shouldConsumeFe(be.burnTime, storedFe, feCost)) {
                    be.energyStorage.set(storedFe - feCost);
                    be.poweredByEnergyLastTick = true;
                    powered = true;
                } else {
                    ItemStack fuel = be.items.get(PolymerCentrifugeLogic.SLOT_FUEL);
                    int duration = PolymerCentrifugeLogic.clampBurnTime(be.getBurnDuration(level, fuel));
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
                activelyWorking = true;
                be.rpm = PolymerCentrifugeLogic.stepRpm(be.rpm, true);
                int step = PolymerCentrifugeLogic.progressStepForRpm(be.rpm, level.getGameTime());
                if (step > 0) {
                    be.progress += step;
                    if (be.progress >= be.maxProgress) {
                        be.completeCraft(level, pos, recipe);
                        be.progress = 0;
                        dirtyForSave = true;
                    } else if ((be.progress % 20) == 0) {
                        dirtyForSave = true;
                    }
                }
            } else {
                be.rpm = PolymerCentrifugeLogic.stepRpm(be.rpm, false);
                if (be.progress > 0) {
                    be.progress = Math.max(0, be.progress - 1);
                    if (be.progress == 0) {
                        dirtyForSave = true;
                    }
                }
            }
        } else {
            be.rpm = PolymerCentrifugeLogic.stepRpm(be.rpm, false);
            if (be.progress > 0) {
                be.progress = 0;
                dirtyForSave = true;
            }
        }

        boolean isActive = activelyWorking || be.rpm >= PolymerCentrifugeLogic.OPERATING_RPM / 2;
        BlockState currentState = state;
        if (blockActive != isActive) {
            currentState = state.setValue(PolymerCentrifugeBlock.ACTIVE, isActive);
            level.setBlock(pos, currentState, Block.UPDATE_ALL);
            dirtyForSave = true;
        }

        int rpmBucket = be.rpm / RPM_SYNC_BUCKET;
        if (rpmBucket != be.lastSyncedRpmBucket) {
            be.lastSyncedRpmBucket = rpmBucket;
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
        output.putInt("rpm", this.rpm);
        this.inputTank.serialize(output.child("input_tank"));
        this.outputTank.serialize(output.child("output_tank"));
        this.energyStorage.serialize(output.child("energy"));
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        this.items = NonNullList.withSize(this.getContainerSize(), ItemStack.EMPTY);
        ContainerHelper.loadAllItems(input, this.items);

        this.maxProgress = PolymerCentrifugeLogic.clampProcessTime(
                input.getIntOr("max_progress", PolymerCentrifugeLogic.DEFAULT_PROCESS_TIME));
        this.progress = PolymerCentrifugeLogic.clampProgress(input.getIntOr("progress", 0), this.maxProgress);
        this.burnTime = PolymerCentrifugeLogic.clampBurnTime(input.getIntOr("burn_time", 0));
        this.burnDuration = PolymerCentrifugeLogic.clampBurnDuration(
                input.getIntOr("burn_duration", 0), this.burnTime);
        this.rpm = PolymerCentrifugeLogic.clampRpm(input.getIntOr("rpm", 0));
        this.lastSyncedRpmBucket = this.rpm / RPM_SYNC_BUCKET;

        deserializeTank(input.child("input_tank"), this.inputTank, PolymerCentrifugeLogic.INPUT_TANK_CAPACITY_MB);
        deserializeTank(input.child("output_tank"), this.outputTank, PolymerCentrifugeLogic.OUTPUT_TANK_CAPACITY_MB);

        Optional<ValueInput> energyIn = input.child("energy");
        if (energyIn.isPresent()) {
            this.energyStorage.deserialize(energyIn.get());
            int clamped = PolymerCentrifugeLogic.clampEnergy(this.energyStorage.getAmountAsInt());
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
        this.fluidContainerCheckDirty = true;
    }

    private static void deserializeTank(
            Optional<ValueInput> tankInput,
            FluidStacksResourceHandler tank,
            int capacityMb
    ) {
        if (tankInput.isPresent()) {
            tank.deserialize(tankInput.get());
            FluidResource stored = tank.getResource(0);
            int amount = tank.getAmountAsInt(0);
            int clamped = PolymerCentrifugeLogic.clampFluid(amount, capacityMb);
            if (stored.isEmpty() || clamped <= 0 || !isAcceptedInputFluid(stored.getFluid())) {
                tank.set(0, FluidResource.EMPTY, 0);
            } else if (clamped != amount) {
                tank.set(0, stored, clamped);
            }
        } else {
            tank.set(0, FluidResource.EMPTY, 0);
        }
    }

    private void invalidateSlotCache(int slot) {
        if (slot == PolymerCentrifugeLogic.SLOT_ITEM_INPUT) {
            recipeCacheDirty = true;
            fluidContainerCheckDirty = true;
        } else if (slot == PolymerCentrifugeLogic.SLOT_FLUID_OUT_CONTAINER) {
            fluidContainerCheckDirty = true;
        }
    }

    @Override
    protected Component getDefaultName() {
        return Component.translatable("container.latexcraft.polymer_centrifuge");
    }

    @Override
    protected NonNullList<ItemStack> getItems() {
        return this.items;
    }

    @Override
    protected void setItems(NonNullList<ItemStack> items) {
        this.items = items;
        this.recipeCacheDirty = true;
        this.fluidContainerCheckDirty = true;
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
        this.fluidContainerCheckDirty = true;
    }

    @Override
    public int getContainerSize() {
        return PolymerCentrifugeLogic.SLOT_COUNT;
    }

    @Override
    public boolean canPlaceItem(int slot, ItemStack stack) {
        return switch (slot) {
            case PolymerCentrifugeLogic.SLOT_PRIMARY_OUTPUT, PolymerCentrifugeLogic.SLOT_BYPRODUCT_OUTPUT -> false;
            case PolymerCentrifugeLogic.SLOT_FUEL -> stack.has(DataComponents.COOKING_FUEL);
            case PolymerCentrifugeLogic.SLOT_FLUID_OUT_CONTAINER ->
                    stack.is(Items.BUCKET) || stack.is(Items.GLASS_BOTTLE);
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
        if (index == PolymerCentrifugeLogic.SLOT_PRIMARY_OUTPUT
                || index == PolymerCentrifugeLogic.SLOT_BYPRODUCT_OUTPUT) {
            return true;
        }
        if (index == PolymerCentrifugeLogic.SLOT_FLUID_OUT_CONTAINER) {
            return !stack.is(Items.BUCKET) && !stack.is(Items.GLASS_BOTTLE);
        }
        return (index == PolymerCentrifugeLogic.SLOT_FUEL && stack.is(Items.BUCKET))
                || (index == PolymerCentrifugeLogic.SLOT_ITEM_INPUT
                        && (stack.is(Items.BUCKET) || stack.is(Items.GLASS_BOTTLE)));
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
        return new PolymerCentrifugeMenu(containerId, playerInventory, this, this.dataAccess);
    }
}
