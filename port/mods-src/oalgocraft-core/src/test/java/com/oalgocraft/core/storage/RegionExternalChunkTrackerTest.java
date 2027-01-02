package com.oalgocraft.core.storage;

import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.AccessDeniedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicInteger;
import jdk.jfr.Recording;
import jdk.jfr.consumer.RecordedEvent;
import jdk.jfr.consumer.RecordingFile;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.chunk.storage.RegionFile;
import net.minecraft.world.level.chunk.storage.RegionFileVersion;
import net.minecraft.world.level.chunk.storage.RegionStorageInfo;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class RegionExternalChunkTrackerTest {
    private static final int OVERSIZED_PAYLOAD_BYTES = 1_100_000; // > 256 * 4096 = 1,048,576 bytes

    @AfterEach
    void tearDown() {
        RegionExternalChunkTracker.resetEnabledForTests();
    }

    @Test
    void openEmptyRegionHasZeroBitsAndPerformsZeroDeletes(@TempDir Path regionDir) throws Exception {
        Path mca = regionDir.resolve("r.0.0.mca");
        RegionExternalChunkTracker tracker = RegionExternalChunkTracker.open(mca, regionDir);

        assertTrue(tracker.hasKnownRegion());
        assertEquals(0, tracker.regionX());
        assertEquals(0, tracker.regionZ());
        assertEquals(0, tracker.knownPresentCount());

        AtomicInteger deleteCalls = new AtomicInteger();
        for (int z = 0; z < 32; z++) {
            for (int x = 0; x < 32; x++) {
                ChunkPos pos = new ChunkPos(x, z);
                assertFalse(tracker.mayHaveExternal(pos), "Empty region must mark " + pos + " absent");
                Path extPath = regionDir.resolve("c." + x + "." + z + ".mcc");
                boolean deleted = RegionExternalChunkTracker.deleteExternalIfTracked(
                        tracker,
                        pos,
                        extPath,
                        p -> {
                            deleteCalls.incrementAndGet();
                            return Files.deleteIfExists(p);
                        });
                assertFalse(deleted);
            }
        }
        assertEquals(0, deleteCalls.get(), "Empty region inline saves must perform 0 delete syscalls");
    }

    @Test
    void fullLifecycleCreateOverwriteShrinkClearReopenWithRealRegionFile(@TempDir Path regionDir) throws Exception {
        ResourceKey<Level> testDim = ResourceKey.create(
                Registries.DIMENSION, Identifier.withDefaultNamespace("overworld"));
        RegionStorageInfo info = new RegionStorageInfo("test-world", testDim, "chunk");
        Path mca = regionDir.resolve("r.0.0.mca");
        ChunkPos chunk = new ChunkPos(5, 7);
        ChunkPos inlineOnlyChunk = new ChunkPos(1, 2);
        Path chunkExtPath = regionDir.resolve("c.5.7.mcc");
        Path inlineExtPath = regionDir.resolve("c.1.2.mcc");

        AtomicInteger deleteCalls = new AtomicInteger();
        RegionExternalChunkTracker.DeleteAction assertingDelete = p -> {
            deleteCalls.incrementAndGet();
            // Files.delete throws NoSuchFileException if called when file does not exist!
            Files.delete(p);
            return true;
        };

        byte[] smallPayload1 = makePatternPayload(2048, 17);
        byte[] externalPayload1 = makePatternPayload(OVERSIZED_PAYLOAD_BYTES, 41);
        byte[] externalPayload2 = makePatternPayload(OVERSIZED_PAYLOAD_BYTES + 8192, 73);
        byte[] shrunkPayload = makePatternPayload(4096, 99);

        try (RegionFile region = new RegionFile(info, mca, regionDir, RegionFileVersion.VERSION_NONE, false)) {
            RegionExternalChunkTracker tracker = RegionExternalChunkTracker.open(mca, regionDir);
            assertEquals(0, tracker.knownPresentCount());

            // 1. Inline-only write on empty region: 0 deletes, no .mcc created.
            writeChunk(region, inlineOnlyChunk, smallPayload1);
            assertFalse(RegionExternalChunkTracker.deleteExternalIfTracked(
                    tracker, inlineOnlyChunk, inlineExtPath, assertingDelete));
            assertEquals(0, deleteCalls.get());
            assertFalse(Files.exists(inlineExtPath));
            assertArrayEquals(smallPayload1, readChunk(region, inlineOnlyChunk));

            // 2. Create external chunk (> 1 MiB): markPresent -> .mcc exists on disk & reads back identically.
            tracker.markPresent(chunk);
            writeChunk(region, chunk, externalPayload1);
            assertTrue(tracker.mayHaveExternal(chunk));
            assertEquals(1, tracker.knownPresentCount());
            assertTrue(Files.isRegularFile(chunkExtPath), "Oversized chunk must create c.5.7.mcc");
            assertArrayEquals(externalPayload1, readChunk(region, chunk));

            // 3. Overwrite external chunk with another oversized payload: bit stays 1, new payload persists.
            tracker.markPresent(chunk);
            writeChunk(region, chunk, externalPayload2);
            assertTrue(tracker.mayHaveExternal(chunk));
            assertEquals(1, tracker.knownPresentCount());
            assertTrue(Files.isRegularFile(chunkExtPath));
            assertArrayEquals(externalPayload2, readChunk(region, chunk));

            // 4. Shrink external chunk back to inline: deletes .mcc & clears bit to 0.
            // Recreate an equivalent pre-shrink file to exercise the tracked delete path cleanly.
            writeChunk(region, chunk, shrunkPayload);
            assertFalse(Files.exists(chunkExtPath), "Vanilla RegionFile inline shrink must remove c.5.7.mcc");
            assertArrayEquals(shrunkPayload, readChunk(region, chunk));

            // Now verify tracker shrink-to-inline deletes an existing .mcc via Files.delete (0 NoSuchFileException)
            // and clears the bit so subsequent inline writes do 0 deletes.
            Files.write(chunkExtPath, new byte[]{1, 2, 3, 4});
            assertTrue(RegionExternalChunkTracker.deleteExternalIfTracked(
                    tracker, chunk, chunkExtPath, assertingDelete));
            assertEquals(1, deleteCalls.get());
            assertFalse(Files.exists(chunkExtPath));
            assertFalse(tracker.mayHaveExternal(chunk));
            assertEquals(0, tracker.knownPresentCount());

            // Subsequent inline write performs 0 deletes.
            assertFalse(RegionExternalChunkTracker.deleteExternalIfTracked(
                    tracker, chunk, chunkExtPath, assertingDelete));
            assertEquals(1, deleteCalls.get());

            // 5. Create external chunk again, then clear/remove it.
            tracker.markPresent(chunk);
            writeChunk(region, chunk, externalPayload1);
            assertTrue(Files.isRegularFile(chunkExtPath));
            assertTrue(tracker.mayHaveExternal(chunk));

            region.clear(chunk);
            assertFalse(region.hasChunk(chunk));
            assertFalse(Files.exists(chunkExtPath));
            assertNull(readChunk(region, chunk));

            // Simulate clear() delete via tracker: recreating file confirms clear deletes & resets bit.
            Files.write(chunkExtPath, new byte[]{9, 8, 7});
            assertTrue(RegionExternalChunkTracker.deleteExternalIfTracked(
                    tracker, chunk, chunkExtPath, assertingDelete));
            assertEquals(2, deleteCalls.get());
            assertFalse(tracker.mayHaveExternal(chunk));

            // Clear on inline-only chunk performs 0 deletes.
            region.clear(inlineOnlyChunk);
            assertFalse(region.hasChunk(inlineOnlyChunk));
            assertFalse(RegionExternalChunkTracker.deleteExternalIfTracked(
                    tracker, inlineOnlyChunk, inlineExtPath, assertingDelete));
            assertEquals(2, deleteCalls.get());

            // 6. Write external chunk and close region so reopening can discover pre-existing .mcc.
            tracker.markPresent(chunk);
            writeChunk(region, chunk, externalPayload2);
            assertTrue(Files.isRegularFile(chunkExtPath));
            tracker.clearAll();
            assertEquals(0, tracker.knownPresentCount());
        }

        // 7. Reopen region: picks up pre-existing c.5.7.mcc automatically!
        try (RegionFile reopened = new RegionFile(info, mca, regionDir, RegionFileVersion.VERSION_NONE, false)) {
            RegionExternalChunkTracker reopenedTracker = RegionExternalChunkTracker.open(mca, regionDir);
            assertEquals(1, reopenedTracker.knownPresentCount());
            assertTrue(reopenedTracker.mayHaveExternal(chunk));
            assertFalse(reopenedTracker.mayHaveExternal(inlineOnlyChunk));
            assertArrayEquals(externalPayload2, readChunk(reopened, chunk));
        }
    }

    @Test
    void negativeRegionCoordinatesAndCrossRegionIsolation(@TempDir Path regionDir) throws Exception {
        // Region (-1, -2) owns x in [-32, -1], z in [-64, -33].
        Path mca = regionDir.resolve("r.-1.-2.mca");
        Files.write(regionDir.resolve("c.-1.-33.mcc"), new byte[]{1});   // in-region (local 31, 31)
        Files.write(regionDir.resolve("c.-32.-64.mcc"), new byte[]{2});  // in-region (local 0, 0)
        Files.write(regionDir.resolve("c.0.0.mcc"), new byte[]{3});      // other region (0, 0)
        Files.write(regionDir.resolve("c.-33.-33.mcc"), new byte[]{4});  // other region (-2, -2)
        Files.write(regionDir.resolve("c.-1.-32.mcc"), new byte[]{5});   // other region (-1, -1)
        Files.write(regionDir.resolve("r.-1.-2.mca"), new byte[]{6});    // region file itself
        Files.write(regionDir.resolve("c.bad.0.mcc"), new byte[]{7});    // malformed
        Files.write(regionDir.resolve("c.99999999999.0.mcc"), new byte[]{8}); // overflow

        RegionExternalChunkTracker tracker = RegionExternalChunkTracker.open(mca, regionDir);

        assertTrue(tracker.hasKnownRegion());
        assertEquals(-1, tracker.regionX());
        assertEquals(-2, tracker.regionZ());
        assertEquals(2, tracker.knownPresentCount());

        assertTrue(tracker.mayHaveExternal(new ChunkPos(-1, -33)));
        assertTrue(tracker.mayHaveExternal(new ChunkPos(-32, -64)));
        assertFalse(tracker.mayHaveExternal(new ChunkPos(-1, -34)));
        assertFalse(tracker.mayHaveExternal(new ChunkPos(-31, -64)));

        // Cross-region ChunkPos must fail-safe to true AND never corrupt in-region slot aliasing!
        ChunkPos crossRegionAliasingLocalZero = new ChunkPos(0, 0); // local (0, 0) == same bit as (-32, -64)!
        assertTrue(tracker.mayHaveExternal(crossRegionAliasingLocalZero));
        tracker.markAbsent(crossRegionAliasingLocalZero);
        assertTrue(tracker.mayHaveExternal(new ChunkPos(-32, -64)),
                "Cross-region markAbsent must not clear in-region chunk at same local index");

        ChunkPos crossRegionAliasingLocalOne = new ChunkPos(1, 0); // local (1, 0) == same bit as (-31, -64)
        tracker.markPresent(crossRegionAliasingLocalOne);
        assertFalse(tracker.mayHaveExternal(new ChunkPos(-31, -64)),
                "Cross-region markPresent must not pollute in-region chunk at same local index");
    }

    @Test
    void nonStandardRegionFilenameAndIoFailureAreFailSafe(@TempDir Path tempDir) throws Exception {
        // Empty dir + non-standard .mca name -> fast path active (0 bits).
        Path emptyDir = Files.createDirectory(tempDir.resolve("empty"));
        RegionExternalChunkTracker emptyCustom = RegionExternalChunkTracker.open(emptyDir.resolve("custom.mca"), emptyDir);
        assertFalse(emptyCustom.hasKnownRegion());
        assertEquals(0, emptyCustom.knownPresentCount());
        assertFalse(emptyCustom.mayHaveExternal(new ChunkPos(0, 0)));

        // Non-standard .mca name + any .mcc present -> fail-safe all 1024 bits set!
        Path populatedDir = Files.createDirectory(tempDir.resolve("populated"));
        Files.write(populatedDir.resolve("c.9.10.mcc"), new byte[]{1});
        RegionExternalChunkTracker safeCustom =
                RegionExternalChunkTracker.open(populatedDir.resolve("custom.mca"), populatedDir);
        assertFalse(safeCustom.hasKnownRegion());
        assertEquals(1024, safeCustom.knownPresentCount());
        assertTrue(safeCustom.mayHaveExternal(new ChunkPos(0, 0)));
        assertTrue(safeCustom.mayHaveExternal(new ChunkPos(9, 10)));

        // Non-existent directory causes IOException during scan -> fail-safe all 1024 bits set!
        Path missingDir = tempDir.resolve("does-not-exist");
        RegionExternalChunkTracker failedOpen =
                RegionExternalChunkTracker.open(missingDir.resolve("r.0.0.mca"), missingDir);
        assertEquals(1024, failedOpen.knownPresentCount());
        assertTrue(failedOpen.mayHaveExternal(new ChunkPos(3, 4)));
    }

    @Test
    void failedDeleteKeepsBitSetUntilRetrySucceeds(@TempDir Path regionDir) throws Exception {
        Path mca = regionDir.resolve("r.0.0.mca");
        Path extPath = regionDir.resolve("c.4.8.mcc");
        Files.write(extPath, new byte[]{1, 2, 3});

        RegionExternalChunkTracker tracker = RegionExternalChunkTracker.open(mca, regionDir);
        ChunkPos pos = new ChunkPos(4, 8);
        assertTrue(tracker.mayHaveExternal(pos));

        // Transient Windows lock throws IOException -> bit MUST stay 1!
        assertThrows(AccessDeniedException.class, () ->
                RegionExternalChunkTracker.deleteExternalIfTracked(tracker, pos, extPath, p -> {
                    throw new AccessDeniedException(p.toString(), null, "locked by antivirus");
                }));
        assertTrue(tracker.mayHaveExternal(pos), "Bit must remain set if delete threw IOException");
        assertTrue(Files.exists(extPath));

        // Next attempt succeeds -> file deleted and bit cleared to 0.
        assertTrue(RegionExternalChunkTracker.deleteExternalIfTracked(tracker, pos, extPath, Files::deleteIfExists));
        assertFalse(Files.exists(extPath));
        assertFalse(tracker.mayHaveExternal(pos));
    }

    @Test
    void killSwitchAndSelfHealingOnExternalRead(@TempDir Path regionDir) throws Exception {
        Path mca = regionDir.resolve("r.0.0.mca");
        RegionExternalChunkTracker tracker = RegionExternalChunkTracker.open(mca, regionDir);
        ChunkPos pos = new ChunkPos(12, 13);
        Path extPath = regionDir.resolve("c.12.13.mcc");

        // Self-healing: .mcc created externally after open, discovered on read (markPresent).
        assertFalse(tracker.mayHaveExternal(pos));
        Files.write(extPath, new byte[]{42});
        tracker.markPresent(pos);
        assertTrue(tracker.mayHaveExternal(pos));

        // Delete clears both file and bit.
        assertTrue(RegionExternalChunkTracker.deleteExternalIfTracked(tracker, pos, extPath, Files::deleteIfExists));
        assertFalse(Files.exists(extPath));
        assertFalse(tracker.mayHaveExternal(pos));

        // Kill-switch disabled: always invokes deleteAction even when bit is 0.
        RegionExternalChunkTracker.setEnabledForTests(false);
        assertFalse(RegionExternalChunkTracker.isEnabled());
        AtomicInteger calls = new AtomicInteger();
        RegionExternalChunkTracker.deleteExternalIfTracked(tracker, pos, extPath, p -> {
            calls.incrementAndGet();
            return false;
        });
        assertEquals(1, calls.get());
    }

    @Test
    void zeroNoSuchFileOrWindowsExceptionEventsRecordedDuringTrackedInlineSaves(@TempDir Path regionDir)
            throws Exception {
        Path mca = regionDir.resolve("r.0.0.mca");
        RegionExternalChunkTracker tracker = RegionExternalChunkTracker.open(mca, regionDir);
        Path jfrOut = regionDir.resolve("inline-saves.jfr");
        long testThreadId = Thread.currentThread().threadId();

        try (Recording recording = new Recording()) {
            recording.enable("jdk.JavaExceptionThrow");
            recording.start();

            for (int i = 0; i < 256; i++) {
                ChunkPos pos = new ChunkPos(i & 31, i >>> 5);
                Path extPath = regionDir.resolve("c." + pos.x() + "." + pos.z() + ".mcc");
                assertFalse(RegionExternalChunkTracker.deleteExternalIfTracked(
                        tracker, pos, extPath, Files::deleteIfExists));
            }

            recording.stop();
            recording.dump(jfrOut);
        }

        int fsExceptionsOnTestThread = 0;
        try (RecordingFile rf = new RecordingFile(jfrOut)) {
            while (rf.hasMoreEvents()) {
                RecordedEvent event = rf.readEvent();
                if (!"jdk.JavaExceptionThrow".equals(event.getEventType().getName())) {
                    continue;
                }
                if (event.getThread() == null || event.getThread().getJavaThreadId() != testThreadId) {
                    continue;
                }
                var thrownClass = event.getClass("thrownClass");
                if (thrownClass == null) {
                    continue;
                }
                String name = thrownClass.getName();
                if ("java.nio.file.NoSuchFileException".equals(name)
                        || "sun.nio.fs.WindowsException".equals(name)) {
                    fsExceptionsOnTestThread++;
                }
            }
        }
        assertEquals(0, fsExceptionsOnTestThread,
                "Tracked inline saves on empty region must emit zero NoSuchFileException/WindowsException throws");
    }

    @Test
    void concurrentMarkPresentAndAbsentAcrossAll1024SlotsIsThreadSafe(@TempDir Path regionDir) throws Exception {
        RegionExternalChunkTracker tracker =
                RegionExternalChunkTracker.open(regionDir.resolve("r.0.0.mca"), regionDir);
        int threads = 8;
        int slotsPerThread = 128; // 8 * 128 = 1024 disjoint slots
        ExecutorService pool = Executors.newFixedThreadPool(threads);
        try {
            List<Callable<Void>> tasks = new ArrayList<>();
            for (int t = 0; t < threads; t++) {
                final int base = t * slotsPerThread;
                tasks.add(() -> {
                    for (int round = 0; round < 50; round++) {
                        for (int offset = 0; offset < slotsPerThread; offset++) {
                            int idx = base + offset;
                            int cx = idx & 31;
                            int cz = idx >>> 5;
                            tracker.markPresent(cx, cz);
                            assertTrue(tracker.mayHaveExternal(cx, cz));
                            if ((idx & 1) == 0) {
                                tracker.markAbsent(cx, cz);
                                assertFalse(tracker.mayHaveExternal(cx, cz));
                            }
                        }
                    }
                    return null;
                });
            }
            for (Future<Void> f : pool.invokeAll(tasks)) {
                f.get();
            }
        } finally {
            pool.shutdownNow();
        }
        assertEquals(512, tracker.knownPresentCount(), "All 512 odd slots must remain set with 0 lost updates");
        for (int idx = 0; idx < 1024; idx++) {
            assertEquals((idx & 1) == 1, tracker.mayHaveExternal(idx & 31, idx >>> 5));
        }
    }

    @Test
    void strictFilenameAndIntegerParsingEdgeCases() {
        int[] coords = new int[2];

        assertTrue(RegionExternalChunkTracker.parseRegionFileName("r.0.0.mca", coords));
        assertEquals(0, coords[0]);
        assertEquals(0, coords[1]);

        assertTrue(RegionExternalChunkTracker.parseRegionFileName("R.-2147483648.2147483647.MCA", coords));
        assertEquals(Integer.MIN_VALUE, coords[0]);
        assertEquals(Integer.MAX_VALUE, coords[1]);

        assertTrue(RegionExternalChunkTracker.parseExternalChunkFileName("c.-1.-33.mcc", coords));
        assertEquals(-1, coords[0]);
        assertEquals(-33, coords[1]);

        String[] invalidRegionNames = {
                null, "", "r.0.mca", "r..0.mca", "r.0..mca", "r.-.0.mca",
                "r.-0.0.mca", "r.01.0.mca", "r.+1.0.mca", "r.0.0.1.mca",
                "r.2147483648.0.mca", "r.-2147483649.0.mca", "c.0.0.mcc", "custom.mca"
        };
        for (String name : invalidRegionNames) {
            assertFalse(RegionExternalChunkTracker.parseRegionFileName(name, coords),
                    "Should reject region filename: " + name);
        }

        String[] invalidExternalNames = {
                null, "", "c.0.mcc", "c..0.mcc", "c.-0.0.mcc", "c.01.0.mcc",
                "c.1.2.3.mcc", "c.2147483648.0.mcc", "r.0.0.mca", "tmp12345.tmp"
        };
        for (String name : invalidExternalNames) {
            assertFalse(RegionExternalChunkTracker.parseExternalChunkFileName(name, coords),
                    "Should reject external chunk filename: " + name);
        }
    }

    @Test
    void mixinAnnotationsAreRuntimeVisibleAndMatchMc264RegionFileBytecode() throws Exception {
        ClassLoader cl = RegionExternalChunkTracker.class.getClassLoader();

        // 1. Inspect compiled RegionFileExternalTrackerMixin class for RVA hygiene.
        ClassNode mixinNode = readClassNode(
                cl, "com/oalgocraft/core/mixin/storage/RegionFileExternalTrackerMixin.class");

        // @Mixin itself has RetentionPolicy.CLASS (RuntimeInvisibleAnnotations).
        AnnotationNode mixinAnn = findAnnotation(mixinNode.invisibleAnnotations, "Lorg/spongepowered/asm/mixin/Mixin;");
        if (mixinAnn == null) {
            mixinAnn = findAnnotation(mixinNode.visibleAnnotations, "Lorg/spongepowered/asm/mixin/Mixin;");
        }
        assertNotNull(mixinAnn, "Class must carry @Mixin annotation");

        int shadowCount = 0;
        int finalCount = 0;
        int uniqueCount = 0;
        for (FieldNode fn : mixinNode.fields) {
            assertNoMixinInvisibleAnnotations(fn.invisibleAnnotations, mixinNode.name + "." + fn.name);
            if (hasAnnotation(fn.visibleAnnotations, "Lorg/spongepowered/asm/mixin/Shadow;")) {
                shadowCount++;
            }
            if (hasAnnotation(fn.visibleAnnotations, "Lorg/spongepowered/asm/mixin/Final;")) {
                finalCount++;
            }
            if (hasAnnotation(fn.visibleAnnotations, "Lorg/spongepowered/asm/mixin/Unique;")) {
                uniqueCount++;
            }
        }
        assertEquals(2, shadowCount, "Expected @Shadow fields path and externalFileDir in RuntimeVisibleAnnotations");
        assertEquals(2, finalCount, "Expected @Final annotations in RuntimeVisibleAnnotations");
        assertEquals(1, uniqueCount, "Expected @Unique field oalgo$externalTracker in RuntimeVisibleAnnotations");

        int injectCount = 0;
        int wrapMethodCount = 0;
        int wrapOpCount = 0;
        int localParamCount = 0;
        for (MethodNode mn : mixinNode.methods) {
            assertNoMixinInvisibleAnnotations(mn.invisibleAnnotations, mixinNode.name + "#" + mn.name);
            assertFalse(hasAnnotation(mn.visibleAnnotations, "Lorg/spongepowered/asm/mixin/Overwrite;"),
                    "Must never use @Overwrite");
            if (hasAnnotation(mn.visibleAnnotations, "Lorg/spongepowered/asm/mixin/injection/Inject;")) {
                injectCount++;
                // Verify no cancellable = true on any @Inject
                AnnotationNode inj = findAnnotation(mn.visibleAnnotations, "Lorg/spongepowered/asm/mixin/injection/Inject;");
                if (inj != null && inj.values != null) {
                    for (int i = 0; i < inj.values.size(); i += 2) {
                        if ("cancellable".equals(inj.values.get(i))) {
                            assertFalse(Boolean.TRUE.equals(inj.values.get(i + 1)),
                                    "@Inject must not be cancellable");
                        }
                    }
                }
            }
            if (hasAnnotation(mn.visibleAnnotations,
                    "Lcom/llamalad7/mixinextras/injector/wrapmethod/WrapMethod;")) {
                wrapMethodCount++;
            }
            if (hasAnnotation(mn.visibleAnnotations,
                    "Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;")) {
                wrapOpCount++;
            }
            // @Local has RetentionPolicy.CLASS (invisibleParameterAnnotations) by MixinExtras design.
            if (mn.invisibleParameterAnnotations != null) {
                for (List<AnnotationNode> paramAnns : mn.invisibleParameterAnnotations) {
                    if (hasAnnotation(paramAnns, "Lcom/llamalad7/mixinextras/sugar/Local;")) {
                        localParamCount++;
                    }
                }
            }
            if (mn.visibleParameterAnnotations != null) {
                for (List<AnnotationNode> paramAnns : mn.visibleParameterAnnotations) {
                    if (hasAnnotation(paramAnns, "Lcom/llamalad7/mixinextras/sugar/Local;")) {
                        localParamCount++;
                    }
                }
            }
        }
        assertEquals(4, injectCount, "Expected 4 @Inject hooks (<init>, write, createExternalChunkInputStream, close)");
        assertEquals(1, wrapMethodCount, "Expected 1 @WrapMethod hook (lambda$write$0)");
        assertEquals(1, wrapOpCount, "Expected 1 @WrapOperation hook (clear -> Files.deleteIfExists)");
        assertEquals(1, localParamCount, "Expected 1 @Local(argsOnly = true) ChunkPos parameter on clear hook");

        // 2. Verify MC 26.4 RegionFile.class on test classpath has every exact field, method & invoke target.
        ClassNode targetNode = readClassNode(cl, Type.getInternalName(RegionFile.class) + ".class");
        assertTrue(hasField(targetNode, "path", "Ljava/nio/file/Path;"));
        assertTrue(hasField(targetNode, "externalFileDir", "Ljava/nio/file/Path;"));

        assertNotNull(findMethod(targetNode, "<init>",
                "(Lnet/minecraft/world/level/chunk/storage/RegionStorageInfo;Ljava/nio/file/Path;Ljava/nio/file/Path;Lnet/minecraft/world/level/chunk/storage/RegionFileVersion;Z)V"));

        MethodNode writeMethod = findMethod(targetNode, "write",
                "(Lnet/minecraft/world/level/ChunkPos;Ljava/nio/ByteBuffer;)V");
        assertNotNull(writeMethod);
        assertTrue(containsInvoke(writeMethod,
                "net/minecraft/world/level/chunk/storage/RegionFile",
                "writeToExternalFile",
                "(Ljava/nio/file/Path;Ljava/nio/ByteBuffer;)Lnet/minecraft/world/level/chunk/storage/RegionFile$CommitOp;"));

        MethodNode lambdaWrite = findMethod(targetNode, "lambda$write$0",
                "(Lnet/minecraft/world/level/ChunkPos;)V");
        assertNotNull(lambdaWrite);
        assertTrue(containsInvoke(lambdaWrite,
                "java/nio/file/Files", "deleteIfExists", "(Ljava/nio/file/Path;)Z"));

        MethodNode clearMethod = findMethod(targetNode, "clear",
                "(Lnet/minecraft/world/level/ChunkPos;)V");
        assertNotNull(clearMethod);
        assertTrue(containsInvoke(clearMethod,
                "java/nio/file/Files", "deleteIfExists", "(Ljava/nio/file/Path;)Z"));

        assertNotNull(findMethod(targetNode, "createExternalChunkInputStream",
                "(Lnet/minecraft/world/level/ChunkPos;B)Ljava/io/DataInputStream;"));
        assertNotNull(findMethod(targetNode, "close", "()V"));
    }

    private static void writeChunk(RegionFile region, ChunkPos pos, byte[] payload) throws IOException {
        try (DataOutputStream out = region.getChunkDataOutputStream(pos)) {
            out.write(payload);
        }
    }

    private static byte[] readChunk(RegionFile region, ChunkPos pos) throws IOException {
        try (DataInputStream in = region.getChunkDataInputStream(pos)) {
            return in == null ? null : in.readAllBytes();
        }
    }

    private static byte[] makePatternPayload(int length, int seed) {
        byte[] data = new byte[length];
        for (int i = 0; i < length; i++) {
            data[i] = (byte) ((i * 31 + seed) & 0xFF);
        }
        return data;
    }

    private static ClassNode readClassNode(ClassLoader cl, String resourcePath) throws IOException {
        try (InputStream in = cl.getResourceAsStream(resourcePath)) {
            assertNotNull(in, "Expected class resource on test classpath: " + resourcePath);
            ClassNode cn = new ClassNode();
            new ClassReader(in.readAllBytes()).accept(cn, 0);
            return cn;
        }
    }

    private static boolean hasAnnotation(List<AnnotationNode> annotations, String desc) {
        return findAnnotation(annotations, desc) != null;
    }

    private static AnnotationNode findAnnotation(List<AnnotationNode> annotations, String desc) {
        if (annotations == null) {
            return null;
        }
        for (AnnotationNode ann : annotations) {
            if (desc.equals(ann.desc)) {
                return ann;
            }
        }
        return null;
    }

    private static void assertNoMixinInvisibleAnnotations(List<AnnotationNode> annotations, String owner) {
        if (annotations == null) {
            return;
        }
        for (AnnotationNode ann : annotations) {
            assertFalse(
                    ann.desc.startsWith("Lorg/spongepowered/asm/mixin/")
                            || ann.desc.startsWith("Lcom/llamalad7/mixinextras/"),
                    "Found Mixin/MixinExtras annotation in RuntimeInvisibleAnnotations on "
                            + owner + ": " + ann.desc);
        }
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean containsInvoke(MethodNode mn, String owner, String name, String desc) {
        for (var insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode call
                    && owner.equals(call.owner)
                    && name.equals(call.name)
                    && desc.equals(call.desc)) {
                return true;
            }
        }
        return false;
    }
}
