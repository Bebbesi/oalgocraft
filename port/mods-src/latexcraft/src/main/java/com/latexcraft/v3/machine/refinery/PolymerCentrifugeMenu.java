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
import net.minecraft.world.item.Items;

/**
 * Container menu for the Polymer Centrifuge &amp; Ore Refinery.
 *
 * <p>Slot map:
 * <ul>
 *   <li>0: Solid/bucket input ({@code x=40, y=20})</li>
 *   <li>1: Furnace fuel ({@code x=40, y=54})</li>
 *   <li>2: Primary refined output ({@code x=101, y=20}, take-only)</li>
 *   <li>3: Secondary byproduct output ({@code x=123, y=20}, take-only)</li>
 *   <li>4: Output fluid container ({@code x=112, y=54}, accepts empty buckets/bottles)</li>
 *   <li>5..31: Player main inventory (27 slots)</li>
 *   <li>32..40: Player hotbar (9 slots)</li>
 * </ul>
 */
public final class PolymerCentrifugeMenu extends AbstractContainerMenu {
    public static final int INPUT_SLOT_X = 40;
    public static final int INPUT_SLOT_Y = 20;
    public static final int FUEL_SLOT_X = 40;
    public static final int FUEL_SLOT_Y = 54;
    public static final int PRIMARY_OUT_X = 101;
    public static final int PRIMARY_OUT_Y = 20;
    public static final int BYPRODUCT_OUT_X = 123;
    public static final int BYPRODUCT_OUT_Y = 20;
    public static final int FLUID_OUT_SLOT_X = 112;
    public static final int FLUID_OUT_SLOT_Y = 54;

    private static final int PLAYER_INV_START = PolymerCentrifugeLogic.SLOT_COUNT;
    private static final int PLAYER_HOTBAR_START = PLAYER_INV_START + 27;
    private static final int TOTAL_SLOT_COUNT = PLAYER_HOTBAR_START + 9;

    private final Container container;
    private final ContainerData data;

    /** Client-side factory constructor registered on {@link RefineryMachinesV3#POLYMER_CENTRIFUGE_MENU}. */
    public PolymerCentrifugeMenu(int containerId, Inventory playerInventory) {
        this(
                containerId,
                playerInventory,
                new SimpleContainer(PolymerCentrifugeLogic.SLOT_COUNT),
                new SimpleContainerData(PolymerCentrifugeLogic.DATA_COUNT)
        );
    }

    /** Server-side constructor bound to {@link PolymerCentrifugeBlockEntity}. */
    public PolymerCentrifugeMenu(int containerId, Inventory playerInventory, Container container, ContainerData data) {
        super(RefineryMachinesV3.POLYMER_CENTRIFUGE_MENU.get(), containerId);
        checkContainerSize(container, PolymerCentrifugeLogic.SLOT_COUNT);
        checkContainerDataCount(data, PolymerCentrifugeLogic.DATA_COUNT);
        this.container = container;
        this.data = data;

        this.addSlot(new Slot(container, PolymerCentrifugeLogic.SLOT_ITEM_INPUT,
                INPUT_SLOT_X, INPUT_SLOT_Y, Slot.Section.INPUT));

        this.addSlot(new Slot(container, PolymerCentrifugeLogic.SLOT_FUEL,
                FUEL_SLOT_X, FUEL_SLOT_Y, Slot.Section.FUEL) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return isFuel(stack);
            }
        });

        this.addSlot(new Slot(container, PolymerCentrifugeLogic.SLOT_PRIMARY_OUTPUT,
                PRIMARY_OUT_X, PRIMARY_OUT_Y, Slot.Section.RESULT) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return false;
            }
        });

        this.addSlot(new Slot(container, PolymerCentrifugeLogic.SLOT_BYPRODUCT_OUTPUT,
                BYPRODUCT_OUT_X, BYPRODUCT_OUT_Y, Slot.Section.RESULT) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return false;
            }
        });

        this.addSlot(new Slot(container, PolymerCentrifugeLogic.SLOT_FLUID_OUT_CONTAINER,
                FLUID_OUT_SLOT_X, FLUID_OUT_SLOT_Y, Slot.Section.SECOND_INPUT) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return stack.is(Items.BUCKET) || stack.is(Items.GLASS_BOTTLE);
            }

            @Override
            public int getMaxStackSize() {
                return 1;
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

        if (index == PolymerCentrifugeLogic.SLOT_PRIMARY_OUTPUT
                || index == PolymerCentrifugeLogic.SLOT_BYPRODUCT_OUTPUT) {
            if (!this.moveItemStackTo(slotStack, PLAYER_INV_START, TOTAL_SLOT_COUNT, true)) {
                return ItemStack.EMPTY;
            }
            slot.onQuickCraft(slotStack, original);
        } else if (index < PolymerCentrifugeLogic.SLOT_COUNT) {
            if (!this.moveItemStackTo(slotStack, PLAYER_INV_START, TOTAL_SLOT_COUNT, false)) {
                return ItemStack.EMPTY;
            }
        } else {
            boolean moved = false;
            if (slotStack.is(Items.BUCKET) || slotStack.is(Items.GLASS_BOTTLE)) {
                moved = this.moveItemStackTo(
                        slotStack,
                        PolymerCentrifugeLogic.SLOT_FLUID_OUT_CONTAINER,
                        PolymerCentrifugeLogic.SLOT_FLUID_OUT_CONTAINER + 1,
                        false
                );
            }
            if (!moved && isFuel(slotStack)) {
                moved = this.moveItemStackTo(
                        slotStack,
                        PolymerCentrifugeLogic.SLOT_FUEL,
                        PolymerCentrifugeLogic.SLOT_FUEL + 1,
                        false
                );
            }
            if (!moved) {
                moved = this.moveItemStackTo(
                        slotStack,
                        PolymerCentrifugeLogic.SLOT_ITEM_INPUT,
                        PolymerCentrifugeLogic.SLOT_ITEM_INPUT + 1,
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
        return data.get(PolymerCentrifugeLogic.DATA_PROGRESS);
    }

    public int getMaxProgress() {
        return Math.max(1, data.get(PolymerCentrifugeLogic.DATA_MAX_PROGRESS));
    }

    public int getBurnTime() {
        return data.get(PolymerCentrifugeLogic.DATA_BURN_TIME);
    }

    public int getBurnDuration() {
        return Math.max(1, data.get(PolymerCentrifugeLogic.DATA_BURN_DURATION));
    }

    public int getRpm() {
        return PolymerCentrifugeLogic.clampRpm(data.get(PolymerCentrifugeLogic.DATA_RPM));
    }

    public int getInputFluidMb() {
        return data.get(PolymerCentrifugeLogic.DATA_INPUT_FLUID_MB);
    }

    public int getInputFluidKind() {
        return data.get(PolymerCentrifugeLogic.DATA_INPUT_FLUID_KIND);
    }

    public int getOutputFluidMb() {
        return data.get(PolymerCentrifugeLogic.DATA_OUTPUT_FLUID_MB);
    }

    public int getOutputFluidKind() {
        return data.get(PolymerCentrifugeLogic.DATA_OUTPUT_FLUID_KIND);
    }

    public int getEnergy() {
        return RefineryIds.unpackEnergy(
                data.get(PolymerCentrifugeLogic.DATA_ENERGY_LOW),
                data.get(PolymerCentrifugeLogic.DATA_ENERGY_HIGH)
        );
    }

    public int getEnergyCapacity() {
        return PolymerCentrifugeLogic.ENERGY_CAPACITY_FE;
    }

    public int getScaledProgress(int maxPixels) {
        return PolymerCentrifugeLogic.computeScaledPixels(getProgress(), getMaxProgress(), maxPixels);
    }

    public int getScaledBurn(int maxPixels) {
        return PolymerCentrifugeLogic.computeScaledPixels(getBurnTime(), getBurnDuration(), maxPixels);
    }

    public int getScaledRpm(int maxPixels) {
        return PolymerCentrifugeLogic.computeScaledPixels(getRpm(), PolymerCentrifugeLogic.MAX_RPM, maxPixels);
    }

    public int getScaledInputFluid(int maxPixels) {
        return PolymerCentrifugeLogic.computeScaledPixels(
                getInputFluidMb(), PolymerCentrifugeLogic.INPUT_TANK_CAPACITY_MB, maxPixels);
    }

    public int getScaledOutputFluid(int maxPixels) {
        return PolymerCentrifugeLogic.computeScaledPixels(
                getOutputFluidMb(), PolymerCentrifugeLogic.OUTPUT_TANK_CAPACITY_MB, maxPixels);
    }

    public int getScaledEnergy(int maxPixels) {
        return PolymerCentrifugeLogic.computeScaledPixels(getEnergy(), getEnergyCapacity(), maxPixels);
    }
}
