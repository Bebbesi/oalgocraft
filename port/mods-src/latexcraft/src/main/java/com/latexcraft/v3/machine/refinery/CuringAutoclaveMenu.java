package com.latexcraft.v3.machine.refinery;

import net.minecraft.core.component.DataComponents;
import net.minecraft.world.Container;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ContainerData;
import net.minecraft.world.inventory.SimpleContainerData;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;

/**
 * Container menu for the Pressurized Curing Autoclave.
 *
 * <p>Slot map:
 * <ul>
 *   <li>0: Primary armor/weapon/core input ({@code x=54, y=18})</li>
 *   <li>1: Secondary infusion reagent/seal ({@code x=76, y=18})</li>
 *   <li>2: Thermal fuel ({@code x=65, y=53})</li>
 *   <li>3: Pressurized output ({@code x=136, y=35}, take-only)</li>
 *   <li>4..30: Player main inventory (27 slots)</li>
 *   <li>31..39: Player hotbar (9 slots)</li>
 * </ul>
 */
public final class CuringAutoclaveMenu extends AbstractContainerMenu {
    public static final int PRIMARY_SLOT_X = 54;
    public static final int PRIMARY_SLOT_Y = 18;
    public static final int REAGENT_SLOT_X = 76;
    public static final int REAGENT_SLOT_Y = 18;
    public static final int FUEL_SLOT_X = 65;
    public static final int FUEL_SLOT_Y = 53;
    public static final int OUTPUT_SLOT_X = 136;
    public static final int OUTPUT_SLOT_Y = 35;

    private static final int PLAYER_INV_START = CuringAutoclaveLogic.SLOT_COUNT;
    private static final int PLAYER_HOTBAR_START = PLAYER_INV_START + 27;
    private static final int TOTAL_SLOT_COUNT = PLAYER_HOTBAR_START + 9;

    private final Container container;
    private final ContainerData data;

    /** Client-side factory constructor registered on {@link RefineryMachinesV3#CURING_AUTOCLAVE_MENU}. */
    public CuringAutoclaveMenu(int containerId, Inventory playerInventory) {
        this(
                containerId,
                playerInventory,
                new SimpleContainer(CuringAutoclaveLogic.SLOT_COUNT),
                new SimpleContainerData(CuringAutoclaveLogic.DATA_COUNT)
        );
    }

    /** Server-side constructor bound to {@link CuringAutoclaveBlockEntity}. */
    public CuringAutoclaveMenu(int containerId, Inventory playerInventory, Container container, ContainerData data) {
        super(RefineryMachinesV3.CURING_AUTOCLAVE_MENU.get(), containerId);
        checkContainerSize(container, CuringAutoclaveLogic.SLOT_COUNT);
        checkContainerDataCount(data, CuringAutoclaveLogic.DATA_COUNT);
        this.container = container;
        this.data = data;

        this.addSlot(new Slot(container, CuringAutoclaveLogic.SLOT_PRIMARY,
                PRIMARY_SLOT_X, PRIMARY_SLOT_Y, Slot.Section.INPUT));

        this.addSlot(new Slot(container, CuringAutoclaveLogic.SLOT_REAGENT,
                REAGENT_SLOT_X, REAGENT_SLOT_Y, Slot.Section.SECOND_INPUT));

        this.addSlot(new Slot(container, CuringAutoclaveLogic.SLOT_FUEL,
                FUEL_SLOT_X, FUEL_SLOT_Y, Slot.Section.FUEL) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return isFuel(stack);
            }
        });

        this.addSlot(new Slot(container, CuringAutoclaveLogic.SLOT_OUTPUT,
                OUTPUT_SLOT_X, OUTPUT_SLOT_Y, Slot.Section.RESULT) {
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
        ItemStack original = slotStack.copy();

        if (index == CuringAutoclaveLogic.SLOT_OUTPUT) {
            if (!this.moveItemStackTo(slotStack, PLAYER_INV_START, TOTAL_SLOT_COUNT, true)) {
                return ItemStack.EMPTY;
            }
            slot.onQuickCraft(slotStack, original);
        } else if (index < CuringAutoclaveLogic.SLOT_COUNT) {
            if (!this.moveItemStackTo(slotStack, PLAYER_INV_START, TOTAL_SLOT_COUNT, false)) {
                return ItemStack.EMPTY;
            }
        } else {
            boolean moved = false;
            if (isFuel(slotStack)) {
                moved = this.moveItemStackTo(
                        slotStack,
                        CuringAutoclaveLogic.SLOT_FUEL,
                        CuringAutoclaveLogic.SLOT_FUEL + 1,
                        false
                );
            }
            if (!moved) {
                moved = this.moveItemStackTo(
                        slotStack,
                        CuringAutoclaveLogic.SLOT_PRIMARY,
                        CuringAutoclaveLogic.SLOT_PRIMARY + 1,
                        false
                );
            }
            if (!moved) {
                moved = this.moveItemStackTo(
                        slotStack,
                        CuringAutoclaveLogic.SLOT_REAGENT,
                        CuringAutoclaveLogic.SLOT_REAGENT + 1,
                        false
                );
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
        if (slotStack.getCount() == original.getCount()) {
            return ItemStack.EMPTY;
        }
        slot.onTake(player, slotStack);
        return original;
    }

    // --- Synced ContainerData getters ---

    public int getProgress() {
        return data.get(CuringAutoclaveLogic.DATA_PROGRESS);
    }

    public int getMaxProgress() {
        return Math.max(1, data.get(CuringAutoclaveLogic.DATA_MAX_PROGRESS));
    }

    public int getBurnTime() {
        return data.get(CuringAutoclaveLogic.DATA_BURN_TIME);
    }

    public int getBurnDuration() {
        return Math.max(1, data.get(CuringAutoclaveLogic.DATA_BURN_DURATION));
    }

    public int getPressureKpa() {
        return CuringAutoclaveLogic.clampPressure(data.get(CuringAutoclaveLogic.DATA_PRESSURE_KPA));
    }

    public int getTargetPressureKpa() {
        return CuringAutoclaveLogic.clampPressure(data.get(CuringAutoclaveLogic.DATA_TARGET_PRESSURE_KPA));
    }

    public int getFluidMb() {
        return data.get(CuringAutoclaveLogic.DATA_FLUID_MB);
    }

    public int getFluidKind() {
        return data.get(CuringAutoclaveLogic.DATA_FLUID_KIND);
    }

    public int getEnergy() {
        return RefineryIds.unpackEnergy(
                data.get(CuringAutoclaveLogic.DATA_ENERGY_LOW),
                data.get(CuringAutoclaveLogic.DATA_ENERGY_HIGH)
        );
    }

    public int getEnergyCapacity() {
        return CuringAutoclaveLogic.ENERGY_CAPACITY_FE;
    }

    public int getScaledProgress(int maxPixels) {
        return CuringAutoclaveLogic.computeScaledPixels(getProgress(), getMaxProgress(), maxPixels);
    }

    public int getScaledBurn(int maxPixels) {
        return CuringAutoclaveLogic.computeScaledPixels(getBurnTime(), getBurnDuration(), maxPixels);
    }

    public int getScaledPressure(int maxPixels) {
        return CuringAutoclaveLogic.computeScaledPixels(
                getPressureKpa(), CuringAutoclaveLogic.MAX_PRESSURE_KPA, maxPixels);
    }

    public int getScaledTargetPressure(int maxPixels) {
        return CuringAutoclaveLogic.computeScaledPixels(
                getTargetPressureKpa(), CuringAutoclaveLogic.MAX_PRESSURE_KPA, maxPixels);
    }

    public int getScaledFluid(int maxPixels) {
        return CuringAutoclaveLogic.computeScaledPixels(
                getFluidMb(), CuringAutoclaveLogic.TANK_CAPACITY_MB, maxPixels);
    }

    public int getScaledEnergy(int maxPixels) {
        return CuringAutoclaveLogic.computeScaledPixels(getEnergy(), getEnergyCapacity(), maxPixels);
    }
}
