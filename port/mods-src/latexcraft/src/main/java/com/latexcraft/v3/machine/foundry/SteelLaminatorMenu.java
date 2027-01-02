package com.latexcraft.v3.machine.foundry;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.machine.MachineRegistry;
import net.minecraft.core.component.DataComponents;
import net.minecraft.world.Container;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ContainerData;
import net.minecraft.world.inventory.SimpleContainerData;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.BucketItem;
import net.minecraft.world.item.ItemStack;
import net.neoforged.neoforge.transfer.fluid.FluidUtil;

/**
 * Container menu for the <strong>Steel-Rubber Laminator</strong>.
 *
 * <p>Slot coordinates aligned 1:1 with {@code textures/gui/steel_laminator_gui.png} ({@code 176x166}):
 * <ul>
 *   <li>0: Structural metal/plate substrate ({@code x=46, y=17})</li>
 *   <li>1: Vulcanized latex / elastomer layer ({@code x=68, y=17})</li>
 *   <li>2: Thermal-hydraulic fuel or latex adhesive bottle/bucket ({@code x=57, y=53})</li>
 *   <li>3: Laminated output ({@code x=128, y=35}, take-only)</li>
 * </ul>
 */
public final class SteelLaminatorMenu extends AbstractContainerMenu {
    public static final int BASE_SLOT_X = 46;
    public static final int BASE_SLOT_Y = 17;
    public static final int LAYER_SLOT_X = 68;
    public static final int LAYER_SLOT_Y = 17;
    public static final int FUEL_SLOT_X = 57;
    public static final int FUEL_SLOT_Y = 53;
    public static final int OUTPUT_SLOT_X = 128;
    public static final int OUTPUT_SLOT_Y = 35;

    private static final int PLAYER_INV_START = SteelLaminatorLogic.SLOT_COUNT;
    private static final int PLAYER_HOTBAR_START = PLAYER_INV_START + 27;
    private static final int TOTAL_SLOT_COUNT = PLAYER_HOTBAR_START + 9;

    private final Container container;
    private final ContainerData data;

    public SteelLaminatorMenu(int containerId, Inventory playerInventory) {
        this(
                containerId,
                playerInventory,
                new SimpleContainer(SteelLaminatorLogic.SLOT_COUNT),
                new SimpleContainerData(SteelLaminatorLogic.DATA_COUNT)
        );
    }

    public SteelLaminatorMenu(int containerId, Inventory playerInventory, Container container, ContainerData data) {
        super(ModFoundryLaminatorV3.STEEL_RUBBER_LAMINATOR_MENU.get(), containerId);
        checkContainerSize(container, SteelLaminatorLogic.SLOT_COUNT);
        checkContainerDataCount(data, SteelLaminatorLogic.DATA_COUNT);
        this.container = container;
        this.data = data;

        this.addSlot(new Slot(container, SteelLaminatorLogic.SLOT_BASE_PLATE, BASE_SLOT_X, BASE_SLOT_Y, Slot.Section.INPUT));
        this.addSlot(new Slot(container, SteelLaminatorLogic.SLOT_LATEX_LAYER, LAYER_SLOT_X, LAYER_SLOT_Y, Slot.Section.SECOND_INPUT));

        this.addSlot(new Slot(container, SteelLaminatorLogic.SLOT_FUEL, FUEL_SLOT_X, FUEL_SLOT_Y, Slot.Section.FUEL) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return isFuelOrLatexContainer(stack);
            }
        });

        this.addSlot(new Slot(container, SteelLaminatorLogic.SLOT_OUTPUT, OUTPUT_SLOT_X, OUTPUT_SLOT_Y, Slot.Section.RESULT) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return false;
            }
        });

        this.addStandardInventorySlots(playerInventory, 8, 84);
        this.addDataSlots(data);
    }

    public static boolean isFuelOrLatexContainer(ItemStack stack) {
        if (stack.isEmpty()) {
            return false;
        }
        if (stack.has(DataComponents.COOKING_FUEL)) {
            return true;
        }
        if (MachineRegistry.RAW_LATEX_BOTTLE.isBound() && stack.is(MachineRegistry.RAW_LATEX_BOTTLE.get())) {
            return true;
        }
        if (stack.getItem() instanceof BucketItem bucketItem
                && IndustrialForegoingCompat.isLatexFluid(bucketItem.getContent())) {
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

        if (index == SteelLaminatorLogic.SLOT_OUTPUT) {
            if (!this.moveItemStackTo(slotStack, PLAYER_INV_START, TOTAL_SLOT_COUNT, true)) {
                return ItemStack.EMPTY;
            }
            slot.onQuickCraft(slotStack, result);
        } else if (index < SteelLaminatorLogic.SLOT_COUNT) {
            if (!this.moveItemStackTo(slotStack, PLAYER_INV_START, TOTAL_SLOT_COUNT, false)) {
                return ItemStack.EMPTY;
            }
        } else {
            boolean moved = false;
            if (isFuelOrLatexContainer(slotStack)) {
                moved = this.moveItemStackTo(
                        slotStack, SteelLaminatorLogic.SLOT_FUEL, SteelLaminatorLogic.SLOT_FUEL + 1, false);
            }
            if (!moved) {
                moved = this.moveItemStackTo(
                        slotStack, SteelLaminatorLogic.SLOT_BASE_PLATE, SteelLaminatorLogic.SLOT_LATEX_LAYER + 1, false);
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

    public int getProgress() {
        return data.get(SteelLaminatorLogic.DATA_PROGRESS);
    }

    public int getMaxProgress() {
        return Math.max(1, data.get(SteelLaminatorLogic.DATA_MAX_PROGRESS));
    }

    public int getBurnTime() {
        return data.get(SteelLaminatorLogic.DATA_BURN_TIME);
    }

    public int getBurnDuration() {
        return Math.max(1, data.get(SteelLaminatorLogic.DATA_BURN_DURATION));
    }

    public int getFluidAmountMb() {
        return data.get(SteelLaminatorLogic.DATA_FLUID_AMOUNT);
    }

    public int getFluidCapacityMb() {
        int cap = data.get(SteelLaminatorLogic.DATA_FLUID_CAPACITY);
        return cap > 0 ? cap : SteelLaminatorLogic.TANK_CAPACITY_MB;
    }

    public int getEnergy() {
        return data.get(SteelLaminatorLogic.DATA_ENERGY);
    }

    public int getEnergyCapacity() {
        int cap = data.get(SteelLaminatorLogic.DATA_ENERGY_CAPACITY);
        return cap > 0 ? cap : SteelLaminatorLogic.ENERGY_CAPACITY_FE;
    }

    public int getPressure() {
        return Math.max(0, data.get(SteelLaminatorLogic.DATA_PRESSURE));
    }

    public int getMaxPressure() {
        int max = data.get(SteelLaminatorLogic.DATA_MAX_PRESSURE);
        return max > 0 ? max : SteelLaminatorLogic.MAX_PRESSURE;
    }

    public int getScaledProgress(int maxPixels) {
        return SteelLaminatorLogic.computeScaledPixels(getProgress(), getMaxProgress(), maxPixels);
    }

    public int getScaledBurn(int maxPixels) {
        return SteelLaminatorLogic.computeScaledPixels(getBurnTime(), getBurnDuration(), maxPixels);
    }

    public int getScaledFluid(int maxPixels) {
        return SteelLaminatorLogic.computeScaledPixels(getFluidAmountMb(), getFluidCapacityMb(), maxPixels);
    }

    public int getScaledEnergy(int maxPixels) {
        return SteelLaminatorLogic.computeScaledPixels(getEnergy(), getEnergyCapacity(), maxPixels);
    }

    public int getScaledPressure(int maxPixels) {
        return SteelLaminatorLogic.computeScaledPixels(getPressure(), getMaxPressure(), maxPixels);
    }
}
