package com.latexcraft.machine;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.Container;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ContainerData;
import net.minecraft.world.inventory.SimpleContainerData;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;
import net.neoforged.neoforge.transfer.fluid.FluidUtil;

/**
 * Container menu for the Vulcanizer workstation.
 *
 * <p>Slot map:
 * <ul>
 *   <li>0: Latex / rubber input ({@code x=46, y=17})</li>
 *   <li>1: Catalyst input ({@code x=68, y=17})</li>
 *   <li>2: Furnace fuel ({@code x=57, y=53})</li>
 *   <li>3: Cured output ({@code x=128, y=35}, take-only)</li>
 *   <li>4..30: Player main inventory (27 slots)</li>
 *   <li>31..39: Player hotbar (9 slots)</li>
 * </ul>
 */
public final class VulcanizerMenu extends AbstractContainerMenu {
    public static final int LATEX_SLOT_X = 46;
    public static final int LATEX_SLOT_Y = 17;
    public static final int CATALYST_SLOT_X = 68;
    public static final int CATALYST_SLOT_Y = 17;
    public static final int FUEL_SLOT_X = 57;
    public static final int FUEL_SLOT_Y = 53;
    public static final int OUTPUT_SLOT_X = 128;
    public static final int OUTPUT_SLOT_Y = 35;

    private static final int PLAYER_INV_START = VulcanizerLogic.SLOT_COUNT;
    private static final int PLAYER_HOTBAR_START = PLAYER_INV_START + 27;
    private static final int TOTAL_SLOT_COUNT = PLAYER_HOTBAR_START + 9;

    private final Container container;
    private final ContainerData data;

    /** Client-side factory constructor used by {@link MachineRegistry#VULCANIZER_MENU}. */
    public VulcanizerMenu(int containerId, Inventory playerInventory) {
        this(
                containerId,
                playerInventory,
                new SimpleContainer(VulcanizerLogic.SLOT_COUNT),
                new SimpleContainerData(VulcanizerLogic.DATA_COUNT)
        );
    }

    /** Server-side constructor bound directly to {@link VulcanizerBlockEntity}. */
    public VulcanizerMenu(int containerId, Inventory playerInventory, Container container, ContainerData data) {
        super(MachineRegistry.VULCANIZER_MENU.get(), containerId);
        checkContainerSize(container, VulcanizerLogic.SLOT_COUNT);
        checkContainerDataCount(data, VulcanizerLogic.DATA_COUNT);
        this.container = container;
        this.data = data;

        // 0: Primary latex / bottle / bucket / rubber input
        this.addSlot(new Slot(container, VulcanizerLogic.SLOT_LATEX_INPUT, LATEX_SLOT_X, LATEX_SLOT_Y, Slot.Section.INPUT));

        // 1: Optional curing catalyst (coal, charcoal, sulfur, iron ingot, slime ball, etc.)
        this.addSlot(new Slot(container, VulcanizerLogic.SLOT_CATALYST, CATALYST_SLOT_X, CATALYST_SLOT_Y, Slot.Section.SECOND_INPUT));

        // 2: Furnace fuel slot
        this.addSlot(new Slot(container, VulcanizerLogic.SLOT_FUEL, FUEL_SLOT_X, FUEL_SLOT_Y, Slot.Section.FUEL) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return isFuel(stack);
            }
        });

        // 3: Cured output slot (take-only)
        this.addSlot(new Slot(container, VulcanizerLogic.SLOT_OUTPUT, OUTPUT_SLOT_X, OUTPUT_SLOT_Y, Slot.Section.RESULT) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return false;
            }
        });

        this.addStandardInventorySlots(playerInventory, 8, 84);
        this.addDataSlots(data);
    }

    public static boolean isFuel(ItemStack stack) {
        return !stack.isEmpty() && stack.has(DataComponents.COOKING_FUEL);
    }

    public static boolean isPreferredLatexInput(ItemStack stack) {
        if (stack.isEmpty()) {
            return false;
        }
        String itemId = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
        if (VulcanizerLogic.isPreferredLatexInputId(itemId, IndustrialForegoingCompat.isLoaded())) {
            return true;
        }
        return IndustrialForegoingCompat.isLatexFluid(FluidUtil.getFirstStackContained(stack));
    }

    @Override
    public boolean stillValid(Player player) {
        return this.container.stillValid(player);
    }

    @Override
    public ItemStack quickMoveStack(Player player, int index) {
        ItemStack result = ItemStack.EMPTY;
        Slot slot = this.slots.get(index);
        if (slot == null || !slot.hasItem()) {
            return ItemStack.EMPTY;
        }

        ItemStack slotStack = slot.getItem();
        result = slotStack.copy();

        if (index == VulcanizerLogic.SLOT_OUTPUT) {
            if (!this.moveItemStackTo(slotStack, PLAYER_INV_START, TOTAL_SLOT_COUNT, true)) {
                return ItemStack.EMPTY;
            }
            slot.onQuickCraft(slotStack, result);
        } else if (index < VulcanizerLogic.SLOT_COUNT) {
            if (!this.moveItemStackTo(slotStack, PLAYER_INV_START, TOTAL_SLOT_COUNT, false)) {
                return ItemStack.EMPTY;
            }
        } else {
            boolean moved = false;
            if (isPreferredLatexInput(slotStack)) {
                moved = this.moveItemStackTo(
                        slotStack, VulcanizerLogic.SLOT_LATEX_INPUT, VulcanizerLogic.SLOT_LATEX_INPUT + 1, false);
            }
            if (!moved && isFuel(slotStack)) {
                moved = this.moveItemStackTo(
                        slotStack, VulcanizerLogic.SLOT_FUEL, VulcanizerLogic.SLOT_FUEL + 1, false);
            }
            if (!moved) {
                moved = this.moveItemStackTo(
                        slotStack, VulcanizerLogic.SLOT_CATALYST, VulcanizerLogic.SLOT_CATALYST + 1, false);
            }
            if (!moved) {
                moved = this.moveItemStackTo(
                        slotStack, VulcanizerLogic.SLOT_LATEX_INPUT, VulcanizerLogic.SLOT_LATEX_INPUT + 1, false);
            }
            if (!moved) {
                if (index < PLAYER_HOTBAR_START) {
                    if (!this.moveItemStackTo(slotStack, PLAYER_HOTBAR_START, TOTAL_SLOT_COUNT, false)) {
                        return ItemStack.EMPTY;
                    }
                } else if (!this.moveItemStackTo(slotStack, PLAYER_INV_START, PLAYER_HOTBAR_START, false)) {
                    return ItemStack.EMPTY;
                }
            }
        }

        if (slotStack.isEmpty()) {
            slot.setByPlayer(ItemStack.EMPTY);
        } else {
            slot.setChanged();
        }

        if (slotStack.getCount() == result.getCount()) {
            return ItemStack.EMPTY;
        }

        slot.onTake(player, slotStack);
        return result;
    }

    // --- Synced ContainerData getters ---
    public int getProgress() {
        return data.get(VulcanizerLogic.DATA_PROGRESS);
    }

    public int getMaxProgress() {
        return Math.max(1, data.get(VulcanizerLogic.DATA_MAX_PROGRESS));
    }

    public int getBurnTime() {
        return data.get(VulcanizerLogic.DATA_BURN_TIME);
    }

    public int getBurnDuration() {
        return Math.max(1, data.get(VulcanizerLogic.DATA_BURN_DURATION));
    }

    public int getFluidAmountMb() {
        return data.get(VulcanizerLogic.DATA_FLUID_AMOUNT);
    }

    public int getFluidCapacityMb() {
        int cap = data.get(VulcanizerLogic.DATA_FLUID_CAPACITY);
        return cap > 0 ? cap : VulcanizerLogic.TANK_CAPACITY_MB;
    }

    public int getEnergy() {
        return data.get(VulcanizerLogic.DATA_ENERGY);
    }

    public int getEnergyCapacity() {
        int cap = data.get(VulcanizerLogic.DATA_ENERGY_CAPACITY);
        return cap > 0 ? cap : VulcanizerLogic.ENERGY_CAPACITY_FE;
    }

    public boolean isLit() {
        return getBurnTime() > 0;
    }

    public int getScaledProgress(int maxPixels) {
        return VulcanizerLogic.computeScaledPixels(getProgress(), getMaxProgress(), maxPixels);
    }

    public int getScaledBurn(int maxPixels) {
        return VulcanizerLogic.computeScaledPixels(getBurnTime(), getBurnDuration(), maxPixels);
    }

    public int getScaledFluid(int maxPixels) {
        return VulcanizerLogic.computeScaledPixels(getFluidAmountMb(), getFluidCapacityMb(), maxPixels);
    }

    public int getScaledEnergy(int maxPixels) {
        return VulcanizerLogic.computeScaledPixels(getEnergy(), getEnergyCapacity(), maxPixels);
    }
}
