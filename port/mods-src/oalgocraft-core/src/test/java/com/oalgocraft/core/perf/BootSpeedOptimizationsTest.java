package com.oalgocraft.core.perf;

import static org.junit.jupiter.api.Assertions.*;

import com.oalgocraft.core.client.perf.StitcherRegionBounds;
import com.oalgocraft.core.mixin.VoxelShapeAccessor;
import com.oalgocraft.core.resources.StripedZipFilePool;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ForkJoinPool;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import net.minecraft.client.renderer.texture.Stitcher;
import net.minecraft.resources.Identifier;
import net.minecraft.util.thread.ParallelMapTransform;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

class BootSpeedOptimizationsTest {
    @AfterEach
    void tearDown() {
        BlockStateCacheDedup.clearAfterBoot();
    }

    @Test
    void blockCallbacksParallelInitCapsWorkersForGcHeadroom() {
        String prev = System.getProperty(BlockCallbacksParallelInit.WORKERS_PROPERTY);
        try {
            System.clearProperty(BlockCallbacksParallelInit.WORKERS_PROPERTY);
            assertEquals(1, BlockCallbacksParallelInit.resolveWorkerCount(1, 50));
            assertEquals(1, BlockCallbacksParallelInit.resolveWorkerCount(2, 50));
            assertEquals(2, BlockCallbacksParallelInit.resolveWorkerCount(4, 50));
            assertEquals(4, BlockCallbacksParallelInit.resolveWorkerCount(8, 50));
            assertEquals(6, BlockCallbacksParallelInit.resolveWorkerCount(16, 50));
            assertEquals(6, BlockCallbacksParallelInit.resolveWorkerCount(32, 50));
            assertEquals(3, BlockCallbacksParallelInit.resolveWorkerCount(16, 3));

            System.setProperty(BlockCallbacksParallelInit.WORKERS_PROPERTY, "10");
            assertEquals(10, BlockCallbacksParallelInit.resolveWorkerCount(16, 50));
            assertEquals(8, BlockCallbacksParallelInit.resolveWorkerCount(8, 50));

            System.clearProperty(BlockCallbacksParallelInit.WORKERS_PROPERTY);
            System.setProperty(BlockCallbacksParallelInit.WORKERS_ALIAS_PROPERTY, "5");
            assertEquals(5, BlockCallbacksParallelInit.resolveWorkerCount(16, 50));
        } finally {
            System.clearProperty(BlockCallbacksParallelInit.WORKERS_ALIAS_PROPERTY);
            if (prev == null) {
                System.clearProperty(BlockCallbacksParallelInit.WORKERS_PROPERTY);
            } else {
                System.setProperty(BlockCallbacksParallelInit.WORKERS_PROPERTY, prev);
            }
        }
    }

    @Test
    void blockStateCacheDedupDirectCachesHandleFreshArraysAndPackedFlags() {
        BlockStateCacheDedup.clearAfterBoot();
        VoxelShape slab = Shapes.box(0.0, 0.0, 0.0, 1.0, 0.5, 1.0);
        VoxelShape canonSlab = BlockStateCacheDedup.internShape(slab, ((VoxelShapeAccessor) slab).oalgocraft$getShape());

        // Distinct 6-element VoxelShape[] instances with identical contents hit the zero-alloc 6-face direct cache.
        VoxelShape[] f1 = new VoxelShape[] {canonSlab, Shapes.empty(), Shapes.block(), canonSlab, Shapes.empty(), Shapes.block()};
        VoxelShape[] f2 = new VoxelShape[] {canonSlab, Shapes.empty(), Shapes.block(), canonSlab, Shapes.empty(), Shapes.block()};
        VoxelShape[] f3 = new VoxelShape[] {Shapes.block(), Shapes.empty(), Shapes.block(), canonSlab, Shapes.empty(), Shapes.block()};
        VoxelShape[] canonF1 = BlockStateCacheDedup.internFaceArray(f1);
        assertSame(canonF1, BlockStateCacheDedup.internFaceArray(f2));
        assertNotSame(canonF1, BlockStateCacheDedup.internFaceArray(f3));

        // Packed cache flags distinguish null, empty, length, bits, large, and full; >32 falls back safely.
        long flagNull = BlockStateCacheDedup.packCacheFlags(false, false, null);
        long flagEmpty = BlockStateCacheDedup.packCacheFlags(false, false, new boolean[0]);
        long flagA = BlockStateCacheDedup.packCacheFlags(false, true, new boolean[] {true, false, true});
        long flagB = BlockStateCacheDedup.packCacheFlags(false, true, new boolean[] {true, true, true});
        long flagLarge = BlockStateCacheDedup.packCacheFlags(true, true, new boolean[] {true, false, true});
        assertNotEquals(flagNull, flagEmpty);
        assertNotEquals(flagA, flagB);
        assertNotEquals(flagA, flagLarge);
        assertEquals(Long.MIN_VALUE, BlockStateCacheDedup.packCacheFlags(false, false, new boolean[33]));

        // Distinct boolean[18] instances with identical bits deduplicate through the direct ThreadCache path.
        boolean[] sturdy1 = new boolean[18];
        boolean[] sturdy2 = new boolean[18];
        sturdy1[0] = sturdy2[0] = true;
        sturdy1[17] = sturdy2[17] = true;
        Object c1 = new Object();
        Object c2 = new Object();
        assertSame(c1, BlockStateCacheDedup.internCache(c1, canonSlab, false, sturdy1, false));
        assertSame(c1, BlockStateCacheDedup.internCache(c2, canonSlab, false, sturdy2, false));
    }

    @Test
    void blockCallbacksParallelInitDetectsThreadSafeAndUnsafeMaps() {
        assertTrue(BlockCallbacksParallelInit.isThreadSafeMapInstance(null));
        assertTrue(BlockCallbacksParallelInit.isThreadSafeMapInstance(new ConcurrentHashMap<>()));
        assertTrue(BlockCallbacksParallelInit.isThreadSafeMapInstance(
                Collections.synchronizedMap(new HashMap<>())));
        assertFalse(BlockCallbacksParallelInit.isThreadSafeMapInstance(new HashMap<>()));
    }

    @Test
    void blockCallbacksParallelInitPartitionsByModRootPackage() {
        assertEquals("ca.teamdman", BlockCallbacksParallelInit.rootPackage("ca.teamdman.sfm.common.block"));
        assertEquals("mekanism.common", BlockCallbacksParallelInit.rootPackage("mekanism.common.block.basic"));
        assertEquals("single", BlockCallbacksParallelInit.rootPackage("single"));
        assertEquals("com.oalgocraft", BlockCallbacksParallelInit.bucketKeyForClass(BootSpeedOptimizationsTest.class));
        assertEquals(
                "net.minecraft.world.level.block.Block",
                BlockCallbacksParallelInit.bucketKeyForClass(net.minecraft.world.level.block.Block.class));
    }

    @Test
    void blockCallbacksParallelInitWorkStealingVisitsEveryItemExactlyOnce() {
        int n = 1000;
        List<AtomicInteger> counters = new ArrayList<>(n);
        for (int i = 0; i < n; i++) {
            counters.add(new AtomicInteger());
        }
        BlockCallbacksParallelInit.runWorkStealing(counters, 4, AtomicInteger::incrementAndGet);
        for (int i = 0; i < n; i++) {
            assertEquals(1, counters.get(i).get(), "Item " + i + " must be visited exactly once");
        }
    }

    @Test
    void blockStateCacheDedupThreadLocalFastPathAndGenerationReset() {
        VoxelShape s1 = Shapes.box(0.0, 0.0, 0.0, 0.5, 0.5, 0.5);
        VoxelShape s2 = Shapes.box(0.0, 0.0, 0.0, 0.5, 0.5, 0.5);
        assertNotSame(s1, s2);

        VoxelShape canon1 = BlockStateCacheDedup.internShape(s1, ((VoxelShapeAccessor) s1).oalgocraft$getShape());
        VoxelShape canon2 = BlockStateCacheDedup.internShape(s2, ((VoxelShapeAccessor) s2).oalgocraft$getShape());
        assertSame(canon1, canon2);

        // Second lookup on same pointer must hit ThreadLocal identity fast-path and return same instance.
        VoxelShape fastHit = BlockStateCacheDedup.internShape(canon1, ((VoxelShapeAccessor) canon1).oalgocraft$getShape());
        assertSame(canon1, fastHit);

        VoxelShape[] faces = new VoxelShape[] {canon1, Shapes.empty(), Shapes.block()};
        assertNull(BlockStateCacheDedup.tryFastFaceArray(faces));
        VoxelShape[] canonFaces = BlockStateCacheDedup.internFaceArray(faces);
        BlockStateCacheDedup.recordFastFaceArray(faces, canonFaces);
        assertSame(canonFaces, BlockStateCacheDedup.tryFastFaceArray(faces));

        // After clearAfterBoot(), generation advances and thread-local cache must reset cleanly.
        BlockStateCacheDedup.clearAfterBoot();
        assertEquals(0, BlockStateCacheDedup.totalPoolEntries());
        assertNull(BlockStateCacheDedup.tryFastFaceArray(faces));
    }

    @Test
    void stitcherRegionMixinTargetsAndStitcherPackingAreValid() throws Exception {
        // Verify Stitcher$Region and Stitcher$Holder methods targeted by StitcherRegionMixin / StitcherHolderAccessor exist.
        Class<?> holderClass = Class.forName("net.minecraft.client.renderer.texture.Stitcher$Holder");
        assertEquals(int.class, holderClass.getDeclaredMethod("width").getReturnType());
        assertEquals(int.class, holderClass.getDeclaredMethod("height").getReturnType());
        assertNotNull(Stitcher.Region.class.getDeclaredConstructor(int.class, int.class, int.class, int.class));
        assertNotNull(Stitcher.Region.class.getDeclaredMethod("add", holderClass));
        assertNotNull(Stitcher.Region.class.getDeclaredField("subSlots"));

        // Verify NeoForgeRegistryCallbacks$BlockCallbacks target for BlockCallbacksParallelInitMixin exists.
        Class<?> blockCallbacks = Class.forName(
                "net.neoforged.neoforge.registries.NeoForgeRegistryCallbacks$BlockCallbacks");
        assertNotNull(blockCallbacks.getDeclaredField("addedBlocks"));
        assertNotNull(blockCallbacks.getDeclaredMethod("lambda$onBake$0"));

        // Exercise Stitcher packing end-to-end.
        Stitcher<TestEntry> stitcher = new Stitcher<>(2048, 2048, 0, 0);
        int total = 1_000;
        for (int i = 0; i < total; i++) {
            int w = (i % 50 == 0) ? 64 : ((i % 10 == 0) ? 32 : 16);
            int h = (i % 75 == 0) ? 64 : ((i % 10 == 0) ? 32 : 16);
            stitcher.registerSprite(new TestEntry(
                    Identifier.fromNamespaceAndPath("oalgotest", "s_" + i), w, h));
        }
        stitcher.stitch();
        Map<Identifier, int[]> placed = new HashMap<>(total * 2);
        stitcher.gatherSprites((entry, x, y, padding) -> {
            assertTrue(x >= 0 && y >= 0);
            assertTrue(x + entry.width() <= stitcher.getWidth());
            assertTrue(y + entry.height() <= stitcher.getHeight());
            assertNull(placed.put(entry.name(), new int[] {x, y, entry.width(), entry.height()}));
        });
        assertEquals(total, placed.size(), "All 1,000 sprites must be packed");
    }

    @Test
    void parallelMapTransformMixinMatchesExactSemanticsWithNullFiltering() {
        Map<Integer, String> input = new HashMap<>();
        for (int i = 0; i < 500; i++) {
            input.put(i, "v" + i);
        }
        Map<Integer, String> out = ParallelMapTransform.schedule(
                        input,
                        (k, v) -> (k % 3 == 0) ? null : (v + "_ok"),
                        8,
                        ForkJoinPool.commonPool())
                .join();
        assertInstanceOf(HashMap.class, out);
        int expected = 0;
        for (int i = 0; i < 500; i++) {
            if (i % 3 == 0) {
                assertFalse(out.containsKey(i));
            } else {
                expected++;
                assertEquals("v" + i + "_ok", out.get(i));
            }
        }
        assertEquals(expected, out.size());
    }

    @Test
    void stripedZipFilePoolReadsAndClosesCleanly() throws Exception {
        Path tmp = Files.createTempFile("oalgo_striped_zip_test", ".zip");
        try {
            try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
                zos.putNextEntry(new ZipEntry("assets/test/hello.txt"));
                zos.write("hello_world".getBytes(StandardCharsets.UTF_8));
                zos.closeEntry();
            }
            var supplier = StripedZipFilePool.createSupplier(
                    tmp,
                    "assets/test/hello.txt",
                    () -> new java.io.ByteArrayInputStream("hello_world".getBytes(StandardCharsets.UTF_8)));
            try (InputStream is = supplier.get()) {
                assertEquals("hello_world", new String(is.readAllBytes(), StandardCharsets.UTF_8));
            }
            StripedZipFilePool.closeAll();
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    @Test
    void stripedZipFilePoolKeepsActiveDeflatedStreamsAliveAcrossCloseAndReleasesOnClose() throws Exception {
        Path tmp = createLargeTestArchive();
        byte[] expected = new byte[128 * 1024];
        for (int i = 0; i < expected.length; i++) {
            expected[i] = (byte) ((i * 31 + 17) & 0xFF);
        }
        try {
            var supplier = StripedZipFilePool.createSupplier(
                    tmp,
                    "assets/test/stream.ogg",
                    () -> {
                        throw new AssertionError("non-zero stripe should read from pooled ZipFile");
                    });
            // Run on a thread guaranteed to hit a non-zero pool stripe (threadId & 3 != 0).
            java.util.concurrent.atomic.AtomicReference<Throwable> failure =
                    new java.util.concurrent.atomic.AtomicReference<>();
            Thread t = runOnNonZeroStripe(() -> {
                try {
                    InputStream s1 = supplier.get();
                    InputStream s2 = supplier.get();
                    // Read first chunk from both deflated InflaterInputStreams.
                    byte[] head1 = s1.readNBytes(16384);
                    byte[] head2 = s2.readNBytes(16384);
                    assertArrayEquals(java.util.Arrays.copyOf(expected, 16384), head1);
                    assertArrayEquals(java.util.Arrays.copyOf(expected, 16384), head2);

                    // Simulate server datapack reload (closeArchive) and ModelManager.apply (closeAll).
                    StripedZipFilePool.closeArchive(tmp);
                    StripedZipFilePool.closeAll();

                    // Double-closing s1 must not prematurely close s2's backing ZipFile.
                    s1.close();
                    s1.close();

                    byte[] tail2 = s2.readAllBytes();
                    assertArrayEquals(java.util.Arrays.copyOfRange(expected, 16384, expected.length), tail2);
                    s2.close();
                } catch (Throwable ex) {
                    failure.set(ex);
                }
            });
            t.join(10_000L);
            assertFalse(t.isAlive(), "worker thread timed out");
            if (failure.get() != null) {
                throw new AssertionError("stream failed across closeArchive/closeAll", failure.get());
            }
            // Deleting the file proves the retired ZipFile handle was closed cleanly after s2.close().
            Files.delete(tmp);
        } finally {
            StripedZipFilePool.closeAll();
            Files.deleteIfExists(tmp);
        }
    }

    @Test
    void stripedZipFilePoolSurvivesConcurrentCloseStress() throws Exception {
        Path tmp = createLargeTestArchive();
        byte[] expected = new byte[128 * 1024];
        for (int i = 0; i < expected.length; i++) {
            expected[i] = (byte) ((i * 31 + 17) & 0xFF);
        }
        try {
            var supplier = StripedZipFilePool.createSupplier(
                    tmp,
                    "assets/test/stream.ogg",
                    () -> {
                        try {
                            try (java.util.zip.ZipFile zf = new java.util.zip.ZipFile(tmp.toFile())) {
                                return new java.io.ByteArrayInputStream(
                                        zf.getInputStream(zf.getEntry("assets/test/stream.ogg")).readAllBytes());
                            }
                        } catch (java.io.IOException e) {
                            throw new java.io.UncheckedIOException(e);
                        }
                    });
            java.util.concurrent.atomic.AtomicBoolean stop = new java.util.concurrent.atomic.AtomicBoolean();
            java.util.concurrent.atomic.AtomicReference<Throwable> failure =
                    new java.util.concurrent.atomic.AtomicReference<>();
            List<Thread> readers = new ArrayList<>();
            for (int r = 0; r < 6; r++) {
                Thread reader = new Thread(() -> {
                    try {
                        for (int i = 0; i < 60 && failure.get() == null; i++) {
                            try (InputStream in = supplier.get()) {
                                byte[] got = in.readAllBytes();
                                assertArrayEquals(expected, got);
                            }
                        }
                    } catch (Throwable ex) {
                        failure.compareAndSet(null, ex);
                    }
                }, "oalgo-zip-reader-" + r);
                reader.start();
                readers.add(reader);
            }
            Thread closer = new Thread(() -> {
                while (!stop.get() && failure.get() == null) {
                    StripedZipFilePool.closeArchive(tmp);
                    StripedZipFilePool.closeAll();
                    Thread.yield();
                }
            }, "oalgo-zip-closer");
            closer.start();
            for (Thread reader : readers) {
                reader.join(20_000L);
                assertFalse(reader.isAlive(), "reader timed out");
            }
            stop.set(true);
            closer.join(5_000L);
            if (failure.get() != null) {
                throw new AssertionError("concurrent close stress failed", failure.get());
            }
            StripedZipFilePool.closeAll();
            Files.delete(tmp);
        } finally {
            StripedZipFilePool.closeAll();
            Files.deleteIfExists(tmp);
        }
    }

    private static Path createLargeTestArchive() throws Exception {
        Path tmp = Files.createTempFile("oalgo_striped_zip_large", ".zip");
        byte[] payload = new byte[128 * 1024];
        for (int i = 0; i < payload.length; i++) {
            payload[i] = (byte) ((i * 31 + 17) & 0xFF);
        }
        byte[] padding = new byte[4 * 1024 * 1024 + 64 * 1024];
        java.util.zip.CRC32 crc = new java.util.zip.CRC32();
        crc.update(padding);
        try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
            ZipEntry padEntry = new ZipEntry("assets/test/pad.bin");
            padEntry.setMethod(ZipEntry.STORED);
            padEntry.setSize(padding.length);
            padEntry.setCompressedSize(padding.length);
            padEntry.setCrc(crc.getValue());
            zos.putNextEntry(padEntry);
            zos.write(padding);
            zos.closeEntry();

            ZipEntry streamEntry = new ZipEntry("assets/test/stream.ogg");
            streamEntry.setMethod(ZipEntry.DEFLATED);
            zos.putNextEntry(streamEntry);
            zos.write(payload);
            zos.closeEntry();
        }
        assertTrue(Files.size(tmp) >= 4L * 1024L * 1024L);
        return tmp;
    }

    private static Thread runOnNonZeroStripe(Runnable task) throws InterruptedException {
        // Keep dummy threads alive briefly so the JVM hands out a threadId with (id & 3) != 0.
        List<Thread> held = new ArrayList<>();
        Thread chosen = null;
        for (int i = 0; i < 8; i++) {
            Thread candidate = new Thread(task, "oalgo-stripe-test-" + i);
            if ((candidate.threadId() & 3L) != 0L) {
                chosen = candidate;
                break;
            }
            held.add(candidate);
        }
        assertNotNull(chosen, "failed to allocate thread on non-zero stripe");
        chosen.start();
        return chosen;
    }

    private record TestEntry(Identifier name, int width, int height) implements Stitcher.Entry {}
}
