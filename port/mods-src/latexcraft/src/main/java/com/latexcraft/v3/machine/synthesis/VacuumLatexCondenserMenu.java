package com.latexcraft.v3.machine.synthesis;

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
import org.jspecify.annotations.Nullable;

/**
 * Container menu for the <strong>Vacuum Latex Condenser</strong>
 * ({@code latexcraft:vacuum_latex_condenser}).
 *
 * <p>Slot coordinates match {@code textures/gui/vacuum_condenser_gui.png} 1:1:
 * <ul>
 *   <li>0: Empty bucket / glass bottle input ({@code x=114, y=52})</li>
 *   <li>1: Optional filter / catalyst boost ({@code x=134, y=52})</li>
 *   <li>2: Condensed Rubber Pearl output ({@code x=142, y=22}, take-only)</li>
 *   <li>3: Filled bucket / bottle / mist canister output ({@code x=154, y=52}, take-only)</li>
 * </ul>
 */
public final class VacuumLatexCondenserMenu extends AbstractContainerMenu {
    public static final int CONTAINER_IN_SLOT_X = 114;
    public static final int CONTAINER_IN_SLOT_Y = 52;
    public static final int FILTER_SLOT_X = 134;
    public static final int FILTER_SLOT_Y = 52;
    public static final int PEARL_OUT_SLOT_X = 142;
    public static final int PEARL_OUT_SLOT_Y = 22;
    public static final int CONTAINER_OUT_SLOT_X = 154;
    public static final int CONTAINER_OUT_SLOT_Y = 52;

    private static final int PLAYER_INV_START = VacuumCondenserLogic.SLOT_COUNT;
    private static final int PLAYER_HOTBAR_START = PLAYER_INV_START + 27;
    private static final int TOTAL_SLOTS = PLAYER_HOTBAR_START + 9;

    private final Container container;
    private final ContainerData data;
    private final @Nullable VacuumLatexCondenserBlockEntity blockEntity;

    public VacuumLatexCondenserMenu(int containerId, Inventory playerInventory) {
        this(
                containerId,
                playerInventory,
                new SimpleContainer(VacuumCondenserLogic.SLOT_COUNT),
                new SimpleContainerData(VacuumCondenserLogic.DATA_COUNT)
        );
    }

    public VacuumLatexCondenserMenu(
            int containerId, Inventory playerInventory, Container container, ContainerData data
    ) {
        super(ModSynthesisMachinesV3.VACUUM_LATEX_CONDENSER_MENU.get(), containerId);
        checkContainerSize(container, VacuumCondenserLogic.SLOT_COUNT);
        checkContainerDataCount(data, VacuumCondenserLogic.DATA_COUNT);
        this.container = container;
        this.data = data;
        this.blockEntity = container instanceof VacuumLatexCondenserBlockEntity be ? be : null;

        this.addSlot(new Slot(container, VacuumCondenserLogic.SLOT_CONTAINER_IN,
                CONTAINER_IN_SLOT_X, CONTAINER_IN_SLOT_Y, Slot.Section.INPUT) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return isFillableContainer(stack);
            }
        });
        this.addSlot(new Slot(container, VacuumCondenserLogic.SLOT_FILTER,
                FILTER_SLOT_X, FILTER_SLOT_Y, Slot.Section.SECOND_INPUT) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return isValidFilter(stack);
            }
        });
        this.addSlot(new Slot(container, VacuumCondenserLogic.SLOT_PEARL_OUT,
                PEARL_OUT_SLOT_X, PEARL_OUT_SLOT_Y, Slot.Section.RESULT) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return false;
            }
        });
        this.addSlot(new Slot(container, VacuumCondenserLogic.SLOT_CONTAINER_OUT,
                CONTAINER_OUT_SLOT_X, CONTAINER_OUT_SLOT_Y, Slot.Section.RESULT) {
            @Override
            public boolean mayPlace(ItemStack stack) {
                return false;
            }
        });

        this.addStandardInventorySlots(playerInventory, 8, 84);
        this.addDataSlots(data);
    }

    public static boolean isFillableContainer(ItemStack stack) {
        if (stack.isEmpty()) {
            return false;
        }
        String id = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
        return VacuumCondenserLogic.isFillableContainerId(id);
    }

    public static boolean isValidFilter(ItemStack stack) {
        if (stack.isEmpty()) {
            return false;
        }
        String id = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
        return VacuumCondenserLogic.isFilterItemId(id);
    }

    @Override
    public boolean clickMenuButton(Player player, int id) {
        if (id == VacuumCondenserLogic.BUTTON_CYCLE_MODE && blockEntity != null) {
            blockEntity.cycleMode();
            return true;
        }
        return false;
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

        if (index == VacuumCondenserLogic.SLOT_PEARL_OUT || index == VacuumCondenserLogic.SLOT_CONTAINER_OUT) {
            if (!this.moveItemStackTo(stack, PLAYER_INV_START, TOTAL_SLOTS, true)) {
                return ItemStack.EMPTY;
            }
            slot.onQuickCraft(stack, original);
        } else if (index < VacuumCondenserLogic.SLOT_COUNT) {
            if (!this.moveItemStackTo(stack, PLAYER_INV_START, TOTAL_SLOTS, false)) {
                return ItemStack.EMPTY;
            }
        } else {
            boolean moved = false;
            if (isFillableContainer(stack)) {
                moved = this.moveItemStackTo(stack,
                        VacuumCondenserLogic.SLOT_CONTAINER_IN, VacuumCondenserLogic.SLOT_CONTAINER_IN + 1, false);
            }
            if (!moved && isValidFilter(stack)) {
                moved = this.moveItemStackTo(stack,
                        VacuumCondenserLogic.SLOT_FILTER, VacuumCondenserLogic.SLOT_FILTER + 1, false);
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
    public int getPearlProgress() {
        return data.get(VacuumCondenserLogic.DATA_PEARL_PROGRESS);
    }

    public int getPearlMaxProgress() {
        return Math.max(1, data.get(VacuumCondenserLogic.DATA_PEARL_MAX_PROGRESS));
    }

    public int getFluidAmountMb() {
        return data.get(VacuumCondenserLogic.DATA_FLUID_AMOUNT);
    }

    public int getFluidCapacityMb() {
        int cap = data.get(VacuumCondenserLogic.DATA_FLUID_CAPACITY);
        return cap > 0 ? cap : VacuumCondenserLogic.TANK_CAPACITY_MB;
    }

    public int getEnergy() {
        return SynthesisMath.unpackInt32(
                data.get(VacuumCondenserLogic.DATA_ENERGY_LO),
                data.get(VacuumCondenserLogic.DATA_ENERGY_HI)
        );
    }

    public int getEnergyCapacity() {
        int cap = SynthesisMath.unpackInt32(
                data.get(VacuumCondenserLogic.DATA_ENERGY_CAP_LO),
                data.get(VacuumCondenserLogic.DATA_ENERGY_CAP_HI)
        );
        return cap > 0 ? cap : VacuumCondenserLogic.ENERGY_CAPACITY_FE;
    }

    public VacuumCondenserLogic.CondenserMode getMode() {
        return VacuumCondenserLogic.CondenserMode.fromId(data.get(VacuumCondenserLogic.DATA_MODE));
    }

    public int getHarvestRateMbPerSec() {
        return Math.max(0, data.get(VacuumCondenserLogic.DATA_RATE_MB_PER_SEC));
    }

    public boolean isInLatexDimension() {
        return data.get(VacuumCondenserLogic.DATA_IN_LATEX_DIM) != 0;
    }

    public int getDetectedTreeCount() {
        return Math.max(0, data.get(VacuumCondenserLogic.DATA_TREE_COUNT));
    }

    public int getDetectedLiquidCount() {
        return Math.max(0, data.get(VacuumCondenserLogic.DATA_LIQUID_COUNT));
    }

    public boolean isOverclocked() {
        return data.get(VacuumCondenserLogic.DATA_OVERCLOCKED) != 0;
    }

    public boolean isFilterActive() {
        return data.get(VacuumCondenserLogic.DATA_FILTER_ACTIVE) != 0;
    }

    public int getScaledPearlProgress(int maxPixels) {
        return SynthesisMath.computeScaledPixels(getPearlProgress(), getPearlMaxProgress(), maxPixels);
    }

    public int getScaledFluid(int maxPixels) {
        return SynthesisMath.computeScaledPixels(getFluidAmountMb(), getFluidCapacityMb(), maxPixels);
    }

    public int getScaledEnergy(int maxPixels) {
        return SynthesisMath.computeScaledPixels(getEnergy(), getEnergyCapacity(), maxPixels);
    }
}
