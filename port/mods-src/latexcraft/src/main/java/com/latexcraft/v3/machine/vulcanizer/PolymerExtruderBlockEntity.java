package com.latexcraft.v3.machine.vulcanizer;

import com.latexcraft.v3.audio.LatexSoundThrottle;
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
import net.minecraft.sounds.SoundSource;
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
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.level.storage.loot.providers.number.ints.ResolvableInt;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.energy.EnergyHandler;
import net.neoforged.neoforge.transfer.energy.SimpleEnergyHandler;
import net.neoforged.neoforge.transfer.item.ItemResource;
import net.neoforged.neoforge.transfer.item.VanillaContainerWrapper;
import net.neoforged.neoforge.transfer.item.WorldlyContainerWrapper;
import org.jspecify.annotations.Nullable;

/**
 * Block entity for the V3 High-Pressure Polymer Extruder ({@code latexcraft:polymer_extruder}).
 *
 * <p>Extrudes vulcanized rubber + steel/chrome-ferrite cores under hydraulic pressure (0..1000 bar)
 * into insulated cables, armored tubing, elastic bands, reinforced grates, and weapon/armor
 * components. Runs on FE energy (preferred) or standard furnace fuel fallback.
 */
public final class PolymerExtruderBlockEntity extends BaseContainerBlockEntity implements WorldlyContainer {
    private static final int[] SLOTS_TOP = new int[]{
            PolymerExtruderLogic.SLOT_POLYMER,
            PolymerExtruderLogic.SLOT_CORE
    };
    private static final int[] SLOTS_SIDES = new int[]{
            PolymerExtruderLogic.SLOT_FUEL,
            PolymerExtruderLogic.SLOT_POLYMER,
            PolymerExtruderLogic.SLOT_CORE
    };
    private static final int[] SLOTS_BOTTOM = new int[]{
            PolymerExtruderLogic.SLOT_OUTPUT,
            PolymerExtruderLogic.SLOT_BYPRODUCT
    };

    private static final int ENERGY_SAVE_DELTA_THRESHOLD = 400;
    private static final int DIRECTION_COUNT = Direction.values().length;
    private static final Comparator<RecipeHolder<PolymerExtruderRecipe>> BY_CORE_AND_PRESSURE =
            Comparator.comparingInt((RecipeHolder<PolymerExtruderRecipe> h) -> h.value().core().isPresent() ? 1 : 0)
                    .thenComparingInt(h -> h.value().minPressure());

    private NonNullList<ItemStack> items =
            NonNullList.withSize(PolymerExtruderLogic.SLOT_COUNT, ItemStack.EMPTY);
    private int progress;
    private int maxProgress = PolymerExtruderLogic.DEFAULT_EXTRUSION_TIME;
    private int burnTime;
    private int burnDuration;
    private int pressure = PolymerExtruderLogic.MIN_PRESSURE;
    private int soundCooldown;
    private boolean poweredByEnergyLastTick;

    private int lastSavedEnergy;
    private boolean energyDirty;

    private @Nullable ResolvedRecipe cachedRecipe;
    private @Nullable Object lastRecipeAccess;
    private boolean recipeCacheDirty = true;

    private @Nullable ResourceHandler<ItemResource> unsidedItemHandler;
    private final @Nullable ResourceHandler<ItemResource>[] sidedItemHandlers = createSidedHandlerArray();

    private final SimpleEnergyHandler energyStorage = new SimpleEnergyHandler(
            PolymerExtruderLogic.ENERGY_CAPACITY_FE,
            PolymerExtruderLogic.ENERGY_MAX_RECEIVE_FE,
            0
    ) {
        @Override
        protected void onEnergyChanged(int previousEnergy) {
            int current = getAmountAsInt();
            boolean boundary = (current == 0 && previousEnergy > 0)
                    || (current == PolymerExtruderLogic.ENERGY_CAPACITY_FE
                            && previousEnergy < PolymerExtruderLogic.ENERGY_CAPACITY_FE)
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
                case PolymerExtruderLogic.DATA_PROGRESS -> progress;
                case PolymerExtruderLogic.DATA_MAX_PROGRESS -> maxProgress;
                case PolymerExtruderLogic.DATA_BURN_TIME -> burnTime;
                case PolymerExtruderLogic.DATA_BURN_DURATION -> burnDuration;
                case PolymerExtruderLogic.DATA_PRESSURE -> pressure;
                case PolymerExtruderLogic.DATA_MAX_PRESSURE -> PolymerExtruderLogic.MAX_PRESSURE;
                case PolymerExtruderLogic.DATA_ENERGY -> energyStorage.getAmountAsInt();
                case PolymerExtruderLogic.DATA_ENERGY_CAPACITY -> energyStorage.getCapacityAsInt();
                default -> 0;
            };
        }

        @Override
        public void set(int index, int value) {
            switch (index) {
                case PolymerExtruderLogic.DATA_MAX_PROGRESS ->
                        maxProgress = PolymerExtruderLogic.clampExtrusionTime(value);
                case PolymerExtruderLogic.DATA_PROGRESS ->
                        progress = PolymerExtruderLogic.clampProgress(value, maxProgress);
                case PolymerExtruderLogic.DATA_BURN_TIME ->
                        burnTime = PolymerExtruderLogic.clampBurnTime(value);
                case PolymerExtruderLogic.DATA_BURN_DURATION ->
                        burnDuration = PolymerExtruderLogic.clampBurnDuration(value, burnTime);
                case PolymerExtruderLogic.DATA_PRESSURE ->
                        pressure = PolymerExtruderLogic.clampPressure(value);
                case PolymerExtruderLogic.DATA_ENERGY -> energyStorage.set(
                        PolymerExtruderLogic.clampEnergy(value, PolymerExtruderLogic.ENERGY_CAPACITY_FE));
                default -> {}
            }
        }

        @Override
        public int getCount() {
            return PolymerExtruderLogic.DATA_COUNT;
        }
    };

    public PolymerExtruderBlockEntity(BlockPos pos, BlockState state) {
        super(ModVulcanizerExtruderV3.POLYMER_EXTRUDER_BE.get(), pos, state);
    }

    @SuppressWarnings("unchecked")
    private static @Nullable ResourceHandler<ItemResource>[] createSidedHandlerArray() {
        return (ResourceHandler<ItemResource>[]) new ResourceHandler<?>[DIRECTION_COUNT];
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

    public int getEnergyStored() {
        return energyStorage.getAmountAsInt();
    }

    public int getPressure() {
        return pressure;
    }

    public ContainerData getDataAccess() {
        return dataAccess;
    }

    private void invalidateSlotCache(int slot) {
        if (slot == PolymerExtruderLogic.SLOT_POLYMER || slot == PolymerExtruderLogic.SLOT_CORE) {
            recipeCacheDirty = true;
        }
    }

    private record ResolvedRecipe(
            ItemStack output,
            ItemStack byproduct,
            float byproductChance,
            boolean consumeCore,
            int minPressure,
            int extrusionTimeTicks,
            int fePerTick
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
        ItemStack polymer = items.get(PolymerExtruderLogic.SLOT_POLYMER);
        ItemStack core = items.get(PolymerExtruderLogic.SLOT_CORE);
        if (polymer.isEmpty()) {
            return null;
        }

        // 1. Data-driven JSON recipes (latexcraft:extruding)
        PolymerExtruderRecipeInput input = new PolymerExtruderRecipeInput(polymer, core, pressure);
        Optional<RecipeHolder<PolymerExtruderRecipe>> jsonMatch = level.recipeAccess()
                .recipeMap()
                .getRecipesFor(ModVulcanizerExtruderV3.EXTRUDING_RECIPE_TYPE.get(), input, level)
                .max(BY_CORE_AND_PRESSURE);
        if (jsonMatch.isPresent()) {
            PolymerExtruderRecipe r = jsonMatch.get().value();
            ItemStack out = r.assemble(input);
            if (!out.isEmpty()) {
                ItemStack bp = r.byproduct().map(ItemStackTemplate::create).orElse(ItemStack.EMPTY);
                return new ResolvedRecipe(
                        out,
                        bp,
                        r.byproductChance(),
                        r.core().isPresent(),
                        r.minPressure(),
                        r.extrusionTime(),
                        r.fePerTick()
                );
            }
        }

        // 2. Pure-Java built-in extrusion fallback table
        String polymerId = BuiltInRegistries.ITEM.getKey(polymer.getItem()).toString();
        String coreId = core.isEmpty() ? null : BuiltInRegistries.ITEM.getKey(core.getItem()).toString();
        Optional<PolymerExtruderLogic.RecipeSpec> builtin =
                PolymerExtruderLogic.resolveBuiltinRecipeForPressurizing(polymerId, coreId);
        if (builtin.isPresent()) {
            PolymerExtruderLogic.RecipeSpec spec = builtin.get();
            Optional<Item> outItem = BuiltInRegistries.ITEM.getOptional(Identifier.parse(spec.outputId()));
            if (outItem.isPresent()) {
                ItemStack bp = ItemStack.EMPTY;
                if (spec.byproductId() != null && spec.byproductCount() > 0) {
                    Optional<Item> bpItem = BuiltInRegistries.ITEM.getOptional(Identifier.parse(spec.byproductId()));
                    if (bpItem.isPresent()) {
                        bp = new ItemStack(bpItem.get(), spec.byproductCount());
                    }
                }
                return new ResolvedRecipe(
                        new ItemStack(outItem.get(), spec.outputCount()),
                        bp,
                        spec.byproductChance(),
                        spec.consumesCore(),
                        spec.minPressure(),
                        spec.extrusionTimeTicks(),
                        spec.fePerTick()
                );
            }
        }

        return null;
    }

    private boolean canAcceptSlot(int slotIndex, ItemStack result) {
        if (result.isEmpty()) {
            return true;
        }
        ItemStack current = items.get(slotIndex);
        if (current.isEmpty()) {
            return result.getCount() <= Math.min(getMaxStackSize(), result.getMaxStackSize());
        }
        if (!ItemStack.isSameItemSameComponents(current, result)) {
            return false;
        }
        int limit = Math.min(getMaxStackSize(), current.getMaxStackSize());
        return current.getCount() + result.getCount() <= limit;
    }

    private boolean canAcceptOutputs(ResolvedRecipe recipe) {
        if (recipe.output().isEmpty()) {
            return false;
        }
        if (!canAcceptSlot(PolymerExtruderLogic.SLOT_OUTPUT, recipe.output())) {
            return false;
        }
        if (!recipe.byproduct().isEmpty() && recipe.byproductChance() > 0.0F) {
            return canAcceptSlot(PolymerExtruderLogic.SLOT_BYPRODUCT, recipe.byproduct());
        }
        return true;
    }

    private void completeExtrusion(ServerLevel level, BlockPos pos, ResolvedRecipe recipe) {
        items.get(PolymerExtruderLogic.SLOT_POLYMER).shrink(1);
        if (recipe.consumeCore()) {
            items.get(PolymerExtruderLogic.SLOT_CORE).shrink(1);
        }

        ItemStack outSlot = items.get(PolymerExtruderLogic.SLOT_OUTPUT);
        if (outSlot.isEmpty()) {
            items.set(PolymerExtruderLogic.SLOT_OUTPUT, recipe.output().copy());
        } else {
            outSlot.grow(recipe.output().getCount());
        }

        if (!recipe.byproduct().isEmpty()
                && recipe.byproductChance() > 0.0F
                && level.getRandom().nextFloat() <= recipe.byproductChance()) {
            ItemStack bpSlot = items.get(PolymerExtruderLogic.SLOT_BYPRODUCT);
            if (bpSlot.isEmpty()) {
                items.set(PolymerExtruderLogic.SLOT_BYPRODUCT, recipe.byproduct().copy());
            } else if (ItemStack.isSameItemSameComponents(bpSlot, recipe.byproduct())
                    && bpSlot.getCount() + recipe.byproduct().getCount() <= bpSlot.getMaxStackSize()) {
                bpSlot.grow(recipe.byproduct().getCount());
            }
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
                items.set(PolymerExtruderLogic.SLOT_FUEL, remStack);
            } else {
                Containers.dropItemStack(level, pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5, remStack);
            }
        }
    }

    public static void serverTick(
            ServerLevel level, BlockPos pos, BlockState state, PolymerExtruderBlockEntity be
    ) {
        boolean blockLit = state.getValue(PolymerExtruderBlock.LIT);

        if (be.soundCooldown > 0) {
            be.soundCooldown--;
        }

        // Zero-allocation idle fast-path
        if (be.burnTime <= 0
                && be.progress <= 0
                && be.pressure <= PolymerExtruderLogic.MIN_PRESSURE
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

        ResolvedRecipe recipe = be.getOrResolveActiveRecipe(level);
        boolean activelyPowered = false;

        if (recipe != null && be.canAcceptOutputs(recipe)) {
            if (be.maxProgress != recipe.extrusionTimeTicks()) {
                be.maxProgress = recipe.extrusionTimeTicks();
                dirtyForSave = true;
            }

            activelyPowered = be.burnTime > 0;
            if (!activelyPowered) {
                int fePerTick = recipe.fePerTick();
                int storedFe = be.energyStorage.getAmountAsInt();
                if (PolymerExtruderLogic.shouldConsumeFe(be.burnTime, storedFe, fePerTick)) {
                    be.energyStorage.set(storedFe - fePerTick);
                    be.poweredByEnergyLastTick = true;
                    activelyPowered = true;
                } else {
                    ItemStack fuel = be.items.get(PolymerExtruderLogic.SLOT_FUEL);
                    int duration = PolymerExtruderLogic.clampBurnTime(be.getBurnDuration(level, fuel));
                    if (duration > 0) {
                        be.burnTime = duration;
                        be.burnDuration = duration;
                        be.consumeFuelItem(level, pos, fuel);
                        activelyPowered = true;
                        dirtyForSave = true;
                    }
                }
            }

            int nextPressure = PolymerExtruderLogic.stepPressure(be.pressure, activelyPowered);
            if (nextPressure != be.pressure) {
                be.pressure = nextPressure;
                if ((be.pressure % 25) == 0) {
                    dirtyForSave = true;
                }
            }

            if (activelyPowered && be.pressure >= recipe.minPressure()) {
                int step = PolymerExtruderLogic.computeProgressStep(be.pressure, be.progress);
                be.progress = Math.min(be.maxProgress, be.progress + step);
                if (be.soundCooldown <= 0 && ModVulcanizerExtruderV3.SOUND_POLYMER_EXTRUDER_PRESS.isBound()) {
                    be.soundCooldown = PolymerExtruderLogic.SOUND_COOLDOWN_TICKS;
                    if (LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                            level, pos, 3,
                            LatexSoundThrottle.CHANNEL_MACHINE_AMBIENT,
                            LatexSoundThrottle.MACHINE_AMBIENT_COOLDOWN_TICKS)) {
                        level.playSound(
                                null,
                                pos,
                                ModVulcanizerExtruderV3.SOUND_POLYMER_EXTRUDER_PRESS.get(),
                                SoundSource.BLOCKS,
                                0.24F,
                                0.96F + level.getRandom().nextFloat() * 0.10F
                        );
                    }
                }
                if (be.progress >= be.maxProgress) {
                    be.completeExtrusion(level, pos, recipe);
                    be.progress = 0;
                    dirtyForSave = true;
                } else if ((be.progress % 20) == 0) {
                    dirtyForSave = true;
                }
            } else if (!activelyPowered && be.progress > 0) {
                be.progress = Math.max(0, be.progress - 2);
                if (be.progress == 0) {
                    dirtyForSave = true;
                }
            }
        } else {
            int nextPressure = PolymerExtruderLogic.stepPressure(be.pressure, false);
            if (nextPressure != be.pressure) {
                be.pressure = nextPressure;
                if (be.pressure == PolymerExtruderLogic.MIN_PRESSURE || (be.pressure % 50) == 0) {
                    dirtyForSave = true;
                }
            }
            if (be.progress > 0) {
                be.progress = 0;
                dirtyForSave = true;
            }
        }

        boolean isLit = be.burnTime > 0 || be.poweredByEnergyLastTick;
        BlockState currentState = state;
        if (wasLit != isLit || blockLit != isLit) {
            currentState = state.setValue(PolymerExtruderBlock.LIT, isLit);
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
        output.putInt("pressure", this.pressure);
        this.energyStorage.serialize(output.child("energy"));
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        this.items = NonNullList.withSize(this.getContainerSize(), ItemStack.EMPTY);
        ContainerHelper.loadAllItems(input, this.items);

        this.maxProgress = PolymerExtruderLogic.clampExtrusionTime(
                input.getIntOr("max_progress", PolymerExtruderLogic.DEFAULT_EXTRUSION_TIME));
        this.progress = PolymerExtruderLogic.clampProgress(input.getIntOr("progress", 0), this.maxProgress);
        this.burnTime = PolymerExtruderLogic.clampBurnTime(input.getIntOr("burn_time", 0));
        this.burnDuration = PolymerExtruderLogic.clampBurnDuration(
                input.getIntOr("burn_duration", 0), this.burnTime);
        this.pressure = PolymerExtruderLogic.clampPressure(input.getIntOr("pressure", 0));

        Optional<ValueInput> energyInput = input.child("energy");
        if (energyInput.isPresent()) {
            this.energyStorage.deserialize(energyInput.get());
            int rawEnergy = this.energyStorage.getAmountAsInt();
            int clampedEnergy = PolymerExtruderLogic.clampEnergy(
                    rawEnergy, PolymerExtruderLogic.ENERGY_CAPACITY_FE);
            if (clampedEnergy != rawEnergy) {
                this.energyStorage.set(clampedEnergy);
            }
        } else {
            this.energyStorage.set(0);
        }

        this.lastSavedEnergy = this.energyStorage.getAmountAsInt();
        this.energyDirty = false;
        this.poweredByEnergyLastTick = false;
        this.soundCooldown = 0;
        this.cachedRecipe = null;
        this.lastRecipeAccess = null;
        this.recipeCacheDirty = true;
    }

    @Override
    protected Component getDefaultName() {
        return Component.translatable("container.latexcraft.polymer_extruder");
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
        return PolymerExtruderLogic.SLOT_COUNT;
    }

    @Override
    public boolean canPlaceItem(int slot, ItemStack stack) {
        return switch (slot) {
            case PolymerExtruderLogic.SLOT_OUTPUT, PolymerExtruderLogic.SLOT_BYPRODUCT -> false;
            case PolymerExtruderLogic.SLOT_FUEL -> stack.has(DataComponents.COOKING_FUEL);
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
        return index == PolymerExtruderLogic.SLOT_OUTPUT
                || index == PolymerExtruderLogic.SLOT_BYPRODUCT
                || (index == PolymerExtruderLogic.SLOT_FUEL && stack.is(Items.BUCKET));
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
        return new PolymerExtruderMenu(containerId, playerInventory, this, this.dataAccess);
    }
}
