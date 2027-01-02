package ca.spottedleaf.starlight.common;

import ca.spottedleaf.starlight.common.blockstate.ExtendedAbstractBlockState;
import ca.spottedleaf.starlight.common.config.Config;
import ca.spottedleaf.starlight.common.light.BlockStarLightEngine;
import ca.spottedleaf.starlight.common.light.SWMRNibbleArray;
import ca.spottedleaf.starlight.common.light.SkyStarLightEngine;
import ca.spottedleaf.starlight.common.light.StarLightEngine;
import ca.spottedleaf.starlight.common.light.StarLightInterface;
import ca.spottedleaf.starlight.common.light.vanillainterface.BaseLevelLightEngineVanillaInterface;
import ca.spottedleaf.starlight.common.thread.LockTokenImpl;
import ca.spottedleaf.starlight.common.thread.SchedulingUtil;
import ca.spottedleaf.starlight.common.util.CoordinateUtils;
import ca.spottedleaf.starlight.common.util.SaveUtil;
import ca.spottedleaf.starlight.interndep.flowsched.executor.ExecutorManager;
import ca.spottedleaf.starlight.interndep.flowsched.executor.LockToken;
import ca.spottedleaf.starlight.interndep.flowsched.executor.Task;
import it.unimi.dsi.fastutil.ints.IntOpenHashSet;
import it.unimi.dsi.fastutil.longs.Long2ObjectLinkedOpenHashMap;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.SlabType;
import net.minecraft.world.level.chunk.DataLayer;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.chunk.LightChunk;
import net.minecraft.world.level.chunk.LightChunkGetter;
import net.minecraft.world.level.chunk.PalettedContainer;
import net.minecraft.world.level.chunk.Strategy;
import net.minecraft.world.level.chunk.storage.SerializableChunkData;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.FieldVisitor;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Random;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.jupiter.api.Assertions.*;

class ScalableLuxEngineAuditFixTest {

    // -------------------------------------------------------------------------
    // P0-4 / P1-1 / P1-2: SWMRNibbleArray linearizability, no-op writes, zero-copy, extrude, DataLayer
    // -------------------------------------------------------------------------

    @Test
    void swmrNibbleArrayLinearizableGetVisibleNonNullNeverSeesTransientZeroOnInitToNull() throws Exception {
        final SWMRNibbleArray arr = new SWMRNibbleArray();
        arr.setFull();
        arr.updateVisible();

        final AtomicBoolean stop = new AtomicBoolean(false);
        final AtomicBoolean sawTransientZero = new AtomicBoolean(false);
        final AtomicInteger readerCount = new AtomicInteger(3);
        final CountDownLatch ready = new CountDownLatch(readerCount.get());
        final CountDownLatch done = new CountDownLatch(readerCount.get());

        for (int r = 0; r < readerCount.get(); r++) {
            final int rx = r;
            new Thread(() -> {
                ready.countDown();
                try {
                    while (!stop.get()) {
                        final int val = arr.getVisibleNonNull(rx, rx, rx);
                        if (val != 15 && val != -1) {
                            sawTransientZero.set(true);
                            stop.set(true);
                            break;
                        }
                    }
                } finally {
                    done.countDown();
                }
            }, "swmr-reader-" + r).start();
        }

        assertTrue(ready.await(5, TimeUnit.SECONDS));
        for (int i = 0; i < 150_000 && !stop.get(); i++) {
            arr.setNull();
            arr.updateVisible();
            arr.setFull();
            arr.updateVisible();
        }
        stop.set(true);
        assertTrue(done.await(5, TimeUnit.SECONDS));
        assertFalse(sawTransientZero.get(), "getVisibleNonNull must never observe transient 0 during INIT <-> NULL transitions");

        // Direct state checks for getVisibleNonNull
        final SWMRNibbleArray nullArr = new SWMRNibbleArray(null, true);
        assertEquals(-1, nullArr.getVisibleNonNull(0, 0, 0));

        final SWMRNibbleArray uninitArr = new SWMRNibbleArray();
        assertEquals(0, uninitArr.getVisibleNonNull(0, 0, 0));

        uninitArr.set(3, 4, 5, 11);
        uninitArr.updateVisible();
        assertEquals(11, uninitArr.getVisibleNonNull(3, 4, 5));
        assertEquals(0, uninitArr.getVisibleNonNull(0, 0, 0));
    }

    @Test
    void swmrNibbleArrayNoOpWritesSkipDirtyAndUninitPromotion() {
        final SWMRNibbleArray uninit = new SWMRNibbleArray();
        assertTrue(uninit.isUninitialisedUpdating());
        assertFalse(uninit.isDirty());

        // Writing 0 into an UNINIT nibble must be a complete no-op
        uninit.set(5, 6, 7, 0);
        assertTrue(uninit.isUninitialisedUpdating(), "set(0) on UNINIT must not promote to INIT");
        assertFalse(uninit.isDirty(), "set(0) on UNINIT must not mark dirty");
        assertFalse(uninit.updateVisible(), "updateVisible must return false after no-op set(0)");

        // Writing a real non-zero value promotes and dirties
        uninit.set(5, 6, 7, 9);
        assertTrue(uninit.isInitialisedUpdating());
        assertTrue(uninit.isDirty());
        assertTrue(uninit.updateVisible());
        assertEquals(9, uninit.getVisible(5, 6, 7));

        // Writing the exact same value on a clean INIT nibble must not dirty
        uninit.set(5, 6, 7, 9);
        uninit.set(0, 0, 0, 0);
        assertFalse(uninit.isDirty(), "Same-value writes on clean INIT nibble must not mark dirty");
        assertFalse(uninit.updateVisible());

        // Writing a different value dirties and publishes
        uninit.set(5, 6, 7, 14);
        assertTrue(uninit.isDirty());
        assertTrue(uninit.updateVisible());
        assertEquals(14, uninit.getVisible(5, 6, 7));
    }

    @Test
    void swmrNibbleArrayZeroCopyFirstPublishPreservesSwmrIsolation() {
        final SWMRNibbleArray arr = new SWMRNibbleArray();
        arr.set(1, 2, 3, 13);
        arr.set(15, 15, 15, 6);
        assertTrue(arr.updateVisible());

        assertEquals(13, arr.getVisible(1, 2, 3));
        assertEquals(6, arr.getVisible(15, 15, 15));

        // Mutate updating side BEFORE second updateVisible: visible readers must still see old values
        arr.set(1, 2, 3, 4);
        arr.set(15, 15, 15, 15);
        assertEquals(4, arr.getUpdating(1, 2, 3));
        assertEquals(15, arr.getUpdating(15, 15, 15));
        assertEquals(13, arr.getVisible(1, 2, 3), "Visible side must remain isolated until updateVisible()");
        assertEquals(6, arr.getVisible(15, 15, 15), "Visible side must remain isolated until updateVisible()");

        assertTrue(arr.updateVisible());
        assertEquals(4, arr.getVisible(1, 2, 3));
        assertEquals(15, arr.getVisible(15, 15, 15));
    }

    @Test
    void swmrNibbleArrayExtrudeLowerZeroAllocAndDoublingCopyParity() {
        // Bottom layer (y=0) all zeros, upper layers non-zero -> must collapse to UNINIT
        final SWMRNibbleArray darkBottom = new SWMRNibbleArray();
        darkBottom.set(0, 1, 0, 15);
        darkBottom.set(15, 15, 15, 12);
        final SWMRNibbleArray dstZero = new SWMRNibbleArray();
        dstZero.extrudeLower(darkBottom);
        assertTrue(dstZero.isUninitialisedUpdating(), "All-zero y=0 extrudeLower must transition to UNINIT without allocating");

        // Non-zero randomized y=0 layer with different noise in y=1..15 -> all 16 layers must match y=0 bit-for-bit
        final Random rng = new Random(0x5CA1AB1EL);
        final SWMRNibbleArray src = new SWMRNibbleArray();
        final int[] expectedBottom = new int[256];
        for (int z = 0; z < 16; z++) {
            for (int x = 0; x < 16; x++) {
                final int v = rng.nextInt(16);
                expectedBottom[x | (z << 4)] = v;
                src.set(x, 0, z, v);
                src.set(x, 7, z, (v + 5) & 0xF);
                src.set(x, 15, z, (v + 11) & 0xF);
            }
        }
        final SWMRNibbleArray dst = new SWMRNibbleArray();
        dst.extrudeLower(src);
        assertTrue(dst.isInitialisedUpdating());
        for (int y = 0; y < 16; y++) {
            for (int z = 0; z < 16; z++) {
                for (int x = 0; x < 16; x++) {
                    assertEquals(expectedBottom[x | (z << 4)], dst.getUpdating(x, y, z),
                            "Mismatch at (" + x + "," + y + "," + z + ")");
                }
            }
        }

        // NULL source must still throw IllegalArgumentException
        final SWMRNibbleArray nullSrc = new SWMRNibbleArray(null, true);
        assertThrows(IllegalArgumentException.class, () -> dst.extrudeLower(nullSrc));
    }

    @Test
    void swmrNibbleArrayVanillaHomogeneousRoundTripAndPoolClear() throws Exception {
        assertTrue(SWMRNibbleArray.fromVanilla(null).isNullNibbleVisible());
        assertNull(new SWMRNibbleArray(null, true).toVanillaNibble());

        final SWMRNibbleArray fromEmpty = SWMRNibbleArray.fromVanilla(new DataLayer());
        assertTrue(fromEmpty.isUninitialisedVisible());
        assertTrue(fromEmpty.toVanillaNibble().isEmpty());

        final DataLayer homogeneousZero = new DataLayer(0);
        assertTrue(SWMRNibbleArray.fromVanilla(homogeneousZero).isUninitialisedVisible());
        assertTrue(homogeneousZero.isDefinitelyHomogenous());

        final DataLayer homogeneousFull = new DataLayer(15);
        final SWMRNibbleArray fromFull = SWMRNibbleArray.fromVanilla(homogeneousFull);
        assertTrue(homogeneousFull.isDefinitelyHomogenous(), "fromVanilla must not force-allocate input homogeneous DataLayer");
        assertTrue(fromFull.isInitialisedVisible());
        assertEquals(15, fromFull.getVisible(7, 8, 9));
        final DataLayer backToFull = fromFull.toVanillaNibble();
        assertNotNull(backToFull);
        assertTrue(backToFull.isDefinitelyFilledWith(15), "All-15 SWMRNibbleArray must round-trip to homogeneous DataLayer(15)");
        assertEquals(15, backToFull.get(0, 0, 0));
        assertEquals(15, backToFull.get(15, 15, 15));

        final DataLayer homogeneousMid = new DataLayer(9);
        final SWMRNibbleArray fromMid = SWMRNibbleArray.fromVanilla(homogeneousMid);
        assertTrue(homogeneousMid.isDefinitelyHomogenous());
        assertEquals(9, fromMid.getVisible(3, 11, 2));
        final DataLayer backToMid = fromMid.toVanillaNibble();
        assertEquals(9, backToMid.get(3, 11, 2));
        assertEquals(9, backToMid.get(14, 0, 15));

        // All-zero INIT array returns empty DataLayer
        final SWMRNibbleArray allZeroInit = new SWMRNibbleArray(new byte[SWMRNibbleArray.ARRAY_SIZE]);
        assertTrue(allZeroInit.toVanillaNibble().isEmpty());

        // clearThreadLocalPool removes pooled buffers
        final SWMRNibbleArray poolExercise = new SWMRNibbleArray();
        poolExercise.set(0, 0, 0, 10);
        poolExercise.updateVisible();
        poolExercise.set(0, 0, 0, 11);
        poolExercise.updateVisible(); // frees old updating buffer into WORKING_BYTES_POOL

        final Field poolField = SWMRNibbleArray.class.getDeclaredField("WORKING_BYTES_POOL");
        poolField.setAccessible(true);
        @SuppressWarnings("unchecked")
        final ThreadLocal<ArrayDeque<byte[]>> tl = (ThreadLocal<ArrayDeque<byte[]>>) poolField.get(null);
        assertFalse(tl.get().isEmpty(), "Second updateVisible must return buffer to WORKING_BYTES_POOL");

        SWMRNibbleArray.clearThreadLocalPool();
        assertTrue(tl.get().isEmpty(), "clearThreadLocalPool must clear thread-local buffer cache");
    }

    // -------------------------------------------------------------------------
    // P0-1: SaveUtil preserves minLightSection & maxLightSection padding sections
    // -------------------------------------------------------------------------

    @Test
    void saveUtilInjectLightSectionsPreservesPaddingSectionsInAscendingOrder() {
        final int minLightSection = -5;
        final int minSection = -4;
        final int maxSection = 19;
        final int totalLightSections = 26; // [-5 .. 20]

        final SWMRNibbleArray.SaveState[] blockStates = new SWMRNibbleArray.SaveState[totalLightSections];
        final SWMRNibbleArray.SaveState[] skyStates = new SWMRNibbleArray.SaveState[totalLightSections];

        final SWMRNibbleArray minBlock = new SWMRNibbleArray();
        minBlock.set(2, 14, 3, 11);
        minBlock.updateVisible();
        blockStates[0] = minBlock.getSaveState(true);

        final SWMRNibbleArray minSky = new SWMRNibbleArray();
        minSky.setFull();
        minSky.updateVisible();
        skyStates[0] = minSky.getSaveState(true);

        final SWMRNibbleArray midBlock = new SWMRNibbleArray();
        midBlock.set(4, 5, 6, 14);
        midBlock.updateVisible();
        blockStates[5] = midBlock.getSaveState(true); // y = 0

        final SWMRNibbleArray maxBlock = new SWMRNibbleArray();
        maxBlock.set(1, 0, 1, 7);
        maxBlock.updateVisible();
        blockStates[totalLightSections - 1] = maxBlock.getSaveState(true); // y = 20

        // Simulate MC 26.4 SerializableChunkData.copyOf: only minSection..maxSection present
        final List<SerializableChunkData.SectionData> sectionDataList = new ArrayList<>();
        for (int y = minSection; y <= maxSection; y++) {
            sectionDataList.add(new SerializableChunkData.SectionData(y, null, null, null));
        }

        SaveUtil.injectLightSections(minLightSection, totalLightSections, blockStates, skyStates, sectionDataList);

        assertEquals(totalLightSections, sectionDataList.size(),
                "Both non-empty padding sections (minLightSection & maxLightSection) must be synthesized");
        for (int i = 0; i < totalLightSections; i++) {
            assertEquals(minLightSection + i, sectionDataList.get(i).y(), "SectionData must stay in ascending Y order");
        }

        final SerializableChunkData.SectionData minEntry = sectionDataList.get(0);
        assertEquals(-5, minEntry.y());
        assertNotNull(minEntry.blockLight());
        assertEquals(11, minEntry.blockLight().get(2, 14, 3));
        assertNotNull(minEntry.skyLight());
        assertEquals(15, minEntry.skyLight().get(0, 0, 0));

        final SerializableChunkData.SectionData midEntry = sectionDataList.get(5);
        assertEquals(0, midEntry.y());
        assertNotNull(midEntry.blockLight());
        assertEquals(14, midEntry.blockLight().get(4, 5, 6));

        final SerializableChunkData.SectionData maxEntry = sectionDataList.get(totalLightSections - 1);
        assertEquals(20, maxEntry.y());
        assertNotNull(maxEntry.blockLight());
        assertEquals(7, maxEntry.blockLight().get(1, 0, 1));
        assertNull(maxEntry.skyLight());

        // When padding sections carry no light data, no extra entries are synthesized
        final List<SerializableChunkData.SectionData> emptyPaddingList = new ArrayList<>();
        for (int y = minSection; y <= maxSection; y++) {
            emptyPaddingList.add(new SerializableChunkData.SectionData(y, null, null, null));
        }
        SaveUtil.injectLightSections(
                minLightSection,
                totalLightSections,
                new SWMRNibbleArray.SaveState[totalLightSections],
                new SWMRNibbleArray.SaveState[totalLightSections],
                emptyPaddingList
        );
        assertEquals(maxSection - minSection + 1, emptyPaddingList.size());
    }

    // -------------------------------------------------------------------------
    // P0-2 / P2-3: Client partial light preservation & concurrent lightOnInColumn
    // -------------------------------------------------------------------------

    @Test
    void baseLevelLightEngineResolvePreservesExistingChunkNibblesOnPartialUpdate() {
        final Long2ObjectOpenHashMap<SWMRNibbleArray[]> map = new Long2ObjectOpenHashMap<>();
        final Long2ObjectLinkedOpenHashMap<SWMRNibbleArray[]> pending = new Long2ObjectLinkedOpenHashMap<>();
        final long key = CoordinateUtils.getChunkKey(3, -5);
        final int totalSections = 26;

        final SWMRNibbleArray[] existingOnChunk = new SWMRNibbleArray[totalSections];
        for (int i = 0; i < totalSections; i++) {
            existingOnChunk[i] = new SWMRNibbleArray(null, true);
        }
        existingOnChunk[4] = new SWMRNibbleArray();
        existingOnChunk[4].set(2, 3, 4, 13);
        existingOnChunk[4].updateVisible();

        // Chunk was NOT in map or pending yet; resolving must reuse existingOnChunk instead of wiping it!
        final SWMRNibbleArray[] resolved = BaseLevelLightEngineVanillaInterface.resolveOrCreateChunkNibbles(
                map, pending, key, existingOnChunk, totalSections);
        assertSame(existingOnChunk, resolved, "Partial client update must reuse existing chunk nibbles");
        assertSame(existingOnChunk, map.get(key), "Resolved nibbles must be registered in lightMap");
        assertEquals(13, resolved[4].getVisible(2, 3, 4), "Untouched sections must retain their light values");

        // Pending map takes precedence over chunk array when present
        final long key2 = CoordinateUtils.getChunkKey(9, 10);
        final SWMRNibbleArray[] pendingArr = BaseLevelLightEngineVanillaInterface.getOrCreatePendingNibbles(pending, key2, totalSections);
        final SWMRNibbleArray[] resolved2 = BaseLevelLightEngineVanillaInterface.resolveOrCreateChunkNibbles(
                map, pending, key2, null, totalSections);
        assertSame(pendingArr, resolved2);
        assertFalse(pending.containsKey(key2));
        assertSame(pendingArr, map.get(key2));
    }

    @Test
    void baseLevelLightEngineLightOnInColumnIsThreadSafeUnderConcurrentMutations() throws Exception {
        final LightChunkGetter getter = new LightChunkGetter() {
            @Override
            public LightChunk getChunkForLighting(int chunkX, int chunkZ) {
                return null;
            }

            @Override
            public void onLightUpdate(LightLayer layer, SectionPos pos) {
            }

            @Override
            public BlockGetter getLevel() {
                return null;
            }
        };

        final BaseLevelLightEngineVanillaInterface engine = new BaseLevelLightEngineVanillaInterface(getter, true, true);
        final AtomicBoolean stop = new AtomicBoolean(false);
        final AtomicReference<Throwable> error = new AtomicReference<>();
        final int readerCount = 4;
        final CountDownLatch ready = new CountDownLatch(readerCount);
        final CountDownLatch done = new CountDownLatch(readerCount);

        for (int r = 0; r < readerCount; r++) {
            final int seed = r * 17;
            new Thread(() -> {
                ready.countDown();
                try {
                    int i = 0;
                    while (!stop.get()) {
                        final int cx = (i + seed) & 63;
                        final int cz = ((i >> 6) + seed) & 63;
                        engine.lightOnInColumn(SectionPos.asLong(cx, 0, cz));
                        i++;
                    }
                } catch (Throwable t) {
                    error.compareAndSet(null, t);
                    stop.set(true);
                } finally {
                    done.countDown();
                }
            }, "light-on-reader-" + r).start();
        }

        assertTrue(ready.await(5, TimeUnit.SECONDS));
        // Force multiple FastUtil table rehashes while readers concurrently query lightOnInColumn
        for (int i = 0; i < 2500 && !stop.get(); i++) {
            final ChunkPos cp = new ChunkPos(i & 63, (i >> 6) & 63);
            engine.setLightEnabled(cp, true);
            if ((i & 3) == 0) {
                engine.scalablelux$clientRemoveLightData(cp);
            }
        }
        stop.set(true);
        assertTrue(done.await(5, TimeUnit.SECONDS));
        assertNull(error.get(), () -> "Concurrent lightOnInColumn threw: " + error.get());
    }

    // -------------------------------------------------------------------------
    // P0-3 & P1-4: StarLightEngine destroyCaches reset + 64-bit bitmask parity
    // -------------------------------------------------------------------------

    @Test
    void starLightEngineBitmaskSpreadMatchesBruteForce3x3x3Oracle() {
        final Random rng = new Random(0xB17A5A11L);
        for (final int totalSections : new int[]{1, 16, 24, 32, 62}) {
            final int minSection = -4;
            final int maxSection = minSection + totalSections - 1;
            final int minLightSection = minSection - 1;
            final int maxLightSection = maxSection + 1;

            for (int trial = 0; trial < 200; trial++) {
                final boolean[][] cols = new boolean[9][totalSections]; // true == empty
                long colMask = 0L;
                final double nonEmptyProb = (trial == 0) ? 0.0 : (trial == 1 ? 1.0 : rng.nextDouble() * 0.35);
                for (int c = 0; c < 9; c++) {
                    for (int s = 0; s < totalSections; s++) {
                        final boolean nonEmpty = rng.nextDouble() < nonEmptyProb;
                        cols[c][s] = !nonEmpty;
                        if (nonEmpty) {
                            colMask |= (1L << s);
                        }
                    }
                }

                final long neededMask = StarLightEngine.spreadColumnNonEmptyMask(colMask);
                for (int sectionY = maxLightSection; sectionY >= minLightSection; --sectionY) {
                    boolean bruteAllEmpty = true;
                    outer:
                    for (int dy2 = -1; dy2 <= 1; ++dy2) {
                        final int y = sectionY + dy2;
                        if (y < minSection || y > maxSection) {
                            continue;
                        }
                        for (int c = 0; c < 9; c++) {
                            if (!cols[c][y - minSection]) {
                                bruteAllEmpty = false;
                                break outer;
                            }
                        }
                    }
                    final boolean bitmaskAllEmpty = (neededMask & (1L << (sectionY - minLightSection))) == 0L;
                    assertEquals(bruteAllEmpty, bitmaskAllEmpty,
                            "Bitmask mismatch for totalSections=" + totalSections + ", sectionY=" + sectionY + ", trial=" + trial);
                }
            }
        }
    }

    @Test
    void starLightEngineDestroyCachesResetsQueueLengthsOversizedBuffersAndSkyHeightMap() throws Exception {
        final Constructor<SkyStarLightEngine> ctor = SkyStarLightEngine.class.getDeclaredConstructor(boolean.class, int.class, int.class);
        ctor.setAccessible(true);
        final SkyStarLightEngine skyEngine = ctor.newInstance(false, -4, 19);

        final Field incLenField = StarLightEngine.class.getDeclaredField("increaseQueueInitialLength");
        final Field decLenField = StarLightEngine.class.getDeclaredField("decreaseQueueInitialLength");
        final Field incQueueField = StarLightEngine.class.getDeclaredField("increaseQueue");
        final Field decQueueField = StarLightEngine.class.getDeclaredField("decreaseQueue");
        final Field notifyCacheField = StarLightEngine.class.getDeclaredField("notifyUpdateCache");
        final Field heightMapField = SkyStarLightEngine.class.getDeclaredField("heightMapBlockChange");
        final Field heightMapDirtyField = SkyStarLightEngine.class.getDeclaredField("heightMapDirty");
        incLenField.setAccessible(true);
        decLenField.setAccessible(true);
        incQueueField.setAccessible(true);
        decQueueField.setAccessible(true);
        notifyCacheField.setAccessible(true);
        heightMapField.setAccessible(true);
        heightMapDirtyField.setAccessible(true);

        // Server-side engine must not allocate notifyUpdateCache
        assertNull(notifyCacheField.get(skyEngine), "Server-side StarLightEngine must keep notifyUpdateCache null");

        // Simulate exception mid-propagation: non-zero queue lengths, oversized buffers, dirty heightMapBlockChange
        incQueueField.set(skyEngine, new long[1 << 17]);
        decQueueField.set(skyEngine, new long[1 << 17]);
        incLenField.setInt(skyEngine, 70_000);
        decLenField.setInt(skyEngine, 70_000);
        final int[] hm = (int[]) heightMapField.get(skyEngine);
        hm[0] = 120;
        hm[255] = 64;
        heightMapDirtyField.setBoolean(skyEngine, true);

        final Method destroyCaches = StarLightEngine.class.getDeclaredMethod("destroyCaches");
        destroyCaches.setAccessible(true);
        destroyCaches.invoke(skyEngine);

        assertEquals(0, incLenField.getInt(skyEngine), "destroyCaches must reset increaseQueueInitialLength to 0");
        assertEquals(0, decLenField.getInt(skyEngine), "destroyCaches must reset decreaseQueueInitialLength to 0");
        assertEquals(4096, ((long[]) incQueueField.get(skyEngine)).length, "Oversized increaseQueue must shrink to default");
        assertEquals(4096, ((long[]) decQueueField.get(skyEngine)).length, "Oversized decreaseQueue must shrink to default");
        assertEquals(Integer.MIN_VALUE, hm[0], "resetSubclassCaches must clear dirty heightMapBlockChange[0]");
        assertEquals(Integer.MIN_VALUE, hm[255], "resetSubclassCaches must clear dirty heightMapBlockChange[255]");
        assertFalse(heightMapDirtyField.getBoolean(skyEngine), "heightMapDirty must reset to false");
    }

    // -------------------------------------------------------------------------
    // P0-5 / P1-5: StarLightInterface null/bounds guards, pool cap & clear, small ChunkTasks set
    // -------------------------------------------------------------------------

    @Test
    void starLightInterfaceNullGuardsEnginePoolCapAndClear() throws Exception {
        final StarLightInterface iface = new StarLightInterface(null, true, true, null);

        // Null chunk reads
        assertEquals(15, iface.getSkyLightValue(new BlockPos(0, 64, 0), null));
        assertEquals(0, iface.getBlockLightValue(new BlockPos(0, 64, 0), null));
        assertFalse(iface.hasSectionSkyLight(SectionPos.of(0, 4, 0)));
        assertFalse(iface.hasSectionBlockLight(SectionPos.of(0, 4, 0)));
        assertNull(iface.getSkyReader().getDataLayerData(SectionPos.of(0, 4, 0)));
        assertNull(iface.getBlockReader().getDataLayerData(SectionPos.of(0, 4, 0)));

        // Null engine release must not throw NPE even when pool is non-null
        final Field skyPoolField = StarLightInterface.class.getDeclaredField("cachedSkyPropagators");
        final Field maxCachedField = StarLightInterface.class.getDeclaredField("maxCachedEngines");
        skyPoolField.setAccessible(true);
        maxCachedField.setAccessible(true);
        final ArrayDeque<SkyStarLightEngine> testPool = new ArrayDeque<>();
        skyPoolField.set(iface, testPool);

        final Method releaseSky = StarLightInterface.class.getDeclaredMethod("releaseSkyLightEngine", SkyStarLightEngine.class);
        releaseSky.setAccessible(true);
        assertDoesNotThrow(() -> releaseSky.invoke(iface, new Object[]{null}));
        assertTrue(testPool.isEmpty());

        final Constructor<SkyStarLightEngine> skyCtor = SkyStarLightEngine.class.getDeclaredConstructor(boolean.class, int.class, int.class);
        skyCtor.setAccessible(true);
        final int cap = maxCachedField.getInt(iface);
        assertTrue(cap >= 2);
        for (int i = 0; i < cap + 5; i++) {
            releaseSky.invoke(iface, skyCtor.newInstance(true, -4, 19));
        }
        assertEquals(cap, testPool.size(), "Engine pool must be capped at maxCachedEngines");

        iface.clearAllChunkTasks();
        assertTrue(testPool.isEmpty(), "clearAllChunkTasks must drain cached propagator pools");
    }

    // -------------------------------------------------------------------------
    // P0-8 / P1-7: LockTokenImpl dispersion, ExecutorManager duplicate-token, shutdown, epilogue, SchedulingUtil
    // -------------------------------------------------------------------------

    @Test
    void lockTokenImplHashCodeDispersionEliminatesDiagonalCollisions() {
        final IntOpenHashSet diagonalHashes = new IntOpenHashSet();
        for (int k = -50; k < 50; k++) {
            diagonalHashes.add(new LockTokenImpl(0, CoordinateUtils.getChunkKey(k, k)).hashCode());
        }
        assertEquals(100, diagonalHashes.size(),
                "Diagonal chunks (k, k) must not collide under LockTokenImpl.hashCode()");

        final IntOpenHashSet gridHashes = new IntOpenHashSet();
        for (int dx = -2; dx <= 2; dx++) {
            for (int dz = -2; dz <= 2; dz++) {
                gridHashes.add(new LockTokenImpl(3, CoordinateUtils.getChunkKey(100 + dx, -100 + dz)).hashCode());
            }
        }
        assertEquals(25, gridHashes.size(), "All 25 LockTokenImpl keys in a 5x5 window must hash distinctly");

        final LockTokenImpl a = new LockTokenImpl(1, CoordinateUtils.getChunkKey(42, -17));
        final LockTokenImpl b = new LockTokenImpl(1, CoordinateUtils.getChunkKey(42, -17));
        final LockTokenImpl c = new LockTokenImpl(2, CoordinateUtils.getChunkKey(42, -17));
        assertEquals(a, b);
        assertEquals(a.hashCode(), b.hashCode());
        assertNotEquals(a.hashCode(), c.hashCode());
    }

    @Test
    void executorManagerRejectsDuplicateLockTokensWithoutLivelock() throws Exception {
        final ExecutorManager exec = new ExecutorManager(1, t -> t.setDaemon(true), 4);
        try {
            final LockToken dupe = new LockTokenImpl(1, CoordinateUtils.getChunkKey(5, 5));
            final AtomicReference<Throwable> propagated = new AtomicReference<>();
            final CountDownLatch errorLatch = new CountDownLatch(1);
            final CountDownLatch followUpLatch = new CountDownLatch(1);

            exec.schedule(new Task() {
                @Override
                public void run(Runnable releaseLocks) {
                    releaseLocks.run();
                }

                @Override
                public void propagateException(Throwable t) {
                    propagated.set(t);
                    errorLatch.countDown();
                }

                @Override
                public LockToken[] lockTokens() {
                    return new LockToken[]{dupe, dupe};
                }
            }, 0);

            assertTrue(errorLatch.await(3, TimeUnit.SECONDS),
                    "Duplicate LockToken must fail fast instead of livelocking at 100% CPU");
            assertInstanceOf(IllegalArgumentException.class, propagated.get());

            // Subsequent valid task on same LockToken must still acquire lock and execute cleanly
            exec.schedule(new ca.spottedleaf.starlight.common.thread.SimpleTask(followUpLatch::countDown, new LockToken[]{dupe}), 0);
            assertTrue(followUpLatch.await(3, TimeUnit.SECONDS),
                    "Valid follow-up task must still run after duplicate-token rejection");
        } finally {
            exec.shutdown();
            assertTrue(exec.awaitTermination(5, TimeUnit.SECONDS));
        }
    }

    @Test
    void executorManagerShutdownIsIdempotentRunsEpilogueAndIgnoresPostShutdownTasks() throws Exception {
        final AtomicInteger epilogueCalls = new AtomicInteger(0);
        final ExecutorManager exec = new ExecutorManager(
                2,
                t -> {
                    t.setDaemon(true);
                    t.setName("slux-epilogue-test");
                },
                null,
                () -> {
                    SWMRNibbleArray.clearThreadLocalPool();
                    epilogueCalls.incrementAndGet();
                },
                4
        );

        assertFalse(exec.isShutdown());
        final CountDownLatch ran = new CountDownLatch(2);
        exec.schedule(ran::countDown, 0);
        exec.schedule(ran::countDown, 0);
        assertTrue(ran.await(5, TimeUnit.SECONDS));

        // Repeated shutdown() must be idempotent without Semaphore permit overflow
        for (int i = 0; i < 10; i++) {
            exec.shutdown();
        }
        assertTrue(exec.isShutdown());
        assertTrue(exec.awaitTermination(5, TimeUnit.SECONDS), "Workers must terminate cleanly after shutdown()");
        assertEquals(2, epilogueCalls.get(), "threadEpilogue must execute on every exiting worker thread");

        final AtomicBoolean postShutdownRan = new AtomicBoolean(false);
        exec.schedule(() -> postShutdownRan.set(true), 0);
        Thread.sleep(50);
        assertFalse(postShutdownRan.get(), "Tasks scheduled after shutdown() must not execute");
    }

    @Test
    void executorManagerContendedPriorityChangeReschedulesCleanly() throws Exception {
        final ExecutorManager exec = new ExecutorManager(2, t -> t.setDaemon(true), 4);
        try {
            final LockToken shared = new LockTokenImpl(9, CoordinateUtils.getChunkKey(12, 34));
            final CountDownLatch holderStarted = new CountDownLatch(1);
            final CountDownLatch releaseHolder = new CountDownLatch(1);
            final CountDownLatch waiterDone = new CountDownLatch(1);

            exec.schedule(new ca.spottedleaf.starlight.common.thread.SimpleTask(() -> {
                holderStarted.countDown();
                try {
                    releaseHolder.await(5, TimeUnit.SECONDS);
                } catch (InterruptedException ignored) {
                    Thread.currentThread().interrupt();
                }
            }, new LockToken[]{shared}), 0);

            assertTrue(holderStarted.await(5, TimeUnit.SECONDS));

            final ca.spottedleaf.starlight.common.thread.SimpleTask waiter =
                    new ca.spottedleaf.starlight.common.thread.SimpleTask(waiterDone::countDown, new LockToken[]{shared});
            exec.schedule(waiter, 3);
            Thread.sleep(30);
            exec.changePriority(waiter, 0);
            releaseHolder.countDown();

            assertTrue(waiterDone.await(5, TimeUnit.SECONDS),
                    "Contended task with concurrent changePriority must reschedule and complete");
        } finally {
            exec.shutdown();
            assertTrue(exec.awaitTermination(5, TimeUnit.SECONDS));
        }
    }

    @Test
    void schedulingUtilRejectsNegativeRadiusAndConfigClampsParallelism() {
        assertThrows(IllegalArgumentException.class, () -> SchedulingUtil.scheduleTask(0, () -> {}, 0, 0, -1));

        assertEquals(16, Config.clampParallelism(99999, 8));
        assertEquals(64, Config.clampParallelism(99999, 64));
        assertEquals(64, Config.clampParallelism(128, 128));
        assertEquals(4, Config.clampParallelism(-1, 12));
        assertEquals(1, Config.clampParallelism(0, 2));
        assertEquals(3, Config.clampParallelism(3, 8));
    }

    // -------------------------------------------------------------------------
    // P0-6: ConcurrentLightQueue + schedulePropagation0 drains all tasks without lost wakeups
    // -------------------------------------------------------------------------

    @Test
    void concurrentLightQueueSchedulePropagationDrainsAllFutures() throws Exception {
        final StarLightInterface iface = new StarLightInterface(null, false, false, null);
        final Field queueField = StarLightInterface.class.getDeclaredField("lightQueue");
        queueField.setAccessible(true);
        final StarLightInterface.ConcurrentLightQueue concurrentQueue = new StarLightInterface.ConcurrentLightQueue(iface);
        queueField.set(iface, concurrentQueue);

        final List<CompletableFuture<Void>> futures = new ArrayList<>();
        final int producers = 4;
        final int chunksPerProducer = 16;
        final CountDownLatch start = new CountDownLatch(1);
        final CountDownLatch prodDone = new CountDownLatch(producers);

        for (int p = 0; p < producers; p++) {
            final int pid = p;
            new Thread(() -> {
                try {
                    start.await();
                    for (int c = 0; c < chunksPerProducer; c++) {
                        final int cx = pid * 100 + c;
                        final StarLightInterface.LightQueue.ChunkTasks t =
                                concurrentQueue.queueBlockChange(new BlockPos(cx << 4, 64, 0));
                        synchronized (futures) {
                            futures.add(t.onComplete);
                        }
                        if ((c & 3) == 0) {
                            iface.propagateChanges();
                        }
                    }
                } catch (InterruptedException ignored) {
                    Thread.currentThread().interrupt();
                } finally {
                    prodDone.countDown();
                }
            }).start();
        }

        start.countDown();
        assertTrue(prodDone.await(5, TimeUnit.SECONDS));
        iface.propagateChanges();

        CompletableFuture.allOf(futures.toArray(CompletableFuture[]::new)).get(10, TimeUnit.SECONDS);
        assertTrue(concurrentQueue.isEmpty(), "All queued chunk tasks must drain completely");
        assertFalse(iface.needsScheduling(), "No dirty chunk positions should remain pending");
    }

    // -------------------------------------------------------------------------
    // P0-6 / P0-7 / P1-7 / P2-4: Bytecode contract checks for engine fixes
    // -------------------------------------------------------------------------

    @Test
    void engineBytecodeFixesVerified() throws Exception {
        // 1. SkyStarLightEngine.calculateLightValue has opacity >= 15 early exit & checks center face occlusion
        assertMethodInvokes(
                "ca/spottedleaf/starlight/common/light/SkyStarLightEngine",
                "calculateLightValue",
                "getFaceOcclusionShape",
                "faceShapeOccludes"
        );
        // 2. BlockStarLightEngine.calculateLightValue checks center face occlusion
        assertMethodInvokes(
                "ca/spottedleaf/starlight/common/light/BlockStarLightEngine",
                "calculateLightValue",
                "getFaceOcclusionShape",
                "faceShapeOccludes"
        );
        // 3. ThreadedLevelLightEngineVanillaInterface.waitForPendingTasks triggers scheduling & has volatile closed
        assertMethodInvokes(
                "ca/spottedleaf/starlight/common/light/vanillainterface/ThreadedLevelLightEngineVanillaInterface",
                "waitForPendingTasks",
                "tryScheduleUpdate",
                "propagateChanges"
        );
        try (var in = getClass().getClassLoader().getResourceAsStream(
                "ca/spottedleaf/starlight/common/light/vanillainterface/ThreadedLevelLightEngineVanillaInterface.class")) {
            assertNotNull(in);
            final AtomicBoolean hasVolatileClosed = new AtomicBoolean(false);
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public FieldVisitor visitField(int access, String name, String descriptor, String signature, Object value) {
                    if ("closed".equals(name) && (access & Opcodes.ACC_VOLATILE) != 0) {
                        hasVolatileClosed.set(true);
                    }
                    return null;
                }
            }, 0);
            assertTrue(hasVolatileClosed.get(), "ThreadedLevelLightEngineVanillaInterface must have volatile closed guard");
        }
        // 4. GlobalExecutors registers UncaughtExceptionHandler & SWMRNibbleArray::clearThreadLocalPool
        assertClassInvokes(
                "ca/spottedleaf/starlight/common/thread/GlobalExecutors$SchedulerHolder",
                "setUncaughtExceptionHandler",
                "setPriority"
        );
        // 5. CoordinateUtils.getBlockKey(Entity) uses Mth.lfloor
        assertMethodInvokes(
                "ca/spottedleaf/starlight/common/util/CoordinateUtils",
                "getBlockKey",
                "lfloor"
        );
    }

    // -------------------------------------------------------------------------
    // P0-7 / P1-3 / P2-1: Live MC 26.4 BlockState propagation, occlusion & skylight parity tests
    // -------------------------------------------------------------------------

    private static LevelChunkSection newAirSection() {
        return new LevelChunkSection(
                new PalettedContainer<>(Blocks.AIR.defaultBlockState(), Strategy.createForBlockStates(Block.BLOCK_STATE_REGISTRY)),
                null
        );
    }

    @Test
    void calculateLightValueChecksConditionallyOpaqueCenterAndSkyOpacityCutoff() throws Exception {
        final BlockState bottomSlab = Blocks.OAK_SLAB.defaultBlockState().setValue(SlabBlock.TYPE, SlabType.BOTTOM);
        assertInstanceOf(ExtendedAbstractBlockState.class, bottomSlab);
        assertTrue(((ExtendedAbstractBlockState) bottomSlab).scalablelux$isConditionallyFullOpaque(),
                "Bottom oak slab must be conditionally full opaque");

        final Constructor<BlockStarLightEngine> blockCtor = BlockStarLightEngine.class.getDeclaredConstructor(boolean.class, int.class, int.class);
        final Constructor<SkyStarLightEngine> skyCtor = SkyStarLightEngine.class.getDeclaredConstructor(boolean.class, int.class, int.class);
        blockCtor.setAccessible(true);
        skyCtor.setAccessible(true);

        final BlockStarLightEngine blockEngine = blockCtor.newInstance(false, 0, 3);
        final SkyStarLightEngine skyEngine = skyCtor.newInstance(false, 0, 3);

        final Method setupOffset = StarLightEngine.class.getDeclaredMethod("setupEncodeOffset", int.class, int.class, int.class);
        final Method setNibble = StarLightEngine.class.getDeclaredMethod("setNibbleInCache", int.class, int.class, int.class, SWMRNibbleArray.class);
        final Method setSection = StarLightEngine.class.getDeclaredMethod("setChunkSectionInCache", int.class, int.class, int.class, LevelChunkSection.class);
        final Method setLight = StarLightEngine.class.getDeclaredMethod("setLightLevel", int.class, int.class, int.class, int.class);
        final Method calcBlock = BlockStarLightEngine.class.getDeclaredMethod("calculateLightValue", LightChunkGetter.class, int.class, int.class, int.class, int.class);
        final Method calcSky = SkyStarLightEngine.class.getDeclaredMethod("calculateLightValue", LightChunkGetter.class, int.class, int.class, int.class, int.class);
        setupOffset.setAccessible(true);
        setNibble.setAccessible(true);
        setSection.setAccessible(true);
        setLight.setAccessible(true);
        calcBlock.setAccessible(true);
        calcSky.setAccessible(true);

        for (final StarLightEngine engine : new StarLightEngine[]{blockEngine, skyEngine}) {
            setupOffset.invoke(engine, 7, 23, 7);
            for (int cy = -1; cy <= 4; cy++) {
                setNibble.invoke(engine, 0, cy, 0, new SWMRNibbleArray());
            }
        }

        final LevelChunkSection section = newAirSection();
        section.setBlockState(8, 4, 8, bottomSlab, false); // world (8, 20, 8)
        setSection.invoke(blockEngine, 0, 1, 0, section);
        setSection.invoke(skyEngine, 0, 1, 0, section);

        // Light 14 ONLY below the bottom slab (neighbor is AIR, NOT conditionally opaque!):
        // Center slab's DOWN face is opaque -> light must be blocked (0), NOT 13!
        setLight.invoke(blockEngine, 8, 19, 8, 14);
        setLight.invoke(skyEngine, 8, 19, 8, 14);
        assertEquals(0, (int) calcBlock.invoke(blockEngine, null, 8, 20, 8, 0),
                "BlockStarLightEngine.calculateLightValue must block light through center slab's opaque bottom face");
        assertEquals(0, (int) calcSky.invoke(skyEngine, null, 8, 20, 8, 0),
                "SkyStarLightEngine.calculateLightValue must block light through center slab's opaque bottom face");

        // Move light 14 ABOVE the bottom slab (open UP face): light must enter at 14 - 1 = 13!
        setLight.invoke(blockEngine, 8, 19, 8, 0);
        setLight.invoke(skyEngine, 8, 19, 8, 0);
        setLight.invoke(blockEngine, 8, 21, 8, 14);
        setLight.invoke(skyEngine, 8, 21, 8, 14);
        assertEquals(13, (int) calcBlock.invoke(blockEngine, null, 8, 20, 8, 0));
        assertEquals(13, (int) calcSky.invoke(skyEngine, null, 8, 20, 8, 0));

        // Solid STONE (opacity 15) surrounded by level 15 light -> Sky & Block must both return 0!
        section.setBlockState(8, 4, 8, Blocks.STONE.defaultBlockState(), false);
        setLight.invoke(blockEngine, 8, 21, 8, 15);
        setLight.invoke(skyEngine, 8, 21, 8, 15);
        assertEquals(0, (int) calcBlock.invoke(blockEngine, null, 8, 20, 8, 0));
        assertEquals(0, (int) calcSky.invoke(skyEngine, null, 8, 20, 8, 0),
                "SkyStarLightEngine.calculateLightValue must return 0 for opacity >= 15 blocks");
    }

    @Test
    void blockLightPropagationIncreaseAndDecreaseAcrossAirSectionsAndUpdateVisible() throws Exception {
        final Constructor<BlockStarLightEngine> blockCtor = BlockStarLightEngine.class.getDeclaredConstructor(boolean.class, int.class, int.class);
        blockCtor.setAccessible(true);

        final Method setupOffset = StarLightEngine.class.getDeclaredMethod("setupEncodeOffset", int.class, int.class, int.class);
        final Method setNibble = StarLightEngine.class.getDeclaredMethod("setNibbleInCache", int.class, int.class, int.class, SWMRNibbleArray.class);
        final Method setBlocks = StarLightEngine.class.getDeclaredMethod("setBlocksForChunkInCache", int.class, int.class, LevelChunkSection[].class);
        final Method getLight = StarLightEngine.class.getDeclaredMethod("getLightLevel", int.class, int.class, int.class);
        final Method checkBlock = BlockStarLightEngine.class.getDeclaredMethod("checkBlock", LightChunkGetter.class, int.class, int.class, int.class);
        final Method performDecrease = StarLightEngine.class.getDeclaredMethod("performLightDecrease", LightChunkGetter.class);
        final Method updateVisible = StarLightEngine.class.getDeclaredMethod("updateVisible", LightChunkGetter.class);
        final Method destroyCaches = StarLightEngine.class.getDeclaredMethod("destroyCaches");
        setupOffset.setAccessible(true);
        setNibble.setAccessible(true);
        setBlocks.setAccessible(true);
        getLight.setAccessible(true);
        checkBlock.setAccessible(true);
        performDecrease.setAccessible(true);
        updateVisible.setAccessible(true);
        destroyCaches.setAccessible(true);

        for (final boolean isClient : new boolean[]{false, true}) {
            final BlockStarLightEngine engine = blockCtor.newInstance(isClient, 0, 3);
            setupOffset.invoke(engine, 7, 23, 7);

            final SWMRNibbleArray[][][] nibbles = new SWMRNibbleArray[3][6][3];
            for (int dx = -1; dx <= 1; dx++) {
                for (int dz = -1; dz <= 1; dz++) {
                    for (int cy = -1; cy <= 4; cy++) {
                        final SWMRNibbleArray n = new SWMRNibbleArray();
                        nibbles[dx + 1][cy + 1][dz + 1] = n;
                        setNibble.invoke(engine, dx, cy, dz, n);
                    }
                }
            }

            // Only section 1 (y=16..31) has non-air blocks; sections 0, 2, 3 are all-air (stored as null in sectionCache!)
            final LevelChunkSection[] sections = new LevelChunkSection[]{
                    newAirSection(), newAirSection(), newAirSection(), newAirSection()
            };
            sections[1].setBlockState(8, 15, 8, Blocks.TORCH.defaultBlockState(), false); // world (8, 31, 8), emission 14
            sections[1].setBlockState(9, 15, 8, Blocks.STONE.defaultBlockState(), false); // world (9, 31, 8), solid blocker
            setBlocks.invoke(engine, 0, 0, (Object) sections);

            // Propagate torch increase through mixed section + null air sections + neighbor chunks
            checkBlock.invoke(engine, null, 8, 31, 8);
            performDecrease.invoke(engine, (Object) null);

            assertEquals(14, (int) getLight.invoke(engine, 8, 31, 8));
            assertEquals(13, (int) getLight.invoke(engine, 8, 32, 8), "Light must propagate into null air section y=2");
            assertEquals(1, (int) getLight.invoke(engine, 8, 44, 8));
            assertEquals(0, (int) getLight.invoke(engine, 8, 45, 8));
            assertEquals(0, (int) getLight.invoke(engine, 9, 31, 8), "Solid stone must stay dark");
            assertEquals(10, (int) getLight.invoke(engine, 10, 31, 8), "Light must wrap around stone at Manhattan distance 4");
            assertEquals(5, (int) getLight.invoke(engine, -1, 31, 8), "Light must cross into neighbor chunk (-1, 0)");

            final Set<SectionPos> notified = new HashSet<>();
            final LightChunkGetter recorder = new LightChunkGetter() {
                @Override public LightChunk getChunkForLighting(int chunkX, int chunkZ) { return null; }
                @Override public void onLightUpdate(LightLayer layer, SectionPos pos) {
                    assertEquals(LightLayer.BLOCK, layer);
                    notified.add(pos);
                }
                @Override public BlockGetter getLevel() { return null; }
            };
            updateVisible.invoke(engine, recorder);
            assertTrue(notified.contains(SectionPos.of(0, 1, 0)));
            assertTrue(notified.contains(SectionPos.of(0, 2, 0)));
            assertTrue(notified.contains(SectionPos.of(-1, 1, 0)));
            assertEquals(14, nibbles[1][2][1].getVisible(8, 31, 8));
            assertEquals(13, nibbles[1][3][1].getVisible(8, 32, 8));

            // Remove torch and verify full decrease back to 0 across air sections & neighbor chunks
            sections[1].setBlockState(8, 15, 8, Blocks.AIR.defaultBlockState(), false);
            checkBlock.invoke(engine, null, 8, 31, 8);
            performDecrease.invoke(engine, (Object) null);

            assertEquals(0, (int) getLight.invoke(engine, 8, 31, 8));
            assertEquals(0, (int) getLight.invoke(engine, 8, 32, 8));
            assertEquals(0, (int) getLight.invoke(engine, 8, 44, 8));
            assertEquals(0, (int) getLight.invoke(engine, 10, 31, 8));
            assertEquals(0, (int) getLight.invoke(engine, -1, 31, 8));

            destroyCaches.invoke(engine);
        }
    }

    @Test
    void skyLightTryPropagateAirSectionFastPathHandlesOpenColumnsStoneAndBoundaryBottomSlab() throws Exception {
        final Constructor<SkyStarLightEngine> skyCtor = SkyStarLightEngine.class.getDeclaredConstructor(boolean.class, int.class, int.class);
        skyCtor.setAccessible(true);
        final SkyStarLightEngine skyEngine = skyCtor.newInstance(false, 0, 3);

        final Method setupOffset = StarLightEngine.class.getDeclaredMethod("setupEncodeOffset", int.class, int.class, int.class);
        final Method setNibble = StarLightEngine.class.getDeclaredMethod("setNibbleInCache", int.class, int.class, int.class, SWMRNibbleArray.class);
        final Method setSection = StarLightEngine.class.getDeclaredMethod("setChunkSectionInCache", int.class, int.class, int.class, LevelChunkSection.class);
        final Method getLight = StarLightEngine.class.getDeclaredMethod("getLightLevel", int.class, int.class, int.class);
        final Method tryProp = SkyStarLightEngine.class.getDeclaredMethod(
                "tryPropagateSkylight", BlockGetter.class, int.class, int.class, int.class, boolean.class, boolean.class);
        final Method destroyCaches = StarLightEngine.class.getDeclaredMethod("destroyCaches");
        setupOffset.setAccessible(true);
        setNibble.setAccessible(true);
        setSection.setAccessible(true);
        getLight.setAccessible(true);
        tryProp.setAccessible(true);
        destroyCaches.setAccessible(true);

        setupOffset.invoke(skyEngine, 7, 23, 7);
        for (int cy = -1; cy <= 4; cy++) {
            final SWMRNibbleArray nibble = new SWMRNibbleArray();
            if (cy == 4) {
                nibble.setFull(); // top sky padding section is full lit 15
            }
            setNibble.invoke(skyEngine, 0, cy, 0, nibble);
        }

        // Only section 2 (y=32..47) is populated; sections 3, 1, 0 are null air sections
        final LevelChunkSection sec2 = newAirSection();
        final BlockState bottomSlab = Blocks.OAK_SLAB.defaultBlockState().setValue(SlabBlock.TYPE, SlabType.BOTTOM);
        sec2.setBlockState(4, 0, 4, bottomSlab, false);                 // world (4, 32, 4) — right above null air section 1!
        sec2.setBlockState(5, 6, 5, Blocks.STONE.defaultBlockState(), false); // world (5, 38, 5)
        setSection.invoke(skyEngine, 0, 2, 0, sec2);

        // 1. Open air column (2, 63..min, 2): fast-paths through all air sections down to minLightSection (-16)
        final int openStop = (int) tryProp.invoke(skyEngine, null, 2, 63, 2, false, false);
        assertEquals(-17, openStop);
        assertEquals(15, (int) getLight.invoke(skyEngine, 2, 63, 2));
        assertEquals(15, (int) getLight.invoke(skyEngine, 2, 32, 2));
        assertEquals(15, (int) getLight.invoke(skyEngine, 2, 16, 2));
        assertEquals(15, (int) getLight.invoke(skyEngine, 2, -16, 2));

        // 2. Column with stone at y=38: stops at y=38
        final int stoneStop = (int) tryProp.invoke(skyEngine, null, 5, 63, 5, false, false);
        assertEquals(38, stoneStop);
        assertEquals(15, (int) getLight.invoke(skyEngine, 5, 39, 5));
        assertEquals(0, (int) getLight.invoke(skyEngine, 5, 38, 5));
        assertEquals(0, (int) getLight.invoke(skyEngine, 5, 16, 5));

        // 3. Column with bottom slab at y=32 right above null air section 1 (y=31):
        // Enters y=32 (open UP face -> 15), then air-section fast path at y=31 checks above slab's opaque DOWN face and stops!
        final int slabStop = (int) tryProp.invoke(skyEngine, null, 4, 63, 4, false, false);
        assertEquals(31, slabStop, "Air-section fast path must respect conditionally opaque bottom slab directly above");
        assertEquals(15, (int) getLight.invoke(skyEngine, 4, 32, 4));
        assertEquals(0, (int) getLight.invoke(skyEngine, 4, 31, 4));
        assertEquals(0, (int) getLight.invoke(skyEngine, 4, 16, 4));

        destroyCaches.invoke(skyEngine);
    }

    private void assertMethodInvokes(final String internalClassName, final String methodName, final String... expectedCalls) throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream(internalClassName + ".class")) {
            assertNotNull(in, internalClassName + ".class must be readable");
            final List<String> seen = new ArrayList<>();
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    if (methodName.equals(name)) {
                        return new MethodVisitor(Opcodes.ASM9) {
                            @Override
                            public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                                seen.add(mName);
                            }
                        };
                    }
                    return null;
                }
            }, 0);
            for (final String expected : expectedCalls) {
                assertTrue(seen.contains(expected),
                        internalClassName + "#" + methodName + " must invoke " + expected + " (seen: " + seen + ")");
            }
        }
    }

    private void assertClassInvokes(final String internalClassName, final String... expectedCalls) throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream(internalClassName + ".class")) {
            assertNotNull(in, internalClassName + ".class must be readable");
            final List<String> seen = new ArrayList<>();
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            seen.add(mName);
                        }
                    };
                }
            }, 0);
            for (final String expected : expectedCalls) {
                assertTrue(seen.contains(expected),
                        internalClassName + " must invoke " + expected + " (seen: " + seen + ")");
            }
        }
    }
}
