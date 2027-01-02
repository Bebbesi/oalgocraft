package com.oalgocraft.createcontrol.server;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.createcontrol.CreateControl;
import dev.ryanhcode.sable.companion.math.BoundingBox3dc;
import dev.ryanhcode.sable.sublevel.ServerSubLevel;
import java.util.OptionalInt;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.attachment.AttachmentHolder;
import org.joml.Vector3d;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

class VoidRescueAndSableTest {
    @AfterEach
    void resetSableState() {
        SableMachines.clear();
    }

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
    void targetRescueYClampsNetherAndRoofedDimensionsBelowCeiling() {
        // Nether: minY=0, maxY=255, hasCeiling=true -> default Y=312 must clamp safely below Y=127 bedrock roof.
        assertEquals(VoidRescue.CEILING_RESCUE_CAP, VoidRescue.targetRescueY(312, 0, 255, true));
        // Lower explicit config value is respected.
        assertEquals(80, VoidRescue.targetRescueY(80, 0, 255, true));
        // Shorter custom roofed dimension clamps to maxY - 16.
        assertEquals(47, VoidRescue.targetRescueY(312, 0, 63, true));
        // Tiny roofed dimension never goes below minY + 1.
        assertEquals(1, VoidRescue.targetRescueY(312, 0, 10, true));
    }

    @Test
    void targetRescueYClampsOpenDimensionsBelowBuildLimit() {
        // Overworld: minY=-64, maxY=319 -> 312 stays 312.
        assertEquals(312, VoidRescue.targetRescueY(312, -64, 319, false));
        // Configured height above maxY clamps to maxY - 4.
        assertEquals(315, VoidRescue.targetRescueY(2000, -64, 319, false));
        // Configured height below minY stays below minY so rescue check disables it.
        assertEquals(-100, VoidRescue.targetRescueY(-100, -64, 319, false));
    }

    @Test
    void findSafePocketYLocatesNearestTwoBlockAirPocketBelowCeiling() {
        // Open cavern at Y=95..100, solid netherrack above 100 and below 95.
        OptionalInt pocket = VoidRescue.findSafePocketY(112, 2, VoidRescue.CEILING_ESCAPE_MAX_Y,
                y -> y >= 95 && y <= 100);
        assertEquals(OptionalInt.of(99), pocket);

        // Single-block gap at Y=90 is not tall enough for a 2-block player; must pick Y=70..71 instead.
        OptionalInt tallOnly = VoidRescue.findSafePocketY(100, 2, VoidRescue.CEILING_ESCAPE_MAX_Y,
                y -> y == 90 || y == 70 || y == 71);
        assertEquals(OptionalInt.of(70), tallOnly);

        // Completely solid column returns empty instead of jumping above the roof.
        assertEquals(OptionalInt.empty(), VoidRescue.findSafePocketY(112, 2, VoidRescue.CEILING_ESCAPE_MAX_Y, y -> false));
        assertEquals(OptionalInt.empty(), VoidRescue.findSafePocketY(10, 50, 50, y -> true));
    }

    @Test
    void sableZeroAllocBoundsCheckMatchesInflatedBoxAndRejectsNaN() {
        BoundingBox3dc box = new StubBox(0, 10, -5, 10, 20, 5);
        assertTrue(SableMachines.isWithinBoardMargin(box, new Vec3(5, 15, 0), SableMachines.ON_BOARD));
        assertTrue(SableMachines.isWithinBoardMargin(box, new Vec3(-8, 2, -13), SableMachines.ON_BOARD));
        assertFalse(SableMachines.isWithinBoardMargin(box, new Vec3(18, 15, 0), SableMachines.ON_BOARD));
        assertFalse(SableMachines.isWithinBoardMargin(box, new Vec3(Double.NaN, 15, 0), SableMachines.ON_BOARD));
        assertFalse(SableMachines.isWithinBoardMargin(box, new Vec3(5, Double.POSITIVE_INFINITY, 0), SableMachines.ON_BOARD));
    }

    @Test
    void sableIsFiniteRejectsNullNaNAndInfinity() {
        assertTrue(SableMachines.isFinite(new Vec3(1.0, -2.5, 300.0)));
        assertFalse(SableMachines.isFinite((Vec3) null));
        assertFalse(SableMachines.isFinite(new Vec3(Double.NaN, 0, 0)));
        assertFalse(SableMachines.isFinite(new Vec3(0, Double.NEGATIVE_INFINITY, 0)));
        assertFalse(SableMachines.isFinite(new Vec3(0, 0, Double.POSITIVE_INFINITY)));

        assertTrue(SableMachines.isFinite(new Vector3d(1.0, 2.0, 3.0)));
        assertFalse(SableMachines.isFinite((Vector3d) null));
        assertFalse(SableMachines.isFinite(new Vector3d(Double.NaN, 0, 0)));
        assertFalse(SableMachines.isFinite(new Vector3d(0, Double.POSITIVE_INFINITY, 0)));
    }

    @Test
    void sableLastShipEvictsRemovedExpiredAndClearedEntries() {
        StubSubLevel ship = new StubSubLevel();
        SableMachines.updateLastShip("Alice", null, ship, new Vec3(1, 2, 3), 100);
        assertSame(ship, SableMachines.rememberedShipForTest("Alice"));

        // Still valid within REMEMBER_TICKS while not removed.
        SableMachines.updateLastShip("Alice", null, null, null, 100 + SableMachines.REMEMBER_TICKS);
        assertTrue(SableMachines.hasRememberedEntryForTest("Alice"));

        // Immediately evicted once ship is removed, even before REMEMBER_TICKS expires.
        ship.removed = true;
        SableMachines.updateLastShip("Alice", null, null, null, 101);
        assertFalse(SableMachines.hasRememberedEntryForTest("Alice"));

        // Evicted after REMEMBER_TICKS elapses.
        StubSubLevel ship2 = new StubSubLevel();
        SableMachines.updateLastShip("Bob", null, ship2, new Vec3(0, 0, 0), 200);
        SableMachines.updateLastShip("Bob", null, null, null, 200 + SableMachines.REMEMBER_TICKS + 1);
        assertFalse(SableMachines.hasRememberedEntryForTest("Bob"));

        // clearLastShips empties cache when void rescue is disabled.
        SableMachines.updateLastShip("Cara", null, ship2, new Vec3(0, 0, 0), 500);
        assertTrue(SableMachines.hasRememberedEntryForTest("Cara"));
        SableMachines.clearLastShips();
        assertFalse(SableMachines.hasRememberedEntryForTest("Cara"));
    }

    @Test
    void sableForgetClearsBothLastShipsAndPassengers() {
        StubSubLevel ship = new StubSubLevel();
        SableMachines.updateLastShip("Alice", null, ship, new Vec3(0, 1, 0), 10);
        SableMachines.addPassengerForTest(null, ship, new Vec3(0, 1, 0));
        assertTrue(SableMachines.hasRescued());

        SableMachines.forget("Alice", null);
        assertFalse(SableMachines.hasRememberedEntryForTest("Alice"));

        SableMachines.clear();
        assertFalse(SableMachines.hasRescued());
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

    @Test
    void savedOwnerExtractsAttachmentNameSafely() {
        assertEquals("", MachineOwners.savedOwner(null));
        assertEquals("", MachineOwners.savedOwner(new CompoundTag()));

        CompoundTag ownerTag = new CompoundTag();
        ownerTag.putString("name", "Engineer");
        CompoundTag attachments = new CompoundTag();
        attachments.put(CreateControl.MOD_ID + ":owner", ownerTag);
        CompoundTag root = new CompoundTag();
        root.put(AttachmentHolder.ATTACHMENTS_NBT_KEY, attachments);

        assertEquals("Engineer", MachineOwners.savedOwner(root));
    }

    @Test
    void isCreateMachineHandlesNullSafely() {
        assertFalse(MachineScanner.isCreateMachine(null));
    }

    private static final class StubSubLevel extends ServerSubLevel {
        private boolean removed;

        @Override
        public boolean isRemoved() {
            return this.removed;
        }

        @Override
        public ServerLevel getLevel() {
            return null;
        }
    }

    private record StubBox(double minX, double minY, double minZ, double maxX, double maxY, double maxZ) implements BoundingBox3dc {
        @Override
        public AABB toMojang() {
            throw new AssertionError("shipOf bounds check must not allocate AABB via toMojang()");
        }
    }
}
