package com.latexcraft.v3.machine.foundry;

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
 * Block entity for the <strong>Molten Latex Foundry</strong> ({@code latexcraft:molten_latex_foundry}).
 *
 * <p>Smelts and alloys obsidian-quartz, ferro-polymer, chrome-ferrite, vulcanite, rubber-steel,
 * and dimension minerals inside an 8,000 mB Molten Black Latex Lava crucible reservoir.
 *
 * <p>Supports three heat sources:
 * <ol>
 *   <li>Standard furnace fuel items ({@link DataComponents#COOKING_FUEL}) in the fuel slot</li>
 *   <li>Optional induction FE power ({@code 30,000 FE} buffer, {@code 40 FE/t})</li>
 *   <li>Molten Black Latex Lava self-heating ({@code 100 mB -> 400 burn ticks}, strictly reserving
 *       sufficient molten fluid for the active alloying recipe!)</li>
 * </ol>
 */
public final class MoltenFoundryBlockEntity extends BaseContainerBlockEntity implements WorldlyContainer {
    private static final int[] SLOTS_TOP = new int[]{
            MoltenFoundryLogic.SLOT_PRIMARY,
            MoltenFoundryLogic.SLOT_SECONDARY
    };
    private static final int[] SLOTS_SIDES = new int[]{
            MoltenFoundryLogic.SLOT_FUEL,
            MoltenFoundryLogic.SLOT_PRIMARY,
            MoltenFoundryLogic.SLOT_SECONDARY
    };
    private static final int[] SLOTS_BOTTOM = new int[]{
            MoltenFoundryLogic.SLOT_OUTPUT,
            MoltenFoundryLogic.SLOT_FUEL
    };

    private static final int ENERGY_SAVE_DELTA_THRESHOLD = 400;
    private static final int DIRECTION_COUNT = Direction.values().length;
    private static final Comparator<RecipeHolder<MoltenAlloyingRecipe>> BY_FLUID_AMOUNT =
            Comparator.comparingInt(h -> h.value().fluidAmount());

    private NonNullList<ItemStack> items = NonNullList.withSize(MoltenFoundryLogic.SLOT_COUNT, ItemStack.EMPTY);
    private int progress;
    private int maxProgress = MoltenFoundryLogic.DEFAULT_COOK_TIME;
    private int burnTime;
    private int burnDuration;
    private int heat = MoltenFoundryLogic.AMBIENT_HEAT;
    private boolean poweredByEnergyLastTick;

    private int lastSavedEnergy;
    private boolean energyDirty;

    private @Nullable ResolvedAlloyRecipe cachedRecipe;
    private @Nullable Object lastRecipeAccess;
    private boolean recipeCacheDirty = true;
    private boolean fuelContainerCheckDirty = true;

    private @Nullable ResourceHandler<ItemResource> unsidedItemHandler;
    private final @Nullable ResourceHandler<ItemResource>[] sidedItemHandlers = createSidedHandlerArray();

    private final FluidStacksResourceHandler moltenTank =
            new FluidStacksResourceHandler(1, MoltenFoundryLogic.TANK_CAPACITY_MB) {
                @Override
                public boolean isValid(int index, FluidResource resource) {
                    return ModFoundryLaminatorV3.isMoltenLatexFluid(resource);
                }

                @Override
                public boolean matches(FluidStack stack, FluidResource resource) {
                    if (super.matches(stack, resource)) {
                        return true;
                    }
                    return ModFoundryLaminatorV3.isMoltenLatexFluid(stack)
                            && ModFoundryLaminatorV3.isMoltenLatexFluid(resource);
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
            MoltenFoundryLogic.ENERGY_CAPACITY_FE,
            MoltenFoundryLogic.ENERGY_MAX_RECEIVE_FE,
            0
    ) {
        @Override
        protected void onEnergyChanged(int previousEnergy) {
            int current = getAmountAsInt();
            boolean boundary = (current == 0 && previousEnergy > 0)
                    || (current == MoltenFoundryLogic.ENERGY_CAPACITY_FE && previousEnergy < MoltenFoundryLogic.ENERGY_CAPACITY_FE)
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
                case MoltenFoundryLogic.DATA_PROGRESS -> progress;
                case MoltenFoundryLogic.DATA_MAX_PROGRESS -> maxProgress;
                case MoltenFoundryLogic.DATA_BURN_TIME -> burnTime;
                case MoltenFoundryLogic.DATA_BURN_DURATION -> burnDuration;
                case MoltenFoundryLogic.DATA_FLUID_AMOUNT -> getFluidAmountMb();
                case MoltenFoundryLogic.DATA_FLUID_CAPACITY -> MoltenFoundryLogic.TANK_CAPACITY_MB;
                case MoltenFoundryLogic.DATA_ENERGY -> energyStorage.getAmountAsInt();
                case MoltenFoundryLogic.DATA_ENERGY_CAPACITY -> energyStorage.getCapacityAsInt();
                case MoltenFoundryLogic.DATA_HEAT -> heat;
                case MoltenFoundryLogic.DATA_MAX_HEAT -> MoltenFoundryLogic.MAX_HEAT;
                default -> 0;
            };
        }

        @Override
        public void set(int index, int value) {
            switch (index) {
                case MoltenFoundryLogic.DATA_MAX_PROGRESS -> maxProgress = MoltenFoundryLogic.clampCookTime(value);
                case MoltenFoundryLogic.DATA_PROGRESS -> progress = MoltenFoundryLogic.clampProgress(value, maxProgress);
                case MoltenFoundryLogic.DATA_BURN_TIME -> burnTime = MoltenFoundryLogic.clampBurnTime(value);
                case MoltenFoundryLogic.DATA_BURN_DURATION -> burnDuration = MoltenFoundryLogic.clampBurnDuration(value, burnTime);
                case MoltenFoundryLogic.DATA_ENERGY -> energyStorage.set(
                        MoltenFoundryLogic.clampEnergy(value, MoltenFoundryLogic.ENERGY_CAPACITY_FE));
                case MoltenFoundryLogic.DATA_HEAT -> heat = MoltenFoundryLogic.clampHeat(value);
                default -> {}
            }
        }

        @Override
        public int getCount() {
            return MoltenFoundryLogic.DATA_COUNT;
        }
    };

    public MoltenFoundryBlockEntity(BlockPos pos, BlockState state) {
        super(ModFoundryLaminatorV3.MOLTEN_LATEX_FOUNDRY_BE.get(), pos, state);
    }

    @SuppressWarnings("unchecked")
    private static @Nullable ResourceHandler<ItemResource>[] createSidedHandlerArray() {
        return (ResourceHandler<ItemResource>[]) new ResourceHandler<?>[DIRECTION_COUNT];
    }

    public ResourceHandler<FluidResource> getMoltenTank() {
        return moltenTank;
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
        return FluidUtil.getStack(moltenTank, 0);
    }

    public int getFluidAmountMb() {
        return moltenTank.getAmountAsInt(0);
    }

    public int getEnergyStored() {
        return energyStorage.getAmountAsInt();
    }

    public int getCrucibleHeat() {
        return heat;
    }

    public ContainerData getDataAccess() {
        return dataAccess;
    }

    private void invalidateSlotCache(int slot) {
        if (slot == MoltenFoundryLogic.SLOT_PRIMARY || slot == MoltenFoundryLogic.SLOT_SECONDARY) {
            recipeCacheDirty = true;
        } else if (slot == MoltenFoundryLogic.SLOT_FUEL) {
            fuelContainerCheckDirty = true;
        }
    }

    /** Inserts 1,000 mB of Molten Black Latex Lava into the crucible reservoir. */
    public boolean tryInsertMoltenBucket(Fluid fluid) {
        if (!ModFoundryLaminatorV3.isMoltenLatexFluid(fluid)) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int inserted = moltenTank.insert(0, FluidResource.of(fluid), MoltenFoundryLogic.BUCKET_VOLUME_MB, tx);
            if (inserted == MoltenFoundryLogic.BUCKET_VOLUME_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    /** Extracts 1,000 mB of Molten Black Latex Lava from the crucible reservoir. */
    public boolean tryExtractMoltenBucket() {
        FluidResource current = moltenTank.getResource(0);
        if (current.isEmpty() || getFluidAmountMb() < MoltenFoundryLogic.BUCKET_VOLUME_MB) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int extracted = moltenTank.extract(0, current, MoltenFoundryLogic.BUCKET_VOLUME_MB, tx);
            if (extracted == MoltenFoundryLogic.BUCKET_VOLUME_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    private boolean tryDrainMoltenContainerInFuelSlot() {
        ItemStack fuel = items.get(MoltenFoundryLogic.SLOT_FUEL);
        if (fuel.isEmpty() || fuel.getCount() != 1) {
            return false;
        }
        int freeSpace = MoltenFoundryLogic.TANK_CAPACITY_MB - getFluidAmountMb();
        if (freeSpace <= 0) {
            return false;
        }

        // 1. NeoForge 26.4 Fluid Item capability (portable drums/tanks drain cleanly in place)
        ItemAccess slotAccess = ItemAccess.forHandlerIndex(getItemHandler(null), MoltenFoundryLogic.SLOT_FUEL);
        ResourceHandler<FluidResource> itemFluids = slotAccess.getCapability(Capabilities.Fluid.ITEM);
        if (itemFluids != null) {
            try (Transaction tx = Transaction.openRoot()) {
                int moved = ResourceHandlerUtil.move(
                        itemFluids,
                        moltenTank,
                        ModFoundryLaminatorV3::isMoltenLatexFluid,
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

        // 2. Direct molten_latex_bucket intake fallback
        if (!(fuel.getItem() instanceof BucketItem bucketItem)) {
            return false;
        }
        Fluid content = bucketItem.getContent();
        if (!ModFoundryLaminatorV3.isMoltenLatexFluid(content) || freeSpace < MoltenFoundryLogic.BUCKET_VOLUME_MB) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int inserted = moltenTank.insert(0, FluidResource.of(content), MoltenFoundryLogic.BUCKET_VOLUME_MB, tx);
            if (inserted == MoltenFoundryLogic.BUCKET_VOLUME_MB) {
                tx.commit();
                ItemStackTemplate remainder = fuel.getCraftingRemainder();
                items.set(
                        MoltenFoundryLogic.SLOT_FUEL,
                        remainder != null ? remainder.create() : new ItemStack(Items.BUCKET)
                );
                recipeCacheDirty = true;
                return true;
            }
        }
        return false;
    }

    private record ResolvedAlloyRecipe(
            ItemStack output,
            boolean consumeSlot0,
            boolean consumeSlot1,
            int fluidCostMb,
            int cookTimeTicks
    ) {}

    private @Nullable ResolvedAlloyRecipe getOrResolveActiveRecipe(ServerLevel level) {
        Object currentRecipeAccess = level.recipeAccess();
        if (!recipeCacheDirty && lastRecipeAccess == currentRecipeAccess) {
            return cachedRecipe;
        }
        lastRecipeAccess = currentRecipeAccess;
        recipeCacheDirty = false;
        cachedRecipe = resolveActiveRecipeUncached(level);
        return cachedRecipe;
    }

    private @Nullable ResolvedAlloyRecipe resolveActiveRecipeUncached(ServerLevel level) {
        ItemStack s0 = items.get(MoltenFoundryLogic.SLOT_PRIMARY);
        ItemStack s1 = items.get(MoltenFoundryLogic.SLOT_SECONDARY);
        if (s0.isEmpty() && s1.isEmpty()) {
            return null;
        }
        int fluidMb = getFluidAmountMb();
        FluidStack fluid = fluidMb > 0 ? getFluidStack() : FluidStack.EMPTY;

        // 1. Data-driven latexcraft:molten_alloying JSON recipes first
        MoltenAlloyingRecipeInput input = new MoltenAlloyingRecipeInput(s0, s1, fluid);
        Optional<RecipeHolder<MoltenAlloyingRecipe>> jsonMatch = level.recipeAccess()
                .recipeMap()
                .getRecipesFor(ModFoundryLaminatorV3.MOLTEN_ALLOYING_RECIPE_TYPE.get(), input, level)
                .max(BY_FLUID_AMOUNT);
        if (jsonMatch.isPresent()) {
            MoltenAlloyingRecipe recipe = jsonMatch.get().value();
            ItemStack assembled = recipe.assemble(input);
            if (!assembled.isEmpty()) {
                boolean hasSec = recipe.secondary().isPresent();
                boolean swapped = recipe.isSwappedMatch(input);
                boolean consume0 = hasSec || !swapped;
                boolean consume1 = hasSec || swapped;
                return new ResolvedAlloyRecipe(
                        assembled,
                        consume0,
                        consume1,
                        recipe.fluidAmount(),
                        recipe.cookingTime()
                );
            }
        }

        // 2. Built-in fallback table
        String id0 = s0.isEmpty() ? null : BuiltInRegistries.ITEM.getKey(s0.getItem()).toString();
        String id1 = s1.isEmpty() ? null : BuiltInRegistries.ITEM.getKey(s1.getItem()).toString();
        int validMb = fluid.isEmpty() || !ModFoundryLaminatorV3.isMoltenLatexFluid(fluid) ? 0 : fluid.getAmount();

        Optional<MoltenFoundryLogic.AlloyRecipeSpec> builtin =
                MoltenFoundryLogic.resolveBuiltinRecipe(id0, id1, validMb);
        if (builtin.isPresent()) {
            MoltenFoundryLogic.AlloyRecipeSpec spec = builtin.get();
            Optional<Item> outItem = BuiltInRegistries.ITEM.getOptional(Identifier.parse(spec.outputId()));
            if (outItem.isPresent()) {
                boolean swapped = spec.isSwappedMatch(id0, id1);
                boolean consume0 = spec.hasSecondary() || !swapped;
                boolean consume1 = spec.hasSecondary() || swapped;
                return new ResolvedAlloyRecipe(
                        new ItemStack(outItem.get(), spec.outputCount()),
                        consume0,
                        consume1,
                        spec.fluidCostMb(),
                        MoltenFoundryLogic.clampCookTime(spec.cookTimeTicks())
                );
            }
        }

        return null;
    }

    private boolean canAcceptOutput(ItemStack result) {
        if (result.isEmpty()) {
            return false;
        }
        ItemStack current = items.get(MoltenFoundryLogic.SLOT_OUTPUT);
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

    private void completeCraft(ServerLevel level, BlockPos pos, ResolvedAlloyRecipe recipe) {
        if (recipe.consumeSlot0()) {
            shrinkSlotPreservingRemainder(level, pos, MoltenFoundryLogic.SLOT_PRIMARY);
        }
        if (recipe.consumeSlot1()) {
            shrinkSlotPreservingRemainder(level, pos, MoltenFoundryLogic.SLOT_SECONDARY);
        }
        if (recipe.fluidCostMb() > 0) {
            FluidResource current = moltenTank.getResource(0);
            if (!current.isEmpty()) {
                try (Transaction tx = Transaction.openRoot()) {
                    moltenTank.extract(0, current, recipe.fluidCostMb(), tx);
                    tx.commit();
                }
            }
        }

        ItemStack outSlot = items.get(MoltenFoundryLogic.SLOT_OUTPUT);
        if (outSlot.isEmpty()) {
            items.set(MoltenFoundryLogic.SLOT_OUTPUT, recipe.output().copy());
        } else {
            outSlot.grow(recipe.output().getCount());
        }
        recipeCacheDirty = true;
    }

    private boolean tryBurnMoltenLatexFuel(int recipeFluidCostMb) {
        if (!MoltenFoundryLogic.canBurnMoltenLatexAsFuel(getFluidAmountMb(), recipeFluidCostMb)) {
            return false;
        }
        FluidResource current = moltenTank.getResource(0);
        if (current.isEmpty()) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int extracted = moltenTank.extract(0, current, MoltenFoundryLogic.MOLTEN_FUEL_COST_MB, tx);
            if (extracted == MoltenFoundryLogic.MOLTEN_FUEL_COST_MB) {
                tx.commit();
                this.burnTime = MoltenFoundryLogic.MOLTEN_FUEL_BURN_TICKS;
                this.burnDuration = MoltenFoundryLogic.MOLTEN_FUEL_BURN_TICKS;
                return true;
            }
        }
        return false;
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

    public static void serverTick(ServerLevel level, BlockPos pos, BlockState state, MoltenFoundryBlockEntity be) {
        boolean blockLit = state.getValue(MoltenFoundryBlock.LIT);
        // Zero-allocation idle fast-path
        if (be.burnTime <= 0
                && be.progress <= 0
                && be.heat <= MoltenFoundryLogic.AMBIENT_HEAT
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
            if (be.tryDrainMoltenContainerInFuelSlot()) {
                dirtyForSave = true;
            }
        }

        if (be.burnTime > 0) {
            be.burnTime--;
            if (be.burnTime == 0 || (be.burnTime % 20) == 0) {
                dirtyForSave = true;
            }
        }

        ResolvedAlloyRecipe recipe = be.getOrResolveActiveRecipe(level);
        boolean canWork = recipe != null && be.canAcceptOutput(recipe.output());
        boolean heated = be.burnTime > 0;

        if (canWork) {
            if (be.maxProgress != recipe.cookTimeTicks()) {
                be.maxProgress = recipe.cookTimeTicks();
                dirtyForSave = true;
            }
            if (!heated) {
                int storedFe = be.energyStorage.getAmountAsInt();
                if (MoltenFoundryLogic.shouldConsumeFe(be.burnTime, storedFe, MoltenFoundryLogic.DEFAULT_FE_PER_TICK)) {
                    be.energyStorage.set(storedFe - MoltenFoundryLogic.DEFAULT_FE_PER_TICK);
                    be.poweredByEnergyLastTick = true;
                    heated = true;
                } else {
                    ItemStack fuel = be.items.get(MoltenFoundryLogic.SLOT_FUEL);
                    int duration = MoltenFoundryLogic.clampBurnTime(be.getBurnDuration(level, fuel));
                    if (duration > 0) {
                        be.burnTime = duration;
                        be.burnDuration = duration;
                        be.shrinkSlotPreservingRemainder(level, pos, MoltenFoundryLogic.SLOT_FUEL);
                        heated = true;
                        dirtyForSave = true;
                    } else if (be.tryBurnMoltenLatexFuel(recipe.fluidCostMb())) {
                        heated = true;
                        dirtyForSave = true;
                    }
                }
            }
        }

        int prevHeat = be.heat;
        be.heat = MoltenFoundryLogic.stepCrucibleHeat(be.heat, heated);
        if (be.heat != prevHeat && (be.heat == MoltenFoundryLogic.AMBIENT_HEAT
                || be.heat == MoltenFoundryLogic.MAX_HEAT
                || (be.heat % 40) == 0)) {
            dirtyForSave = true;
        }

        if (canWork && heated && MoltenFoundryLogic.isAtSmeltingTemperature(be.heat)) {
            int step = MoltenFoundryLogic.computeSmeltSpeedStep(be.heat);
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
        } else if (canWork && !heated && be.progress > 0) {
            be.progress = Math.max(0, be.progress - 2);
            if (be.progress == 0) {
                dirtyForSave = true;
            }
        }

        boolean isLit = heated || be.heat >= MoltenFoundryLogic.MIN_SMELT_HEAT;
        BlockState currentState = state;
        if (wasLit != isLit || blockLit != isLit) {
            currentState = state.setValue(MoltenFoundryBlock.LIT, isLit);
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
        output.putInt("crucible_heat", this.heat);
        this.moltenTank.serialize(output.child("molten_tank"));
        this.energyStorage.serialize(output.child("energy"));
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        this.items = NonNullList.withSize(this.getContainerSize(), ItemStack.EMPTY);
        ContainerHelper.loadAllItems(input, this.items);

        this.maxProgress = MoltenFoundryLogic.clampCookTime(
                input.getIntOr("max_progress", MoltenFoundryLogic.DEFAULT_COOK_TIME));
        this.progress = MoltenFoundryLogic.clampProgress(input.getIntOr("progress", 0), this.maxProgress);
        this.burnTime = MoltenFoundryLogic.clampBurnTime(input.getIntOr("burn_time", 0));
        this.burnDuration = MoltenFoundryLogic.clampBurnDuration(
                input.getIntOr("burn_duration", 0), this.burnTime);
        this.heat = MoltenFoundryLogic.clampHeat(
                input.getIntOr("crucible_heat", MoltenFoundryLogic.AMBIENT_HEAT));

        Optional<ValueInput> fluidInput = input.child("molten_tank");
        if (fluidInput.isPresent()) {
            this.moltenTank.deserialize(fluidInput.get());
            FluidResource stored = this.moltenTank.getResource(0);
            int amount = this.moltenTank.getAmountAsInt(0);
            int clamped = MoltenFoundryLogic.clampFluid(amount, MoltenFoundryLogic.TANK_CAPACITY_MB);
            if (stored.isEmpty() || clamped <= 0 || !ModFoundryLaminatorV3.isMoltenLatexFluid(stored)) {
                this.moltenTank.set(0, FluidResource.EMPTY, 0);
            } else if (clamped != amount) {
                this.moltenTank.set(0, stored, clamped);
            }
        } else {
            this.moltenTank.set(0, FluidResource.EMPTY, 0);
        }

        Optional<ValueInput> energyInput = input.child("energy");
        if (energyInput.isPresent()) {
            this.energyStorage.deserialize(energyInput.get());
            int rawEnergy = this.energyStorage.getAmountAsInt();
            int clampedEnergy = MoltenFoundryLogic.clampEnergy(rawEnergy, MoltenFoundryLogic.ENERGY_CAPACITY_FE);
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
        return Component.translatable("container.latexcraft.molten_latex_foundry");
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
        return MoltenFoundryLogic.SLOT_COUNT;
    }

    @Override
    public boolean canPlaceItem(int slot, ItemStack stack) {
        return switch (slot) {
            case MoltenFoundryLogic.SLOT_OUTPUT -> false;
            case MoltenFoundryLogic.SLOT_FUEL -> MoltenFoundryMenu.isFuelOrMoltenContainer(stack);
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
        return index == MoltenFoundryLogic.SLOT_OUTPUT
                || (index == MoltenFoundryLogic.SLOT_FUEL && stack.is(Items.BUCKET));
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
        return new MoltenFoundryMenu(containerId, playerInventory, this, this.dataAccess);
    }
}
