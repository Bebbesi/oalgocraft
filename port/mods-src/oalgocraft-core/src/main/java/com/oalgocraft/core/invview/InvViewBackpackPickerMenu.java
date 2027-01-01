package com.oalgocraft.core.invview;

import java.util.List;
import java.util.function.BiConsumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.component.DataComponents;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.Container;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.inventory.MenuType;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;

/**
 * 9x3 (or 9x6 when &gt; 27 backpacks) picker menu listing every discovered Sophisticated Backpack
 * for an online or offline player. Clicking any backpack icon opens its {@link InvViewBackpackMenu}
 * on the server thread.
 */
public final class InvViewBackpackPickerMenu extends AbstractContainerMenu {
    public static final int SMALL_SLOTS = 27;
    public static final int LARGE_SLOTS = 54;

    private final List<SophisticatedBackpackBridge.DiscoveredBackpack> backpacks;
    private final int containerSlots;
    private final BiConsumer<ServerPlayer, SophisticatedBackpackBridge.DiscoveredBackpack> onSelect;

    public InvViewBackpackPickerMenu(
            int containerId,
            Inventory viewerInventory,
            List<SophisticatedBackpackBridge.DiscoveredBackpack> backpacks,
            BiConsumer<ServerPlayer, SophisticatedBackpackBridge.DiscoveredBackpack> onSelect
    ) {
        super(backpacks.size() > SMALL_SLOTS ? MenuType.GENERIC_9x6 : MenuType.GENERIC_9x3, containerId);
        this.backpacks = List.copyOf(backpacks);
        this.containerSlots = this.backpacks.size() > SMALL_SLOTS ? LARGE_SLOTS : SMALL_SLOTS;
        this.onSelect = onSelect;

        int rows = this.containerSlots / 9;
        SimpleContainer display = new SimpleContainer(this.containerSlots);
        ItemStack pane = InvViewBackpackMenu.createFillerPane();

        for (int i = 0; i < this.containerSlots; i++) {
            if (i < this.backpacks.size()) {
                SophisticatedBackpackBridge.DiscoveredBackpack bp = this.backpacks.get(i);
                ItemStack icon = bp.stack().isEmpty() ? new ItemStack(Items.CHEST) : bp.stack().copyWithCount(1);
                String bpName = bp.stack().isEmpty() ? "Backpack" : bp.stack().getHoverName().getString();
                icon.set(DataComponents.CUSTOM_NAME,
                        Component.literal("#" + bp.index() + " " + bpName + " " + bp.locationLabel()
                                        + " (" + bp.usedSlots() + "/" + bp.slotCount() + ")")
                                .withStyle(ChatFormatting.GOLD));
                display.setItem(i, icon);
            } else {
                display.setItem(i, pane.copy());
            }
        }

        for (int row = 0; row < rows; row++) {
            for (int col = 0; col < 9; col++) {
                int idx = col + row * 9;
                this.addSlot(new LockedSlot(display, idx, 8 + col * 18, 18 + row * 18));
            }
        }

        int viewerY = 18 + rows * 18 + 13;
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
        if (slotId >= 0 && slotId < this.containerSlots) {
            if (slotId < this.backpacks.size() && player instanceof ServerPlayer serverViewer && this.onSelect != null) {
                SophisticatedBackpackBridge.DiscoveredBackpack chosen = this.backpacks.get(slotId);
                serverViewer.level().getServer().execute(() -> this.onSelect.accept(serverViewer, chosen));
            }
            return;
        }
        super.clicked(slotId, button, containerInput, player);
    }

    @Override
    public ItemStack quickMoveStack(Player player, int index) {
        return ItemStack.EMPTY;
    }

    @Override
    public boolean stillValid(Player player) {
        return player != null && player.isAlive();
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
