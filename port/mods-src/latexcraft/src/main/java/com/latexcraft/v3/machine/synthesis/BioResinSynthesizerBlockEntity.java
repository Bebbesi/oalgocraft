package com.latexcraft.v3.machine.synthesis;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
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
 * Block entity for the <strong>Bioluminescent Resin Synthesizer</strong>
 * ({@code latexcraft:bio_resin_synthesizer}).
 *
 * <p>Features an 8,000 mB latex fluid reactor tank, 40,000 FE buffer + furnace/glow-catalyst dual
 * power, data-driven {@code latexcraft:bio_synthesis} recipe resolution with built-in fallback,
 * probabilistic secondary byproduct output, lossless 32-bit FE sync, and full NeoForge 26.4 Transfer
 * capabilities.
 */
public final class BioResinSynthesizerBlockEntity extends BaseContainerBlockEntity implements WorldlyContainer {
    private static final int[] SLOTS_TOP = new int[]{
            BioSynthesizerLogic.SLOT_PRIMARY,
            BioSynthesizerLogic.SLOT_SECONDARY
    };
    private static final int[] SLOTS_SIDES = new int[]{
            BioSynthesizerLogic.SLOT_FUEL,
            BioSynthesizerLogic.SLOT_PRIMARY,
            BioSynthesizerLogic.SLOT_SECONDARY
    };
    private static final int[] SLOTS_BOTTOM = new int[]{
            BioSynthesizerLogic.SLOT_OUTPUT,
            BioSynthesizerLogic.SLOT_BYPRODUCT
    };

    private static final int ENERGY_SAVE_DELTA = 600;
    private static final int DIRECTION_COUNT = Direction.values().length;
    private static final Comparator<RecipeHolder<BioSynthesisRecipe>> BY_FLUID_COST =
            Comparator.comparingInt(h -> h.value().fluidAmount());

    private NonNullList<ItemStack> items = NonNullList.withSize(BioSynthesizerLogic.SLOT_COUNT, ItemStack.EMPTY);
    private int progress;
    private int maxProgress = BioSynthesizerLogic.DEFAULT_PROCESSING_TIME;
    private int burnTime;
    private int burnDuration;
    private boolean poweredByEnergyLastTick;

    private int lastSavedEnergy;
    private boolean energyDirty;

    private @Nullable ResolvedBioRecipe cachedRecipe;
    private @Nullable Object lastRecipeAccess;
    private boolean recipeCacheDirty = true;

    private @Nullable ResourceHandler<ItemResource> unsidedItemHandler;
    private final @Nullable ResourceHandler<ItemResource>[] sidedItemHandlers = createSidedArray();

    private final FluidStacksResourceHandler fluidTank =
            new FluidStacksResourceHandler(1, BioSynthesizerLogic.TANK_CAPACITY_MB) {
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
                    setChanged();
                    if (level != null && !level.isClientSide()) {
                        BlockState state = getBlockState();
                        level.sendBlockUpdated(worldPosition, state, state, Block.UPDATE_CLIENTS);
                    }
                }
            };

    private final SimpleEnergyHandler energyStorage = new SimpleEnergyHandler(
            BioSynthesizerLogic.ENERGY_CAPACITY_FE,
            BioSynthesizerLogic.ENERGY_MAX_RECEIVE_FE,
            0
    ) {
        @Override
        protected void onEnergyChanged(int previousEnergy) {
            int current = getAmountAsInt();
            boolean boundary = (current == 0 && previousEnergy > 0)
                    || (current == BioSynthesizerLogic.ENERGY_CAPACITY_FE
                            && previousEnergy < BioSynthesizerLogic.ENERGY_CAPACITY_FE)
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
                case BioSynthesizerLogic.DATA_PROGRESS -> progress;
                case BioSynthesizerLogic.DATA_MAX_PROGRESS -> maxProgress;
                case BioSynthesizerLogic.DATA_BURN_TIME -> burnTime;
                case BioSynthesizerLogic.DATA_BURN_DURATION -> burnDuration;
                case BioSynthesizerLogic.DATA_FLUID_AMOUNT -> getFluidAmountMb();
                case BioSynthesizerLogic.DATA_FLUID_CAPACITY -> BioSynthesizerLogic.TANK_CAPACITY_MB;
                case BioSynthesizerLogic.DATA_ENERGY_LO -> SynthesisMath.packLow16(energyStorage.getAmountAsInt());
                case BioSynthesizerLogic.DATA_ENERGY_HI -> SynthesisMath.packHigh16(energyStorage.getAmountAsInt());
                case BioSynthesizerLogic.DATA_ENERGY_CAP_LO ->
                        SynthesisMath.packLow16(energyStorage.getCapacityAsInt());
                case BioSynthesizerLogic.DATA_ENERGY_CAP_HI ->
                        SynthesisMath.packHigh16(energyStorage.getCapacityAsInt());
                default -> 0;
            };
        }

        @Override
        public void set(int index, int value) {
            switch (index) {
                case BioSynthesizerLogic.DATA_MAX_PROGRESS ->
                        maxProgress = SynthesisMath.clampTicks(value, BioSynthesizerLogic.DEFAULT_PROCESSING_TIME);
                case BioSynthesizerLogic.DATA_PROGRESS -> progress = SynthesisMath.clampProgress(value, maxProgress);
                case BioSynthesizerLogic.DATA_BURN_TIME -> burnTime = SynthesisMath.clampBurnTime(value);
                case BioSynthesizerLogic.DATA_BURN_DURATION ->
                        burnDuration = SynthesisMath.clampBurnDuration(value, burnTime);
                default -> {}
            }
        }

        @Override
        public int getCount() {
            return BioSynthesizerLogic.DATA_COUNT;
        }
    };

    public BioResinSynthesizerBlockEntity(BlockPos pos, BlockState state) {
        super(ModSynthesisMachinesV3.BIO_RESIN_SYNTHESIZER_BE.get(), pos, state);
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

    public int getEnergyStored() {
        return energyStorage.getAmountAsInt();
    }

    public boolean tryInsertBottleLatex() {
        Optional<Fluid> latexFluid = IndustrialForegoingCompat.getPreferredLatexFluid();
        if (latexFluid.isEmpty()) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int inserted = fluidTank.insert(
                    0, FluidResource.of(latexFluid.get()), BioSynthesizerLogic.BOTTLE_LATEX_MB, tx);
            if (inserted == BioSynthesizerLogic.BOTTLE_LATEX_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    public boolean tryExtractBottleLatex() {
        FluidResource current = fluidTank.getResource(0);
        if (current.isEmpty() || getFluidAmountMb() < BioSynthesizerLogic.BOTTLE_LATEX_MB) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int extracted = fluidTank.extract(0, current, BioSynthesizerLogic.BOTTLE_LATEX_MB, tx);
            if (extracted == BioSynthesizerLogic.BOTTLE_LATEX_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    private record ResolvedBioRecipe(
            ItemStack output,
            ItemStack byproduct,
            float byproductChance,
            boolean consumeSecondary,
            int fluidCostMb,
            int processingTimeTicks
    ) {}

    private @Nullable ResolvedBioRecipe getOrResolveActiveRecipe(ServerLevel level) {
        Object access = level.recipeAccess();
        if (!recipeCacheDirty && lastRecipeAccess == access) {
            return cachedRecipe;
        }
        lastRecipeAccess = access;
        recipeCacheDirty = false;
        cachedRecipe = resolveActiveRecipeUncached(level);
        return cachedRecipe;
    }

    private @Nullable ResolvedBioRecipe resolveActiveRecipeUncached(ServerLevel level) {
        ItemStack primary = items.get(BioSynthesizerLogic.SLOT_PRIMARY);
        if (primary.isEmpty()) {
            return null;
        }
        ItemStack secondary = items.get(BioSynthesizerLogic.SLOT_SECONDARY);
        int fluidMb = getFluidAmountMb();
        FluidStack fluid = fluidMb > 0 ? getFluidStack() : FluidStack.EMPTY;

        BioSynthesisRecipeInput recipeInput = new BioSynthesisRecipeInput(primary, secondary, fluid);
        Optional<RecipeHolder<BioSynthesisRecipe>> jsonMatch = level.recipeAccess()
                .recipeMap()
                .getRecipesFor(ModSynthesisMachinesV3.BIO_SYNTHESIS_RECIPE_TYPE.get(), recipeInput, level)
                .max(BY_FLUID_COST);
        if (jsonMatch.isPresent()) {
            BioSynthesisRecipe recipe = jsonMatch.get().value();
            ItemStack out = recipe.assemble(recipeInput);
            if (!out.isEmpty()) {
                ItemStack byp = recipe.byproduct().map(ItemStackTemplate::create).orElse(ItemStack.EMPTY);
                return new ResolvedBioRecipe(
                        out,
                        byp,
                        recipe.byproductChance(),
                        recipe.secondary().isPresent(),
                        recipe.fluidAmount(),
                        recipe.processingTime()
                );
            }
        }

        // Built-in standalone fallback table
        String primaryId = BuiltInRegistries.ITEM.getKey(primary.getItem()).toString();
        String secondaryId = secondary.isEmpty() ? null : BuiltInRegistries.ITEM.getKey(secondary.getItem()).toString();
        int validFluid = (!fluid.isEmpty() && IndustrialForegoingCompat.isLatexFluid(fluid)) ? fluid.getAmount() : 0;

        Optional<BioSynthesizerLogic.RecipeSpec> builtin =
                BioSynthesizerLogic.resolveBuiltinRecipe(primaryId, secondaryId, validFluid);
        if (builtin.isPresent()) {
            BioSynthesizerLogic.RecipeSpec spec = builtin.get();
            Optional<Item> outItem = BuiltInRegistries.ITEM.getOptional(Identifier.parse(spec.outputId()));
            if (outItem.isPresent()) {
                ItemStack bypStack = ItemStack.EMPTY;
                if (spec.hasByproduct()) {
                    Optional<Item> bypItem = BuiltInRegistries.ITEM.getOptional(Identifier.parse(spec.byproductId()));
                    if (bypItem.isPresent()) {
                        bypStack = new ItemStack(bypItem.get(), spec.byproductCount());
                    }
                }
                return new ResolvedBioRecipe(
                        new ItemStack(outItem.get(), spec.outputCount()),
                        bypStack,
                        spec.byproductChance(),
                        spec.requiresSecondary(),
                        spec.fluidCostMb(),
                        spec.processingTimeTicks()
                );
            }
        }
        return null;
    }

    private boolean canAcceptStack(int slot, ItemStack stack) {
        if (stack.isEmpty()) {
            return true;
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

    private void completeSynthesis(ServerLevel level, BlockPos pos, ResolvedBioRecipe recipe) {
        ItemStack primary = items.get(BioSynthesizerLogic.SLOT_PRIMARY);
        ItemStackTemplate primaryRem = primary.getCraftingRemainder();
        primary.shrink(1);
        if (primaryRem != null) {
            ItemStack rem = primaryRem.create();
            if (primary.isEmpty()) {
                items.set(BioSynthesizerLogic.SLOT_PRIMARY, rem);
            } else {
                Containers.dropItemStack(level, pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5, rem);
            }
        }

        if (recipe.consumeSecondary()) {
            ItemStack secondary = items.get(BioSynthesizerLogic.SLOT_SECONDARY);
            ItemStackTemplate secRem = secondary.getCraftingRemainder();
            secondary.shrink(1);
            if (secRem != null) {
                ItemStack rem = secRem.create();
                if (secondary.isEmpty()) {
                    items.set(BioSynthesizerLogic.SLOT_SECONDARY, rem);
                } else {
                    Containers.dropItemStack(level, pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5, rem);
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

        ItemStack outSlot = items.get(BioSynthesizerLogic.SLOT_OUTPUT);
        if (outSlot.isEmpty()) {
            items.set(BioSynthesizerLogic.SLOT_OUTPUT, recipe.output().copy());
        } else {
            outSlot.grow(recipe.output().getCount());
        }

        if (!recipe.byproduct().isEmpty()
                && BioSynthesizerLogic.rollByproduct(recipe.byproductChance(), level.getRandom().nextFloat())
                && canAcceptStack(BioSynthesizerLogic.SLOT_BYPRODUCT, recipe.byproduct())) {
            ItemStack bypSlot = items.get(BioSynthesizerLogic.SLOT_BYPRODUCT);
            if (bypSlot.isEmpty()) {
                items.set(BioSynthesizerLogic.SLOT_BYPRODUCT, recipe.byproduct().copy());
            } else {
                bypSlot.grow(recipe.byproduct().getCount());
            }
        }

        recipeCacheDirty = true;
    }

    private int getFuelDuration(ServerLevel level, ItemStack fuelStack) {
        if (fuelStack.isEmpty()) {
            return 0;
        }
        int vanillaBurn = ResolvableInt.getFromItem(
                fuelStack,
                DataComponents.COOKING_FUEL,
                CookingFuel::burnTime,
                this.getLootContext(level, fuelStack),
                0
        );
        if (vanillaBurn > 0) {
            return vanillaBurn;
        }
        String itemId = BuiltInRegistries.ITEM.getKey(fuelStack.getItem()).toString();
        return BioSynthesizerLogic.getBioFuelDuration(itemId);
    }

    private void consumeFuelItem(ServerLevel level, BlockPos pos, ItemStack fuel) {
        ItemStackTemplate remainder = fuel.getCraftingRemainder();
        fuel.shrink(1);
        if (remainder != null) {
            ItemStack remStack = remainder.create();
            if (fuel.isEmpty()) {
                items.set(BioSynthesizerLogic.SLOT_FUEL, remStack);
            } else {
                Containers.dropItemStack(level, pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5, remStack);
            }
        }
    }

    public static void serverTick(
            ServerLevel level, BlockPos pos, BlockState state, BioResinSynthesizerBlockEntity be
    ) {
        boolean blockLit = state.getValue(BioResinSynthesizerBlock.LIT);
        if (be.burnTime <= 0
                && be.progress <= 0
                && !be.poweredByEnergyLastTick
                && !blockLit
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
        boolean wasLit = be.burnTime > 0 || be.poweredByEnergyLastTick;
        be.poweredByEnergyLastTick = false;

        if (be.burnTime > 0) {
            be.burnTime--;
            if (be.burnTime == 0 || (be.burnTime % 20) == 0) {
                dirtyForSave = true;
            }
        }

        ResolvedBioRecipe recipe = be.getOrResolveActiveRecipe(level);
        if (recipe != null && !recipe.output().isEmpty()
                && be.canAcceptStack(BioSynthesizerLogic.SLOT_OUTPUT, recipe.output())) {
            if (be.maxProgress != recipe.processingTimeTicks()) {
                be.maxProgress = recipe.processingTimeTicks();
                dirtyForSave = true;
            }

            boolean powered = be.burnTime > 0;
            if (!powered) {
                int storedFe = be.energyStorage.getAmountAsInt();
                if (SynthesisMath.shouldConsumeFe(be.burnTime, storedFe, BioSynthesizerLogic.FE_PER_TICK)) {
                    be.energyStorage.set(storedFe - BioSynthesizerLogic.FE_PER_TICK);
                    be.poweredByEnergyLastTick = true;
                    powered = true;
                } else {
                    ItemStack fuel = be.items.get(BioSynthesizerLogic.SLOT_FUEL);
                    int duration = SynthesisMath.clampBurnTime(be.getFuelDuration(level, fuel));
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
                    be.completeSynthesis(level, pos, recipe);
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
            currentState = state.setValue(BioResinSynthesizerBlock.LIT, isLit);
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
        this.fluidTank.serialize(output.child("fluid_tank"));
        this.energyStorage.serialize(output.child("energy"));
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        this.items = NonNullList.withSize(this.getContainerSize(), ItemStack.EMPTY);
        ContainerHelper.loadAllItems(input, this.items);

        this.maxProgress = SynthesisMath.clampTicks(
                input.getIntOr("max_progress", BioSynthesizerLogic.DEFAULT_PROCESSING_TIME),
                BioSynthesizerLogic.DEFAULT_PROCESSING_TIME
        );
        this.progress = SynthesisMath.clampProgress(input.getIntOr("progress", 0), this.maxProgress);
        this.burnTime = SynthesisMath.clampBurnTime(input.getIntOr("burn_time", 0));
        this.burnDuration = SynthesisMath.clampBurnDuration(input.getIntOr("burn_duration", 0), this.burnTime);

        Optional<ValueInput> fluidInput = input.child("fluid_tank");
        if (fluidInput.isPresent()) {
            this.fluidTank.deserialize(fluidInput.get());
            FluidResource stored = this.fluidTank.getResource(0);
            int amount = this.fluidTank.getAmountAsInt(0);
            int clamped = SynthesisMath.clampFluid(amount, BioSynthesizerLogic.TANK_CAPACITY_MB);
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
            int clamped = SynthesisMath.clampEnergy(raw, BioSynthesizerLogic.ENERGY_CAPACITY_FE);
            if (clamped != raw) {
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

    @Override
    protected Component getDefaultName() {
        return Component.translatable("container.latexcraft.bio_resin_synthesizer");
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
        if (!removed.isEmpty() && (slot == BioSynthesizerLogic.SLOT_PRIMARY || slot == BioSynthesizerLogic.SLOT_SECONDARY)) {
            recipeCacheDirty = true;
        }
        return removed;
    }

    @Override
    public ItemStack removeItemNoUpdate(int slot) {
        ItemStack removed = super.removeItemNoUpdate(slot);
        if (!removed.isEmpty() && (slot == BioSynthesizerLogic.SLOT_PRIMARY || slot == BioSynthesizerLogic.SLOT_SECONDARY)) {
            recipeCacheDirty = true;
        }
        return removed;
    }

    @Override
    public void setItem(int slot, ItemStack stack, boolean insideTransaction) {
        super.setItem(slot, stack, insideTransaction);
        if (slot == BioSynthesizerLogic.SLOT_PRIMARY || slot == BioSynthesizerLogic.SLOT_SECONDARY) {
            recipeCacheDirty = true;
        }
    }

    @Override
    public void clearContent() {
        super.clearContent();
        this.recipeCacheDirty = true;
    }

    @Override
    public int getContainerSize() {
        return BioSynthesizerLogic.SLOT_COUNT;
    }

    @Override
    public boolean canPlaceItem(int slot, ItemStack stack) {
        return switch (slot) {
            case BioSynthesizerLogic.SLOT_OUTPUT, BioSynthesizerLogic.SLOT_BYPRODUCT -> false;
            case BioSynthesizerLogic.SLOT_FUEL -> BioResinSynthesizerMenu.isBioFuelOrVanillaFuel(stack);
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
        return index == BioSynthesizerLogic.SLOT_OUTPUT
                || index == BioSynthesizerLogic.SLOT_BYPRODUCT
                || (index == BioSynthesizerLogic.SLOT_FUEL && stack.is(Items.BUCKET));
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
        return new BioResinSynthesizerMenu(containerId, playerInventory, this, this.dataAccess);
    }
}
