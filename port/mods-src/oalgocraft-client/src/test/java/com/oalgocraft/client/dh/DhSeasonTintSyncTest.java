package com.oalgocraft.client.dh;

import static org.junit.jupiter.api.Assertions.*;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

final class DhSeasonTintSyncTest {

    public static final class FakeApiResult {
        public final boolean success;

        public FakeApiResult(boolean success) {
            this.success = success;
        }
    }

    public static final class FakeColorCache {
        static int clears = 0;

        public static void clearCachedTints() {
            clears++;
        }
    }

    public static final class FakeRenderProxy {
        int reloads = 0;
        int clears = 0;
        boolean reloadSuccess = true;
        boolean reloadThrows = false;

        public FakeApiResult reloadRenderDataCache() {
            reloads++;
            if (reloadThrows) {
                throw new UnsupportedOperationException("reload unavailable");
            }
            return new FakeApiResult(reloadSuccess);
        }

        public FakeApiResult clearRenderDataCache() {
            clears++;
            return new FakeApiResult(true);
        }
    }

    @Test
    void skipsInitialEarlySpringJoinAndClearsOnSubSeasonTransitions() {
        DhSeasonTintSync.Tracker tracker = new DhSeasonTintSync.Tracker();
        Object levelA = new Object();
        AtomicInteger clears = new AtomicInteger();

        // Initial tick after join at default EARLY_SPRING -> records without clearing DH caches!
        assertFalse(tracker.onObserve(levelA, "EARLY_SPRING", 10L, () -> {
            clears.incrementAndGet();
            return true;
        }));
        assertEquals(0, clears.get());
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
        assertEquals(0, clears.get());

        // Server SyncSeasonCyclePacket arrives: EARLY_SPRING -> MID_AUTUMN -> refreshes once!
        assertTrue(tracker.onObserve(levelA, "MID_AUTUMN", 110L, () -> {
            clears.incrementAndGet();
            return true;
        }));
        assertEquals(1, clears.get());
        assertEquals("MID_AUTUMN", tracker.getLastAppliedSubSeason());

        // Steady-state MID_AUTUMN -> no-op
        assertFalse(tracker.onObserve(levelA, "MID_AUTUMN", 200L, () -> {
            clears.incrementAndGet();
            return true;
        }));
        assertEquals(1, clears.get());

        // Cycling back MID_AUTUMN -> EARLY_SPRING MUST refresh because it's a real transition
        assertTrue(tracker.onObserve(levelA, "EARLY_SPRING", 300L, () -> {
            clears.incrementAndGet();
            return true;
        }));
        assertEquals(2, clears.get());
        assertEquals("EARLY_SPRING", tracker.getLastAppliedSubSeason());
    }

    @Test
    void refreshesImmediatelyWhenFirstObservationIsNonDefaultSubSeason() {
        DhSeasonTintSync.Tracker tracker = new DhSeasonTintSync.Tracker();
        Object levelA = new Object();
        AtomicInteger clears = new AtomicInteger();

        assertTrue(tracker.onObserve(levelA, "WINTER", 10L, () -> {
            clears.incrementAndGet();
            return true;
        }));
        assertEquals(1, clears.get());
        assertEquals("WINTER", tracker.getLastAppliedSubSeason());
    }

    @Test
    void prefersReloadRenderDataCacheAndFallsBackToClearRenderDataCache() throws Exception {
        FakeColorCache.clears = 0;
        FakeRenderProxy proxy = new FakeRenderProxy();
        Method clearTints = FakeColorCache.class.getMethod("clearCachedTints");
        Method reload = FakeRenderProxy.class.getMethod("reloadRenderDataCache");
        Method clear = FakeRenderProxy.class.getMethod("clearRenderDataCache");
        Field success = FakeApiResult.class.getField("success");

        // Null proxy -> no-op
        assertFalse(DhSeasonTintSync.refreshTintAndRenderCache(null, clearTints, reload, clear, success));
        assertEquals(0, FakeColorCache.clears);

        // Preferred path: calls clearCachedTints + reloadRenderDataCache (never clearRenderDataCache)
        assertTrue(DhSeasonTintSync.refreshTintAndRenderCache(proxy, clearTints, reload, clear, success));
        assertEquals(1, FakeColorCache.clears);
        assertEquals(1, proxy.reloads);
        assertEquals(0, proxy.clears);

        // Failed DhApiResult (e.g. "No world loaded") -> returns false so tracker retries without destructive clear
        proxy.reloadSuccess = false;
        assertFalse(DhSeasonTintSync.refreshTintAndRenderCache(proxy, clearTints, reload, clear, success));
        assertEquals(2, FakeColorCache.clears);
        assertEquals(2, proxy.reloads);
        assertEquals(0, proxy.clears);

        // Missing reloadRenderDataCache -> falls back to clearRenderDataCache
        assertTrue(DhSeasonTintSync.refreshTintAndRenderCache(proxy, clearTints, null, clear, success));
        assertEquals(3, FakeColorCache.clears);
        assertEquals(2, proxy.reloads);
        assertEquals(1, proxy.clears);

        // reloadRenderDataCache throwing -> falls back to clearRenderDataCache
        proxy.reloadSuccess = true;
        proxy.reloadThrows = true;
        assertTrue(DhSeasonTintSync.refreshTintAndRenderCache(proxy, clearTints, reload, clear, success));
        assertEquals(4, FakeColorCache.clears);
        assertEquals(3, proxy.reloads);
        assertEquals(2, proxy.clears);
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
