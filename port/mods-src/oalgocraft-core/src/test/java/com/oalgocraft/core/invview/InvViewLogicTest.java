package com.oalgocraft.core.invview;

import java.util.UUID;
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
    }
}
