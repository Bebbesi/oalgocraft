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
 * Container menu for the <strong>Latex-Steel Infusion Chamber</strong>
 * ({@code latexcraft:latex_steel_infuser}).
 *
 * <p>Slot coordinates match {@code textures/gui/infusion_chamber_gui.png} 1:1:
 * <ul>
 *   <li>0: Weapon Blank / Base ({@code x=48, y=18})</li>
 *   <li>1: Boss / Crystal Core ({@code x=68, y=18})</li>
 *   <li>2: Pressurized Catalyst ({@code x=88, y=18})</li>
 *   <li>3: Furnace Fuel ({@code x=68, y=54})</li>
 *   <li>4: Infused Relic Output ({@code x=138, y=22}, take-only)</li>
 *   <li>5: Condensed Residue Pearl ({@code x=138, y=50}, take-only)</li>
 * </ul>
 */
public final class LatexSteelInfuserMenu extends AbstractContainerMenu {
    public static final int BASE_SLOT_X = 48;
    public static final int BASE_SLOT_Y = 18;
    public static final int CORE_SLOT_X = 68;
    public static final int CORE_SLOT_Y = 18;
    public static final int CATALYST_SLOT_X = 88;
    public static final int CATALYST_SLOT_Y = 18;
    public static final int FUEL_SLOT_X = 68;
    public static final int FUEL_SLOT_Y = 54;
    public static final int OUTPUT_SLOT_X = 138;
    public static final int OUTPUT_SLOT_Y = 22;
    public static final int RESIDUE_SLOT_X = 138;
    public static final int RESIDUE_SLOT_Y = 50;

    private static final int PLAYER_INV_START = InfusionChamberLogic.SLOT_COUNT;
    private static final int PLAYER_HOTBAR_START = PLAYER_INV_START + 27;
    private static final int TOTAL_SLOTS = PLAYER_HOTBAR_START + 9;

    private final Container container;
    private final ContainerData data;

    public LatexSteelInfuserMenu(int containerId, Inventory playerInventory) {
        this(
                containerId,
                playerInventory,
                new SimpleContainer(InfusionChamberLogic.SLOT_COUNT),
                new SimpleContainerData(InfusionChamberLogic.DATA_COUNT)
        );
    }

    public LatexSteelInfuserMenu(
            int containerId, Inventory playerInventory, Container container, ContainerData data
    ) {
        super(ModSynthesisMachinesV3.LATEX_STEEL_INFUSER_MENU.get(), containerId);
        checkContainerSize(container, InfusionChamberLogic.SLOT_COUNT);
        checkContainerDataCount(data, InfusionChamberLogic.DATA_COUNT);
        this.container = container;
        this.data = data;

        this.addSlot(new Slot(container, InfusionChamberLogic.SLOT_BASE,
                BASE_SLOT_X, BASE_SLOT_Y, Slot.Section.INPUT));
        this.addSlot(new Slot(container, InfusionChamberLogic.SLOT_CORE,
                CORE_SLOT_X, CORE_SLOT_Y, Slot.Section.SECOND_INPUT));
        this.addSlot(new Slot(container, InfusionChamberLogic.SLOT_CATALYST,
                CATALYST_SLOT_X, CATALYST_SLOT_Y, Slot.Section.SECOND_INPUT));
        this.addSlot(new Slot(container, InfusionChamberLogic.SLOT_FUEL,
                FUEL_SLOT_X, FUEL_SLOT_Y, Slot.Section.FUEL) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return isFuel(stack);
            }
        });
        this.addSlot(new Slot(container, InfusionChamberLogic.SLOT_OUTPUT,
                OUTPUT_SLOT_X, OUTPUT_SLOT_Y, Slot.Section.RESULT) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return false;
            }
        });
        this.addSlot(new Slot(container, InfusionChamberLogic.SLOT_RESIDUE,
                RESIDUE_SLOT_X, RESIDUE_SLOT_Y, Slot.Section.RESULT) {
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
        ItemStack stack = slot.getItem();
        ItemStack original = stack.copy();

        if (index == InfusionChamberLogic.SLOT_OUTPUT || index == InfusionChamberLogic.SLOT_RESIDUE) {
            if (!this.moveItemStackTo(stack, PLAYER_INV_START, TOTAL_SLOTS, true)) {
                return ItemStack.EMPTY;
            }
            slot.onQuickCraft(stack, original);
        } else if (index < InfusionChamberLogic.SLOT_COUNT) {
            if (!this.moveItemStackTo(stack, PLAYER_INV_START, TOTAL_SLOTS, false)) {
                return ItemStack.EMPTY;
            }
        } else {
            String itemId = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
            boolean moved = false;
            if (InfusionChamberLogic.isPreferredBaseId(itemId)) {
                moved = this.moveItemStackTo(stack,
                        InfusionChamberLogic.SLOT_BASE, InfusionChamberLogic.SLOT_BASE + 1, false);
            }
            if (!moved && InfusionChamberLogic.isPreferredCoreId(itemId)) {
                moved = this.moveItemStackTo(stack,
                        InfusionChamberLogic.SLOT_CORE, InfusionChamberLogic.SLOT_CORE + 1, false);
            }
            if (!moved && InfusionChamberLogic.isPreferredCatalystId(itemId)) {
                moved = this.moveItemStackTo(stack,
                        InfusionChamberLogic.SLOT_CATALYST, InfusionChamberLogic.SLOT_CATALYST + 1, false);
            }
            if (!moved && isFuel(stack)) {
                moved = this.moveItemStackTo(stack,
                        InfusionChamberLogic.SLOT_FUEL, InfusionChamberLogic.SLOT_FUEL + 1, false);
            }
            if (!moved) {
                moved = this.moveItemStackTo(stack,
                        InfusionChamberLogic.SLOT_BASE, InfusionChamberLogic.SLOT_CATALYST + 1, false);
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
        return data.get(InfusionChamberLogic.DATA_PROGRESS);
    }

    public int getMaxProgress() {
        return Math.max(1, data.get(InfusionChamberLogic.DATA_MAX_PROGRESS));
    }

    public int getBurnTime() {
        return data.get(InfusionChamberLogic.DATA_BURN_TIME);
    }

    public int getBurnDuration() {
        return Math.max(1, data.get(InfusionChamberLogic.DATA_BURN_DURATION));
    }

    public int getFluidAmountMb() {
        return data.get(InfusionChamberLogic.DATA_FLUID_AMOUNT);
    }

    public int getFluidCapacityMb() {
        int cap = data.get(InfusionChamberLogic.DATA_FLUID_CAPACITY);
        return cap > 0 ? cap : InfusionChamberLogic.TANK_CAPACITY_MB;
    }

    public int getEnergy() {
        return SynthesisMath.unpackInt32(
                data.get(InfusionChamberLogic.DATA_ENERGY_LO),
                data.get(InfusionChamberLogic.DATA_ENERGY_HI)
        );
    }

    public int getEnergyCapacity() {
        int cap = SynthesisMath.unpackInt32(
                data.get(InfusionChamberLogic.DATA_ENERGY_CAP_LO),
                data.get(InfusionChamberLogic.DATA_ENERGY_CAP_HI)
        );
        return cap > 0 ? cap : InfusionChamberLogic.ENERGY_CAPACITY_FE;
    }

    public int getPressureKpa() {
        return data.get(InfusionChamberLogic.DATA_PRESSURE);
    }

    public int getMaxPressureKpa() {
        int cap = data.get(InfusionChamberLogic.DATA_MAX_PRESSURE);
        return cap > 0 ? cap : InfusionChamberLogic.MAX_PRESSURE_KPA;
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

    public int getScaledPressure(int maxPixels) {
        return SynthesisMath.computeScaledPixels(getPressureKpa(), getMaxPressureKpa(), maxPixels);
    }
}
