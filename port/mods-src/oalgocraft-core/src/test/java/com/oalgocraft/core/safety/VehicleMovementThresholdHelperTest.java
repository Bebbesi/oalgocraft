package com.oalgocraft.core.safety;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.regex.Pattern;
import org.junit.jupiter.api.Test;

class VehicleMovementThresholdHelperTest {

    @Test
    void immersiveAircraftGetsRelaxedBoundedThresholds() {
        assertEquals(10_000.0D, VehicleMovementThresholdHelper.AIRCRAFT_MOVED_TOO_QUICKLY_SQR);
        assertEquals(4.0D, VehicleMovementThresholdHelper.AIRCRAFT_MOVED_WRONGLY_SQR);
        for (String ns : new String[] {"immersive_aircraft", "man_of_many_planes", "mts"}) {
            assertEquals(
                    VehicleMovementThresholdHelper.AIRCRAFT_MOVED_TOO_QUICKLY_SQR,
                    VehicleMovementThresholdHelper.movedTooQuicklyThreshold(ns, 100.0D, true)
            );
            assertEquals(
                    VehicleMovementThresholdHelper.AIRCRAFT_MOVED_WRONGLY_SQR,
                    VehicleMovementThresholdHelper.movedWronglyThreshold(ns, 0.0625D, true)
            );
        }
        // Never lowers an already higher threshold.
        assertEquals(
                20_000.0D,
                VehicleMovementThresholdHelper.movedTooQuicklyThreshold("immersive_aircraft", 20_000.0D, true)
        );
    }

    @Test
    void nonAircraftVehiclesKeepVanillaAntiCheatThresholds() {
        for (String ns : new String[] {"minecraft", "create", "aether", "latexcraft", "", null}) {
            assertEquals(
                    100.0D,
                    VehicleMovementThresholdHelper.movedTooQuicklyThreshold(ns, 100.0D, true),
                    "Vanilla speed anti-cheat must remain unchanged for namespace=" + ns
            );
            assertEquals(
                    0.0625D,
                    VehicleMovementThresholdHelper.movedWronglyThreshold(ns, 0.0625D, true),
                    "Vanilla moved-wrongly anti-cheat must remain unchanged for namespace=" + ns
            );
        }
    }

    @Test
    void killSwitchAndNullEntityFallbackToVanilla() {
        assertEquals(
                100.0D,
                VehicleMovementThresholdHelper.movedTooQuicklyThreshold("immersive_aircraft", 100.0D, false)
        );
        assertEquals(
                0.0625D,
                VehicleMovementThresholdHelper.movedWronglyThreshold("immersive_aircraft", 0.0625D, false)
        );
        assertEquals(100.0D, VehicleMovementThresholdHelper.movedTooQuicklyThreshold(null, 100.0D));
        assertEquals(0.0625D, VehicleMovementThresholdHelper.movedWronglyThreshold(null, 0.0625D));
    }

    @Test
    void simpleBackupsIgnoreRegexMatchesDhAndJourneyMapPlayerWaypointsOnly() {
        Pattern pattern = Pattern.compile(
                "(^|.*/)(DistantHorizons\\.sqlite(-(wal|shm))?|data/journeymap/player_waypoints\\.dat(_old|\\.[^/]+)?)$"
        );
        assertTrue(pattern.matcher("DistantHorizons.sqlite").matches());
        assertTrue(pattern.matcher("dimensions/aether/the_aether/DistantHorizons.sqlite-wal").matches());
        assertTrue(pattern.matcher("dimensions/aether/the_aether/DistantHorizons.sqlite-shm").matches());
        assertTrue(pattern.matcher("data/journeymap/player_waypoints.dat").matches());
        assertTrue(pattern.matcher("data/journeymap/player_waypoints.dat_old").matches());
        assertTrue(pattern.matcher("data/journeymap/player_waypoints.dat.tmp").matches());
        assertTrue(pattern.matcher("dimensions/the_nether/data/journeymap/player_waypoints.dat").matches());

        assertFalse(pattern.matcher("level.dat").matches());
        assertFalse(pattern.matcher("region/r.0.0.mca").matches());
        assertFalse(pattern.matcher("data/journeymap/server_waypoints.dat").matches());
        assertFalse(pattern.matcher("data/raids.dat").matches());
    }
}
