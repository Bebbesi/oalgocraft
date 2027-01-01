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
 * Distance-independent, online+offline 9x6 vanilla chest menu backed directly by a
 * Sophisticated Backpack's {@code InventoryHandler} via {@link SophisticatedBackpackBridge}.
 * <ul>
 *   <li>GUI slots {@code 0..44}: live editable page ({@code pageIndex * 45 .. +44}); out-of-range slots are locked glass panes.</li>
 *   <li>GUI slots {@code 45..53}: locked control bar:
 *     <ul>
 *       <li>{@code 45}: Previous Page</li>
 *       <li>{@code 48}: Back to Picker / Inventory</li>
 *       <li>{@code 49}: Info icon (backpack + location + Page X/Y + Used/Total slots)</li>
 *       <li>{@code 53}: Next Page</li>
 *     </ul>
 *   </li>
 * </ul>
 */
public final class InvViewBackpackMenu extends AbstractContainerMenu {
    public static final int CONTENT_SLOTS = 45;
    public static final int CONTROL_BAR_SLOTS = 9;
    public static final int TOTAL_GUI_SLOTS = 54;

    public static final int SLOT_PREV_PAGE = 45;
    public static final int SLOT_BACK = 48;
    public static final int SLOT_INFO = 49;
    public static final int SLOT_NEXT_PAGE = 53;

    private final UUID targetUuid;
    private final UUID viewerUuid;
    private final SophisticatedBackpackBridge.BackpackInventoryHandle backpackHandle;
    private final int pageIndex;
    private final int totalBackpackSlots;
    private final int totalPages;
    private final @Nullable Runnable onPrevPage;
    private final @Nullable Runnable onNextPage;
    private final @Nullable Runnable onBack;
    private boolean keepLockOnClose;

    public InvViewBackpackMenu(
            int containerId,
            Inventory viewerInventory,
            UUID targetUuid,
            SophisticatedBackpackBridge.DiscoveredBackpack backpack,
            SophisticatedBackpackBridge.BackpackInventoryHandle backpackHandle,
            int requestedPage,
            @Nullable Runnable onPrevPage,
            @Nullable Runnable onNextPage,
            @Nullable Runnable onBack
    ) {
        super(MenuType.GENERIC_9x6, containerId);
        this.targetUuid = targetUuid;
        this.viewerUuid = viewerInventory.player.getUUID();
        this.backpackHandle = backpackHandle;
        this.totalBackpackSlots = Math.max(0, backpackHandle.getSlotCount());
        this.totalPages = totalPages(this.totalBackpackSlots);
        this.pageIndex = clampPage(requestedPage, this.totalBackpackSlots);
        this.onPrevPage = onPrevPage;
        this.onNextPage = onNextPage;
        this.onBack = onBack;

        Container liveAdapter = new BackpackContainerAdapter(backpackHandle);
        SimpleContainer lockedContainer = new SimpleContainer(TOTAL_GUI_SLOTS);
        ItemStack pane = createFillerPane();

        // Rows 0..4 (slots 0..44): live editable backpack slots or locked out-of-range panes
        for (int guiSlot = 0; guiSlot < CONTENT_SLOTS; guiSlot++) {
            int row = guiSlot / 9;
            int col = guiSlot % 9;
            int x = 8 + col * 18;
            int y = 18 + row * 18;
            int bpSlot = guiSlotToBackpackSlot(guiSlot, this.pageIndex, this.totalBackpackSlots);
            if (bpSlot >= 0) {
                this.addSlot(new BackpackSlot(liveAdapter, backpackHandle, bpSlot, x, y));
            } else {
                lockedContainer.setItem(guiSlot, pane.copy());
                this.addSlot(new LockedSlot(lockedContainer, guiSlot, x, y));
            }
        }

        // Row 5 (slots 45..53): locked control bar
        populateControlBar(lockedContainer, pane, backpack);
        for (int guiSlot = CONTENT_SLOTS; guiSlot < TOTAL_GUI_SLOTS; guiSlot++) {
            int col = guiSlot - CONTENT_SLOTS;
            int x = 8 + col * 18;
            int y = 18 + 5 * 18;
            this.addSlot(new LockedSlot(lockedContainer, guiSlot, x, y));
        }

        // Viewer main inventory (3x9)
        int viewerY = 18 + 6 * 18 + 13;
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

    private void populateControlBar(
            SimpleContainer lockedContainer,
            ItemStack pane,
            SophisticatedBackpackBridge.DiscoveredBackpack backpack
    ) {
        for (int slot = CONTENT_SLOTS; slot < TOTAL_GUI_SLOTS; slot++) {
            lockedContainer.setItem(slot, pane.copy());
        }

        // Slot 45: Previous Page
        if (this.pageIndex > 0 && this.onPrevPage != null) {
            ItemStack prev = new ItemStack(Items.ARROW);
            prev.set(DataComponents.CUSTOM_NAME,
                    Component.literal("Previous Page (" + this.pageIndex + "/" + this.totalPages + ")")
                            .withStyle(ChatFormatting.YELLOW));
            lockedContainer.setItem(SLOT_PREV_PAGE, prev);
        }

        // Slot 48: Back to Picker / Inventory
        if (this.onBack != null) {
            ItemStack back = new ItemStack(Items.OAK_DOOR);
            back.set(DataComponents.CUSTOM_NAME,
                    Component.literal("Back to Picker / Inventory").withStyle(ChatFormatting.AQUA));
            lockedContainer.setItem(SLOT_BACK, back);
        }

        // Slot 49: Info icon
        ItemStack infoIcon = backpack.stack().isEmpty() ? new ItemStack(Items.BOOK) : backpack.stack().copyWithCount(1);
        int used = this.backpackHandle.countUsedSlots();
        String bpName = backpack.stack().isEmpty() ? "Backpack" : backpack.stack().getHoverName().getString();
        infoIcon.set(DataComponents.CUSTOM_NAME,
                Component.literal(bpName + " " + backpack.locationLabel()
                                + " | Page " + (this.pageIndex + 1) + "/" + this.totalPages
                                + " | " + used + "/" + this.totalBackpackSlots + " slots")
                        .withStyle(ChatFormatting.GOLD));
        lockedContainer.setItem(SLOT_INFO, infoIcon);

        // Slot 53: Next Page
        if (this.pageIndex + 1 < this.totalPages && this.onNextPage != null) {
            ItemStack next = new ItemStack(Items.ARROW);
            next.set(DataComponents.CUSTOM_NAME,
                    Component.literal("Next Page (" + (this.pageIndex + 2) + "/" + this.totalPages + ")")
                            .withStyle(ChatFormatting.YELLOW));
            lockedContainer.setItem(SLOT_NEXT_PAGE, next);
        }
    }

    /**
     * Pure-Java total page count for a backpack with {@code totalBackpackSlots} slots (minimum 1 page).
     */
    public static int totalPages(int totalBackpackSlots) {
        if (totalBackpackSlots <= 0) {
            return 1;
        }
        return (totalBackpackSlots + CONTENT_SLOTS - 1) / CONTENT_SLOTS;
    }

    /**
     * Pure-Java page clamp into {@code [0, totalPages - 1]}.
     */
    public static int clampPage(int pageIndex, int totalBackpackSlots) {
        int maxPage = totalPages(totalBackpackSlots) - 1;
        if (pageIndex < 0) {
            return 0;
        }
        return Math.min(pageIndex, maxPage);
    }

    /**
     * Pure-Java mapping from a 9x6 GUI slot index ({@code 0..44}) on {@code pageIndex} to the
     * backing backpack slot index, or {@code -1} if out of range or in the control bar.
     */
    public static int guiSlotToBackpackSlot(int guiSlot, int pageIndex, int totalBackpackSlots) {
        if (guiSlot < 0 || guiSlot >= CONTENT_SLOTS || pageIndex < 0 || totalBackpackSlots <= 0) {
            return -1;
        }
        int bpSlot = pageIndex * CONTENT_SLOTS + guiSlot;
        return bpSlot < totalBackpackSlots ? bpSlot : -1;
    }

    public static boolean isControlBarSlot(int guiSlot) {
        return guiSlot >= CONTENT_SLOTS && guiSlot < TOTAL_GUI_SLOTS;
    }

    public static boolean isEditableGuiSlot(int guiSlot, int pageIndex, int totalBackpackSlots) {
        return guiSlotToBackpackSlot(guiSlot, pageIndex, totalBackpackSlots) >= 0;
    }

    @Override
    public void clicked(int slotId, int button, ContainerInput containerInput, Player player) {
        if (slotId >= 0 && slotId < TOTAL_GUI_SLOTS) {
            if (isControlBarSlot(slotId)) {
                if (player instanceof ServerPlayer serverViewer) {
                    handleControlBarClick(slotId, serverViewer);
                }
                return;
            }
            if (!isEditableGuiSlot(slotId, this.pageIndex, this.totalBackpackSlots)) {
                return;
            }
        }
        super.clicked(slotId, button, containerInput, player);
    }

    private void handleControlBarClick(int slotId, ServerPlayer serverViewer) {
        Runnable action = null;
        boolean preserveLock = false;
        if (slotId == SLOT_PREV_PAGE && this.pageIndex > 0 && this.onPrevPage != null) {
            action = this.onPrevPage;
            preserveLock = true;
        } else if (slotId == SLOT_NEXT_PAGE && this.pageIndex + 1 < this.totalPages && this.onNextPage != null) {
            action = this.onNextPage;
            preserveLock = true;
        } else if (slotId == SLOT_BACK && this.onBack != null) {
            action = this.onBack;
            preserveLock = false;
        }
        if (action == null) {
            return;
        }
        Runnable finalAction = action;
        boolean finalPreserveLock = preserveLock;
        serverViewer.level().getServer().execute(() -> {
            this.keepLockOnClose = finalPreserveLock;
            try {
                finalAction.run();
            } catch (RuntimeException e) {
                this.keepLockOnClose = false;
                InventoryLockManager.INSTANCE.release(targetUuid, InventoryLockManager.ViewKind.BACKPACK, viewerUuid);
                throw e;
            }
        });
    }

    @Override
    public ItemStack quickMoveStack(Player player, int index) {
        if (index < 0 || index >= this.slots.size()) {
            return ItemStack.EMPTY;
        }
        if (index < TOTAL_GUI_SLOTS && !isEditableGuiSlot(index, this.pageIndex, this.totalBackpackSlots)) {
            return ItemStack.EMPTY;
        }
        Slot slot = this.slots.get(index);
        if (!slot.hasItem()) {
            return ItemStack.EMPTY;
        }
        ItemStack stack = slot.getItem();
        ItemStack copy = stack.copy();
        int editableEnd = Math.min(CONTENT_SLOTS, Math.max(0, this.totalBackpackSlots - this.pageIndex * CONTENT_SLOTS));
        if (index < TOTAL_GUI_SLOTS) {
            if (!this.moveItemStackTo(stack, TOTAL_GUI_SLOTS, this.slots.size(), true)) {
                return ItemStack.EMPTY;
            }
        } else {
            if (editableEnd <= 0 || !this.moveItemStackTo(stack, 0, editableEnd, false)) {
                return ItemStack.EMPTY;
            }
        }
        if (stack.isEmpty()) {
            slot.setByPlayer(ItemStack.EMPTY);
        } else {
            slot.setChanged();
        }
        this.backpackHandle.markDirty();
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
            this.backpackHandle.markDirty();
        } finally {
            if (!this.keepLockOnClose) {
                InventoryLockManager.INSTANCE.release(targetUuid, InventoryLockManager.ViewKind.BACKPACK, viewerUuid);
            }
        }
    }

    static ItemStack createFillerPane() {
        Item fillerItem = BuiltInRegistries.ITEM.getValue(Identifier.withDefaultNamespace("gray_stained_glass_pane"));
        if (fillerItem == Items.AIR) {
            fillerItem = Items.BARRIER;
        }
        ItemStack pane = new ItemStack(fillerItem);
        pane.set(DataComponents.CUSTOM_NAME, Component.literal(" "));
        return pane;
    }

    private static final class BackpackContainerAdapter implements Container {
        private final SophisticatedBackpackBridge.BackpackInventoryHandle handle;

        BackpackContainerAdapter(SophisticatedBackpackBridge.BackpackInventoryHandle handle) {
            this.handle = handle;
        }

        @Override
        public int getContainerSize() {
            return handle.getSlotCount();
        }

        @Override
        public boolean isEmpty() {
            return handle.countUsedSlots() == 0;
        }

        @Override
        public ItemStack getItem(int slot) {
            return handle.getItem(slot);
        }

        @Override
        public ItemStack removeItem(int slot, int amount) {
            ItemStack cur = handle.getItem(slot);
            if (cur.isEmpty() || amount <= 0) {
                return ItemStack.EMPTY;
            }
            ItemStack copy = cur.copy();
            ItemStack split = copy.split(amount);
            handle.setItem(slot, copy);
            return split;
        }

        @Override
        public ItemStack removeItemNoUpdate(int slot) {
            ItemStack cur = handle.getItem(slot);
            if (cur.isEmpty()) {
                return ItemStack.EMPTY;
            }
            ItemStack taken = cur.copy();
            handle.setItem(slot, ItemStack.EMPTY);
            return taken;
        }

        @Override
        public void setItem(int slot, ItemStack stack) {
            handle.setItem(slot, stack == null ? ItemStack.EMPTY : stack);
        }

        @Override
        public void setChanged() {
            handle.markDirty();
        }

        @Override
        public boolean stillValid(Player player) {
            return player != null && player.isAlive();
        }

        @Override
        public void clearContent() {
            int size = handle.getSlotCount();
            for (int i = 0; i < size; i++) {
                handle.setItem(i, ItemStack.EMPTY);
            }
        }
    }

    private static final class BackpackSlot extends Slot {
        private final SophisticatedBackpackBridge.BackpackInventoryHandle handle;
        private final int bpSlot;

        BackpackSlot(
                Container container,
                SophisticatedBackpackBridge.BackpackInventoryHandle handle,
                int bpSlot,
                int x,
                int y
        ) {
            super(container, bpSlot, x, y, Slot.Section.CONTAINER);
            this.handle = handle;
            this.bpSlot = bpSlot;
        }

        @Override
        public boolean mayPlace(ItemStack stack) {
            return handle.isItemValid(bpSlot, stack);
        }

        @Override
        public int getMaxStackSize(ItemStack stack) {
            int limit = handle.getSlotLimit(bpSlot);
            return Math.min(limit, stack.getMaxStackSize());
        }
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
