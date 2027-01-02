package com.oalgocraft.createcontrol.server;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.BlockPos;
import org.junit.jupiter.api.Test;

class MachineActionsTest {
    @Test
    void projectsBlockAndContraptionPosWhenSableLoaded() {
        BlockPos subLevelPos = new BlockPos(20_000_012, 64, -20_000_045);
        BlockPos shipWorldPos = new BlockPos(128, 92, -410);
        AtomicBoolean called = new AtomicBoolean(false);

        BlockPos resolved = MachineActions.resolveTeleportPos(null, subLevelPos, true, true, (level, pos) -> {
            called.set(true);
            assertEquals(subLevelPos, pos);
            return shipWorldPos;
        });

        assertTrue(called.get());
        assertEquals(shipWorldPos, resolved);
    }

    @Test
    void skipsProjectionWhenSableAbsent() {
        BlockPos rawPos = new BlockPos(10, 70, 20);
        AtomicBoolean called = new AtomicBoolean(false);

        BlockPos resolved = MachineActions.resolveTeleportPos(null, rawPos, true, false, (level, pos) -> {
            called.set(true);
            return new BlockPos(999, 999, 999);
        });

        assertFalse(called.get());
        assertEquals(rawPos, resolved);
    }

    @Test
    void skipsProjectionForTrainPositionsAlreadyInWorldSpace() {
        BlockPos trainPos = new BlockPos(-300, 68, 512);
        AtomicBoolean called = new AtomicBoolean(false);

        BlockPos resolved = MachineActions.resolveTeleportPos(null, trainPos, false, true, (level, pos) -> {
            called.set(true);
            return new BlockPos(0, 0, 0);
        });

        assertFalse(called.get());
        assertEquals(trainPos, resolved);
    }

    @Test
    void fallsBackToRawPosIfProjectorReturnsNull() {
        BlockPos rawPos = new BlockPos(42, 80, -17);

        BlockPos resolved = MachineActions.resolveTeleportPos(null, rawPos, true, true, (level, pos) -> null);

        assertEquals(rawPos, resolved);
    }

    @Test
    void clampFallbackPosKeepsDestinationInsideBuildHeight() {
        assertEquals(new BlockPos(10, 71, -5), MachineActions.clampFallbackPos(new BlockPos(10, 70, -5), -64, 319));
        assertEquals(new BlockPos(10, 317, -5), MachineActions.clampFallbackPos(new BlockPos(10, 319, -5), -64, 319));
        assertEquals(new BlockPos(10, 253, -5), MachineActions.clampFallbackPos(new BlockPos(10, 300, -5), 0, 255));
        assertEquals(new BlockPos(10, -63, -5), MachineActions.clampFallbackPos(new BlockPos(10, -80, -5), -64, 319));
    }
}
