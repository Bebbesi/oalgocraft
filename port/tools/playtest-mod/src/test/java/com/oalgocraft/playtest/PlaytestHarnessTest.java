package com.oalgocraft.playtest;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import net.minecraft.CrashReport;
import net.minecraft.ReportedException;
import net.minecraft.world.InteractionResult;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class PlaytestHarnessTest {
    @Test
    void mixinPluginDisablesAllMixinsByDefaultAndGatesSelectively() {
        String guard = "com.oalgocraft.playtest.mixin.guard.LevelGuardMixin";
        String menuTypeAccessor = "com.oalgocraft.playtest.mixin.guard.MenuTypeAccessor";
        String savedDataGuard = "com.oalgocraft.playtest.mixin.guard.SavedDataStorageGuardMixin";
        String clientPacketGuard = "com.oalgocraft.playtest.mixin.guard.client.ClientPacketListenerGuardMixin";
        String clientCommonPacketGuard = "com.oalgocraft.playtest.mixin.guard.client.ClientCommonPacketListenerGuardMixin";
        String clientPayloadGuard = "com.oalgocraft.playtest.mixin.guard.client.ClientPayloadHandlerGuardMixin";
        String profiler = "com.oalgocraft.playtest.mixin.profiler.SimpleReloadInstanceMixin";
        String unknown = "com.oalgocraft.playtest.mixin.OtherMixin";

        for (String g : List.of(guard, menuTypeAccessor, savedDataGuard, clientPacketGuard, clientCommonPacketGuard, clientPayloadGuard)) {
            assertFalse(PlaytestMixinPlugin.shouldApply(g, false, false), g);
            assertTrue(PlaytestMixinPlugin.shouldApply(g, true, false), g);
            assertFalse(PlaytestMixinPlugin.shouldApply(g, false, true), g);
            assertTrue(PlaytestMixinPlugin.shouldApply(g, true, true), g);
        }
        assertFalse(PlaytestMixinPlugin.shouldApply(profiler, false, false));
        assertFalse(PlaytestMixinPlugin.shouldApply(unknown, true, true));
        assertFalse(PlaytestMixinPlugin.shouldApply(profiler, true, false));
        assertTrue(PlaytestMixinPlugin.shouldApply(profiler, false, true));
        assertTrue(PlaytestMixinPlugin.shouldApply(profiler, true, true));
    }

    @Test
    void safetyBlacklistsSkipDestructiveEntries() {
        assertTrue(PlaytestConfig.shouldSkipEntity("minecraft:player"));
        assertTrue(PlaytestConfig.shouldSkipEntity("minecraft:wither"));
        assertTrue(PlaytestConfig.shouldSkipEntity("draconicevolution:chaos_guardian"));
        assertFalse(PlaytestConfig.shouldSkipEntity("minecraft:cow"));

        assertTrue(PlaytestConfig.shouldSkipBlockPlace("minecraft:tnt"));
        assertTrue(PlaytestConfig.shouldSkipBlockPlace("draconicevolution:reactor_core"));
        assertTrue(PlaytestConfig.shouldSkipBlockPlace("minecraft:red_bed"));
        assertTrue(PlaytestConfig.shouldSkipBlockPlace("minecraft:nether_portal"));
        assertTrue(PlaytestConfig.shouldSkipBlockPlace("ae2:debug_item_gen"));
        assertTrue(PlaytestConfig.shouldSkipBlockPlace("ae2:debug_cube_gen"));
        assertTrue(PlaytestConfig.shouldSkipBlockPlace("ae2:debug_energy_gen"));
        assertTrue(PlaytestConfig.shouldSkipBlockPlace("ae2:debug_phantom_node"));
        assertTrue(PlaytestConfig.shouldSkipBlockPlace("occultism:debug_block"));
        assertFalse(PlaytestConfig.shouldSkipBlockPlace("minecraft:furnace"));
        assertFalse(PlaytestConfig.shouldSkipBlockPlace("mekanism:enrichment_chamber"));
        assertFalse(PlaytestConfig.shouldSkipBlockPlace("ae2:mysterious_cube"));

        assertTrue(PlaytestConfig.shouldSkipBlockUse("waystones:waystone"));
        assertFalse(PlaytestConfig.shouldSkipBlockUse("minecraft:chest"));

        assertEquals(250, PlaytestConfig.RECIPE_BATCH_PER_TICK);
        assertEquals(250, PlaytestConfig.ITEM_BATCH_PER_TICK);
        assertEquals(10, PlaytestConfig.CLIENT_BE_SYNC_TIMEOUT_TICKS);

        PlaytestState.beginClientBeSync(Map.of());
        assertTrue(PlaytestState.clientBeSyncRequested);
        assertFalse(PlaytestState.clientBeSyncMatched);
        assertEquals(-1, PlaytestState.clientBeSyncMismatchCount);
        assertEquals(-1, PlaytestState.clientBeSyncMismatch00);
        assertEquals(-1, PlaytestState.clientBeSyncMismatch10);
        assertEquals("", PlaytestState.clientBeSyncSampleMismatch);
        assertNotNull(PlaytestState.expectedClientBlockIds);
        PlaytestState.clientBeSyncMismatch00 = 8;
        PlaytestState.clientBeSyncMismatch10 = 8;
        PlaytestState.clientBeSyncSampleMismatch = "(2, 200, 2, srvBe=a:b, cliBe=null, srvBlock=a:b, cliBlock=minecraft:air)";
        PlaytestState.reset();
        assertFalse(PlaytestState.clientBeSyncRequested);
        assertEquals(-1, PlaytestState.clientBeSyncMismatch00);
        assertEquals(-1, PlaytestState.clientBeSyncMismatch10);
        assertEquals("", PlaytestState.clientBeSyncSampleMismatch);
        assertNull(PlaytestState.expectedClientBlockEntities);
        assertNull(PlaytestState.expectedClientBlockIds);
    }

    @Test
    void loggerCheckpointsDeduplicatesFailuresAndWritesReport(@TempDir Path tempDir) throws Exception {
        PlaytestLogger log = new PlaytestLogger(tempDir);
        assertNull(log.loadCheckpoint());

        log.saveCheckpoint("blocks", 42, "mekanism:crusher");
        PlaytestLogger.Checkpoint cp = log.loadCheckpoint();
        assertNotNull(cp);
        assertEquals("blocks", cp.phase());
        assertEquals(42, cp.index());
        assertEquals("mekanism:crusher", cp.id());

        assertTrue(log.recordFailure("blocks", "mekanism:crusher", "be_tick_server", new IllegalStateException("boom")));
        assertFalse(log.recordFailure("blocks", "mekanism:crusher", "be_tick_server", new IllegalStateException("boom again")));
        assertEquals(1, log.totalFailed());

        log.recordPass("blocks");
        log.recordSkip("blocks");
        log.writeReport(List.of("blocks"), 1500L);

        String report = Files.readString(tempDir.resolve("playtest_report.md"));
        assertTrue(report.contains("mekanism:crusher"));
        assertTrue(report.contains("`mekanism` | 1"));
        String jsonl = Files.readString(tempDir.resolve("playtest_failures.jsonl"));
        assertEquals(1, jsonl.lines().count());

        log.clearCheckpoint();
        assertNull(log.loadCheckpoint());
    }

    @Test
    void expectedMenuScreenSkipsAreDocumentedAndSelective() {
        assertNotNull(PlaytestConfig.menuScreenSkipReason("environmental:slabfish_inventory"));
        assertNotNull(PlaytestConfig.menuScreenSkipReason("draconicevolution:energy_crystal"));
        assertNotNull(PlaytestConfig.menuScreenSkipReason("brandonscore:player_access"));
        assertNull(PlaytestConfig.menuScreenSkipReason("appmek:portable_chemical_cell"));
        assertNull(PlaytestConfig.menuScreenSkipReason("minecraft:generic_9x3"));
        assertNull(PlaytestConfig.menuScreenSkipReason(null));
        assertNull(PlaytestConfig.menuScreenSkipReason(""));
    }

    @Test
    void heapTelemetryAndFatalErrorClassification(@TempDir Path tempDir) throws Exception {
        String heap = PlaytestLogger.heapTelemetry();
        Matcher m = Pattern.compile("^heap=(\\d+)/(\\d+)MB$").matcher(heap);
        assertTrue(m.matches(), "unexpected heap telemetry format: " + heap);
        long used = Long.parseLong(m.group(1));
        long max = Long.parseLong(m.group(2));
        assertTrue(used <= max, "used heap should not exceed max: " + heap);

        assertTrue(PlaytestLogger.isFatalError(new OutOfMemoryError("Java heap space")));
        assertTrue(PlaytestLogger.isFatalError(new RuntimeException("wrap", new OutOfMemoryError("oom"))));
        assertTrue(PlaytestLogger.isFatalError(new InternalError("vm internal")));
        assertTrue(PlaytestLogger.isFatalError(new UnknownError("vm unknown")));
        assertFalse(PlaytestLogger.isFatalError(new StackOverflowError()));
        assertFalse(PlaytestLogger.isFatalError(new ReportedException(new CrashReport("Ticking entity", new StackOverflowError()))));
        assertFalse(PlaytestLogger.isFatalError(new NoSuchMethodError("abi mismatch")));
        assertFalse(PlaytestLogger.isFatalError(new AssertionError("assertion")));
        assertFalse(PlaytestLogger.isFatalError(new IllegalStateException("normal")));
        assertFalse(PlaytestLogger.isFatalError(null));

        assertThrows(OutOfMemoryError.class, () -> PlaytestLogger.rethrowIfFatal(new OutOfMemoryError("oom")));
        assertThrows(RuntimeException.class,
                () -> PlaytestLogger.rethrowIfFatal(new RuntimeException("wrap", new OutOfMemoryError("oom"))));
        assertDoesNotThrow(() -> PlaytestLogger.rethrowIfFatal(new StackOverflowError()));
        assertDoesNotThrow(() -> PlaytestLogger.rethrowIfFatal(new NoSuchMethodError("abi")));
        assertDoesNotThrow(() -> PlaytestLogger.rethrowIfFatal(new IllegalStateException("normal")));

        PlaytestLogger log = new PlaytestLogger(tempDir);
        log.recordFatalAndFlush("blocks", "ae2:debug_item_gen", "setBlock", new OutOfMemoryError("Java heap space"));
        String progress = Files.readString(tempDir.resolve("playtest_progress.log"));
        assertTrue(progress.contains("FATAL java.lang.OutOfMemoryError"));
        assertTrue(progress.contains("ae2:debug_item_gen"));
        assertTrue(progress.contains("heap="));
    }

    @Test
    void recordFailureUnwrapsReportedException(@TempDir Path tempDir) throws Exception {
        IllegalStateException inner = new IllegalStateException("real mod failure");
        ReportedException outer = new ReportedException(new CrashReport("Ticking block entity", inner));
        assertEquals(inner, PlaytestLogger.unwrapReported(outer));
        assertEquals(inner, PlaytestLogger.unwrapReported(inner));
        assertNull(PlaytestLogger.unwrapReported(null));

        PlaytestLogger log = new PlaytestLogger(tempDir);
        assertTrue(log.recordFailure("blocks", "enderio:energetic_photovoltaic_module", "be_tick_server", outer));
        String jsonl = Files.readString(tempDir.resolve("playtest_failures.jsonl"));
        assertTrue(jsonl.contains("\"java.lang.IllegalStateException\""), jsonl);
        assertTrue(jsonl.contains("\"real mod failure\""), jsonl);
        assertTrue(jsonl.contains("recordFailureUnwrapsReportedException"), jsonl);
        assertFalse(jsonl.contains("net.minecraft.ReportedException"), jsonl);
    }

    @Test
    void startupProfilerAccumulatesTagAndRegistryTotals() {
        String before = StartupProfiler.formatReloadSummary(2);
        Matcher mb = Pattern.compile(
                "SUMMARY reload_id=2 tag_load_count=(\\d+) tag_load_ms=(\\d+) registry_load_count=(\\d+) registry_load_ms=(\\d+)"
        ).matcher(before);
        assertTrue(mb.matches(), "unexpected summary: " + before);
        int tagCount0 = Integer.parseInt(mb.group(1));
        long tagMs0 = Long.parseLong(mb.group(2));
        int regCount0 = Integer.parseInt(mb.group(3));
        long regMs0 = Long.parseLong(mb.group(4));

        // Sub-threshold timings (below default 250ms) still accumulate without touching default PlaytestLogger.
        StartupProfiler.recordSlow("tag_load", "minecraft:block", TimeUnit.MILLISECONDS.toNanos(12));
        StartupProfiler.recordSlow("registry_load", "minecraft:biome", TimeUnit.MILLISECONDS.toNanos(34));
        StartupProfiler.recordSlow("other_stage", "ignored", TimeUnit.MILLISECONDS.toNanos(50));

        String after = StartupProfiler.formatReloadSummary(2);
        assertEquals(
                "SUMMARY reload_id=2 tag_load_count=" + (tagCount0 + 1)
                        + " tag_load_ms=" + (tagMs0 + 12)
                        + " registry_load_count=" + (regCount0 + 1)
                        + " registry_load_ms=" + (regMs0 + 34),
                after
        );
    }

    @Test
    void invokeBlockUseFallsThroughOnlyOnTryEmptyHandInteraction() {
        for (InteractionResult terminal : List.of(
                InteractionResult.SUCCESS,
                InteractionResult.SUCCESS_SERVER,
                InteractionResult.CONSUME,
                InteractionResult.PASS,
                InteractionResult.FAIL
        )) {
            AtomicInteger withoutItemCalls = new AtomicInteger();
            InteractionResult out = PlaytestRunner.invokeBlockUse(
                    () -> terminal,
                    () -> {
                        withoutItemCalls.incrementAndGet();
                        return InteractionResult.SUCCESS;
                    }
            );
            assertEquals(terminal, out);
            assertEquals(0, withoutItemCalls.get(), "should not call useWithoutItem after " + terminal);
        }

        List<String> order = new java.util.ArrayList<>();
        InteractionResult out = PlaytestRunner.invokeBlockUse(
                () -> {
                    order.add("useItemOn");
                    return InteractionResult.TRY_WITH_EMPTY_HAND;
                },
                () -> {
                    order.add("useWithoutItem");
                    return InteractionResult.CONSUME;
                }
        );
        assertEquals(List.of("useItemOn", "useWithoutItem"), order);
        assertEquals(InteractionResult.CONSUME, out);
    }
}
