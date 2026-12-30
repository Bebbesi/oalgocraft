package com.oalgocraft.createcontrol.server;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.concurrent.atomic.AtomicBoolean;
import org.junit.jupiter.api.Test;

class VoidRescueAndSableTest {
    @Test
    void emptyProtectionFastPathDoesNotTouchServer() {
        VoidRescue.tickProtection(null);
    }

    @Test
    void floorScanSkipsEmptyAndBedrockFreeSectionsAndShortCircuitsAir() {
        AtomicBoolean probed = new AtomicBoolean(false);
        assertFalse(VoidRescue.shouldScanFloorSection(true, () -> {
            probed.set(true);
            return true;
        }));
        assertFalse(probed.get());

        assertFalse(VoidRescue.shouldScanFloorSection(false, () -> {
            probed.set(true);
            return false;
        }));
        assertTrue(probed.get());

        assertTrue(VoidRescue.shouldScanFloorSection(false, () -> true));
    }

    @Test
    void setPlacerHandlesNullNestedAndRestoreCleanly() {
        assertNull(MachineOwners.setPlacer(null));
        assertNull(MachineOwners.setPlacer("Alice"));
        assertEquals("Alice", MachineOwners.setPlacer(null));
        assertNull(MachineOwners.setPlacer("Bob"));
        assertEquals("Bob", MachineOwners.setPlacer("Alice"));
        assertEquals("Alice", MachineOwners.setPlacer(null));
        assertNull(MachineOwners.setPlacer(null));
    }
}
