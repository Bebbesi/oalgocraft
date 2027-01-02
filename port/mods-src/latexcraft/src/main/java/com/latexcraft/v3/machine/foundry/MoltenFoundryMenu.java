package com.latexcraft.v3.machine.foundry;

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
import net.minecraft.world.item.BucketItem;
import net.minecraft.world.item.ItemStack;
import net.neoforged.neoforge.transfer.fluid.FluidUtil;

/**
 * Container menu for the <strong>Molten Latex Foundry</strong>.
 *
 * <p>Slot coordinates aligned 1:1 with {@code textures/gui/molten_foundry_gui.png} ({@code 176x166}):
 * <ul>
 *   <li>0: Primary alloy input ({@code x=46, y=17})</li>
 *   <li>1: Secondary alloying flux ({@code x=68, y=17})</li>
 *   <li>2: Molten bucket intake / crucible fuel ({@code x=57, y=53})</li>
 *   <li>3: Forged alloy output ({@code x=128, y=35}, take-only)</li>
 * </ul>
 */
public final class MoltenFoundryMenu extends AbstractContainerMenu {
    public static final int PRIMARY_SLOT_X = 46;
    public static final int PRIMARY_SLOT_Y = 17;
    public static final int SECONDARY_SLOT_X = 68;
    public static final int SECONDARY_SLOT_Y = 17;
    public static final int FUEL_SLOT_X = 57;
    public static final int FUEL_SLOT_Y = 53;
    public static final int OUTPUT_SLOT_X = 128;
    public static final int OUTPUT_SLOT_Y = 35;

    private static final int PLAYER_INV_START = MoltenFoundryLogic.SLOT_COUNT;
    private static final int PLAYER_HOTBAR_START = PLAYER_INV_START + 27;
    private static final int TOTAL_SLOT_COUNT = PLAYER_HOTBAR_START + 9;

    private final Container container;
    private final ContainerData data;

    public MoltenFoundryMenu(int containerId, Inventory playerInventory) {
        this(
                containerId,
                playerInventory,
                new SimpleContainer(MoltenFoundryLogic.SLOT_COUNT),
                new SimpleContainerData(MoltenFoundryLogic.DATA_COUNT)
        );
    }

    public MoltenFoundryMenu(int containerId, Inventory playerInventory, Container container, ContainerData data) {
        super(ModFoundryLaminatorV3.MOLTEN_LATEX_FOUNDRY_MENU.get(), containerId);
        checkContainerSize(container, MoltenFoundryLogic.SLOT_COUNT);
        checkContainerDataCount(data, MoltenFoundryLogic.DATA_COUNT);
        this.container = container;
        this.data = data;

        this.addSlot(new Slot(container, MoltenFoundryLogic.SLOT_PRIMARY, PRIMARY_SLOT_X, PRIMARY_SLOT_Y, Slot.Section.INPUT));
        this.addSlot(new Slot(container, MoltenFoundryLogic.SLOT_SECONDARY, SECONDARY_SLOT_X, SECONDARY_SLOT_Y, Slot.Section.SECOND_INPUT));

        this.addSlot(new Slot(container, MoltenFoundryLogic.SLOT_FUEL, FUEL_SLOT_X, FUEL_SLOT_Y, Slot.Section.FUEL) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return isFuelOrMoltenContainer(stack);
            }
        });

        this.addSlot(new Slot(container, MoltenFoundryLogic.SLOT_OUTPUT, OUTPUT_SLOT_X, OUTPUT_SLOT_Y, Slot.Section.RESULT) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return false;
            }
        });

        this.addStandardInventorySlots(playerInventory, 8, 84);
        this.addDataSlots(data);
    }

    public static boolean isFuelOrMoltenContainer(ItemStack stack) {
        if (stack.isEmpty()) {
            return false;
        }
        if (stack.has(DataComponents.COOKING_FUEL)) {
            return true;
        }
        String itemId = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
        if (MoltenFoundryLogic.isMoltenBucketId(itemId)) {
            return true;
        }
        if (stack.getItem() instanceof BucketItem bucketItem
                && ModFoundryLaminatorV3.isMoltenLatexFluid(bucketItem.getContent())) {
            return true;
        }
        return ModFoundryLaminatorV3.isMoltenLatexFluid(FluidUtil.getFirstStackContained(stack));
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

        if (index == MoltenFoundryLogic.SLOT_OUTPUT) {
            if (!this.moveItemStackTo(slotStack, PLAYER_INV_START, TOTAL_SLOT_COUNT, true)) {
                return ItemStack.EMPTY;
            }
            slot.onQuickCraft(slotStack, result);
        } else if (index < MoltenFoundryLogic.SLOT_COUNT) {
            if (!this.moveItemStackTo(slotStack, PLAYER_INV_START, TOTAL_SLOT_COUNT, false)) {
                return ItemStack.EMPTY;
            }
        } else {
            boolean moved = false;
            if (isFuelOrMoltenContainer(slotStack)) {
                moved = this.moveItemStackTo(
                        slotStack, MoltenFoundryLogic.SLOT_FUEL, MoltenFoundryLogic.SLOT_FUEL + 1, false);
            }
            if (!moved) {
                moved = this.moveItemStackTo(
                        slotStack, MoltenFoundryLogic.SLOT_PRIMARY, MoltenFoundryLogic.SLOT_SECONDARY + 1, false);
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
        return data.get(MoltenFoundryLogic.DATA_PROGRESS);
    }

    public int getMaxProgress() {
        return Math.max(1, data.get(MoltenFoundryLogic.DATA_MAX_PROGRESS));
    }

    public int getBurnTime() {
        return data.get(MoltenFoundryLogic.DATA_BURN_TIME);
    }

    public int getBurnDuration() {
        return Math.max(1, data.get(MoltenFoundryLogic.DATA_BURN_DURATION));
    }

    public int getFluidAmountMb() {
        return data.get(MoltenFoundryLogic.DATA_FLUID_AMOUNT);
    }

    public int getFluidCapacityMb() {
        int cap = data.get(MoltenFoundryLogic.DATA_FLUID_CAPACITY);
        return cap > 0 ? cap : MoltenFoundryLogic.TANK_CAPACITY_MB;
    }

    public int getEnergy() {
        return data.get(MoltenFoundryLogic.DATA_ENERGY);
    }

    public int getEnergyCapacity() {
        int cap = data.get(MoltenFoundryLogic.DATA_ENERGY_CAPACITY);
        return cap > 0 ? cap : MoltenFoundryLogic.ENERGY_CAPACITY_FE;
    }

    public int getHeat() {
        int h = data.get(MoltenFoundryLogic.DATA_HEAT);
        return h >= MoltenFoundryLogic.AMBIENT_HEAT ? h : MoltenFoundryLogic.AMBIENT_HEAT;
    }

    public int getMaxHeat() {
        int max = data.get(MoltenFoundryLogic.DATA_MAX_HEAT);
        return max > 0 ? max : MoltenFoundryLogic.MAX_HEAT;
    }

    public int getScaledProgress(int maxPixels) {
        return MoltenFoundryLogic.computeScaledPixels(getProgress(), getMaxProgress(), maxPixels);
    }

    public int getScaledBurn(int maxPixels) {
        return MoltenFoundryLogic.computeScaledPixels(getBurnTime(), getBurnDuration(), maxPixels);
    }

    public int getScaledFluid(int maxPixels) {
        return MoltenFoundryLogic.computeScaledPixels(getFluidAmountMb(), getFluidCapacityMb(), maxPixels);
    }

    public int getScaledEnergy(int maxPixels) {
        return MoltenFoundryLogic.computeScaledPixels(getEnergy(), getEnergyCapacity(), maxPixels);
    }

    public int getScaledHeat(int maxPixels) {
        int effective = Math.max(0, getHeat() - MoltenFoundryLogic.AMBIENT_HEAT);
        int range = Math.max(1, getMaxHeat() - MoltenFoundryLogic.AMBIENT_HEAT);
        return MoltenFoundryLogic.computeScaledPixels(effective, range, maxPixels);
    }
}
