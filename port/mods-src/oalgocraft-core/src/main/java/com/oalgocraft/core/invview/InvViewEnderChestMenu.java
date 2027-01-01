package com.oalgocraft.core.invview;

import java.util.UUID;
import java.util.function.BiConsumer;
import javax.annotation.Nullable;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.Container;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.inventory.MenuType;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;

/**
 * 9x3 vanilla chest menu for viewing and editing an online or offline player's Ender Chest
 * (or read-only Curios snapshot when {@code readOnly} is {@code true}).
 */
public final class InvViewEnderChestMenu extends AbstractContainerMenu {
    public static final int SLOT_COUNT = 27;

    private final UUID targetUuid;
    private final UUID viewerUuid;
    private final InventoryLockManager.ViewKind lockKind;
    private final boolean readOnly;
    private final Runnable onCloseAction;
    private final @Nullable BiConsumer<ServerPlayer, Integer> onReadOnlySlotClick;

    public InvViewEnderChestMenu(
            int containerId,
            Inventory viewerInventory,
            UUID targetUuid,
            Container backingContainer,
            InventoryLockManager.ViewKind lockKind,
            boolean readOnly,
            Runnable onCloseAction
    ) {
        this(containerId, viewerInventory, targetUuid, backingContainer, lockKind, readOnly, onCloseAction, null);
    }

    public InvViewEnderChestMenu(
            int containerId,
            Inventory viewerInventory,
            UUID targetUuid,
            Container backingContainer,
            InventoryLockManager.ViewKind lockKind,
            boolean readOnly,
            Runnable onCloseAction,
            @Nullable BiConsumer<ServerPlayer, Integer> onReadOnlySlotClick
    ) {
        super(MenuType.GENERIC_9x3, containerId);
        this.targetUuid = targetUuid;
        this.viewerUuid = viewerInventory.player.getUUID();
        this.lockKind = lockKind;
        this.readOnly = readOnly;
        this.onCloseAction = onCloseAction;
        this.onReadOnlySlotClick = onReadOnlySlotClick;

        for (int row = 0; row < 3; row++) {
            for (int col = 0; col < 9; col++) {
                int idx = col + row * 9;
                int x = 8 + col * 18;
                int y = 18 + row * 18;
                if (readOnly) {
                    this.addSlot(new ReadOnlySlot(backingContainer, idx, x, y));
                } else {
                    this.addSlot(new Slot(backingContainer, idx, x, y, Slot.Section.CONTAINER));
                }
            }
        }

        int viewerY = 18 + 3 * 18 + 13;
        for (int row = 0; row < 3; row++) {
            for (int col = 0; col < 9; col++) {
                this.addSlot(new Slot(viewerInventory, col + row * 9 + 9, 8 + col * 18, viewerY + row * 18, Slot.Section.INVENTORY));
            }
        }
        int hotbarY = viewerY + 58;
        for (int col = 0; col < 9; col++) {
            this.addSlot(new Slot(viewerInventory, col, 8 + col * 18, hotbarY, Slot.Section.HOTBAR));
        }
    }

    @Override
    public void clicked(int slotId, int button, ContainerInput containerInput, Player player) {
        if (this.readOnly && slotId >= 0 && slotId < SLOT_COUNT) {
            if (this.onReadOnlySlotClick != null && player instanceof ServerPlayer serverViewer) {
                serverViewer.level().getServer().execute(() -> this.onReadOnlySlotClick.accept(serverViewer, slotId));
            }
            return;
        }
        super.clicked(slotId, button, containerInput, player);
    }

    @Override
    public ItemStack quickMoveStack(Player player, int index) {
        if (readOnly || index < 0 || index >= this.slots.size()) {
            return ItemStack.EMPTY;
        }
        Slot slot = this.slots.get(index);
        if (!slot.hasItem()) {
            return ItemStack.EMPTY;
        }
        ItemStack stack = slot.getItem();
        ItemStack copy = stack.copy();
        if (index < SLOT_COUNT) {
            if (!this.moveItemStackTo(stack, SLOT_COUNT, this.slots.size(), true)) {
                return ItemStack.EMPTY;
            }
        } else {
            if (!this.moveItemStackTo(stack, 0, SLOT_COUNT, false)) {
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
            InventoryLockManager.INSTANCE.release(targetUuid, lockKind, viewerUuid);
        }
    }

    private static final class ReadOnlySlot extends Slot {
        ReadOnlySlot(Container container, int slot, int x, int y) {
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
