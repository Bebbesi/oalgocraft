package com.oalgocraft.core.perf;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.mojang.brigadier.exceptions.CommandSyntaxException;
import java.lang.ref.WeakReference;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ForkJoinPool;
import java.util.concurrent.TimeUnit;
import java.util.stream.IntStream;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.TagParser;
import net.minecraft.util.datafix.DataFixTypes;
import net.minecraft.util.datafix.DataFixers;
import org.junit.jupiter.api.Test;

/** Converts an old structure template with the real fixer of Minecraft and checks that its memory comes back. */
class DataFixerCachesTest {
    private static final int MC_1_20_1 = 3465;

    private static CompoundTag convertOldStructure() {
        try {
            CompoundTag old = TagParser.parseCompoundFully("{size:[I;1,1,1],entities:[],"
                    + "palette:[{Name:\"minecraft:chest\"}],blocks:[{pos:[I;0,0,0],state:0,nbt:{id:\"minecraft:chest\",Items:[{Slot:0b,"
                    + "id:\"minecraft:diamond_sword\",Count:1b,tag:{Damage:3}}]}}]}");
            return DataFixTypes.STRUCTURE.updateToCurrentVersion(DataFixers.getDataFixer(), old, MC_1_20_1);
        } catch (CommandSyntaxException e) {
            throw new AssertionError(e);
        }
    }

    @Test
    void releaseFreesTheFixerAndConversionsStillWork() throws Exception {
        CompoundTag before = convertOldStructure();
        assertTrue(before.toString().contains("\"minecraft:damage\":3"), before::toString);
        assertTrue(DataFixerCaches.cachedEntries() > 10_000, "the conversion must fill the caches of DFU");
        WeakReference<Object> fixer = new WeakReference<>(LazyDataFixer.getOrBuildReal());
        WeakReference<Object> schema = new WeakReference<>(DataFixers.getDataFixer().getSchema(MC_1_20_1 * 10));

        assertTrue(DataFixerCaches.release());

        assertEquals(0, DataFixerCaches.cachedEntries());
        for (int i = 0; i < 50 && (fixer.get() != null || schema.get() != null); i++) {
            System.gc();
            Thread.sleep(50);
        }
        assertNull(fixer.get());
        assertNull(schema.get(), "something still holds the types of the fixer");
        assertEquals(before, convertOldStructure());
    }

    @Test
    void activeFixerSurvivesGcPressureWithoutSoftRefEvictionUntilIdleRelease() {
        convertOldStructure();
        assertTrue(LazyDataFixer.isMaterialized());
        int buildsBefore = LazyDataFixer.buildCount();

        // Strong retention managed by DataFixerCaches must survive GC cycles while active
        // instead of dropping LazyDataFixer.CACHE behind DataFixerCaches' back under ZGC.
        System.gc();
        assertTrue(LazyDataFixer.isMaterialized(), "materialized DFU must not be dropped by GC while active");
        convertOldStructure();
        assertEquals(buildsBefore, LazyDataFixer.buildCount(), "active DFU must not rebuild after GC");
        assertTrue(DataFixerCaches.release());
        assertFalse(LazyDataFixer.isMaterialized());
    }

    @Test
    void getSchemaMaterializationTracksLastUseForIdleRelease() {
        assertTrue(DataFixerCaches.release());
        assertFalse(LazyDataFixer.isMaterialized());

        assertTrue(DataFixers.getDataFixer().getSchema(MC_1_20_1 * 10) != null);
        assertTrue(LazyDataFixer.isMaterialized());
        assertTrue(
                DataFixerCaches.releaseIfIdle() > 0L,
                "getSchema must record lastUse via DataFixerCaches.whileInUse so idle eviction tracks it");
        assertTrue(DataFixerCaches.release());
        assertFalse(LazyDataFixer.isMaterialized());
    }

    @Test
    void nothingIsReleasedDuringAConversion() {
        boolean released = DataFixerCaches.whileInUse(
                () -> CompletableFuture.supplyAsync(DataFixerCaches::release).join());
        assertFalse(released);
    }

    @Test
    void releaseIfIdleDoesNotEvictFreshlyUsedCache() {
        convertOldStructure();
        assertTrue(DataFixerCaches.cachedEntries() > 0);
        long retryDelay = DataFixerCaches.releaseIfIdle();
        assertTrue(retryDelay > 0L, "freshly used DFU cache must not be evicted before IDLE_NANOS");
        assertTrue(DataFixerCaches.cachedEntries() > 0, "DFU caches must remain populated when not yet idle");
    }

    @Test
    void bootPinPreventsMidBootEvictionAndDoubleDfuBuildUntilDone() {
        try {
            DataFixerCaches.pinBoot();
            assertTrue(DataFixerCaches.isBootPinned());

            convertOldStructure();
            assertTrue(LazyDataFixer.isMaterialized());
            int buildsAfterFirst = LazyDataFixer.buildCount();

            // Simulate >60s elapsing during long server boot before "Done" (ServerStartedEvent)
            DataFixerCaches.setLastUseForTests(System.nanoTime() - DataFixerCaches.IDLE_NANOS * 3L);
            long pinnedRetry = DataFixerCaches.releaseIfIdle();
            assertTrue(pinnedRetry > 0L, "DFU must NOT be evicted while boot pin is active");
            assertTrue(LazyDataFixer.isMaterialized(), "materialized DFU must remain pinned across boot");

            // World-load conversion reuses DFU #1 with zero rebuild
            convertOldStructure();
            assertEquals(buildsAfterFirst, LazyDataFixer.buildCount(), "boot-pinned DFU must never build twice");

            // Server logs "Done" -> unpinBoot(); once post-Done idle window elapses, DFU releases cleanly
            DataFixerCaches.unpinBoot();
            assertFalse(DataFixerCaches.isBootPinned());
            DataFixerCaches.setLastUseForTests(System.nanoTime() - DataFixerCaches.IDLE_NANOS * 3L);
            assertEquals(0L, DataFixerCaches.releaseIfIdle(), "unpinned idle DFU must release cleanly");
            assertFalse(LazyDataFixer.isMaterialized());
        } finally {
            DataFixerCaches.unpinBoot();
        }
    }

    @Test
    void conversionsOnManyWorkersSurviveReleases() throws Exception {
        CompoundTag expected = convertOldStructure();
        try (ForkJoinPool workers = new ForkJoinPool(4)) {
            for (int round = 0; round < 5; round++) {
                DataFixerCaches.release();
                var results = IntStream.range(0, 16)
                        .mapToObj(i -> workers.submit(DataFixerCachesTest::convertOldStructure)).toList();
                DataFixerCaches.release();
                for (var result : results) {
                    assertEquals(expected, result.get(60, TimeUnit.SECONDS));
                }
            }
        }
    }
}
