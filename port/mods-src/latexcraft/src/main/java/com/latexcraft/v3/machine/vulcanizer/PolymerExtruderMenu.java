package com.latexcraft.v3.machine.vulcanizer;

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

/**
 * Container menu for the V3 High-Pressure Polymer Extruder ({@code latexcraft:polymer_extruder}).
 *
 * <p>Slot map:
 * <ul>
 *   <li>0: Polymer / vulcanized rubber feedstock ({@code x=46, y=16})</li>
 *   <li>1: Alloy / steel / conductor core ({@code x=68, y=16})</li>
 *   <li>2: Optional fuel / thermal cell ({@code x=57, y=54})</li>
 *   <li>3: Primary extruded output ({@code x=126, y=26}, take-only)</li>
 *   <li>4: Secondary trim/scrap output ({@code x=148, y=26}, take-only)</li>
 *   <li>5..31: Player main inventory (27 slots)</li>
 *   <li>32..40: Player hotbar (9 slots)</li>
 * </ul>
 */
public final class PolymerExtruderMenu extends AbstractContainerMenu {
    public static final int POLYMER_SLOT_X = 46;
    public static final int POLYMER_SLOT_Y = 16;
    public static final int CORE_SLOT_X = 68;
    public static final int CORE_SLOT_Y = 16;
    public static final int FUEL_SLOT_X = 57;
    public static final int FUEL_SLOT_Y = 54;
    public static final int OUTPUT_SLOT_X = 126;
    public static final int OUTPUT_SLOT_Y = 26;
    public static final int BYPRODUCT_SLOT_X = 148;
    public static final int BYPRODUCT_SLOT_Y = 26;

    private static final int PLAYER_INV_START = PolymerExtruderLogic.SLOT_COUNT;
    private static final int PLAYER_HOTBAR_START = PLAYER_INV_START + 27;
    private static final int TOTAL_SLOT_COUNT = PLAYER_HOTBAR_START + 9;

    private final Container container;
    private final ContainerData data;

    public PolymerExtruderMenu(int containerId, Inventory playerInventory) {
        this(
                containerId,
                playerInventory,
                new SimpleContainer(PolymerExtruderLogic.SLOT_COUNT),
                new SimpleContainerData(PolymerExtruderLogic.DATA_COUNT)
        );
    }

    public PolymerExtruderMenu(
            int containerId, Inventory playerInventory, Container container, ContainerData data
    ) {
        super(ModVulcanizerExtruderV3.POLYMER_EXTRUDER_MENU.get(), containerId);
        checkContainerSize(container, PolymerExtruderLogic.SLOT_COUNT);
        checkContainerDataCount(data, PolymerExtruderLogic.DATA_COUNT);
        this.container = container;
        this.data = data;

        this.addSlot(new Slot(
                container, PolymerExtruderLogic.SLOT_POLYMER, POLYMER_SLOT_X, POLYMER_SLOT_Y, Slot.Section.INPUT));

        this.addSlot(new Slot(
                container, PolymerExtruderLogic.SLOT_CORE, CORE_SLOT_X, CORE_SLOT_Y, Slot.Section.SECOND_INPUT));

        this.addSlot(new Slot(
                container, PolymerExtruderLogic.SLOT_FUEL, FUEL_SLOT_X, FUEL_SLOT_Y, Slot.Section.FUEL) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return isFuel(stack);
            }
        });

        this.addSlot(new Slot(
                container, PolymerExtruderLogic.SLOT_OUTPUT, OUTPUT_SLOT_X, OUTPUT_SLOT_Y, Slot.Section.RESULT) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return false;
            }
        });

        this.addSlot(new Slot(
                container, PolymerExtruderLogic.SLOT_BYPRODUCT, BYPRODUCT_SLOT_X, BYPRODUCT_SLOT_Y, Slot.Section.RESULT) {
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

    public static boolean isPreferredPolymer(ItemStack stack) {
        if (stack.isEmpty()) {
            return false;
        }
        String itemId = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
        return PolymerExtruderLogic.isPreferredPolymerInputId(itemId);
    }

    public static boolean isKnownCore(ItemStack stack) {
        if (stack.isEmpty()) {
            return false;
        }
        String itemId = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
        return PolymerExtruderLogic.isKnownCoreInputId(itemId);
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

        if (index == PolymerExtruderLogic.SLOT_OUTPUT || index == PolymerExtruderLogic.SLOT_BYPRODUCT) {
            if (!this.moveItemStackTo(slotStack, PLAYER_INV_START, TOTAL_SLOT_COUNT, true)) {
                return ItemStack.EMPTY;
            }
            slot.onQuickCraft(slotStack, result);
        } else if (index < PolymerExtruderLogic.SLOT_COUNT) {
            if (!this.moveItemStackTo(slotStack, PLAYER_INV_START, TOTAL_SLOT_COUNT, false)) {
                return ItemStack.EMPTY;
            }
        } else {
            boolean moved = false;
            if (isPreferredPolymer(slotStack)) {
                moved = this.moveItemStackTo(
                        slotStack, PolymerExtruderLogic.SLOT_POLYMER, PolymerExtruderLogic.SLOT_POLYMER + 1, false);
            }
            if (!moved && isKnownCore(slotStack)) {
                moved = this.moveItemStackTo(
                        slotStack, PolymerExtruderLogic.SLOT_CORE, PolymerExtruderLogic.SLOT_CORE + 1, false);
            }
            if (!moved && isFuel(slotStack)) {
                moved = this.moveItemStackTo(
                        slotStack, PolymerExtruderLogic.SLOT_FUEL, PolymerExtruderLogic.SLOT_FUEL + 1, false);
            }
            if (!moved) {
                moved = this.moveItemStackTo(
                        slotStack, PolymerExtruderLogic.SLOT_POLYMER, PolymerExtruderLogic.SLOT_CORE + 1, false);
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
        return data.get(PolymerExtruderLogic.DATA_PROGRESS);
    }

    public int getMaxProgress() {
        return Math.max(1, data.get(PolymerExtruderLogic.DATA_MAX_PROGRESS));
    }

    public int getBurnTime() {
        return data.get(PolymerExtruderLogic.DATA_BURN_TIME);
    }

    public int getBurnDuration() {
        return Math.max(1, data.get(PolymerExtruderLogic.DATA_BURN_DURATION));
    }

    public int getPressure() {
        return PolymerExtruderLogic.clampPressure(data.get(PolymerExtruderLogic.DATA_PRESSURE));
    }

    public int getMaxPressure() {
        int max = data.get(PolymerExtruderLogic.DATA_MAX_PRESSURE);
        return max > 0 ? max : PolymerExtruderLogic.MAX_PRESSURE;
    }

    public int getEnergy() {
        return data.get(PolymerExtruderLogic.DATA_ENERGY);
    }

    public int getEnergyCapacity() {
        int cap = data.get(PolymerExtruderLogic.DATA_ENERGY_CAPACITY);
        return cap > 0 ? cap : PolymerExtruderLogic.ENERGY_CAPACITY_FE;
    }

    public int getScaledProgress(int maxPixels) {
        return PolymerExtruderLogic.computeScaledPixels(getProgress(), getMaxProgress(), maxPixels);
    }

    public int getScaledBurn(int maxPixels) {
        return PolymerExtruderLogic.computeScaledPixels(getBurnTime(), getBurnDuration(), maxPixels);
    }

    public int getScaledPressure(int maxPixels) {
        return PolymerExtruderLogic.computeScaledPixels(getPressure(), getMaxPressure(), maxPixels);
    }

    public int getScaledEnergy(int maxPixels) {
        return PolymerExtruderLogic.computeScaledPixels(getEnergy(), getEnergyCapacity(), maxPixels);
    }
}
