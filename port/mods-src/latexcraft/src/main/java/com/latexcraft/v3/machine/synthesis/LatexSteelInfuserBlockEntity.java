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
 * Block entity for the <strong>Latex-Steel Infusion Chamber</strong>
 * ({@code latexcraft:latex_steel_infuser}).
 *
 * <p>Pressurizes a 12,000 mB liquid latex reservoir ({@code 0..1000 kPa}) using 80,000 FE or
 * furnace fuel to bond weapon blanks, boss cores, and catalysts via {@code latexcraft:latex_infusion}
 * recipes. Peak pressure accelerates forging speed and yields Condensed Rubber Pearl residue on
 * high-volume relic infusions.
 */
public final class LatexSteelInfuserBlockEntity extends BaseContainerBlockEntity implements WorldlyContainer {
    private static final int[] SLOTS_TOP = new int[]{
            InfusionChamberLogic.SLOT_BASE,
            InfusionChamberLogic.SLOT_CORE,
            InfusionChamberLogic.SLOT_CATALYST
    };
    private static final int[] SLOTS_SIDES = new int[]{
            InfusionChamberLogic.SLOT_FUEL,
            InfusionChamberLogic.SLOT_BASE,
            InfusionChamberLogic.SLOT_CORE,
            InfusionChamberLogic.SLOT_CATALYST
    };
    private static final int[] SLOTS_BOTTOM = new int[]{
            InfusionChamberLogic.SLOT_OUTPUT,
            InfusionChamberLogic.SLOT_RESIDUE
    };

    private static final int ENERGY_SAVE_DELTA = 1_000;
    private static final int DIRECTION_COUNT = Direction.values().length;
    private static final Comparator<RecipeHolder<LatexInfusionRecipe>> BY_PRESSURE_AND_FLUID =
            Comparator.comparingInt((RecipeHolder<LatexInfusionRecipe> h) -> h.value().minPressure())
                    .thenComparingInt(h -> h.value().fluidAmount());

    private NonNullList<ItemStack> items = NonNullList.withSize(InfusionChamberLogic.SLOT_COUNT, ItemStack.EMPTY);
    private int progress;
    private int maxProgress = InfusionChamberLogic.DEFAULT_PROCESSING_TIME;
    private int burnTime;
    private int burnDuration;
    private int pressureKpa;
    private boolean poweredByEnergyLastTick;

    private int lastSavedEnergy;
    private boolean energyDirty;

    private @Nullable ResolvedInfusionRecipe cachedRecipe;
    private @Nullable Object lastRecipeAccess;
    private boolean recipeCacheDirty = true;

    private @Nullable ResourceHandler<ItemResource> unsidedItemHandler;
    private final @Nullable ResourceHandler<ItemResource>[] sidedItemHandlers = createSidedArray();

    private final FluidStacksResourceHandler fluidTank =
            new FluidStacksResourceHandler(1, InfusionChamberLogic.TANK_CAPACITY_MB) {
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
            InfusionChamberLogic.ENERGY_CAPACITY_FE,
            InfusionChamberLogic.ENERGY_MAX_RECEIVE_FE,
            0
    ) {
        @Override
        protected void onEnergyChanged(int previousEnergy) {
            int current = getAmountAsInt();
            boolean boundary = (current == 0 && previousEnergy > 0)
                    || (current == InfusionChamberLogic.ENERGY_CAPACITY_FE
                            && previousEnergy < InfusionChamberLogic.ENERGY_CAPACITY_FE)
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
                case InfusionChamberLogic.DATA_PROGRESS -> progress;
                case InfusionChamberLogic.DATA_MAX_PROGRESS -> maxProgress;
                case InfusionChamberLogic.DATA_BURN_TIME -> burnTime;
                case InfusionChamberLogic.DATA_BURN_DURATION -> burnDuration;
                case InfusionChamberLogic.DATA_FLUID_AMOUNT -> getFluidAmountMb();
                case InfusionChamberLogic.DATA_FLUID_CAPACITY -> InfusionChamberLogic.TANK_CAPACITY_MB;
                case InfusionChamberLogic.DATA_ENERGY_LO -> SynthesisMath.packLow16(energyStorage.getAmountAsInt());
                case InfusionChamberLogic.DATA_ENERGY_HI -> SynthesisMath.packHigh16(energyStorage.getAmountAsInt());
                case InfusionChamberLogic.DATA_ENERGY_CAP_LO ->
                        SynthesisMath.packLow16(energyStorage.getCapacityAsInt());
                case InfusionChamberLogic.DATA_ENERGY_CAP_HI ->
                        SynthesisMath.packHigh16(energyStorage.getCapacityAsInt());
                case InfusionChamberLogic.DATA_PRESSURE -> pressureKpa;
                case InfusionChamberLogic.DATA_MAX_PRESSURE -> InfusionChamberLogic.MAX_PRESSURE_KPA;
                default -> 0;
            };
        }

        @Override
        public void set(int index, int value) {
            switch (index) {
                case InfusionChamberLogic.DATA_MAX_PROGRESS ->
                        maxProgress = SynthesisMath.clampTicks(value, InfusionChamberLogic.DEFAULT_PROCESSING_TIME);
                case InfusionChamberLogic.DATA_PROGRESS ->
                        progress = SynthesisMath.clampProgress(value, maxProgress);
                case InfusionChamberLogic.DATA_BURN_TIME -> burnTime = SynthesisMath.clampBurnTime(value);
                case InfusionChamberLogic.DATA_BURN_DURATION ->
                        burnDuration = SynthesisMath.clampBurnDuration(value, burnTime);
                case InfusionChamberLogic.DATA_PRESSURE ->
                        pressureKpa = SynthesisMath.clampPressure(value, InfusionChamberLogic.MAX_PRESSURE_KPA);
                default -> {}
            }
        }

        @Override
        public int getCount() {
            return InfusionChamberLogic.DATA_COUNT;
        }
    };

    public LatexSteelInfuserBlockEntity(BlockPos pos, BlockState state) {
        super(ModSynthesisMachinesV3.LATEX_STEEL_INFUSER_BE.get(), pos, state);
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

    public int getPressureKpa() {
        return pressureKpa;
    }

    public boolean tryInsertBottleLatex() {
        Optional<Fluid> latexFluid = IndustrialForegoingCompat.getPreferredLatexFluid();
        if (latexFluid.isEmpty()) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int inserted = fluidTank.insert(
                    0, FluidResource.of(latexFluid.get()), InfusionChamberLogic.BOTTLE_LATEX_MB, tx);
            if (inserted == InfusionChamberLogic.BOTTLE_LATEX_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    public boolean tryExtractBottleLatex() {
        FluidResource current = fluidTank.getResource(0);
        if (current.isEmpty() || getFluidAmountMb() < InfusionChamberLogic.BOTTLE_LATEX_MB) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int extracted = fluidTank.extract(0, current, InfusionChamberLogic.BOTTLE_LATEX_MB, tx);
            if (extracted == InfusionChamberLogic.BOTTLE_LATEX_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    private record ResolvedInfusionRecipe(
            ItemStack output,
            boolean consumeCatalyst,
            int fluidCostMb,
            int minPressureKpa,
            int processingTimeTicks
    ) {}

    private @Nullable ResolvedInfusionRecipe getOrResolveRecipe(ServerLevel level) {
        Object access = level.recipeAccess();
        if (!recipeCacheDirty && lastRecipeAccess == access) {
            return cachedRecipe;
        }
        lastRecipeAccess = access;
        recipeCacheDirty = false;
        cachedRecipe = resolveRecipeUncached(level);
        return cachedRecipe;
    }

    private @Nullable ResolvedInfusionRecipe resolveRecipeUncached(ServerLevel level) {
        ItemStack base = items.get(InfusionChamberLogic.SLOT_BASE);
        ItemStack core = items.get(InfusionChamberLogic.SLOT_CORE);
        if (base.isEmpty() || core.isEmpty()) {
            return null;
        }
        ItemStack catalyst = items.get(InfusionChamberLogic.SLOT_CATALYST);
        int fluidMb = getFluidAmountMb();
        FluidStack fluid = fluidMb > 0 ? getFluidStack() : FluidStack.EMPTY;

        LatexInfusionRecipeInput input =
                new LatexInfusionRecipeInput(base, core, catalyst, fluid, InfusionChamberLogic.MAX_PRESSURE_KPA);
        Optional<RecipeHolder<LatexInfusionRecipe>> jsonMatch = level.recipeAccess()
                .recipeMap()
                .getRecipesFor(ModSynthesisMachinesV3.LATEX_INFUSION_RECIPE_TYPE.get(), input, level)
                .max(BY_PRESSURE_AND_FLUID);
        if (jsonMatch.isPresent()) {
            LatexInfusionRecipe recipe = jsonMatch.get().value();
            ItemStack out = recipe.assemble(input);
            if (!out.isEmpty()) {
                return new ResolvedInfusionRecipe(
                        out,
                        recipe.catalyst().isPresent(),
                        recipe.fluidAmount(),
                        recipe.minPressure(),
                        recipe.processingTime()
                );
            }
        }

        // Built-in fallback table (match ignoring current pressure so machine pressurizes automatically!)
        String baseId = BuiltInRegistries.ITEM.getKey(base.getItem()).toString();
        String coreId = BuiltInRegistries.ITEM.getKey(core.getItem()).toString();
        String catId = catalyst.isEmpty() ? null : BuiltInRegistries.ITEM.getKey(catalyst.getItem()).toString();
        int validFluid = (!fluid.isEmpty() && IndustrialForegoingCompat.isLatexFluid(fluid)) ? fluid.getAmount() : 0;

        Optional<InfusionChamberLogic.RecipeSpec> builtin = InfusionChamberLogic.resolveBuiltinRecipe(
                baseId, coreId, catId, validFluid, InfusionChamberLogic.MAX_PRESSURE_KPA);
        if (builtin.isPresent()) {
            InfusionChamberLogic.RecipeSpec spec = builtin.get();
            Optional<Item> outItem = BuiltInRegistries.ITEM.getOptional(Identifier.parse(spec.outputId()));
            if (outItem.isPresent()) {
                return new ResolvedInfusionRecipe(
                        new ItemStack(outItem.get(), spec.outputCount()),
                        spec.requiresCatalyst(),
                        spec.fluidCostMb(),
                        spec.minPressureKpa(),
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

    private void completeInfusion(ServerLevel level, BlockPos pos, ResolvedInfusionRecipe recipe) {
        items.get(InfusionChamberLogic.SLOT_BASE).shrink(1);
        items.get(InfusionChamberLogic.SLOT_CORE).shrink(1);
        if (recipe.consumeCatalyst()) {
            ItemStack cat = items.get(InfusionChamberLogic.SLOT_CATALYST);
            ItemStackTemplate rem = cat.getCraftingRemainder();
            cat.shrink(1);
            if (rem != null) {
                ItemStack remStack = rem.create();
                if (cat.isEmpty()) {
                    items.set(InfusionChamberLogic.SLOT_CATALYST, remStack);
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

        ItemStack outSlot = items.get(InfusionChamberLogic.SLOT_OUTPUT);
        if (outSlot.isEmpty()) {
            items.set(InfusionChamberLogic.SLOT_OUTPUT, recipe.output().copy());
        } else {
            outSlot.grow(recipe.output().getCount());
        }

        // High-volume infusions condense excess latex into a bonus Condensed Rubber Pearl residue
        if (InfusionChamberLogic.yieldsResiduePearl(recipe.fluidCostMb())
                && ModSynthesisMachinesV3.VACUUM_CONDENSER_RUBBER_PEARL.isBound()) {
            ItemStack pearl = new ItemStack(ModSynthesisMachinesV3.VACUUM_CONDENSER_RUBBER_PEARL.get(), 1);
            if (canAcceptStack(InfusionChamberLogic.SLOT_RESIDUE, pearl)) {
                ItemStack resSlot = items.get(InfusionChamberLogic.SLOT_RESIDUE);
                if (resSlot.isEmpty()) {
                    items.set(InfusionChamberLogic.SLOT_RESIDUE, pearl);
                } else {
                    resSlot.grow(1);
                }
            }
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
        ItemStackTemplate remainder = fuel.getCraftingRemainder();
        fuel.shrink(1);
        if (remainder != null) {
            ItemStack remStack = remainder.create();
            if (fuel.isEmpty()) {
                items.set(InfusionChamberLogic.SLOT_FUEL, remStack);
            } else {
                Containers.dropItemStack(level, pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5, remStack);
            }
        }
    }

    public static void serverTick(
            ServerLevel level, BlockPos pos, BlockState state, LatexSteelInfuserBlockEntity be
    ) {
        boolean blockLit = state.getValue(LatexSteelInfuserBlock.LIT);
        if (be.burnTime <= 0
                && be.progress <= 0
                && be.pressureKpa <= 0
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

        ResolvedInfusionRecipe recipe = be.getOrResolveRecipe(level);
        boolean hasWork = recipe != null && !recipe.output().isEmpty()
                && be.canAcceptStack(InfusionChamberLogic.SLOT_OUTPUT, recipe.output());

        boolean powered = be.burnTime > 0;
        if (hasWork && !powered) {
            int storedFe = be.energyStorage.getAmountAsInt();
            if (SynthesisMath.shouldConsumeFe(be.burnTime, storedFe, InfusionChamberLogic.FE_PER_TICK)) {
                be.energyStorage.set(storedFe - InfusionChamberLogic.FE_PER_TICK);
                be.poweredByEnergyLastTick = true;
                powered = true;
            } else {
                ItemStack fuel = be.items.get(InfusionChamberLogic.SLOT_FUEL);
                int duration = SynthesisMath.clampBurnTime(be.getBurnDuration(level, fuel));
                if (duration > 0) {
                    be.burnTime = duration;
                    be.burnDuration = duration;
                    be.consumeFuelItem(level, pos, fuel);
                    powered = true;
                    dirtyForSave = true;
                }
            }
        }

        // Advance chamber pressure cleanly toward 1000 kPa while powered + fluid present
        int nextPressure = InfusionChamberLogic.stepPressureKpa(be.pressureKpa, powered, be.getFluidAmountMb());
        if (nextPressure != be.pressureKpa) {
            be.pressureKpa = nextPressure;
            if ((be.pressureKpa % 40) == 0 || be.pressureKpa == 0
                    || be.pressureKpa == InfusionChamberLogic.MAX_PRESSURE_KPA) {
                dirtyForSave = true;
            }
        }

        if (hasWork) {
            if (be.maxProgress != recipe.processingTimeTicks()) {
                be.maxProgress = recipe.processingTimeTicks();
                dirtyForSave = true;
            }
            if (powered && be.pressureKpa >= recipe.minPressureKpa()) {
                be.progress = Math.min(
                        be.maxProgress,
                        be.progress + InfusionChamberLogic.computeProgressStep(be.pressureKpa)
                );
                if (be.progress >= be.maxProgress) {
                    be.completeInfusion(level, pos, recipe);
                    be.progress = 0;
                    dirtyForSave = true;
                } else if ((be.progress % 20) == 0) {
                    dirtyForSave = true;
                }
            } else if (!powered && be.progress > 0) {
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
            currentState = state.setValue(LatexSteelInfuserBlock.LIT, isLit);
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
        output.putInt("pressure_kpa", this.pressureKpa);
        this.fluidTank.serialize(output.child("fluid_tank"));
        this.energyStorage.serialize(output.child("energy"));
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        this.items = NonNullList.withSize(this.getContainerSize(), ItemStack.EMPTY);
        ContainerHelper.loadAllItems(input, this.items);

        this.maxProgress = SynthesisMath.clampTicks(
                input.getIntOr("max_progress", InfusionChamberLogic.DEFAULT_PROCESSING_TIME),
                InfusionChamberLogic.DEFAULT_PROCESSING_TIME
        );
        this.progress = SynthesisMath.clampProgress(input.getIntOr("progress", 0), this.maxProgress);
        this.burnTime = SynthesisMath.clampBurnTime(input.getIntOr("burn_time", 0));
        this.burnDuration = SynthesisMath.clampBurnDuration(input.getIntOr("burn_duration", 0), this.burnTime);
        this.pressureKpa = SynthesisMath.clampPressure(
                input.getIntOr("pressure_kpa", 0), InfusionChamberLogic.MAX_PRESSURE_KPA);

        Optional<ValueInput> fluidInput = input.child("fluid_tank");
        if (fluidInput.isPresent()) {
            this.fluidTank.deserialize(fluidInput.get());
            FluidResource stored = this.fluidTank.getResource(0);
            int amount = this.fluidTank.getAmountAsInt(0);
            int clamped = SynthesisMath.clampFluid(amount, InfusionChamberLogic.TANK_CAPACITY_MB);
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
            int clamped = SynthesisMath.clampEnergy(raw, InfusionChamberLogic.ENERGY_CAPACITY_FE);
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
        return Component.translatable("container.latexcraft.latex_steel_infuser");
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

    private void invalidateIfInputSlot(int slot) {
        if (slot == InfusionChamberLogic.SLOT_BASE
                || slot == InfusionChamberLogic.SLOT_CORE
                || slot == InfusionChamberLogic.SLOT_CATALYST) {
            recipeCacheDirty = true;
        }
    }

    @Override
    public ItemStack removeItem(int slot, int count) {
        ItemStack removed = super.removeItem(slot, count);
        if (!removed.isEmpty()) {
            invalidateIfInputSlot(slot);
        }
        return removed;
    }

    @Override
    public ItemStack removeItemNoUpdate(int slot) {
        ItemStack removed = super.removeItemNoUpdate(slot);
        if (!removed.isEmpty()) {
            invalidateIfInputSlot(slot);
        }
        return removed;
    }

    @Override
    public void setItem(int slot, ItemStack stack, boolean insideTransaction) {
        super.setItem(slot, stack, insideTransaction);
        invalidateIfInputSlot(slot);
    }

    @Override
    public void clearContent() {
        super.clearContent();
        this.recipeCacheDirty = true;
    }

    @Override
    public int getContainerSize() {
        return InfusionChamberLogic.SLOT_COUNT;
    }

    @Override
    public boolean canPlaceItem(int slot, ItemStack stack) {
        return switch (slot) {
            case InfusionChamberLogic.SLOT_OUTPUT, InfusionChamberLogic.SLOT_RESIDUE -> false;
            case InfusionChamberLogic.SLOT_FUEL -> stack.has(DataComponents.COOKING_FUEL);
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
        return index == InfusionChamberLogic.SLOT_OUTPUT
                || index == InfusionChamberLogic.SLOT_RESIDUE
                || (index == InfusionChamberLogic.SLOT_FUEL && stack.is(Items.BUCKET));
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
        return new LatexSteelInfuserMenu(containerId, playerInventory, this, this.dataAccess);
    }
}
