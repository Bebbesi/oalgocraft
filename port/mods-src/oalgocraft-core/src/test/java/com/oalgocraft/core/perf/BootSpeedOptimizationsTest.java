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

    private record TestEntry(Identifier name, int width, int height) implements Stitcher.Entry {}
}
