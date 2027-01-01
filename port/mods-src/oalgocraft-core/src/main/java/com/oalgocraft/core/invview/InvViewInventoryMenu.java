package com.oalgocraft.core.invview;

import java.util.UUID;
import javax.annotation.Nullable;
import net.minecraft.ChatFormatting;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.Container;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.inventory.MenuType;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;

/**
 * 9x5 vanilla chest container menu exposing a target player's full inventory:
 * <ul>
 *   <li>GUI slots {@code 0..26}: main inventory ({@code 9..35})</li>
 *   <li>GUI slots {@code 27..35}: hotbar ({@code 0..8})</li>
 *   <li>GUI slots {@code 36..39}: armor (Helmet, Chestplate, Leggings, Boots)</li>
 *   <li>GUI slot {@code 40}: offhand</li>
 *   <li>GUI slots {@code 41..44}: locked glass-pane filler slots</li>
 * </ul>
 */
public final class InvViewInventoryMenu extends AbstractContainerMenu {
    public static final int TARGET_SLOT_COUNT = 45;
    public static final int EDITABLE_SLOT_COUNT = 41;
    public static final int FIRST_FILLER_SLOT = 41;
    public static final int LAST_FILLER_SLOT = 44;
    public static final int BACKPACK_SHORTCUT_SLOT = 44;

    private final UUID targetUuid;
    private final UUID viewerUuid;
    private final Runnable onCloseAction;
    private final @Nullable Runnable onOpenBackpacks;

    public InvViewInventoryMenu(
            int containerId,
            Inventory viewerInventory,
            UUID targetUuid,
            Container backingContainer,
            Runnable onCloseAction
    ) {
        this(containerId, viewerInventory, targetUuid, backingContainer, onCloseAction, -1, null);
    }

    public InvViewInventoryMenu(
            int containerId,
            Inventory viewerInventory,
            UUID targetUuid,
            Container backingContainer,
            Runnable onCloseAction,
            int backpackCount,
            @Nullable Runnable onOpenBackpacks
    ) {
        super(MenuType.GENERIC_9x5, containerId);
        this.targetUuid = targetUuid;
        this.viewerUuid = viewerInventory.player.getUUID();
        this.onCloseAction = onCloseAction;
        this.onOpenBackpacks = onOpenBackpacks;

        SimpleContainer filler = new SimpleContainer(4);
        Item fillerItem = BuiltInRegistries.ITEM.getValue(Identifier.withDefaultNamespace("gray_stained_glass_pane"));
        if (fillerItem == Items.AIR) {
            fillerItem = Items.BARRIER;
        }
        ItemStack pane = new ItemStack(fillerItem);
        pane.set(DataComponents.CUSTOM_NAME, Component.literal(" "));
        for (int i = 0; i < 4; i++) {
            filler.setItem(i, pane.copy());
        }
        if (onOpenBackpacks != null && backpackCount >= 0) {
            Item bpIconItem = BuiltInRegistries.ITEM.getValue(
                    Identifier.fromNamespaceAndPath(SophisticatedBackpackBridge.MOD_ID, "backpack"));
            if (bpIconItem == Items.AIR) {
                bpIconItem = Items.CHEST;
            }
            ItemStack bpShortcut = new ItemStack(bpIconItem);
            bpShortcut.set(DataComponents.CUSTOM_NAME,
                    Component.literal("Sophisticated Backpacks (" + backpackCount + ")")
                            .withStyle(backpackCount > 0 ? ChatFormatting.GOLD : ChatFormatting.GRAY));
            filler.setItem(BACKPACK_SHORTCUT_SLOT - FIRST_FILLER_SLOT, bpShortcut);
        }

        // Rows 0..4 (45 slots): target inventory + armor + offhand + 4 locked fillers
        for (int guiSlot = 0; guiSlot < TARGET_SLOT_COUNT; guiSlot++) {
            int row = guiSlot / 9;
            int col = guiSlot % 9;
            int x = 8 + col * 18;
            int y = 18 + row * 18;
            if (isFillerSlot(guiSlot)) {
                this.addSlot(new LockedSlot(filler, guiSlot - FIRST_FILLER_SLOT, x, y));
            } else {
                int backingIndex = guiSlotToBackingIndex(guiSlot);
                this.addSlot(new Slot(backingContainer, backingIndex, x, y, Slot.Section.CONTAINER));
            }
        }

        // Viewer main inventory (3x9)
        int viewerY = 18 + 5 * 18 + 13;
        for (int row = 0; row < 3; row++) {
            for (int col = 0; col < 9; col++) {
                this.addSlot(new Slot(viewerInventory, col + row * 9 + 9, 8 + col * 18, viewerY + row * 18, Slot.Section.INVENTORY));
            }
        }
        // Viewer hotbar (1x9)
        int hotbarY = viewerY + 58;
        for (int col = 0; col < 9; col++) {
            this.addSlot(new Slot(viewerInventory, col, 8 + col * 18, hotbarY, Slot.Section.HOTBAR));
        }
    }

    /**
     * Pure-Java mapping from 9x5 GUI slot index ({@code 0..40}) to canonical backing index:
     * {@code 0..8} hotbar, {@code 9..35} main, {@code 36} helmet, {@code 37} chest,
     * {@code 38} legs, {@code 39} boots, {@code 40} offhand.
     */
    public static int guiSlotToBackingIndex(int guiSlot) {
        if (guiSlot >= 0 && guiSlot < 27) {
            return guiSlot + 9;
        }
        if (guiSlot >= 27 && guiSlot < 36) {
            return guiSlot - 27;
        }
        if (guiSlot >= 36 && guiSlot <= 40) {
            return guiSlot;
        }
        return -1;
    }

    public static boolean isFillerSlot(int guiSlot) {
        return guiSlot >= FIRST_FILLER_SLOT && guiSlot <= LAST_FILLER_SLOT;
    }

    @Override
    public void clicked(int slotId, int button, ContainerInput containerInput, Player player) {
        if (slotId == BACKPACK_SHORTCUT_SLOT && this.onOpenBackpacks != null) {
            if (player instanceof ServerPlayer serverViewer) {
                serverViewer.level().getServer().execute(this.onOpenBackpacks);
            }
            return;
        }
        super.clicked(slotId, button, containerInput, player);
    }

    @Override
    public ItemStack quickMoveStack(Player player, int index) {
        if (index < 0 || index >= this.slots.size() || isFillerSlot(index)) {
            return ItemStack.EMPTY;
        }
        Slot slot = this.slots.get(index);
        if (!slot.hasItem()) {
            return ItemStack.EMPTY;
        }
        ItemStack stack = slot.getItem();
        ItemStack copy = stack.copy();
        if (index < TARGET_SLOT_COUNT) {
            if (!this.moveItemStackTo(stack, TARGET_SLOT_COUNT, this.slots.size(), true)) {
                return ItemStack.EMPTY;
            }
        } else {
            if (!this.moveItemStackTo(stack, 0, EDITABLE_SLOT_COUNT, false)) {
                return ItemStack.EMPTY;
            }
        }
        if (stack.isEmpty()) {
            slot.setByPlayer(ItemStack.EMPTY);
        } else {
            slot.setChanged();
        }
        return copy;
    }

    @Override
    public boolean stillValid(Player player) {
        return player != null && player.isAlive();
    }

    @Override
    public void removed(Player player) {
        super.removed(player);
        try {
            if (onCloseAction != null) {
                onCloseAction.run();
            }
        } finally {
            InventoryLockManager.INSTANCE.release(targetUuid, InventoryLockManager.ViewKind.INVENTORY, viewerUuid);
        }
    }

    /**
     * Live {@link Container} adapter over an online {@link ServerPlayer}'s inventory + armor + offhand.
     */
    public static Container liveContainerFor(ServerPlayer target) {
        return new Container() {
            @Override
            public int getContainerSize() {
                return OfflinePlayerDataBridge.TOTAL_INV_SLOTS;
            }

            @Override
            public boolean isEmpty() {
                for (int i = 0; i < getContainerSize(); i++) {
                    if (!getItem(i).isEmpty()) {
                        return false;
                    }
                }
                return true;
            }

            @Override
            public ItemStack getItem(int slot) {
                if (slot >= 0 && slot < OfflinePlayerDataBridge.MAIN_SLOTS) {
                    return target.getInventory().getItem(slot);
                }
                return switch (slot) {
                    case OfflinePlayerDataBridge.ARMOR_HELMET_IDX -> target.getItemBySlot(EquipmentSlot.HEAD);
                    case OfflinePlayerDataBridge.ARMOR_CHEST_IDX -> target.getItemBySlot(EquipmentSlot.CHEST);
                    case OfflinePlayerDataBridge.ARMOR_LEGS_IDX -> target.getItemBySlot(EquipmentSlot.LEGS);
                    case OfflinePlayerDataBridge.ARMOR_BOOTS_IDX -> target.getItemBySlot(EquipmentSlot.FEET);
                    case OfflinePlayerDataBridge.OFFHAND_IDX -> target.getItemBySlot(EquipmentSlot.OFFHAND);
                    default -> ItemStack.EMPTY;
                };
            }

            @Override
            public ItemStack removeItem(int slot, int amount) {
                ItemStack cur = getItem(slot);
                if (cur.isEmpty() || amount <= 0) {
                    return ItemStack.EMPTY;
                }
                ItemStack split = cur.split(amount);
                if (cur.isEmpty()) {
                    setItem(slot, ItemStack.EMPTY);
                } else {
                    setChanged();
                }
                return split;
            }

            @Override
            public ItemStack removeItemNoUpdate(int slot) {
                ItemStack cur = getItem(slot);
                if (cur.isEmpty()) {
                    return ItemStack.EMPTY;
                }
                setItem(slot, ItemStack.EMPTY);
                return cur;
            }

            @Override
            public void setItem(int slot, ItemStack stack) {
                ItemStack safe = stack == null ? ItemStack.EMPTY : stack;
                if (slot >= 0 && slot < OfflinePlayerDataBridge.MAIN_SLOTS) {
                    target.getInventory().setItem(slot, safe);
                } else {
                    switch (slot) {
                        case OfflinePlayerDataBridge.ARMOR_HELMET_IDX -> target.setItemSlot(EquipmentSlot.HEAD, safe);
                        case OfflinePlayerDataBridge.ARMOR_CHEST_IDX -> target.setItemSlot(EquipmentSlot.CHEST, safe);
                        case OfflinePlayerDataBridge.ARMOR_LEGS_IDX -> target.setItemSlot(EquipmentSlot.LEGS, safe);
                        case OfflinePlayerDataBridge.ARMOR_BOOTS_IDX -> target.setItemSlot(EquipmentSlot.FEET, safe);
                        case OfflinePlayerDataBridge.OFFHAND_IDX -> target.setItemSlot(EquipmentSlot.OFFHAND, safe);
                        default -> {
                        }
                    }
                }
                setChanged();
            }

            @Override
            public void setChanged() {
                target.getInventory().setChanged();
                target.inventoryMenu.broadcastChanges();
            }

            @Override
            public boolean stillValid(Player player) {
                return target.isAlive() && !target.isRemoved();
            }

            @Override
            public void clearContent() {
                for (int i = 0; i < getContainerSize(); i++) {
                    setItem(i, ItemStack.EMPTY);
                }
            }
        };
    }

    private static final class LockedSlot extends Slot {
        LockedSlot(Container container, int slot, int x, int y) {
            super(container, slot, x, y, Slot.Section.CONTAINER);
        }

        @Override
        public boolean mayPlace(ItemStack stack) {
            return false;
        }

        @Override
        public boolean mayPickup(Player player) {
            return false;
        }
    }
}
