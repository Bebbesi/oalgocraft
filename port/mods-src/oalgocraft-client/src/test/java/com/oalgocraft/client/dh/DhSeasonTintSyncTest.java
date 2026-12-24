package com.oalgocraft.client.dh;

import static org.junit.jupiter.api.Assertions.*;

import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

final class DhSeasonTintSyncTest {

    @Test
    void clearsOncePerJoinAndPerSubSeasonTransition() {
        DhSeasonTintSync.Tracker tracker = new DhSeasonTintSync.Tracker();
        Object levelA = new Object();
        AtomicInteger clears = new AtomicInteger();

        // Initial tick after join: EARLY_SPRING -> clears once
        assertTrue(tracker.onObserve(levelA, "EARLY_SPRING", 10L, () -> {
            clears.incrementAndGet();
            return true;
        }));
        assertEquals(1, clears.get());
        assertEquals("EARLY_SPRING", tracker.getLastAppliedSubSeason());

        // Steady-state ticks with same sub-season -> debounced (no-op)
        assertFalse(tracker.onObserve(levelA, "EARLY_SPRING", 20L, () -> {
            clears.incrementAndGet();
            return true;
        }));
        assertFalse(tracker.onObserve(levelA, "EARLY_SPRING", 100L, () -> {
            clears.incrementAndGet();
            return true;
        }));
        assertEquals(1, clears.get());

        // Server SyncSeasonCyclePacket arrives: EARLY_SPRING -> MID_AUTUMN -> clears once!
        assertTrue(tracker.onObserve(levelA, "MID_AUTUMN", 110L, () -> {
            clears.incrementAndGet();
            return true;
        }));
        assertEquals(2, clears.get());
        assertEquals("MID_AUTUMN", tracker.getLastAppliedSubSeason());

        // Steady-state MID_AUTUMN -> no-op
        assertFalse(tracker.onObserve(levelA, "MID_AUTUMN", 200L, () -> {
            clears.incrementAndGet();
            return true;
        }));
        assertEquals(2, clears.get());
    }

    @Test
    void retriesWithBackoffWhenDhRenderProxyNotReadyYet() {
        DhSeasonTintSync.Tracker tracker = new DhSeasonTintSync.Tracker();
        Object levelA = new Object();
        AtomicBoolean dhReady = new AtomicBoolean(false);
        AtomicInteger attempts = new AtomicInteger();

        // First attempt at tick 10 fails because DH world not loaded yet
        assertFalse(tracker.onObserve(levelA, "LATE_AUTUMN", 10L, () -> {
            attempts.incrementAndGet();
            return dhReady.get();
        }));
        assertEquals(1, attempts.get());
        assertNull(tracker.getLastAppliedSubSeason());

        // Within retry backoff window (<20 ticks) -> does NOT spam
        assertFalse(tracker.onObserve(levelA, "LATE_AUTUMN", 20L, () -> {
            attempts.incrementAndGet();
            return dhReady.get();
        }));
        assertEquals(1, attempts.get());

        // After retry interval (>=20 ticks) and DH is now ready -> succeeds once!
        dhReady.set(true);
        assertTrue(tracker.onObserve(levelA, "LATE_AUTUMN", 30L, () -> {
            attempts.incrementAndGet();
            return dhReady.get();
        }));
        assertEquals(2, attempts.get());
        assertEquals("LATE_AUTUMN", tracker.getLastAppliedSubSeason());

        // Subsequent ticks -> no-op
        assertFalse(tracker.onObserve(levelA, "LATE_AUTUMN", 60L, () -> {
            attempts.incrementAndGet();
            return true;
        }));
        assertEquals(2, attempts.get());
    }

    @Test
    void resetsOnDisconnectAndDimensionChange() {
        DhSeasonTintSync.Tracker tracker = new DhSeasonTintSync.Tracker();
        Object overworld = new Object();
        Object nether = new Object();
        AtomicInteger clears = new AtomicInteger();

        assertTrue(tracker.onObserve(overworld, "MID_AUTUMN", 10L, () -> {
            clears.incrementAndGet();
            return true;
        }));
        assertEquals(1, clears.get());

        // Switching to a new ClientLevel triggers a fresh sync even for same sub-season name
        assertTrue(tracker.onObserve(nether, "MID_AUTUMN", 20L, () -> {
            clears.incrementAndGet();
            return true;
        }));
        assertEquals(2, clears.get());

        // Disconnect (level == null) resets tracker
        assertFalse(tracker.onObserve(null, "MID_AUTUMN", 30L, () -> {
            clears.incrementAndGet();
            return true;
        }));
        assertNull(tracker.getLastAppliedSubSeason());

        // Rejoining same level instance clears cleanly once
        assertTrue(tracker.onObserve(overworld, "MID_AUTUMN", 40L, () -> {
            clears.incrementAndGet();
            return true;
        }));
        assertEquals(3, clears.get());
    }
}
