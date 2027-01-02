package com.latexcraft.v3.machine.synthesis;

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
 * Container menu for the <strong>Bioluminescent Resin Synthesizer</strong>
 * ({@code latexcraft:bio_resin_synthesizer}).
 *
 * <p>Slot coordinates match {@code textures/gui/bio_synthesizer_gui.png} 1:1:
 * <ul>
 *   <li>0: Primary bio-reagent ({@code x=44, y=19})</li>
 *   <li>1: Secondary amber/catalyst ({@code x=66, y=19})</li>
 *   <li>2: Fuel / bioluminescent catalyst ({@code x=55, y=54})</li>
 *   <li>3: Primary synthesized output ({@code x=122, y=26}, take-only)</li>
 *   <li>4: Bonus byproduct output ({@code x=144, y=26}, take-only)</li>
 * </ul>
 */
public final class BioResinSynthesizerMenu extends AbstractContainerMenu {
    public static final int PRIMARY_SLOT_X = 44;
    public static final int PRIMARY_SLOT_Y = 19;
    public static final int SECONDARY_SLOT_X = 66;
    public static final int SECONDARY_SLOT_Y = 19;
    public static final int FUEL_SLOT_X = 55;
    public static final int FUEL_SLOT_Y = 54;
    public static final int OUTPUT_SLOT_X = 122;
    public static final int OUTPUT_SLOT_Y = 26;
    public static final int BYPRODUCT_SLOT_X = 144;
    public static final int BYPRODUCT_SLOT_Y = 26;

    private static final int PLAYER_INV_START = BioSynthesizerLogic.SLOT_COUNT;
    private static final int PLAYER_HOTBAR_START = PLAYER_INV_START + 27;
    private static final int TOTAL_SLOTS = PLAYER_HOTBAR_START + 9;

    private final Container container;
    private final ContainerData data;

    public BioResinSynthesizerMenu(int containerId, Inventory playerInventory) {
        this(
                containerId,
                playerInventory,
                new SimpleContainer(BioSynthesizerLogic.SLOT_COUNT),
                new SimpleContainerData(BioSynthesizerLogic.DATA_COUNT)
        );
    }

    public BioResinSynthesizerMenu(
            int containerId, Inventory playerInventory, Container container, ContainerData data
    ) {
        super(ModSynthesisMachinesV3.BIO_RESIN_SYNTHESIZER_MENU.get(), containerId);
        checkContainerSize(container, BioSynthesizerLogic.SLOT_COUNT);
        checkContainerDataCount(data, BioSynthesizerLogic.DATA_COUNT);
        this.container = container;
        this.data = data;

        this.addSlot(new Slot(container, BioSynthesizerLogic.SLOT_PRIMARY,
                PRIMARY_SLOT_X, PRIMARY_SLOT_Y, Slot.Section.INPUT));
        this.addSlot(new Slot(container, BioSynthesizerLogic.SLOT_SECONDARY,
                SECONDARY_SLOT_X, SECONDARY_SLOT_Y, Slot.Section.SECOND_INPUT));
        this.addSlot(new Slot(container, BioSynthesizerLogic.SLOT_FUEL,
                FUEL_SLOT_X, FUEL_SLOT_Y, Slot.Section.FUEL) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return isBioFuelOrVanillaFuel(stack);
            }
        });
        this.addSlot(new Slot(container, BioSynthesizerLogic.SLOT_OUTPUT,
                OUTPUT_SLOT_X, OUTPUT_SLOT_Y, Slot.Section.RESULT) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return false;
            }
        });
        this.addSlot(new Slot(container, BioSynthesizerLogic.SLOT_BYPRODUCT,
                BYPRODUCT_SLOT_X, BYPRODUCT_SLOT_Y, Slot.Section.RESULT) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return false;
            }
        });

        this.addStandardInventorySlots(playerInventory, 8, 84);
        this.addDataSlots(data);
    }

    public static boolean isBioFuelOrVanillaFuel(ItemStack stack) {
        if (stack.isEmpty()) {
            return false;
        }
        if (stack.has(DataComponents.COOKING_FUEL)) {
            return true;
        }
        String id = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
        return BioSynthesizerLogic.isBioCatalystFuelId(id);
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
        ItemStack stack = slot.getItem();
        ItemStack original = stack.copy();

        if (index == BioSynthesizerLogic.SLOT_OUTPUT || index == BioSynthesizerLogic.SLOT_BYPRODUCT) {
            if (!this.moveItemStackTo(stack, PLAYER_INV_START, TOTAL_SLOTS, true)) {
                return ItemStack.EMPTY;
            }
            slot.onQuickCraft(stack, original);
        } else if (index < BioSynthesizerLogic.SLOT_COUNT) {
            if (!this.moveItemStackTo(stack, PLAYER_INV_START, TOTAL_SLOTS, false)) {
                return ItemStack.EMPTY;
            }
        } else {
            String itemId = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
            boolean moved = false;
            if (BioSynthesizerLogic.isPreferredPrimaryId(itemId)) {
                moved = this.moveItemStackTo(stack,
                        BioSynthesizerLogic.SLOT_PRIMARY, BioSynthesizerLogic.SLOT_PRIMARY + 1, false);
            }
            if (!moved && BioSynthesizerLogic.isPreferredSecondaryId(itemId)) {
                moved = this.moveItemStackTo(stack,
                        BioSynthesizerLogic.SLOT_SECONDARY, BioSynthesizerLogic.SLOT_SECONDARY + 1, false);
            }
            if (!moved && isBioFuelOrVanillaFuel(stack)) {
                moved = this.moveItemStackTo(stack,
                        BioSynthesizerLogic.SLOT_FUEL, BioSynthesizerLogic.SLOT_FUEL + 1, false);
            }
            if (!moved) {
                moved = this.moveItemStackTo(stack,
                        BioSynthesizerLogic.SLOT_PRIMARY, BioSynthesizerLogic.SLOT_SECONDARY + 1, false);
            }
            if (!moved) {
                if (index < PLAYER_HOTBAR_START) {
                    if (!this.moveItemStackTo(stack, PLAYER_HOTBAR_START, TOTAL_SLOTS, false)) {
                        return ItemStack.EMPTY;
                    }
                } else if (!this.moveItemStackTo(stack, PLAYER_INV_START, PLAYER_HOTBAR_START, false)) {
                    return ItemStack.EMPTY;
                }
            }
        }

        if (stack.isEmpty()) {
            slot.setByPlayer(ItemStack.EMPTY);
        } else {
            slot.setChanged();
        }
        if (stack.getCount() == original.getCount()) {
            return ItemStack.EMPTY;
        }
        slot.onTake(player, stack);
        return original;
    }

    // --- Synced ContainerData getters ---
    public int getProgress() {
        return data.get(BioSynthesizerLogic.DATA_PROGRESS);
    }

    public int getMaxProgress() {
        return Math.max(1, data.get(BioSynthesizerLogic.DATA_MAX_PROGRESS));
    }

    public int getBurnTime() {
        return data.get(BioSynthesizerLogic.DATA_BURN_TIME);
    }

    public int getBurnDuration() {
        return Math.max(1, data.get(BioSynthesizerLogic.DATA_BURN_DURATION));
    }

    public int getFluidAmountMb() {
        return data.get(BioSynthesizerLogic.DATA_FLUID_AMOUNT);
    }

    public int getFluidCapacityMb() {
        int cap = data.get(BioSynthesizerLogic.DATA_FLUID_CAPACITY);
        return cap > 0 ? cap : BioSynthesizerLogic.TANK_CAPACITY_MB;
    }

    public int getEnergy() {
        return SynthesisMath.unpackInt32(
                data.get(BioSynthesizerLogic.DATA_ENERGY_LO),
                data.get(BioSynthesizerLogic.DATA_ENERGY_HI)
        );
    }

    public int getEnergyCapacity() {
        int cap = SynthesisMath.unpackInt32(
                data.get(BioSynthesizerLogic.DATA_ENERGY_CAP_LO),
                data.get(BioSynthesizerLogic.DATA_ENERGY_CAP_HI)
        );
        return cap > 0 ? cap : BioSynthesizerLogic.ENERGY_CAPACITY_FE;
    }

    public int getScaledProgress(int maxPixels) {
        return SynthesisMath.computeScaledPixels(getProgress(), getMaxProgress(), maxPixels);
    }

    public int getScaledBurn(int maxPixels) {
        return SynthesisMath.computeScaledPixels(getBurnTime(), getBurnDuration(), maxPixels);
    }

    public int getScaledFluid(int maxPixels) {
        return SynthesisMath.computeScaledPixels(getFluidAmountMb(), getFluidCapacityMb(), maxPixels);
    }

    public int getScaledEnergy(int maxPixels) {
        return SynthesisMath.computeScaledPixels(getEnergy(), getEnergyCapacity(), maxPixels);
    }
}
