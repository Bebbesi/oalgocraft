package com.oalgocraft.core.safety;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class UnknownEntityPacketWarnGuardTest {
    private static final long ONE_SEC = 1_000_000_000L;

    @BeforeEach
    void reset() {
        UnknownEntityPacketWarnGuard.resetAll();
    }

    @Test
    void pairingPassengersSkipsRemovedOrUnwatchedVehicle() {
        assertFalse(UnknownEntityPacketWarnGuard.shouldEmitPairingPassengers(false, true, false, false, true));
        assertFalse(UnknownEntityPacketWarnGuard.shouldEmitPairingPassengers(true, false, false, false, true));
        assertFalse(UnknownEntityPacketWarnGuard.shouldEmitPairingPassengers(true, true, true, false, true));
        assertFalse(UnknownEntityPacketWarnGuard.shouldEmitPairingPassengers(true, true, true, true, true));
        assertFalse(UnknownEntityPacketWarnGuard.shouldEmitPairingPassengers(true, true, false, false, false));
        assertTrue(UnknownEntityPacketWarnGuard.shouldEmitPairingPassengers(true, true, false, true, false));
        assertTrue(UnknownEntityPacketWarnGuard.shouldEmitPairingPassengers(true, true, false, false, true));
    }

    @Test
    void entityAttachmentSyncSkipsRemovedOrDisconnectedPlayer() {
        assertTrue(UnknownEntityPacketWarnGuard.shouldSkipEntityAttachmentSync(false, false, false, false, true));
        assertTrue(UnknownEntityPacketWarnGuard.shouldSkipEntityAttachmentSync(true, true, false, false, true));
        assertTrue(UnknownEntityPacketWarnGuard.shouldSkipEntityAttachmentSync(true, false, true, true, true));
        assertTrue(UnknownEntityPacketWarnGuard.shouldSkipEntityAttachmentSync(true, false, true, false, false));
        assertFalse(UnknownEntityPacketWarnGuard.shouldSkipEntityAttachmentSync(true, false, true, false, true));
        assertFalse(UnknownEntityPacketWarnGuard.shouldSkipEntityAttachmentSync(true, false, false, false, false));
    }

    @Test
    void steadyStateDowngradesOneShotButWarnsOnRepeatedEntityId() {
        int level = 1001;
        long t0 = 10 * ONE_SEC;
        // First hit establishes level change timestamp; move past 5s transition window.
        assertFalse(UnknownEntityPacketWarnGuard.shouldWarnUnknownPassengers(42, 200, true, level, t0));
        long steady = t0 + 6 * ONE_SEC;
        assertFalse(UnknownEntityPacketWarnGuard.shouldWarnUnknownPassengers(42, 200, true, level, steady));
        // Third hit on the same unknown ID escalates to WARN (persistent bug signal).
        assertTrue(UnknownEntityPacketWarnGuard.shouldWarnUnknownPassengers(42, 200, true, level, steady + 1));
        // Subsequent hits throttle until repeat interval (+10).
        for (int i = 4; i < 13; i++) {
            assertFalse(UnknownEntityPacketWarnGuard.shouldWarnUnknownPassengers(42, 200, true, level, steady + i));
        }
        assertTrue(UnknownEntityPacketWarnGuard.shouldWarnUnknownPassengers(42, 200, true, level, steady + 13));
    }

    @Test
    void transitionWindowSuppressesSingleRaceButStillEscalatesStorm() {
        int level = 2002;
        long t0 = 5 * ONE_SEC;
        for (int i = 1; i < UnknownEntityPacketWarnGuard.TRANSITION_WARN_FIRST_HIT; i++) {
            assertFalse(UnknownEntityPacketWarnGuard.shouldWarnUnknownAttachments(77, 10, false, level, t0 + i));
        }
        assertTrue(UnknownEntityPacketWarnGuard.shouldWarnUnknownAttachments(
                77, 10, false, level, t0 + UnknownEntityPacketWarnGuard.TRANSITION_WARN_FIRST_HIT));
    }

    @Test
    void levelSwitchClearsPriorCounts() {
        long t0 = 10 * ONE_SEC;
        assertFalse(UnknownEntityPacketWarnGuard.shouldWarnUnknownPassengers(99, 200, true, 1, t0));
        assertFalse(UnknownEntityPacketWarnGuard.shouldWarnUnknownPassengers(99, 200, true, 1, t0 + 6 * ONE_SEC));
        assertTrue(UnknownEntityPacketWarnGuard.shouldWarnUnknownPassengers(99, 200, true, 1, t0 + 7 * ONE_SEC));
        // New level resets state cleanly.
        assertFalse(UnknownEntityPacketWarnGuard.shouldWarnUnknownPassengers(99, 200, true, 2, t0 + 8 * ONE_SEC));
    }

    @Test
    void trackerStaysBoundedUnderManyUniqueIds() {
        UnknownEntityPacketWarnGuard.Tracker tracker = new UnknownEntityPacketWarnGuard.Tracker();
        long t0 = 0L;
        for (int id = 0; id < 1000; id++) {
            assertFalse(tracker.shouldWarn(id, 500, true, 5, t0 + 10 * ONE_SEC + id));
        }
        // Old evicted ID restarts at count 1 instead of warning immediately.
        assertFalse(tracker.shouldWarn(0, 500, true, 5, t0 + 20 * ONE_SEC));
    }
}
