package com.latexcraft.v3.machine.vulcanizer;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.fluid.FluidMath;
import com.latexcraft.machine.MachineRegistry;
import com.latexcraft.machine.VulcanizerRecipe;
import com.latexcraft.machine.VulcanizerRecipeInput;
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
 * Block entity for the V3 Industrial Vulcanizer ({@code latexcraft:industrial_vulcanizer}).
 *
 * <p>Accepts liquid latex (v1/v2/IF) AND volcanic molten latex ({@code latexcraft:molten_latex})
 * in its 8,000 mB pressurized tank, tracks curing chamber heat (20..1000 C), runs on either FE
 * or furnace fuel, executes {@code latexcraft:industrial_vulcanizing} recipes (plus seamless
 * 1.5x-accelerated fallback to v1 {@code latexcraft:vulcanizing} recipes), and supports secondary
 * curing byproducts.
 */
public final class IndustrialVulcanizerBlockEntity extends BaseContainerBlockEntity implements WorldlyContainer {
    private static final int[] SLOTS_TOP = new int[]{
            IndustrialVulcanizerLogic.SLOT_PRIMARY,
            IndustrialVulcanizerLogic.SLOT_CATALYST
    };
    private static final int[] SLOTS_SIDES = new int[]{
            IndustrialVulcanizerLogic.SLOT_FUEL,
            IndustrialVulcanizerLogic.SLOT_PRIMARY,
            IndustrialVulcanizerLogic.SLOT_CATALYST
    };
    private static final int[] SLOTS_BOTTOM = new int[]{
            IndustrialVulcanizerLogic.SLOT_OUTPUT,
            IndustrialVulcanizerLogic.SLOT_BYPRODUCT
    };

    private static final int ENERGY_SAVE_DELTA_THRESHOLD = 400;
    private static final int DIRECTION_COUNT = Direction.values().length;
    private static final Comparator<RecipeHolder<IndustrialVulcanizerRecipe>> BY_FLUID_AND_HEAT =
            Comparator.comparingInt((RecipeHolder<IndustrialVulcanizerRecipe> h) -> h.value().fluidAmount())
                    .thenComparingInt(h -> h.value().minHeat());
    private static final Comparator<RecipeHolder<VulcanizerRecipe>> V1_BY_FLUID =
            Comparator.comparingInt(h -> h.value().fluidAmount());

    private NonNullList<ItemStack> items =
            NonNullList.withSize(IndustrialVulcanizerLogic.SLOT_COUNT, ItemStack.EMPTY);
    private int progress;
    private int maxProgress = IndustrialVulcanizerLogic.DEFAULT_COOK_TIME;
    private int burnTime;
    private int burnDuration;
    private int heat = IndustrialVulcanizerLogic.AMBIENT_HEAT;
    private int soundCooldown;
    private boolean poweredByEnergyLastTick;

    private int lastSavedEnergy;
    private boolean energyDirty;

    private @Nullable ResolvedRecipe cachedRecipe;
    private @Nullable Object lastRecipeAccess;
    private boolean recipeCacheDirty = true;
    private boolean slot0ContainerCheckDirty = true;

    private @Nullable ResourceHandler<ItemResource> unsidedItemHandler;
    private final @Nullable ResourceHandler<ItemResource>[] sidedItemHandlers = createSidedHandlerArray();

    private final FluidStacksResourceHandler fluidTank = new FluidStacksResourceHandler(
            1, IndustrialVulcanizerLogic.TANK_CAPACITY_MB
    ) {
        @Override
        public boolean isValid(int index, FluidResource resource) {
            return isAcceptedFluid(resource);
        }

        @Override
        public boolean matches(FluidStack stack, FluidResource resource) {
            if (super.matches(stack, resource)) {
                return true;
            }
            if (!isAcceptedFluid(stack) || !isAcceptedFluid(resource)) {
                return false;
            }
            // Keep molten latex separate from cold liquid latex; unify cold latex variants cleanly
            boolean stackMolten = isMoltenLatex(stack.getFluid());
            boolean resMolten = isMoltenLatex(resource.getFluid());
            return stackMolten == resMolten && !stackMolten;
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
            IndustrialVulcanizerLogic.ENERGY_CAPACITY_FE,
            IndustrialVulcanizerLogic.ENERGY_MAX_RECEIVE_FE,
            0
    ) {
        @Override
        protected void onEnergyChanged(int previousEnergy) {
            int current = getAmountAsInt();
            boolean boundary = (current == 0 && previousEnergy > 0)
                    || (current == IndustrialVulcanizerLogic.ENERGY_CAPACITY_FE
                            && previousEnergy < IndustrialVulcanizerLogic.ENERGY_CAPACITY_FE)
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
                case IndustrialVulcanizerLogic.DATA_PROGRESS -> progress;
                case IndustrialVulcanizerLogic.DATA_MAX_PROGRESS -> maxProgress;
                case IndustrialVulcanizerLogic.DATA_BURN_TIME -> burnTime;
                case IndustrialVulcanizerLogic.DATA_BURN_DURATION -> burnDuration;
                case IndustrialVulcanizerLogic.DATA_FLUID_AMOUNT -> getFluidAmountMb();
                case IndustrialVulcanizerLogic.DATA_FLUID_CAPACITY -> IndustrialVulcanizerLogic.TANK_CAPACITY_MB;
                case IndustrialVulcanizerLogic.DATA_ENERGY -> energyStorage.getAmountAsInt();
                case IndustrialVulcanizerLogic.DATA_ENERGY_CAPACITY -> energyStorage.getCapacityAsInt();
                case IndustrialVulcanizerLogic.DATA_HEAT -> heat;
                case IndustrialVulcanizerLogic.DATA_FLUID_KIND -> getFluidKind();
                default -> 0;
            };
        }

        @Override
        public void set(int index, int value) {
            switch (index) {
                case IndustrialVulcanizerLogic.DATA_MAX_PROGRESS ->
                        maxProgress = IndustrialVulcanizerLogic.clampCookTime(value);
                case IndustrialVulcanizerLogic.DATA_PROGRESS ->
                        progress = IndustrialVulcanizerLogic.clampProgress(value, maxProgress);
                case IndustrialVulcanizerLogic.DATA_BURN_TIME ->
                        burnTime = IndustrialVulcanizerLogic.clampBurnTime(value);
                case IndustrialVulcanizerLogic.DATA_BURN_DURATION ->
                        burnDuration = IndustrialVulcanizerLogic.clampBurnDuration(value, burnTime);
                case IndustrialVulcanizerLogic.DATA_ENERGY -> energyStorage.set(
                        IndustrialVulcanizerLogic.clampEnergy(value, IndustrialVulcanizerLogic.ENERGY_CAPACITY_FE));
                case IndustrialVulcanizerLogic.DATA_HEAT ->
                        heat = IndustrialVulcanizerLogic.clampHeat(value);
                default -> {}
            }
        }

        @Override
        public int getCount() {
            return IndustrialVulcanizerLogic.DATA_COUNT;
        }
    };

    public IndustrialVulcanizerBlockEntity(BlockPos pos, BlockState state) {
        super(ModVulcanizerExtruderV3.INDUSTRIAL_VULCANIZER_BE.get(), pos, state);
    }

    @SuppressWarnings("unchecked")
    private static @Nullable ResourceHandler<ItemResource>[] createSidedHandlerArray() {
        return (ResourceHandler<ItemResource>[]) new ResourceHandler<?>[DIRECTION_COUNT];
    }

    public static boolean isMoltenLatex(@Nullable Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY) {
            return false;
        }
        Identifier key = BuiltInRegistries.FLUID.getKey(fluid);
        String keyStr = key.toString();
        return VulcanizerExtruderIds.FLUID_MOLTEN_LATEX.equals(keyStr)
                || VulcanizerExtruderIds.FLUID_MOLTEN_LATEX_FLOWING.equals(keyStr);
    }

    public static boolean isAcceptedFluid(@Nullable Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY) {
            return false;
        }
        return isMoltenLatex(fluid) || IndustrialForegoingCompat.isLatexFluid(fluid);
    }

    public static boolean isAcceptedFluid(@Nullable FluidStack stack) {
        return stack != null && !stack.isEmpty() && isAcceptedFluid(stack.getFluid());
    }

    public static boolean isAcceptedFluid(@Nullable FluidResource resource) {
        return resource != null && !resource.isEmpty() && isAcceptedFluid(resource.getFluid());
    }

    public static int classifyFluid(@Nullable Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY) {
            return IndustrialVulcanizerLogic.FLUID_KIND_EMPTY;
        }
        String key = BuiltInRegistries.FLUID.getKey(fluid).toString();
        int kind = IndustrialVulcanizerLogic.classifyFluidId(key, IndustrialForegoingCompat.isLoaded());
        if (kind != IndustrialVulcanizerLogic.FLUID_KIND_EMPTY) {
            return kind;
        }
        return IndustrialForegoingCompat.isLatexFluid(fluid)
                ? IndustrialVulcanizerLogic.FLUID_KIND_LIQUID_LATEX
                : IndustrialVulcanizerLogic.FLUID_KIND_EMPTY;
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
        if (getFluidAmountMb() <= 0) {
            return IndustrialVulcanizerLogic.FLUID_KIND_EMPTY;
        }
        return classifyFluid(fluidTank.getResource(0).getFluid());
    }

    public int getEnergyStored() {
        return energyStorage.getAmountAsInt();
    }

    public int getHeat() {
        return heat;
    }

    public ContainerData getDataAccess() {
        return dataAccess;
    }

    private void invalidateSlotCache(int slot) {
        if (slot == IndustrialVulcanizerLogic.SLOT_PRIMARY) {
            recipeCacheDirty = true;
            slot0ContainerCheckDirty = true;
        } else if (slot == IndustrialVulcanizerLogic.SLOT_CATALYST) {
            recipeCacheDirty = true;
        }
    }

    public boolean tryInsertBottleLatex() {
        Optional<Fluid> latexFluid = IndustrialForegoingCompat.getPreferredLatexFluid();
        if (latexFluid.isEmpty()) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int inserted = fluidTank.insert(
                    0, FluidResource.of(latexFluid.get()), IndustrialVulcanizerLogic.BOTTLE_LATEX_MB, tx);
            if (inserted == IndustrialVulcanizerLogic.BOTTLE_LATEX_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    public boolean tryExtractBottleLatex() {
        FluidResource current = fluidTank.getResource(0);
        if (current.isEmpty()
                || isMoltenLatex(current.getFluid())
                || getFluidAmountMb() < IndustrialVulcanizerLogic.BOTTLE_LATEX_MB) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int extracted = fluidTank.extract(0, current, IndustrialVulcanizerLogic.BOTTLE_LATEX_MB, tx);
            if (extracted == IndustrialVulcanizerLogic.BOTTLE_LATEX_MB) {
                tx.commit();
                return true;
            }
        }
        return false;
    }

    private boolean tryDrainFluidContainerInInputSlot() {
        ItemStack input = items.get(IndustrialVulcanizerLogic.SLOT_PRIMARY);
        if (input.isEmpty() || input.getCount() != 1) {
            return false;
        }
        int freeSpace = IndustrialVulcanizerLogic.TANK_CAPACITY_MB - getFluidAmountMb();
        if (freeSpace <= 0) {
            return false;
        }

        // 1. NeoForge 26.4 Capabilities.Fluid.ITEM transfer inside single Transaction
        ItemAccess slotAccess = ItemAccess.forHandlerIndex(
                getItemHandler(null), IndustrialVulcanizerLogic.SLOT_PRIMARY);
        ResourceHandler<FluidResource> itemFluids = slotAccess.getCapability(Capabilities.Fluid.ITEM);
        if (itemFluids != null) {
            try (Transaction tx = Transaction.openRoot()) {
                int moved = ResourceHandlerUtil.move(
                        itemFluids,
                        fluidTank,
                        IndustrialVulcanizerBlockEntity::isAcceptedFluid,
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

        // 2. Fallback strictly restricted to BucketItem
        if (!(input.getItem() instanceof BucketItem bucketItem)) {
            return false;
        }
        Fluid content = bucketItem.getContent();
        if (!isAcceptedFluid(content) || freeSpace < FluidMath.BUCKET_VOLUME_MB) {
            return false;
        }
        try (Transaction tx = Transaction.openRoot()) {
            int inserted = fluidTank.insert(0, FluidResource.of(content), FluidMath.BUCKET_VOLUME_MB, tx);
            if (inserted == FluidMath.BUCKET_VOLUME_MB) {
                tx.commit();
                ItemStackTemplate remainder = input.getCraftingRemainder();
                items.set(
                        IndustrialVulcanizerLogic.SLOT_PRIMARY,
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
            ItemStack byproduct,
            float byproductChance,
            boolean consumePrimary,
            boolean consumeCatalyst,
            int fluidCostMb,
            int minHeat,
            int cookTimeTicks,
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
        ItemStack primary = items.get(IndustrialVulcanizerLogic.SLOT_PRIMARY);
        ItemStack catalyst = items.get(IndustrialVulcanizerLogic.SLOT_CATALYST);
        int fluidMb = getFluidAmountMb();
        if (primary.isEmpty() && catalyst.isEmpty() && fluidMb <= 0) {
            return null;
        }

        FluidStack fluid = fluidMb > 0 ? getFluidStack() : FluidStack.EMPTY;
        int kind = fluidMb > 0 ? classifyFluid(fluid.getFluid()) : IndustrialVulcanizerLogic.FLUID_KIND_EMPTY;

        // 1. Primary V3 JSON recipes (latexcraft:industrial_vulcanizing)
        IndustrialVulcanizerRecipeInput recipeInput =
                new IndustrialVulcanizerRecipeInput(primary, catalyst, fluid, kind, heat);
        Optional<RecipeHolder<IndustrialVulcanizerRecipe>> v3Match = level.recipeAccess()
                .recipeMap()
                .getRecipesFor(ModVulcanizerExtruderV3.INDUSTRIAL_VULCANIZING_RECIPE_TYPE.get(), recipeInput, level)
                .max(BY_FLUID_AND_HEAT);
        if (v3Match.isPresent()) {
            IndustrialVulcanizerRecipe r = v3Match.get().value();
            ItemStack out = r.assemble(recipeInput);
            if (!out.isEmpty()) {
                ItemStack bp = r.byproduct().map(ItemStackTemplate::create).orElse(ItemStack.EMPTY);
                return new ResolvedRecipe(
                        out,
                        bp,
                        r.byproductChance(),
                        r.primary().isPresent(),
                        r.catalyst().isPresent(),
                        r.fluidAmount(),
                        r.minHeat(),
                        r.cookingTime(),
                        r.fePerTick()
                );
            }
        }

        // 2. Seamless backward-compatible fallback to v1 latexcraft:vulcanizing JSON recipes (1.5x faster!)
        if (MachineRegistry.VULCANIZER_RECIPE_TYPE.isBound()) {
            VulcanizerRecipeInput v1Input = new VulcanizerRecipeInput(primary, catalyst, fluid);
            Optional<RecipeHolder<VulcanizerRecipe>> v1Match = level.recipeAccess()
                    .recipeMap()
                    .getRecipesFor(MachineRegistry.VULCANIZER_RECIPE_TYPE.get(), v1Input, level)
                    .max(V1_BY_FLUID);
            if (v1Match.isPresent()) {
                VulcanizerRecipe r = v1Match.get().value();
                ItemStack out = r.assemble(v1Input);
                if (!out.isEmpty()) {
                    int boostedTime = Math.max(40, (r.cookingTime() * 2) / 3);
                    return new ResolvedRecipe(
                            out,
                            ItemStack.EMPTY,
                            0.0F,
                            r.primary().isPresent(),
                            r.catalyst().isPresent(),
                            r.fluidAmount(),
                            0,
                            boostedTime,
                            IndustrialVulcanizerLogic.DEFAULT_FE_PER_TICK
                    );
                }
            }
        }

        // 3. Built-in V3 pure-Java curing fallback table
        String primaryId = primary.isEmpty() ? null : BuiltInRegistries.ITEM.getKey(primary.getItem()).toString();
        String catalystId = catalyst.isEmpty() ? null : BuiltInRegistries.ITEM.getKey(catalyst.getItem()).toString();
        Optional<IndustrialVulcanizerLogic.RecipeSpec> builtin =
                IndustrialVulcanizerLogic.resolveBuiltinRecipeForPreheating(primaryId, catalystId, kind, fluidMb);
        if (builtin.isPresent()) {
            IndustrialVulcanizerLogic.RecipeSpec spec = builtin.get();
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
                        spec.consumesPrimary(),
                        spec.consumesCatalyst(),
                        spec.fluidCostMb(),
                        spec.minHeat(),
                        spec.cookTimeTicks(),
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
        if (!canAcceptSlot(IndustrialVulcanizerLogic.SLOT_OUTPUT, recipe.output())) {
            return false;
        }
        if (!recipe.byproduct().isEmpty() && recipe.byproductChance() > 0.0F) {
            return canAcceptSlot(IndustrialVulcanizerLogic.SLOT_BYPRODUCT, recipe.byproduct());
        }
        return true;
    }

    private void completeCraft(ServerLevel level, BlockPos pos, ResolvedRecipe recipe) {
        if (recipe.consumePrimary()) {
            ItemStack primary = items.get(IndustrialVulcanizerLogic.SLOT_PRIMARY);
            ItemStackTemplate remainder = primary.getCraftingRemainder();
            primary.shrink(1);
            if (remainder != null) {
                ItemStack remStack = remainder.create();
                if (primary.isEmpty()) {
                    items.set(IndustrialVulcanizerLogic.SLOT_PRIMARY, remStack);
                } else {
                    Containers.dropItemStack(level, pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5, remStack);
                }
            }
            slot0ContainerCheckDirty = true;
        }

        if (recipe.consumeCatalyst()) {
            items.get(IndustrialVulcanizerLogic.SLOT_CATALYST).shrink(1);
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

        ItemStack outSlot = items.get(IndustrialVulcanizerLogic.SLOT_OUTPUT);
        if (outSlot.isEmpty()) {
            items.set(IndustrialVulcanizerLogic.SLOT_OUTPUT, recipe.output().copy());
        } else {
            outSlot.grow(recipe.output().getCount());
        }

        if (!recipe.byproduct().isEmpty()
                && recipe.byproductChance() > 0.0F
                && level.getRandom().nextFloat() <= recipe.byproductChance()) {
            ItemStack bpSlot = items.get(IndustrialVulcanizerLogic.SLOT_BYPRODUCT);
            if (bpSlot.isEmpty()) {
                items.set(IndustrialVulcanizerLogic.SLOT_BYPRODUCT, recipe.byproduct().copy());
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
                items.set(IndustrialVulcanizerLogic.SLOT_FUEL, remStack);
            } else {
                Containers.dropItemStack(level, pos.getX() + 0.5, pos.getY() + 1.0, pos.getZ() + 0.5, remStack);
            }
        }
    }

    public static void serverTick(
            ServerLevel level, BlockPos pos, BlockState state, IndustrialVulcanizerBlockEntity be
    ) {
        boolean blockLit = state.getValue(IndustrialVulcanizerBlock.LIT);
        boolean hasMolten = be.getFluidKind() == IndustrialVulcanizerLogic.FLUID_KIND_MOLTEN_LATEX;
        int baselineHeat = hasMolten
                ? IndustrialVulcanizerLogic.MOLTEN_BASELINE_HEAT
                : IndustrialVulcanizerLogic.AMBIENT_HEAT;

        if (be.soundCooldown > 0) {
            be.soundCooldown--;
        }

        // Zero-allocation idle fast-path when completely cold/baseline and no recipe cached
        if (be.burnTime <= 0
                && be.progress <= 0
                && be.heat == baselineHeat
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
        boolean activelyPowered = false;

        if (recipe != null && be.canAcceptOutputs(recipe)) {
            if (be.maxProgress != recipe.cookTimeTicks()) {
                be.maxProgress = recipe.cookTimeTicks();
                dirtyForSave = true;
            }

            activelyPowered = be.burnTime > 0;
            if (!activelyPowered) {
                int fePerTick = recipe.fePerTick();
                int storedFe = be.energyStorage.getAmountAsInt();
                if (IndustrialVulcanizerLogic.shouldConsumeFe(be.burnTime, storedFe, fePerTick)) {
                    be.energyStorage.set(storedFe - fePerTick);
                    be.poweredByEnergyLastTick = true;
                    activelyPowered = true;
                } else {
                    ItemStack fuel = be.items.get(IndustrialVulcanizerLogic.SLOT_FUEL);
                    int duration = IndustrialVulcanizerLogic.clampBurnTime(be.getBurnDuration(level, fuel));
                    if (duration > 0) {
                        be.burnTime = duration;
                        be.burnDuration = duration;
                        be.consumeFuelItem(level, pos, fuel);
                        activelyPowered = true;
                        dirtyForSave = true;
                    }
                }
            }

            int nextHeat = IndustrialVulcanizerLogic.stepHeat(be.heat, activelyPowered, hasMolten);
            if (nextHeat != be.heat) {
                be.heat = nextHeat;
                if ((be.heat % 20) == 0) {
                    dirtyForSave = true;
                }
            }

            if (activelyPowered && be.heat >= recipe.minHeat()) {
                int step = IndustrialVulcanizerLogic.computeProgressStep(be.heat, be.progress);
                be.progress = Math.min(be.maxProgress, be.progress + step);
                if (be.soundCooldown <= 0 && ModVulcanizerExtruderV3.SOUND_INDUSTRIAL_VULCANIZER_HUM.isBound()) {
                    be.soundCooldown = IndustrialVulcanizerLogic.SOUND_COOLDOWN_TICKS;
                    if (LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                            level, pos, 3,
                            LatexSoundThrottle.CHANNEL_MACHINE_AMBIENT,
                            LatexSoundThrottle.MACHINE_AMBIENT_COOLDOWN_TICKS)) {
                        level.playSound(
                                null,
                                pos,
                                ModVulcanizerExtruderV3.SOUND_INDUSTRIAL_VULCANIZER_HUM.get(),
                                SoundSource.BLOCKS,
                                0.26F,
                                0.94F + level.getRandom().nextFloat() * 0.12F
                        );
                    }
                }
                if (be.progress >= be.maxProgress) {
                    be.completeCraft(level, pos, recipe);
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
            int nextHeat = IndustrialVulcanizerLogic.stepHeat(be.heat, be.burnTime > 0, hasMolten);
            if (nextHeat != be.heat) {
                be.heat = nextHeat;
                if (be.heat == baselineHeat || (be.heat % 40) == 0) {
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
            currentState = state.setValue(IndustrialVulcanizerBlock.LIT, isLit);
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
        output.putInt("heat", this.heat);
        this.fluidTank.serialize(output.child("fluid_tank"));
        this.energyStorage.serialize(output.child("energy"));
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        this.items = NonNullList.withSize(this.getContainerSize(), ItemStack.EMPTY);
        ContainerHelper.loadAllItems(input, this.items);

        this.maxProgress = IndustrialVulcanizerLogic.clampCookTime(
                input.getIntOr("max_progress", IndustrialVulcanizerLogic.DEFAULT_COOK_TIME));
        this.progress = IndustrialVulcanizerLogic.clampProgress(input.getIntOr("progress", 0), this.maxProgress);
        this.burnTime = IndustrialVulcanizerLogic.clampBurnTime(input.getIntOr("burn_time", 0));
        this.burnDuration = IndustrialVulcanizerLogic.clampBurnDuration(
                input.getIntOr("burn_duration", 0), this.burnTime);
        this.heat = IndustrialVulcanizerLogic.clampHeat(
                input.getIntOr("heat", IndustrialVulcanizerLogic.AMBIENT_HEAT));

        Optional<ValueInput> fluidInput = input.child("fluid_tank");
        if (fluidInput.isPresent()) {
            this.fluidTank.deserialize(fluidInput.get());
            FluidResource stored = this.fluidTank.getResource(0);
            int amount = this.fluidTank.getAmountAsInt(0);
            int clamped = IndustrialVulcanizerLogic.clampFluid(amount, IndustrialVulcanizerLogic.TANK_CAPACITY_MB);
            if (stored.isEmpty() || clamped <= 0 || !isAcceptedFluid(stored)) {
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
            int clampedEnergy = IndustrialVulcanizerLogic.clampEnergy(
                    rawEnergy, IndustrialVulcanizerLogic.ENERGY_CAPACITY_FE);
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
        this.slot0ContainerCheckDirty = true;
    }

    @Override
    protected Component getDefaultName() {
        return Component.translatable("container.latexcraft.industrial_vulcanizer");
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
        return IndustrialVulcanizerLogic.SLOT_COUNT;
    }

    @Override
    public boolean canPlaceItem(int slot, ItemStack stack) {
        return switch (slot) {
            case IndustrialVulcanizerLogic.SLOT_OUTPUT, IndustrialVulcanizerLogic.SLOT_BYPRODUCT -> false;
            case IndustrialVulcanizerLogic.SLOT_FUEL -> stack.has(DataComponents.COOKING_FUEL);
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
        return index == IndustrialVulcanizerLogic.SLOT_OUTPUT
                || index == IndustrialVulcanizerLogic.SLOT_BYPRODUCT
                || (index == IndustrialVulcanizerLogic.SLOT_FUEL && stack.is(Items.BUCKET))
                || (index == IndustrialVulcanizerLogic.SLOT_PRIMARY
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
        return new IndustrialVulcanizerMenu(containerId, playerInventory, this, this.dataAccess);
    }
}
