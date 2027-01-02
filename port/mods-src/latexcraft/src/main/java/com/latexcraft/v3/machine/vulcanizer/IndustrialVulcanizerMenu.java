package com.latexcraft.v3.machine.vulcanizer;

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
 * Container menu for the V3 Industrial Vulcanizer ({@code latexcraft:industrial_vulcanizer}).
 *
 * <p>Slot map:
 * <ul>
 *   <li>0: Primary latex / bottle / bucket / sheet input ({@code x=48, y=16})</li>
 *   <li>1: Catalyst input ({@code x=70, y=16})</li>
 *   <li>2: Fuel / thermal core input ({@code x=59, y=54})</li>
 *   <li>3: Primary cured output ({@code x=126, y=26}, take-only)</li>
 *   <li>4: Secondary byproduct output ({@code x=148, y=26}, take-only)</li>
 *   <li>5..31: Player main inventory (27 slots)</li>
 *   <li>32..40: Player hotbar (9 slots)</li>
 * </ul>
 */
public final class IndustrialVulcanizerMenu extends AbstractContainerMenu {
    public static final int PRIMARY_SLOT_X = 48;
    public static final int PRIMARY_SLOT_Y = 16;
    public static final int CATALYST_SLOT_X = 70;
    public static final int CATALYST_SLOT_Y = 16;
    public static final int FUEL_SLOT_X = 59;
    public static final int FUEL_SLOT_Y = 54;
    public static final int OUTPUT_SLOT_X = 126;
    public static final int OUTPUT_SLOT_Y = 26;
    public static final int BYPRODUCT_SLOT_X = 148;
    public static final int BYPRODUCT_SLOT_Y = 26;

    private static final int PLAYER_INV_START = IndustrialVulcanizerLogic.SLOT_COUNT;
    private static final int PLAYER_HOTBAR_START = PLAYER_INV_START + 27;
    private static final int TOTAL_SLOT_COUNT = PLAYER_HOTBAR_START + 9;

    private final Container container;
    private final ContainerData data;

    public IndustrialVulcanizerMenu(int containerId, Inventory playerInventory) {
        this(
                containerId,
                playerInventory,
                new SimpleContainer(IndustrialVulcanizerLogic.SLOT_COUNT),
                new SimpleContainerData(IndustrialVulcanizerLogic.DATA_COUNT)
        );
    }

    public IndustrialVulcanizerMenu(
            int containerId, Inventory playerInventory, Container container, ContainerData data
    ) {
        super(ModVulcanizerExtruderV3.INDUSTRIAL_VULCANIZER_MENU.get(), containerId);
        checkContainerSize(container, IndustrialVulcanizerLogic.SLOT_COUNT);
        checkContainerDataCount(data, IndustrialVulcanizerLogic.DATA_COUNT);
        this.container = container;
        this.data = data;

        this.addSlot(new Slot(
                container, IndustrialVulcanizerLogic.SLOT_PRIMARY, PRIMARY_SLOT_X, PRIMARY_SLOT_Y, Slot.Section.INPUT));

        this.addSlot(new Slot(
                container, IndustrialVulcanizerLogic.SLOT_CATALYST, CATALYST_SLOT_X, CATALYST_SLOT_Y, Slot.Section.SECOND_INPUT));

        this.addSlot(new Slot(
                container, IndustrialVulcanizerLogic.SLOT_FUEL, FUEL_SLOT_X, FUEL_SLOT_Y, Slot.Section.FUEL) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return isFuel(stack);
            }
        });

        this.addSlot(new Slot(
                container, IndustrialVulcanizerLogic.SLOT_OUTPUT, OUTPUT_SLOT_X, OUTPUT_SLOT_Y, Slot.Section.RESULT) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return false;
            }
        });

        this.addSlot(new Slot(
                container, IndustrialVulcanizerLogic.SLOT_BYPRODUCT, BYPRODUCT_SLOT_X, BYPRODUCT_SLOT_Y, Slot.Section.RESULT) {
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

    public static boolean isPreferredPrimary(ItemStack stack) {
        if (stack.isEmpty()) {
            return false;
        }
        String itemId = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
        if (IndustrialVulcanizerLogic.isPreferredPrimaryInputId(itemId, IndustrialForegoingCompat.isLoaded())) {
            return true;
        }
        return IndustrialVulcanizerBlockEntity.isAcceptedFluid(FluidUtil.getFirstStackContained(stack));
    }

    public static boolean isKnownCatalyst(ItemStack stack) {
        if (stack.isEmpty()) {
            return false;
        }
        String itemId = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
        return IndustrialVulcanizerLogic.isKnownCatalystId(itemId);
    }

    @Override
    public boolean stillValid(Player player) {
        return this.container.stillValid(player);
    }

    @Override
    public ItemStack quickMoveStack(Player player, int index) {
        Slot slot = this.slots.get(index);
        if (slot == null || !slot.hasItem()) {
            return ItemStack.EMPTY;
        }

        ItemStack slotStack = slot.getItem();
        ItemStack result = slotStack.copy();

        if (index == IndustrialVulcanizerLogic.SLOT_OUTPUT || index == IndustrialVulcanizerLogic.SLOT_BYPRODUCT) {
            if (!this.moveItemStackTo(slotStack, PLAYER_INV_START, TOTAL_SLOT_COUNT, true)) {
                return ItemStack.EMPTY;
            }
            slot.onQuickCraft(slotStack, result);
        } else if (index < IndustrialVulcanizerLogic.SLOT_COUNT) {
            if (!this.moveItemStackTo(slotStack, PLAYER_INV_START, TOTAL_SLOT_COUNT, false)) {
                return ItemStack.EMPTY;
            }
        } else {
            boolean moved = false;
            if (isPreferredPrimary(slotStack)) {
                moved = this.moveItemStackTo(
                        slotStack, IndustrialVulcanizerLogic.SLOT_PRIMARY, IndustrialVulcanizerLogic.SLOT_PRIMARY + 1, false);
            }
            if (!moved && isKnownCatalyst(slotStack)) {
                moved = this.moveItemStackTo(
                        slotStack, IndustrialVulcanizerLogic.SLOT_CATALYST, IndustrialVulcanizerLogic.SLOT_CATALYST + 1, false);
            }
            if (!moved && isFuel(slotStack)) {
                moved = this.moveItemStackTo(
                        slotStack, IndustrialVulcanizerLogic.SLOT_FUEL, IndustrialVulcanizerLogic.SLOT_FUEL + 1, false);
            }
            if (!moved) {
                moved = this.moveItemStackTo(
                        slotStack, IndustrialVulcanizerLogic.SLOT_PRIMARY, IndustrialVulcanizerLogic.SLOT_CATALYST + 1, false);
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
        return data.get(IndustrialVulcanizerLogic.DATA_PROGRESS);
    }

    public int getMaxProgress() {
        return Math.max(1, data.get(IndustrialVulcanizerLogic.DATA_MAX_PROGRESS));
    }

    public int getBurnTime() {
        return data.get(IndustrialVulcanizerLogic.DATA_BURN_TIME);
    }

    public int getBurnDuration() {
        return Math.max(1, data.get(IndustrialVulcanizerLogic.DATA_BURN_DURATION));
    }

    public int getFluidAmountMb() {
        return data.get(IndustrialVulcanizerLogic.DATA_FLUID_AMOUNT);
    }

    public int getFluidCapacityMb() {
        int cap = data.get(IndustrialVulcanizerLogic.DATA_FLUID_CAPACITY);
        return cap > 0 ? cap : IndustrialVulcanizerLogic.TANK_CAPACITY_MB;
    }

    public int getEnergy() {
        return data.get(IndustrialVulcanizerLogic.DATA_ENERGY);
    }

    public int getEnergyCapacity() {
        int cap = data.get(IndustrialVulcanizerLogic.DATA_ENERGY_CAPACITY);
        return cap > 0 ? cap : IndustrialVulcanizerLogic.ENERGY_CAPACITY_FE;
    }

    public int getHeat() {
        return IndustrialVulcanizerLogic.clampHeat(data.get(IndustrialVulcanizerLogic.DATA_HEAT));
    }

    public int getFluidKind() {
        return data.get(IndustrialVulcanizerLogic.DATA_FLUID_KIND);
    }

    public int getScaledProgress(int maxPixels) {
        return IndustrialVulcanizerLogic.computeScaledPixels(getProgress(), getMaxProgress(), maxPixels);
    }

    public int getScaledBurn(int maxPixels) {
        return IndustrialVulcanizerLogic.computeScaledPixels(getBurnTime(), getBurnDuration(), maxPixels);
    }

    public int getScaledFluid(int maxPixels) {
        return IndustrialVulcanizerLogic.computeScaledPixels(getFluidAmountMb(), getFluidCapacityMb(), maxPixels);
    }

    public int getScaledEnergy(int maxPixels) {
        return IndustrialVulcanizerLogic.computeScaledPixels(getEnergy(), getEnergyCapacity(), maxPixels);
    }

    public int getScaledHeat(int maxPixels) {
        int range = IndustrialVulcanizerLogic.MAX_HEAT - IndustrialVulcanizerLogic.AMBIENT_HEAT;
        int aboveAmbient = Math.max(0, getHeat() - IndustrialVulcanizerLogic.AMBIENT_HEAT);
        return IndustrialVulcanizerLogic.computeScaledPixels(aboveAmbient, range, maxPixels);
    }
}
