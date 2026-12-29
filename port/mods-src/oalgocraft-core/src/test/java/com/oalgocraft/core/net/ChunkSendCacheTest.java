package com.oalgocraft.core.net;

import static org.junit.jupiter.api.Assertions.*;

import java.lang.reflect.Method;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.network.PlayerChunkSender;
import net.minecraft.world.level.chunk.LevelChunk;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

final class ChunkSendCacheTest {
    @BeforeEach
    void setUp() {
        ChunkSendCache.resetForTest();
    }

    @AfterEach
    void tearDown() {
        ChunkSendCache.resetForTest();
    }

    @Test
    void hitAndMissReuseSameImmutablePacket() {
        Object level = new Object();
        long pos = packPos(3, -5);
        AtomicInteger builds = new AtomicInteger();

        String p1 = ChunkSendCache.getOrCompute(level, pos, () -> "pkt-" + builds.incrementAndGet());
        String p2 = ChunkSendCache.getOrCompute(level, pos, () -> "pkt-" + builds.incrementAndGet());

        assertSame(p1, p2);
        assertEquals(1, builds.get());
        assertEquals(1, ChunkSendCache.cachedEntryCount(level));

        ChunkSendCache.MetricsSnapshot snap = ChunkSendCache.snapshot();
        assertEquals(1, snap.misses());
        assertEquals(1, snap.hits());
        assertEquals(0, snap.evictions());
    }

    @Test
    void dirtyInvalidationForcesRebuildForBlockLightAndBeUpdates() {
        Object level = new Object();
        long pos = packPos(10, 20);
        AtomicInteger builds = new AtomicInteger();

        String v1 = ChunkSendCache.getOrCompute(level, pos, () -> "v" + builds.incrementAndGet());
        assertEquals("v1", v1);

        // Simulate block change / light update / BE change
        ChunkSendCache.markDirty(level, pos);
        assertEquals(0, ChunkSendCache.cachedEntryCount(level));

        String v2 = ChunkSendCache.getOrCompute(level, pos, () -> "v" + builds.incrementAndGet());
        assertEquals("v2", v2);
        assertNotSame(v1, v2);
        assertEquals(2, builds.get());

        // Subsequent send hits v2
        String v2Hit = ChunkSendCache.getOrCompute(level, pos, () -> "v" + builds.incrementAndGet());
        assertSame(v2, v2Hit);
        assertEquals(2, builds.get());
        assertEquals(1, ChunkSendCache.snapshot().invalidations());
    }

    @Test
    void concurrentInvalidationDuringBuildPreventsStaleCacheInsert() throws Exception {
        Object level = new Object();
        long pos = packPos(7, 8);
        CountDownLatch insideFactory = new CountDownLatch(1);
        CountDownLatch allowFinish = new CountDownLatch(1);

        ExecutorService pool = Executors.newSingleThreadExecutor();
        try {
            Future<String> f = pool.submit(() -> ChunkSendCache.getOrCompute(level, pos, () -> {
                insideFactory.countDown();
                try {
                    assertTrue(allowFinish.await(5, TimeUnit.SECONDS));
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                }
                return "stale-snapshot";
            }));

            assertTrue(insideFactory.await(5, TimeUnit.SECONDS));
            // Light or block update arrives while packet is being built
            ChunkSendCache.markDirty(level, pos);
            allowFinish.countDown();

            assertEquals("stale-snapshot", f.get(5, TimeUnit.SECONDS));
            // Must NOT have been inserted into cache
            assertEquals(0, ChunkSendCache.cachedEntryCount(level));
            assertEquals(1, ChunkSendCache.snapshot().staleBuilds());

            // Next request builds fresh packet and caches it
            String fresh = ChunkSendCache.getOrCompute(level, pos, () -> "fresh-snapshot");
            assertEquals("fresh-snapshot", fresh);
            assertEquals(1, ChunkSendCache.cachedEntryCount(level));
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    void lruEvictionIsBoundedAndAccessOrder() {
        ChunkSendCache.setMaxEntriesForTest(3);
        Object level = new Object();

        ChunkSendCache.getOrCompute(level, packPos(0, 0), () -> "c0");
        ChunkSendCache.getOrCompute(level, packPos(1, 0), () -> "c1");
        ChunkSendCache.getOrCompute(level, packPos(2, 0), () -> "c2");
        // Touch c0 so c1 becomes eldest
        assertEquals("c0", ChunkSendCache.getOrCompute(level, packPos(0, 0), () -> "c0-new"));

        // Insert c3 -> evicts c1
        ChunkSendCache.getOrCompute(level, packPos(3, 0), () -> "c3");
        assertEquals(3, ChunkSendCache.cachedEntryCount(level));
        assertEquals(1, ChunkSendCache.snapshot().evictions());

        // c0, c2, c3 are still hits; c1 must rebuild
        assertEquals("c0", ChunkSendCache.getOrCompute(level, packPos(0, 0), () -> "miss"));
        assertEquals("c2", ChunkSendCache.getOrCompute(level, packPos(2, 0), () -> "miss"));
        assertEquals("c3", ChunkSendCache.getOrCompute(level, packPos(3, 0), () -> "miss"));
        assertEquals("c1-rebuilt", ChunkSendCache.getOrCompute(level, packPos(1, 0), () -> "c1-rebuilt"));
    }

    @Test
    void chunkUnloadAndLevelUnloadCleanUpCompletely() {
        Object level1 = new Object();
        Object level2 = new Object();

        ChunkSendCache.getOrCompute(level1, packPos(1, 1), () -> "l1-a");
        ChunkSendCache.getOrCompute(level1, packPos(2, 2), () -> "l1-b");
        ChunkSendCache.getOrCompute(level2, packPos(1, 1), () -> "l2-a");

        assertEquals(2, ChunkSendCache.trackedLevelCount());
        assertEquals(2, ChunkSendCache.cachedEntryCount(level1));

        ChunkSendCache.onChunkUnload(level1, packPos(1, 1));
        assertEquals(1, ChunkSendCache.cachedEntryCount(level1));

        ChunkSendCache.onLevelUnload(level1);
        assertEquals(0, ChunkSendCache.cachedEntryCount(level1));
        assertEquals(1, ChunkSendCache.trackedLevelCount());
        assertEquals(1, ChunkSendCache.cachedEntryCount(level2));
        assertEquals(1, ChunkSendCache.snapshot().levelPurges());
    }

    @Test
    void weakHashMapDoesNotRetainUnclosedOldWorldLevel() {
        Object ephemeralLevel = new Object();
        WeakReference<Object> ref = new WeakReference<>(ephemeralLevel);
        ChunkSendCache.getOrCompute(ephemeralLevel, packPos(0, 0), () -> "pkt");
        assertEquals(1, ChunkSendCache.cachedEntryCount(ephemeralLevel));

        ephemeralLevel = null;
        for (int i = 0; i < 10 && ref.get() != null; i++) {
            System.gc();
            try {
                Thread.sleep(20);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                break;
            }
        }
        assertNull(ref.get(), "ChunkSendCache must not strongly retain ServerLevel keys");
    }

    @Test
    void killSwitchBypassesCacheWithoutRetainingEntries() {
        ChunkSendCache.setEnabledForTest(false);
        Object level = new Object();
        AtomicInteger builds = new AtomicInteger();

        String a = ChunkSendCache.getOrCompute(level, packPos(0, 0), () -> "p" + builds.incrementAndGet());
        String b = ChunkSendCache.getOrCompute(level, packPos(0, 0), () -> "p" + builds.incrementAndGet());

        assertEquals("p1", a);
        assertEquals("p2", b);
        assertEquals(0, ChunkSendCache.cachedEntryCount(level));
        assertEquals(0, ChunkSendCache.trackedLevelCount());
    }

    @Test
    void multiThreadedAccessAndInvalidationsAreThreadSafe() throws Exception {
        Object level = new Object();
        ExecutorService pool = Executors.newFixedThreadPool(4);
        try {
            List<Future<?>> futures = new ArrayList<>();
            for (int t = 0; t < 4; t++) {
                final int tid = t;
                futures.add(pool.submit(() -> {
                    for (int i = 0; i < 500; i++) {
                        long pos = packPos(i % 32, tid);
                        String v = ChunkSendCache.getOrCompute(level, pos, () -> "pkt-" + pos);
                        assertNotNull(v);
                        if ((i & 7) == 0) {
                            ChunkSendCache.markDirty(level, pos);
                        }
                    }
                }));
            }
            for (Future<?> f : futures) {
                f.get(10, TimeUnit.SECONDS);
            }
            assertTrue(ChunkSendCache.formatSummary().contains("ChunkSendCache["));
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    void diagonalChunkCoordsDoNotTreeifyOrBoxOnMarkDirty() {
        Object level = new Object();
        // Diagonal chunk positions (i, i) all had Long.hashCode == 0 (i ^ i == 0),
        // which treeified LinkedHashMap<Long, Long> and triggered Class.getGenericInterfaces().
        for (int i = 0; i < 64; i++) {
            long pos = packPos(i, i);
            final int idx = i;
            assertEquals("diag-" + idx, ChunkSendCache.getOrCompute(level, pos, () -> "diag-" + idx));
        }
        assertEquals(64, ChunkSendCache.cachedEntryCount(level));
        for (int round = 0; round < 50; round++) {
            for (int i = 0; i < 64; i++) {
                ChunkSendCache.markDirty(level, packPos(i, i));
            }
        }
        assertEquals(0, ChunkSendCache.cachedEntryCount(level));
    }

    @Test
    void repeatedMarkDirtyOnAbsentAndSentinelPositionsSkipsRedundantInvalidations() {
        Object level = new Object();
        long hotPos = packPos(4, 9);
        long cachedOther = packPos(12, 13);

        // Cache two chunks so level stays active while hotPos is repeatedly marked dirty.
        assertEquals("hot-v1", ChunkSendCache.getOrCompute(level, hotPos, () -> "hot-v1"));
        assertEquals("other-v1", ChunkSendCache.getOrCompute(level, cachedOther, () -> "other-v1"));

        // First markDirty evicts hotPos and records 1 invalidation.
        ChunkSendCache.markDirty(level, hotPos);
        assertEquals(1, ChunkSendCache.cachedEntryCount(level));
        assertEquals(1, ChunkSendCache.snapshot().invalidations());

        // Repeated markDirty on the same already-evicted chunk takes the lock-free absent fast-path.
        for (int i = 0; i < 100; i++) {
            ChunkSendCache.markDirty(level, hotPos);
        }
        assertEquals(1, ChunkSendCache.snapshot().invalidations());

        // Re-caching hotPos clears lastKnownAbsent so subsequent markDirty still evicts properly.
        assertEquals("hot-v2", ChunkSendCache.getOrCompute(level, hotPos, () -> "hot-v2"));
        assertEquals(2, ChunkSendCache.cachedEntryCount(level));
        ChunkSendCache.markDirty(level, hotPos);
        assertEquals(1, ChunkSendCache.cachedEntryCount(level));
        assertEquals(2, ChunkSendCache.snapshot().invalidations());

        // Sentinel Long.MIN_VALUE chunk key must never be bypassed by absent tracking.
        assertEquals("min-v1", ChunkSendCache.getOrCompute(level, Long.MIN_VALUE, () -> "min-v1"));
        ChunkSendCache.markDirty(level, Long.MIN_VALUE);
        assertEquals("min-v2", ChunkSendCache.getOrCompute(level, Long.MIN_VALUE, () -> "min-v2"));
        assertEquals(2, ChunkSendCache.cachedEntryCount(level));

        // Draining all entries transitions cache to quiescent-empty fast-path.
        ChunkSendCache.markDirty(level, cachedOther);
        ChunkSendCache.markDirty(level, Long.MIN_VALUE);
        assertEquals(0, ChunkSendCache.cachedEntryCount(level));
        long invBefore = ChunkSendCache.snapshot().invalidations();
        ChunkSendCache.markDirty(level, packPos(99, 99));
        ChunkSendCache.onChunkUnload(level, packPos(99, 99));
        assertEquals(invBefore, ChunkSendCache.snapshot().invalidations());
    }

    @Test
    void mixinsAppliedToChunkSendAndInvalidationTargets() {
        assertHasMethodContaining(PlayerChunkSender.class, "oalgo$getOrBuildChunkPacket");
        assertHasMethodContaining(ServerChunkCache.class, "oalgo$onBlockChanged");
        assertHasMethodContaining(ServerChunkCache.class, "oalgo$onLightUpdate");
        assertHasMethodContaining(ServerLevel.class, "oalgo$onSendBlockUpdated");
        assertHasMethodContaining(ServerLevel.class, "oalgo$onChunkUnload");
        assertHasMethodContaining(ServerLevel.class, "oalgo$onLevelClose");
        assertHasMethodContaining(ServerLevel.class, "oalgo$getCachedWorldBorder");
        assertHasMethodContaining(ServerLevel.class, "oalgo$storeCachedWorldBorder");
        assertHasMethodContaining(ServerLevel.class, "oalgo$clearCachedWorldBorder");
        assertHasMethodContaining(
                net.minecraft.server.network.ServerGamePacketListenerImpl.class,
                "oalgo$demoteStandingOnAirLog");
        assertHasMethodContaining(LevelChunk.class, "oalgo$onSetBlockEntity");
        assertHasMethodContaining(LevelChunk.class, "oalgo$onRemoveBlockEntity");
        assertHasMethodContaining(LevelChunk.class, "oalgo$onMarkUnsaved");
    }

    private static void assertHasMethodContaining(Class<?> target, String needle) {
        boolean found = Arrays.stream(target.getDeclaredMethods())
                .map(Method::getName)
                .anyMatch(name -> name.contains(needle));
        assertTrue(found, "Expected mixin method containing '" + needle + "' on " + target.getName());
    }

    private static long packPos(int x, int z) {
        return ((long) x & 0xFFFFFFFFL) | (((long) z & 0xFFFFFFFFL) << 32);
    }
}
