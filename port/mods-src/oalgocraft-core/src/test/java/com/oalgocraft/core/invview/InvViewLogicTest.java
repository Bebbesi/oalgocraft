package com.oalgocraft.core.invview;

import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.tree.ArgumentCommandNode;
import com.mojang.brigadier.tree.CommandNode;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.arguments.SerializableArgument;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

class InvViewLogicTest {

    @Test
    void lockManagerEnforcesExclusiveAccessAndDisconnectRelease() {
        InventoryLockManager mgr = new InventoryLockManager();
        UUID target = UUID.randomUUID();
        UUID admin1 = UUID.randomUUID();
        UUID admin2 = UUID.randomUUID();

        // Acquire inventory lock for admin1; re-entrant for admin1, blocked for admin2
        Assertions.assertTrue(mgr.tryLock(target, InventoryLockManager.ViewKind.INVENTORY, admin1));
        Assertions.assertTrue(mgr.tryLock(target, InventoryLockManager.ViewKind.INVENTORY, admin1));
        Assertions.assertFalse(mgr.tryLock(target, InventoryLockManager.ViewKind.INVENTORY, admin2));
        Assertions.assertTrue(mgr.isLockedByOther(target, InventoryLockManager.ViewKind.INVENTORY, admin2));
        Assertions.assertFalse(mgr.isLockedByOther(target, InventoryLockManager.ViewKind.INVENTORY, admin1));

        // Separate lock kind (ENDER_CHEST) can still be acquired independently
        Assertions.assertTrue(mgr.tryLock(target, InventoryLockManager.ViewKind.ENDER_CHEST, admin2));

        // Admin2 cannot release admin1's lock
        Assertions.assertFalse(mgr.release(target, InventoryLockManager.ViewKind.INVENTORY, admin2));
        Assertions.assertEquals(admin1, mgr.getHolder(target, InventoryLockManager.ViewKind.INVENTORY));

        // Disconnect cleanup releases all locks held by admin1
        Assertions.assertEquals(1, mgr.releaseAllForViewer(admin1));
        Assertions.assertNull(mgr.getHolder(target, InventoryLockManager.ViewKind.INVENTORY));
        Assertions.assertTrue(mgr.tryLock(target, InventoryLockManager.ViewKind.INVENTORY, admin2));
        Assertions.assertEquals(2, mgr.releaseAllForViewer(admin2));
    }

    @Test
    void inventorySlotMappingCoversMainHotbarArmorOffhandAndFillers() {
        // Rows 0..2 (0..26) map to main inventory 9..35
        Assertions.assertEquals(9, InvViewInventoryMenu.guiSlotToBackingIndex(0));
        Assertions.assertEquals(35, InvViewInventoryMenu.guiSlotToBackingIndex(26));
        // Row 3 (27..35) maps to hotbar 0..8
        Assertions.assertEquals(0, InvViewInventoryMenu.guiSlotToBackingIndex(27));
        Assertions.assertEquals(8, InvViewInventoryMenu.guiSlotToBackingIndex(35));
        // Row 4 (36..40) maps to armor (36..39) + offhand (40)
        Assertions.assertEquals(OfflinePlayerDataBridge.ARMOR_HELMET_IDX, InvViewInventoryMenu.guiSlotToBackingIndex(36));
        Assertions.assertEquals(OfflinePlayerDataBridge.ARMOR_CHEST_IDX, InvViewInventoryMenu.guiSlotToBackingIndex(37));
        Assertions.assertEquals(OfflinePlayerDataBridge.ARMOR_LEGS_IDX, InvViewInventoryMenu.guiSlotToBackingIndex(38));
        Assertions.assertEquals(OfflinePlayerDataBridge.ARMOR_BOOTS_IDX, InvViewInventoryMenu.guiSlotToBackingIndex(39));
        Assertions.assertEquals(OfflinePlayerDataBridge.OFFHAND_IDX, InvViewInventoryMenu.guiSlotToBackingIndex(40));
        // Slots 41..44 are locked glass-pane fillers
        for (int s = 41; s <= 44; s++) {
            Assertions.assertTrue(InvViewInventoryMenu.isFillerSlot(s));
            Assertions.assertEquals(-1, InvViewInventoryMenu.guiSlotToBackingIndex(s));
        }
        Assertions.assertFalse(InvViewInventoryMenu.isFillerSlot(40));
        Assertions.assertEquals(44, InvViewInventoryMenu.BACKPACK_SHORTCUT_SLOT);
    }

    @Test
    void backpackPaginationMathCoversAllTierSizes() {
        // Leather (18), Copper (27), Iron (54), Gold (81), Diamond (120), Netherite (144)
        Assertions.assertEquals(1, InvViewBackpackMenu.totalPages(0));
        Assertions.assertEquals(1, InvViewBackpackMenu.totalPages(-5));
        Assertions.assertEquals(1, InvViewBackpackMenu.totalPages(18));
        Assertions.assertEquals(1, InvViewBackpackMenu.totalPages(27));
        Assertions.assertEquals(1, InvViewBackpackMenu.totalPages(45));
        Assertions.assertEquals(2, InvViewBackpackMenu.totalPages(54));
        Assertions.assertEquals(2, InvViewBackpackMenu.totalPages(81));
        Assertions.assertEquals(3, InvViewBackpackMenu.totalPages(120));
        Assertions.assertEquals(4, InvViewBackpackMenu.totalPages(144));

        // Page clamping
        Assertions.assertEquals(0, InvViewBackpackMenu.clampPage(-2, 144));
        Assertions.assertEquals(0, InvViewBackpackMenu.clampPage(0, 18));
        Assertions.assertEquals(0, InvViewBackpackMenu.clampPage(3, 18));
        Assertions.assertEquals(1, InvViewBackpackMenu.clampPage(1, 54));
        Assertions.assertEquals(1, InvViewBackpackMenu.clampPage(9, 81));
        Assertions.assertEquals(2, InvViewBackpackMenu.clampPage(5, 120));
        Assertions.assertEquals(3, InvViewBackpackMenu.clampPage(3, 144));
        Assertions.assertEquals(3, InvViewBackpackMenu.clampPage(99, 144));
    }

    @Test
    void backpackSlotToIndexMappingAndControlBarBounds() {
        // 18-slot leather backpack (1 page): 0..17 editable, 18..44 out-of-range
        Assertions.assertEquals(0, InvViewBackpackMenu.guiSlotToBackpackSlot(0, 0, 18));
        Assertions.assertEquals(17, InvViewBackpackMenu.guiSlotToBackpackSlot(17, 0, 18));
        Assertions.assertEquals(-1, InvViewBackpackMenu.guiSlotToBackpackSlot(18, 0, 18));
        Assertions.assertTrue(InvViewBackpackMenu.isEditableGuiSlot(17, 0, 18));
        Assertions.assertFalse(InvViewBackpackMenu.isEditableGuiSlot(18, 0, 18));

        // 54-slot iron backpack (2 pages): page 0 = 0..44, page 1 = 45..53 (9 slots)
        Assertions.assertEquals(44, InvViewBackpackMenu.guiSlotToBackpackSlot(44, 0, 54));
        Assertions.assertEquals(45, InvViewBackpackMenu.guiSlotToBackpackSlot(0, 1, 54));
        Assertions.assertEquals(53, InvViewBackpackMenu.guiSlotToBackpackSlot(8, 1, 54));
        Assertions.assertEquals(-1, InvViewBackpackMenu.guiSlotToBackpackSlot(9, 1, 54));

        // 120-slot diamond backpack (3 pages): page 2 = 90..119 (30 slots)
        Assertions.assertEquals(90, InvViewBackpackMenu.guiSlotToBackpackSlot(0, 2, 120));
        Assertions.assertEquals(119, InvViewBackpackMenu.guiSlotToBackpackSlot(29, 2, 120));
        Assertions.assertEquals(-1, InvViewBackpackMenu.guiSlotToBackpackSlot(30, 2, 120));

        // 144-slot netherite backpack (4 pages): page 3 = 135..143 (9 slots)
        Assertions.assertEquals(135, InvViewBackpackMenu.guiSlotToBackpackSlot(0, 3, 144));
        Assertions.assertEquals(143, InvViewBackpackMenu.guiSlotToBackpackSlot(8, 3, 144));
        Assertions.assertEquals(-1, InvViewBackpackMenu.guiSlotToBackpackSlot(9, 3, 144));

        // Control bar slots 45..53 are never editable
        for (int s = 45; s <= 53; s++) {
            Assertions.assertTrue(InvViewBackpackMenu.isControlBarSlot(s));
            Assertions.assertEquals(-1, InvViewBackpackMenu.guiSlotToBackpackSlot(s, 0, 144));
            Assertions.assertFalse(InvViewBackpackMenu.isEditableGuiSlot(s, 0, 144));
        }
        Assertions.assertFalse(InvViewBackpackMenu.isControlBarSlot(44));
        Assertions.assertFalse(InvViewBackpackMenu.isControlBarSlot(54));
        Assertions.assertEquals(-1, InvViewBackpackMenu.guiSlotToBackpackSlot(-1, 0, 54));
        Assertions.assertEquals(-1, InvViewBackpackMenu.guiSlotToBackpackSlot(0, -1, 54));
    }

    @Test
    void backpackLockKindIsIndependentAndExclusive() {
        InventoryLockManager mgr = new InventoryLockManager();
        UUID target = UUID.randomUUID();
        UUID admin1 = UUID.randomUUID();
        UUID admin2 = UUID.randomUUID();

        // Admin1 holds INVENTORY, Admin2 can still acquire BACKPACK on the same target
        Assertions.assertTrue(mgr.tryLock(target, InventoryLockManager.ViewKind.INVENTORY, admin1));
        Assertions.assertTrue(mgr.tryLock(target, InventoryLockManager.ViewKind.BACKPACK, admin2));

        // Admin1 cannot acquire BACKPACK while Admin2 holds it; Admin2 is re-entrant
        Assertions.assertFalse(mgr.tryLock(target, InventoryLockManager.ViewKind.BACKPACK, admin1));
        Assertions.assertTrue(mgr.isLockedByOther(target, InventoryLockManager.ViewKind.BACKPACK, admin1));
        Assertions.assertTrue(mgr.tryLock(target, InventoryLockManager.ViewKind.BACKPACK, admin2));

        // Disconnect cleanup releases BACKPACK lock cleanly
        Assertions.assertEquals(1, mgr.releaseAllForViewer(admin2));
        Assertions.assertNull(mgr.getHolder(target, InventoryLockManager.ViewKind.BACKPACK));
        Assertions.assertTrue(mgr.tryLock(target, InventoryLockManager.ViewKind.BACKPACK, admin1));
    }

    @Test
    void sophisticatedBackpackBridgeIsSafeWhenModAbsent() {
        // In unit tests without NeoForge ModList / Sophisticated Backpacks loaded, all calls are safe no-ops
        Assertions.assertFalse(SophisticatedBackpackBridge.isAvailable());
        Assertions.assertFalse(SophisticatedBackpackBridge.isBackpackStack(null));
        Assertions.assertTrue(SophisticatedBackpackBridge.discoverBackpacks(null, null, UUID.randomUUID(), "Test").isEmpty());
        Assertions.assertTrue(SophisticatedBackpackBridge.openBackpackInventory(null).isEmpty());

        // Pure-Java item ID matching & label formatting
        Assertions.assertTrue(SophisticatedBackpackBridge.isBackpackItemId("sophisticatedbackpacks", "backpack"));
        Assertions.assertTrue(SophisticatedBackpackBridge.isBackpackItemId("sophisticatedbackpacks", "netherite_backpack"));
        Assertions.assertFalse(SophisticatedBackpackBridge.isBackpackItemId("sophisticatedbackpacks", "magnet_upgrade"));
        Assertions.assertFalse(SophisticatedBackpackBridge.isBackpackItemId("minecraft", "backpack"));
        Assertions.assertFalse(SophisticatedBackpackBridge.isBackpackItemId(null, "backpack"));

        Assertions.assertEquals("[Curios: back]", SophisticatedBackpackBridge.formatCuriosLabel("back", 0, false));
        Assertions.assertEquals("[Curios: back #2]", SophisticatedBackpackBridge.formatCuriosLabel("back", 1, false));
        Assertions.assertEquals("[Curios: back (cosmetic)]", SophisticatedBackpackBridge.formatCuriosLabel("back", 0, true));
        Assertions.assertEquals("[Hotbar #1]", SophisticatedBackpackBridge.formatInventoryLabel(0));
        Assertions.assertEquals("[Inv #12]", SophisticatedBackpackBridge.formatInventoryLabel(12));
    }

    @Test
    void registeredInvViewCommandsUseMc264SerializableArguments() {
        CommandDispatcher<CommandSourceStack> dispatcher = new CommandDispatcher<>();
        InvViewCommands.register(dispatcher);

        AtomicInteger argumentNodesChecked = new AtomicInteger();
        verifySerializableArguments(dispatcher.getRoot(), argumentNodesChecked);
        // 5 /view subcommands (target) + 2 /view bp/backpack (index) + 4 top-level aliases (target)
        // + 2 bp aliases (target + index) = 15 argument nodes
        Assertions.assertTrue(argumentNodesChecked.get() >= 15,
                "Expected at least 15 argument nodes registered, got " + argumentNodesChecked.get());
    }

    private static void verifySerializableArguments(CommandNode<CommandSourceStack> node, AtomicInteger count) {
        if (node instanceof ArgumentCommandNode<?, ?> argNode) {
            Assertions.assertNotNull(SerializableArgument.castOrThrow(argNode.getType()),
                    "Argument node '" + argNode.getName() + "' must be an MC 26.4 SerializableArgument");
            count.incrementAndGet();
        }
        for (CommandNode<CommandSourceStack> child : node.getChildren()) {
            verifySerializableArguments(child, count);
        }
    }
}
