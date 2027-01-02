package com.oalgocraft.core.light;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotSame;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.sun.management.ThreadMXBean;
import it.unimi.dsi.fastutil.longs.Long2IntMap;
import it.unimi.dsi.fastutil.longs.Long2IntOpenHashMap;
import it.unimi.dsi.fastutil.longs.Long2ObjectMap;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import it.unimi.dsi.fastutil.longs.LongArrayList;
import it.unimi.dsi.fastutil.longs.LongOpenHashSet;
import java.lang.management.ManagementFactory;
import java.util.ArrayList;
import java.util.List;
import java.util.Random;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.core.SectionPos;
import net.minecraft.world.level.chunk.DataLayer;
import org.junit.jupiter.api.Test;

final class ShardedLightMapTest {

    @Test
    void emptyAndFromMapEdgeCases() {
        assertSame(ShardedDataLayerMap.EMPTY, ShardedDataLayerMap.fromMap(null));
        assertSame(ShardedDataLayerMap.EMPTY, ShardedDataLayerMap.fromMap(new Long2ObjectOpenHashMap<>()));
        assertEquals(0, ShardedDataLayerMap.EMPTY.size());
        assertEquals(0, ShardedDataLayerMap.EMPTY.activeShardCount());
        assertNull(ShardedDataLayerMap.EMPTY.get(SectionPos.asLong(0, 0, 0)));
        assertFalse(ShardedDataLayerMap.EMPTY.containsKey(SectionPos.asLong(0, 0, 0)));
        assertTrue(ShardedDataLayerMap.EMPTY.toBackingMap().isEmpty());

        assertSame(ShardedTopSectionsMap.EMPTY, ShardedTopSectionsMap.fromMap(null));
        assertSame(ShardedTopSectionsMap.EMPTY, ShardedTopSectionsMap.fromMap(new Long2IntOpenHashMap()));
        assertEquals(0, ShardedTopSectionsMap.EMPTY.size());
        assertEquals(0, ShardedTopSectionsMap.EMPTY.activeShardCount());
        assertEquals(Integer.MAX_VALUE, ShardedTopSectionsMap.EMPTY.get(SectionPos.getZeroNode(0, 0), Integer.MAX_VALUE));
        assertEquals(-4, ShardedTopSectionsMap.EMPTY.get(SectionPos.getZeroNode(12, -34), -4));

        // EMPTY_TOP_MAP must ignore defaultReturnValue mutations (SkyDataLayerStorageMap.<init> safety).
        int initialDefault = ShardedTopSectionsMap.EMPTY_TOP_MAP.defaultReturnValue();
        ShardedTopSectionsMap.EMPTY_TOP_MAP.defaultReturnValue(-12345);
        ShardedTopSectionsMap.EMPTY_TOP_MAP.defaultReturnValue(99999);
        assertEquals(initialDefault, ShardedTopSectionsMap.EMPTY_TOP_MAP.defaultReturnValue());
        assertTrue(ShardedTopSectionsMap.EMPTY_TOP_MAP.isEmpty());
    }

    @Test
    void columnAlignedShardingMapsEntireVerticalColumnToOneShard() {
        int[][] columns = {
                {0, 0}, {1, -1}, {-500, 321}, {1875000, -1875000}, {-1, -1}
        };
        for (int[] col : columns) {
            int sx = col[0];
            int sz = col[1];
            long zeroNode = SectionPos.getZeroNode(sx, sz);
            int expectedDataShard = ShardedDataLayerMap.shardIndex(zeroNode);
            int expectedTopShard = ShardedTopSectionsMap.shardIndex(zeroNode);
            for (int sy = -64; sy <= 64; sy++) {
                long sec = SectionPos.asLong(sx, sy, sz);
                assertEquals(expectedDataShard, ShardedDataLayerMap.shardIndex(sec),
                        "All vertical sections of column (" + sx + "," + sz + ") must share one shard");
                assertEquals(expectedTopShard, ShardedTopSectionsMap.shardIndex(SectionPos.getZeroNode(sec)));
            }
        }
    }

    @Test
    void dataLayerDeltaCoversAddReplaceRemoveClearAndNoOp() {
        Long2ObjectOpenHashMap<DataLayer> backing = new Long2ObjectOpenHashMap<>();
        LongOpenHashSet dirty = new LongOpenHashSet();

        ShardedDataLayerMap s0 = ShardedDataLayerMap.EMPTY;
        // Empty dirty set returns exact same instance with 0 allocations.
        assertSame(s0, s0.applyDelta(dirty, backing));

        // Add-then-remove before swap (net no-op) also returns exact same instance.
        long phantomKey = SectionPos.asLong(3, 5, -7);
        dirty.add(phantomKey);
        assertSame(s0, s0.applyDelta(dirty, backing));
        dirty.clear();

        // Add a full 24-section chunk column -> exactly 1 shard becomes active.
        DataLayer[] colLayers = new DataLayer[24];
        for (int i = 0; i < 24; i++) {
            long k = SectionPos.asLong(10, i - 4, -20);
            colLayers[i] = new DataLayer(i & 15);
            backing.put(k, colLayers[i]);
            dirty.add(k);
        }
        ShardedDataLayerMap s1 = s0.applyDelta(dirty, backing);
        dirty.clear();

        assertNotSame(s0, s1);
        assertEquals(0, s0.size(), "Prior snapshot s0 must remain immutable and empty");
        assertEquals(24, s1.size());
        assertEquals(1, s1.activeShardCount());
        assertEquals(ShardedDataLayerMap.SHARD_COUNT - 1, s0.sharedShardSlots(s1));
        for (int i = 0; i < 24; i++) {
            long k = SectionPos.asLong(10, i - 4, -20);
            assertSame(colLayers[i], s1.get(k));
            assertTrue(s1.containsKey(k));
            assertNull(s0.get(k));
        }

        // Dirty key pointing to the identical DataLayer reference -> no-op, returns s1!
        dirty.add(SectionPos.asLong(10, 0, -20));
        assertSame(s1, s1.applyDelta(dirty, backing));
        dirty.clear();

        // Replace 1 section -> s1 keeps old DataLayer, s2 sees new DataLayer; 255/256 shards shared.
        long modKey = SectionPos.asLong(10, 2, -20);
        DataLayer replacement = new DataLayer(15);
        backing.put(modKey, replacement);
        dirty.add(modKey);
        ShardedDataLayerMap s2 = s1.applyDelta(dirty, backing);
        dirty.clear();

        assertSame(colLayers[6], s1.get(modKey));
        assertSame(replacement, s2.get(modKey));
        assertEquals(ShardedDataLayerMap.SHARD_COUNT - 1, s1.sharedShardSlots(s2));

        // Remove all 24 sections -> shard pruned back to null (0 active shards), s2 remains intact!
        for (int i = 0; i < 24; i++) {
            long k = SectionPos.asLong(10, i - 4, -20);
            backing.remove(k);
            dirty.add(k);
        }
        ShardedDataLayerMap s3 = s2.applyDelta(dirty, backing);
        dirty.clear();

        assertEquals(0, s3.size());
        assertEquals(0, s3.activeShardCount(), "Emptied shard must be pruned to null");
        assertEquals(24, s2.size(), "Prior snapshot s2 must remain completely intact after unload");
        assertSame(replacement, s2.get(modKey));

        // Defensive materialization round-trip.
        Long2ObjectOpenHashMap<DataLayer> materialized = s2.toBackingMap();
        assertEquals(24, materialized.size());
        assertSame(replacement, materialized.get(modKey));
    }

    @Test
    void topSectionsDeltaCoversLowestYLoweringAddRaiseLowerRemoveAndPruning() {
        Long2IntOpenHashMap backing = new Long2IntOpenHashMap();
        int lowestY = Integer.MAX_VALUE;
        backing.defaultReturnValue(lowestY);
        LongOpenHashSet dirtyCols = new LongOpenHashSet();

        ShardedTopSectionsMap t0 = ShardedTopSectionsMap.EMPTY;
        assertSame(t0, t0.applyDelta(dirtyCols, backing));

        // Column A added at sectionY = 0 -> lowestY = 0, topSections[A] = 1.
        long colA = SectionPos.getZeroNode(4, -9);
        lowestY = 0;
        backing.defaultReturnValue(lowestY);
        backing.put(colA, 1);
        dirtyCols.add(colA);
        ShardedTopSectionsMap t1 = t0.applyDelta(dirtyCols, backing);
        int t1Lowest = lowestY;
        dirtyCols.clear();

        long colAbsent = SectionPos.getZeroNode(99, 99);
        assertEquals(Integer.MAX_VALUE, t0.get(colA, Integer.MAX_VALUE));
        assertEquals(1, t1.get(colA, t1Lowest));
        assertEquals(0, t1.get(colAbsent, t1Lowest));
        assertEquals(1, t1.activeShardCount());

        // Column B added at sectionY = -4 -> lowestY lowers to -4, colA shard untouched!
        long colB = SectionPos.getZeroNode(-17, 23);
        lowestY = -4;
        backing.defaultReturnValue(lowestY);
        backing.put(colB, -3);
        dirtyCols.add(colB);
        ShardedTopSectionsMap t2 = t1.applyDelta(dirtyCols, backing);
        int t2Lowest = lowestY;
        dirtyCols.clear();

        assertEquals(1, t2.get(colA, t2Lowest));
        assertEquals(-3, t2.get(colB, t2Lowest));
        assertEquals(-4, t2.get(colAbsent, t2Lowest), "Lowering currentLowestY updates absent columns without copying shards");
        // Historical snapshot t1 still reports t1Lowest = 0 for absent columns and colB!
        assertEquals(0, t1.get(colB, t1Lowest));
        assertEquals(0, t1.get(colAbsent, t1Lowest));

        // Extreme 20-bit sectionY bounds [-524288, 524287] -> topY in [-524287, 524288] never hits ABSENT.
        long colMin = SectionPos.getZeroNode(-1000, -1000);
        long colMax = SectionPos.getZeroNode(1000, 1000);
        lowestY = -524288;
        backing.defaultReturnValue(lowestY);
        backing.put(colMin, -524287);
        backing.put(colMax, 524288);
        dirtyCols.add(colMin);
        dirtyCols.add(colMax);
        ShardedTopSectionsMap t3 = t2.applyDelta(dirtyCols, backing);
        int t3Lowest = lowestY;
        dirtyCols.clear();

        assertEquals(-524287, t3.get(colMin, t3Lowest));
        assertEquals(524288, t3.get(colMax, t3Lowest));
        assertEquals(-524288, t3.get(colAbsent, t3Lowest));

        // Remove all columns -> all shards pruned to null.
        for (long col : new long[]{colA, colB, colMin, colMax}) {
            backing.remove(col);
            dirtyCols.add(col);
        }
        ShardedTopSectionsMap t4 = t3.applyDelta(dirtyCols, backing);
        dirtyCols.clear();

        assertEquals(0, t4.size());
        assertEquals(0, t4.activeShardCount());
        assertEquals(t3Lowest, t4.get(colA, t3Lowest));
        // t3 remains completely intact and materializes cleanly.
        Long2IntOpenHashMap mat = t3.toBackingMap(t3Lowest);
        assertEquals(4, mat.size());
        assertEquals(t3Lowest, mat.defaultReturnValue());
        assertEquals(1, mat.get(colA));
        assertEquals(-3, mat.get(colB));
        assertEquals(-524287, mat.get(colMin));
        assertEquals(524288, mat.get(colMax));
        assertEquals(t3Lowest, mat.get(colAbsent));
    }

    @Test
    void differentialFuzzMatchesVanillaCloneAcross500RoundsAndHistoricalSnapshots() {
        Random rng = new Random(0x510C0FFEE264L);
        Long2ObjectOpenHashMap<DataLayer> backingData = new Long2ObjectOpenHashMap<>();
        Long2IntOpenHashMap backingTop = new Long2IntOpenHashMap();
        int lowestY = Integer.MAX_VALUE;
        backingTop.defaultReturnValue(lowestY);

        ShardedDataLayerMap cowData = ShardedDataLayerMap.EMPTY;
        ShardedTopSectionsMap cowTop = ShardedTopSectionsMap.EMPTY;

        LongArrayList keyPool = new LongArrayList();
        LongArrayList colPool = new LongArrayList();
        for (int cx = -12; cx <= 12; cx++) {
            for (int cz = -12; cz <= 12; cz++) {
                colPool.add(SectionPos.getZeroNode(cx, cz));
                for (int sy = -4; sy <= 11; sy++) {
                    keyPool.add(SectionPos.asLong(cx, sy, cz));
                }
            }
        }

        record HistoricalSnapshot(
                Long2ObjectOpenHashMap<DataLayer> vanillaData,
                ShardedDataLayerMap cowData,
                Long2IntOpenHashMap vanillaTop,
                ShardedTopSectionsMap cowTop,
                int lowestY
        ) {
        }

        List<HistoricalSnapshot> history = new ArrayList<>();
        LongOpenHashSet dirtySections = new LongOpenHashSet();
        LongOpenHashSet dirtyCols = new LongOpenHashSet();

        for (int round = 0; round < 500; round++) {
            int ops = 1 + rng.nextInt(40);
            for (int op = 0; op < ops; op++) {
                long sec = keyPool.getLong(rng.nextInt(keyPool.size()));
                int action = rng.nextInt(10);
                if (action < 5) {
                    // Add or replace section
                    DataLayer layer = new DataLayer(rng.nextInt(16));
                    backingData.put(sec, layer);
                    dirtySections.add(sec);

                    int sy = SectionPos.y(sec);
                    if (sy < lowestY) {
                        lowestY = sy;
                        backingTop.defaultReturnValue(lowestY);
                    }
                    long col = SectionPos.getZeroNode(sec);
                    if (backingTop.get(col) < sy + 1) {
                        backingTop.put(col, sy + 1);
                        dirtyCols.add(col);
                    }
                } else if (action < 8) {
                    // Remove section
                    backingData.remove(sec);
                    dirtySections.add(sec);
                    if (rng.nextBoolean()) {
                        long col = SectionPos.getZeroNode(sec);
                        if (rng.nextBoolean()) {
                            backingTop.remove(col);
                        } else {
                            backingTop.put(col, SectionPos.y(sec));
                        }
                        dirtyCols.add(col);
                    }
                } else {
                    // Copy-on-write replace same key or touch untouched key (no-op delta test)
                    DataLayer cur = backingData.get(sec);
                    if (cur != null && rng.nextBoolean()) {
                        backingData.put(sec, cur.copy());
                    }
                    dirtySections.add(sec);
                }
            }

            cowData = cowData.applyDelta(dirtySections, backingData);
            cowTop = cowTop.applyDelta(dirtyCols, backingTop);
            dirtySections.clear();
            dirtyCols.clear();

            assertEquals(backingData.size(), cowData.size(), "Round " + round + " data size mismatch");
            assertEquals(backingTop.size(), cowTop.size(), "Round " + round + " top size mismatch");

            if (round % 25 == 0) {
                Long2ObjectOpenHashMap<DataLayer> vanillaDataSnap = backingData.clone();
                Long2IntOpenHashMap vanillaTopSnap = backingTop.clone();
                history.add(new HistoricalSnapshot(vanillaDataSnap, cowData, vanillaTopSnap, cowTop, lowestY));

                for (Long2ObjectMap.Entry<DataLayer> e : vanillaDataSnap.long2ObjectEntrySet()) {
                    assertSame(e.getValue(), cowData.get(e.getLongKey()));
                    assertTrue(cowData.containsKey(e.getLongKey()));
                }
                for (Long2IntMap.Entry e : vanillaTopSnap.long2IntEntrySet()) {
                    assertEquals(e.getIntValue(), cowTop.get(e.getLongKey(), lowestY));
                }
            }
        }

        // Verify EVERY historical snapshot remained 100% isolated and unchanged after 500 subsequent mutations!
        for (int i = 0; i < history.size(); i++) {
            HistoricalSnapshot snap = history.get(i);
            assertEquals(snap.vanillaData.size(), snap.cowData.size(), "Historical snapshot " + i + " mutated");
            assertEquals(snap.vanillaTop.size(), snap.cowTop.size(), "Historical top snapshot " + i + " mutated");
            for (int k = 0; k < keyPool.size(); k += 7) {
                long sec = keyPool.getLong(k);
                assertSame(snap.vanillaData.get(sec), snap.cowData.get(sec), "Snapshot " + i + " data mismatch");
                assertEquals(snap.vanillaData.containsKey(sec), snap.cowData.containsKey(sec));
            }
            for (int c = 0; c < colPool.size(); c++) {
                long col = colPool.getLong(c);
                assertEquals(snap.vanillaTop.get(col), snap.cowTop.get(col, snap.lowestY),
                        "Snapshot " + i + " topSections mismatch");
            }
        }
    }

    @Test
    void concurrentReadersObserveAtomicConsistentSnapshotsUnderContinuousWriterChurn() throws Exception {
        record PublishedLightState(
                int generation,
                ShardedDataLayerMap dataMap,
                ShardedTopSectionsMap topMap,
                int lowestY
        ) {
        }

        // 128 sections across 32 columns; every generation updates an entire column atomically to value = gen & 15.
        final int columnCount = 32;
        final int sectionsPerColumn = 4;
        final long[] cols = new long[columnCount];
        final long[][] secs = new long[columnCount][sectionsPerColumn];
        for (int c = 0; c < columnCount; c++) {
            int sx = (c - 16) * 3;
            int sz = (c % 7) - 3;
            cols[c] = SectionPos.getZeroNode(sx, sz);
            for (int s = 0; s < sectionsPerColumn; s++) {
                secs[c][s] = SectionPos.asLong(sx, s, sz);
            }
        }

        Long2ObjectOpenHashMap<DataLayer> backingData = new Long2ObjectOpenHashMap<>();
        Long2IntOpenHashMap backingTop = new Long2IntOpenHashMap();
        backingTop.defaultReturnValue(0);
        for (int c = 0; c < columnCount; c++) {
            backingTop.put(cols[c], sectionsPerColumn);
            for (int s = 0; s < sectionsPerColumn; s++) {
                backingData.put(secs[c][s], new DataLayer(1));
            }
        }

        AtomicReference<PublishedLightState> visible = new AtomicReference<>(new PublishedLightState(
                1,
                ShardedDataLayerMap.fromMap(backingData),
                ShardedTopSectionsMap.fromMap(backingTop),
                0
        ));
        PublishedLightState pinnedInitial = visible.get();

        AtomicBoolean running = new AtomicBoolean(true);
        CountDownLatch readersReady = new CountDownLatch(4);
        ExecutorService pool = Executors.newFixedThreadPool(4);
        List<Future<?>> readers = new ArrayList<>();
        try {
            for (int r = 0; r < 4; r++) {
                readers.add(pool.submit(() -> {
                    readersReady.countDown();
                    while (running.get()) {
                        PublishedLightState snap = visible.get();
                        // Every section in a column within a snapshot must agree on its coherent value (or all absent when unloaded).
                        for (int c = 0; c < columnCount; c++) {
                            int topY = snap.topMap.get(cols[c], snap.lowestY);
                            DataLayer first = snap.dataMap.get(secs[c][0]);
                            if (topY == snap.lowestY) {
                                // Column was unloaded in this snapshot -> all sections must be null.
                                for (int s = 0; s < sectionsPerColumn; s++) {
                                    assertNull(snap.dataMap.get(secs[c][s]),
                                            "Torn unload read in gen " + snap.generation);
                                }
                            } else {
                                assertEquals(sectionsPerColumn, topY);
                                int expectedLevel = first.get(0, 0, 0);
                                for (int s = 1; s < sectionsPerColumn; s++) {
                                    DataLayer dl = snap.dataMap.get(secs[c][s]);
                                    assertEquals(expectedLevel, dl.get(0, 0, 0),
                                            "Torn column update read in gen " + snap.generation);
                                }
                            }
                        }
                        // Pinned initial snapshot must never change under concurrent writes!
                        assertEquals(1, pinnedInitial.dataMap.get(secs[0][0]).get(0, 0, 0));
                    }
                }));
            }

            readersReady.await();

            ShardedDataLayerMap curData = pinnedInitial.dataMap;
            ShardedTopSectionsMap curTop = pinnedInitial.topMap;
            LongOpenHashSet dirtySec = new LongOpenHashSet();
            LongOpenHashSet dirtyCol = new LongOpenHashSet();

            for (int gen = 2; gen <= 1500; gen++) {
                int c = gen % columnCount;
                boolean unload = (gen % 17 == 0);
                if (unload) {
                    backingTop.remove(cols[c]);
                    for (int s = 0; s < sectionsPerColumn; s++) {
                        backingData.remove(secs[c][s]);
                        dirtySec.add(secs[c][s]);
                    }
                } else {
                    int lvl = (gen % 15) + 1;
                    backingTop.put(cols[c], sectionsPerColumn);
                    for (int s = 0; s < sectionsPerColumn; s++) {
                        backingData.put(secs[c][s], new DataLayer(lvl));
                        dirtySec.add(secs[c][s]);
                    }
                }
                dirtyCol.add(cols[c]);

                curData = curData.applyDelta(dirtySec, backingData);
                curTop = curTop.applyDelta(dirtyCol, backingTop);
                dirtySec.clear();
                dirtyCol.clear();

                visible.set(new PublishedLightState(gen, curData, curTop, 0));
            }
        } finally {
            running.set(false);
            pool.shutdown();
        }

        for (Future<?> f : readers) {
            f.get();
        }
    }

    @Test
    void shardedSwapReducesAllocationByOver95PercentOnRealisticWorldSize() {
        // Simulate 2,600 loaded chunks x 24 vertical sections = 62,400 sections (~1.5 MiB vanilla clone!).
        final int chunkRadius = 25; // 51 x 51 = 2,601 chunks
        Long2ObjectOpenHashMap<DataLayer> backing = new Long2ObjectOpenHashMap<>(65536);
        Long2IntOpenHashMap topBacking = new Long2IntOpenHashMap(4096);
        topBacking.defaultReturnValue(-4);
        DataLayer sharedLayer = new DataLayer(0);

        for (int cx = -chunkRadius; cx <= chunkRadius; cx++) {
            for (int cz = -chunkRadius; cz <= chunkRadius; cz++) {
                topBacking.put(SectionPos.getZeroNode(cx, cz), 20);
                for (int sy = -4; sy < 20; sy++) {
                    backing.put(SectionPos.asLong(cx, sy, cz), sharedLayer);
                }
            }
        }

        ShardedDataLayerMap cowData = ShardedDataLayerMap.fromMap(backing);
        ShardedTopSectionsMap cowTop = ShardedTopSectionsMap.fromMap(topBacking);

        // Dirty 1 full chunk column (24 vertical sections).
        LongOpenHashSet dirtyChunk = new LongOpenHashSet(24);
        DataLayer updated = new DataLayer(12);
        for (int sy = -4; sy < 20; sy++) {
            long sec = SectionPos.asLong(0, sy, 0);
            backing.put(sec, updated);
            dirtyChunk.add(sec);
        }

        ShardedDataLayerMap afterOneChunk = cowData.applyDelta(dirtyChunk, backing);
        assertEquals(ShardedDataLayerMap.SHARD_COUNT - 1, cowData.sharedShardSlots(afterOneChunk),
                "Dirtying 1 full 24-section chunk must copy exactly 1 of 256 shards");

        // Sky topSections during ordinary light propagation (no section add/remove) allocates 0 bytes!
        LongOpenHashSet emptyDirtyCols = new LongOpenHashSet();
        assertSame(cowTop, cowTop.applyDelta(emptyDirtyCols, topBacking));

        // Measure actual thread-allocated bytes over 20 swaps: vanilla clone() vs sharded CoW applyDelta().
        java.lang.management.ThreadMXBean rawBean = ManagementFactory.getThreadMXBean();
        if (rawBean instanceof ThreadMXBean sunBean && sunBean.isThreadAllocatedMemorySupported()) {
            sunBean.setThreadAllocatedMemoryEnabled(true);
            final int iterations = 20;

            // Warmup JIT
            for (int i = 0; i < 5; i++) {
                backing.clone();
                topBacking.clone();
                cowData.applyDelta(dirtyChunk, backing);
            }

            long beforeVanilla = sunBean.getCurrentThreadAllocatedBytes();
            int vanillaSink = 0;
            for (int i = 0; i < iterations; i++) {
                Long2ObjectOpenHashMap<DataLayer> cloned = backing.clone();
                Long2IntOpenHashMap clonedTop = topBacking.clone();
                vanillaSink += cloned.size() + clonedTop.size();
            }
            long vanillaBytes = sunBean.getCurrentThreadAllocatedBytes() - beforeVanilla;

            long beforeCow = sunBean.getCurrentThreadAllocatedBytes();
            int cowSink = 0;
            ShardedDataLayerMap cur = cowData;
            for (int i = 0; i < iterations; i++) {
                DataLayer nextVal = new DataLayer(i & 15);
                for (int sy = -4; sy < 20; sy++) {
                    backing.put(SectionPos.asLong(0, sy, 0), nextVal);
                }
                cur = cur.applyDelta(dirtyChunk, backing);
                ShardedTopSectionsMap topSnap = cowTop.applyDelta(emptyDirtyCols, topBacking);
                cowSink += cur.activeShardCount() + topSnap.activeShardCount();
            }
            long cowBytes = sunBean.getCurrentThreadAllocatedBytes() - beforeCow;

            assertTrue(vanillaSink > 0 && cowSink > 0);
            assertTrue(vanillaBytes > 0, "Expected measurable vanilla clone allocations");
            double ratio = (double) cowBytes / (double) vanillaBytes;
            assertTrue(ratio < 0.05,
                    "Expected >95% allocation reduction vs vanilla clone(), got cow=" + cowBytes
                            + " B vs vanilla=" + vanillaBytes + " B (ratio=" + ratio + ")");
        }
    }
}
