package com.oalgocraft.core.rules;

import java.util.List;
import java.util.function.BooleanSupplier;
import java.util.function.IntPredicate;
import java.util.function.Predicate;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ArmorSlot;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.inventory.FurnaceResultSlot;
import net.minecraft.world.inventory.MerchantResultSlot;
import net.minecraft.world.inventory.NonInteractiveResultSlot;
import net.minecraft.world.inventory.ResultSlot;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;

/**
 * Container-click Age-lock policy: players may pick up, carry, shift-click, and store sealed items
 * between regular inventory, hotbar, offhand storage, chests, barrels, and backpacks, while
 * preventing:
 * <ol>
 *   <li>taking a sealed item out of crafting/processing/trading output slots (before inputs are consumed), and</li>
 *   <li>placing, swapping, dragging, or shift-clicking a sealed item into armor, Curios, or Accessories slots.</li>
 * </ol>
 */
public final class ContainerAgeLock {
    public static final int FIRST_ARMOR_SLOT = 36;
    public static final int LAST_ARMOR_SLOT = 39;

    private static final String CURIOS_SLOT_INTERFACE = "top.theillusivec4.curios.api.type.ICurioSlot";
    private static final String CURIOS_SLOT_CLASS = "top.theillusivec4.curios.common.inventory.CurioSlot";
    private static final String ACCESSORIES_PACKAGE_PREFIX = "io.wispforest.accessories.";
    private static final String TRINKETS_PACKAGE_PREFIX = "dev.emi.trinkets.";

    private static final ClassValue<Boolean> EQUIPMENT_SLOT_CLASS_CACHE = new ClassValue<>() {
        @Override
        protected Boolean computeValue(Class<?> type) {
            return detectCuriosOrAccessoriesSlotClass(type);
        }
    };

    private ContainerAgeLock() {
    }

    public static boolean isArmorSlotIndex(int containerSlot) {
        return containerSlot >= FIRST_ARMOR_SLOT && containerSlot <= LAST_ARMOR_SLOT;
    }

    public static boolean isCuriosOrAccessoriesSlotClass(Class<?> slotClass) {
        return slotClass != null && EQUIPMENT_SLOT_CLASS_CACHE.get(slotClass);
    }

    static boolean detectCuriosOrAccessoriesSlotClass(Class<?> slotClass) {
        for (Class<?> current = slotClass; current != null && current != Object.class; current = current.getSuperclass()) {
            if (isMatchingEquipmentType(current)) {
                return true;
            }
            for (Class<?> iface : current.getInterfaces()) {
                if (hasMatchingEquipmentInterface(iface)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean hasMatchingEquipmentInterface(Class<?> iface) {
        if (CURIOS_SLOT_INTERFACE.equals(iface.getName())) {
            return true;
        }
        for (Class<?> parent : iface.getInterfaces()) {
            if (hasMatchingEquipmentInterface(parent)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isMatchingEquipmentType(Class<?> type) {
        return isMatchingEquipmentTypeName(type.getName(), type.getSimpleName());
    }

    static boolean isMatchingEquipmentTypeName(String className, String simpleName) {
        if (CURIOS_SLOT_CLASS.equals(className) || CURIOS_SLOT_INTERFACE.equals(className)) {
            return true;
        }
        return simpleName.contains("Slot")
                && (className.startsWith(ACCESSORIES_PACKAGE_PREFIX) || className.startsWith(TRINKETS_PACKAGE_PREFIX));
    }

    public static boolean isEquipmentSlot(Slot slot) {
        if (slot == null) {
            return false;
        }
        if (slot instanceof ArmorSlot) {
            return true;
        }
        if (slot.container instanceof Inventory && isArmorSlotIndex(slot.getContainerSlot())) {
            return true;
        }
        return isCuriosOrAccessoriesSlotClass(slot.getClass());
    }

    public static boolean isOutputSlot(Slot slot) {
        if (slot == null || isEquipmentSlot(slot)) {
            return false;
        }
        if (slot instanceof ResultSlot
                || slot instanceof FurnaceResultSlot
                || slot instanceof MerchantResultSlot
                || slot instanceof NonInteractiveResultSlot) {
            return true;
        }
        if (slot.getSection() == Slot.Section.RESULT) {
            return true;
        }
        ItemStack item = slot.getItem();
        return isOutputSlotByPlacement(item.isEmpty(), slot.mayPlace(item));
    }

    /**
     * Pure placement-based fallback for modded output slots whose {@code mayPlace(ItemStack.EMPTY)}
     * may return {@code true} while rejecting non-empty items.
     */
    static boolean isOutputSlotByPlacement(boolean itemEmpty, boolean mayPlaceItem) {
        return !itemEmpty && !mayPlaceItem;
    }

    public static boolean shouldCancelClick(
            AbstractContainerMenu menu,
            int slotId,
            int button,
            ContainerInput clickType,
            Player player,
            ItemStack carried) {
        if (menu == null || player == null || slotId == -999 || slotId < 0 || slotId >= menu.slots.size()) {
            return false;
        }
        ItemAges ages = RulesManager.forSide(player.level().isClientSide());
        AgeRules rules = ages.rules();
        if (player.isCreative() && rules.exemptCreative()) {
            return false;
        }
        int playerAge = AgeLock.playerAge(player);
        if (playerAge >= rules.maxAge()) {
            return false;
        }
        Slot target = menu.slots.get(slotId);
        ItemStack targetItem = target.getItem();
        boolean slotLocked = !targetItem.isEmpty() && ages.age(targetItem) > playerAge;
        boolean equipmentSlot = isEquipmentSlot(target);
        if (!equipmentSlot && slotLocked && isOutputSlot(target)) {
            return true;
        }
        boolean carriedLocked = carried != null && !carried.isEmpty() && ages.age(carried) > playerAge;
        if (clickType == ContainerInput.PICKUP_ALL
                && carriedLocked
                && hasMatchingLockedOutputSlot(menu.slots, ages, playerAge, carried)) {
            return true;
        }
        if (equipmentSlot) {
            if (clickType == ContainerInput.SWAP) {
                return isSwapSourceLocked(player, ages, playerAge, button);
            }
            return carriedLocked;
        }
        return clickType == ContainerInput.QUICK_MOVE
                && slotLocked
                && hasCompatibleEmptyEquipmentSlot(menu.slots, targetItem);
    }

    /**
     * Policy check for modded crafting output slots (such as AE2's {@code CraftingTermSlot.doClick})
     * that execute crafts via a custom menu packet instead of vanilla's {@code AbstractContainerMenu.clicked}.
     */
    public static boolean shouldCancelDirectCraftSlot(Slot slot, Player player) {
        if (slot == null || player == null) {
            return false;
        }
        ItemStack result = slot.getItem();
        if (result == null || result.isEmpty()) {
            return false;
        }
        return shouldCancelDirectCraft(true, false, AgeLock.isLocked(player, result));
    }

    /**
     * Pure decision helper for direct crafting output slots so every boundary condition can be unit tested
     * without constructing a Minecraft player or level.
     */
    static boolean shouldCancelDirectCraft(boolean hasPlayer, boolean resultEmpty, boolean resultLocked) {
        return hasPlayer && !resultEmpty && resultLocked;
    }

    /**
     * Pure decision function kept free of Minecraft container instantiation so every click mode
     * and slot category can be unit tested directly.
     */
    static boolean shouldCancelClick(
            int slotId,
            int slotCount,
            int button,
            ContainerInput clickType,
            boolean isEquipmentSlot,
            boolean isOutputSlot,
            boolean slotLocked,
            boolean carriedLocked,
            IntPredicate isSwapButtonLocked,
            BooleanSupplier hasMatchingOutputSlot,
            BooleanSupplier hasCompatibleEmptyEquipmentSlot) {
        if (slotId == -999 || slotId < 0 || slotId >= slotCount) {
            return false;
        }
        if (isOutputSlot && slotLocked) {
            return true;
        }
        if (clickType == ContainerInput.PICKUP_ALL && carriedLocked && hasMatchingOutputSlot.getAsBoolean()) {
            return true;
        }
        if (isEquipmentSlot) {
            if (clickType == ContainerInput.SWAP) {
                return isSwapButtonLocked.test(button);
            }
            return carriedLocked;
        }
        if (clickType == ContainerInput.QUICK_MOVE && slotLocked && hasCompatibleEmptyEquipmentSlot.getAsBoolean()) {
            return true;
        }
        return false;
    }

    private static boolean isSwapSourceLocked(Player player, ItemAges ages, int playerAge, int button) {
        Inventory inventory = player.getInventory();
        if (button < 0 || button >= inventory.getContainerSize()) {
            return false;
        }
        ItemStack source = inventory.getItem(button);
        return !source.isEmpty() && ages.age(source) > playerAge;
    }

    private static boolean hasMatchingLockedOutputSlot(List<Slot> slots, ItemAges ages, int playerAge, ItemStack carried) {
        if (carried.isEmpty()) {
            return false;
        }
        for (int i = 0, n = slots.size(); i < n; i++) {
            Slot slot = slots.get(i);
            if (!isOutputSlot(slot)) {
                continue;
            }
            ItemStack item = slot.getItem();
            if (!item.isEmpty()
                    && ItemStack.isSameItemSameComponents(carried, item)
                    && ages.age(item) > playerAge) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasCompatibleEmptyEquipmentSlot(List<Slot> slots, ItemStack stack) {
        if (stack.isEmpty()) {
            return false;
        }
        for (int i = 0, n = slots.size(); i < n; i++) {
            Slot slot = slots.get(i);
            if (!isEquipmentSlot(slot) || slot.hasItem() || !slot.isActive()) {
                continue;
            }
            if (slot.mayPlace(stack)) {
                return true;
            }
        }
        return false;
    }

    /**
     * Checks armor slots {@code 36..39} only (never regular inventory {@code 0..35} or offhand
     * storage {@code 40}), clearing any locked wearable before passing it to {@code returnToInventoryOrDrop}.
     */
    public static boolean unequipLockedArmorSlots(
            int containerSize,
            java.util.function.IntFunction<ItemStack> getter,
            java.util.function.BiConsumer<Integer, ItemStack> setter,
            Predicate<ItemStack> isLocked,
            java.util.function.Consumer<ItemStack> returnToInventoryOrDrop) {
        boolean found = false;
        int end = Math.min(LAST_ARMOR_SLOT, containerSize - 1);
        for (int slot = FIRST_ARMOR_SLOT; slot <= end; slot++) {
            ItemStack stack = getter.apply(slot);
            if (stack == null || stack.isEmpty() || !isLocked.test(stack)) {
                continue;
            }
            ItemStack preserved = stack.copy();
            setter.accept(slot, ItemStack.EMPTY);
            returnToInventoryOrDrop.accept(preserved);
            found = true;
        }
        return found;
    }

    /**
     * Attempts to place a removed locked wearable into regular inventory first, dropping any
     * remaining stack only if the inventory cannot accept it.
     */
    public static void returnToInventoryOrDrop(
            ItemStack stack,
            Predicate<ItemStack> addToInventory,
            java.util.function.Consumer<ItemStack> dropFallback) {
        if (stack == null || stack.isEmpty()) {
            return;
        }
        ItemStack copy = stack.copy();
        boolean added = addToInventory.test(copy);
        if ((!added || !copy.isEmpty()) && !copy.isEmpty()) {
            dropFallback.accept(copy);
        }
    }
}
