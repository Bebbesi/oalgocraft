package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindEvent;
import com.oalgocraft.mind.autonomy.SurvivalReflexEngine;
import com.oalgocraft.mind.bridge.EventBusStream;
import com.oalgocraft.mind.bridge.HttpApiServer;
import com.oalgocraft.mind.core.TaskManager;
import com.oalgocraft.mind.guard.CrashShieldState;
import com.oalgocraft.mind.knowledge.PackKnowledgeReader;
import com.oalgocraft.mind.knowledge.RegistryKnowledgeIndex;
import com.oalgocraft.mind.perception.AudioSenseEngine;
import com.oalgocraft.mind.perception.OalgoMindLogAppender;
import com.oalgocraft.mind.perception.PanoramaScanner;
import com.oalgocraft.mind.perception.VisionCaptureService;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.List;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * Regression tests for Phase B optimizations and leak fixes in {@code port/mods-src/oalgomind}.
 */
class OptPhaseBRegressionTest {
    private static final String TEST_TOKEN = "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789";

    @BeforeEach
    void setUp() {
        MindContext.get().resetForTests();
    }

    @AfterEach
    void tearDown() {
        MindContext.get().resetForTests();
    }

    @Test
    void eventBusStreamPublishOwnedSkipsCopyAndCloseClearsRing() {
        MindContext ctx = MindContext.get();
        try (EventBusStream bus = new EventBusStream(16, 8, ctx)) {
            JsonObject owned = new JsonObject();
            owned.addProperty("msg", "hello");
            bus.publishOwned("log", "INFO", owned);

            List<MindEvent> events = bus.recent(0L, null, 10);
            Assertions.assertEquals(1, events.size());
            Assertions.assertEquals("hello", events.get(0).data().get("msg").getAsString());
            Assertions.assertEquals(1, bus.size());

            bus.close();
            Assertions.assertEquals(0, bus.size());
            Assertions.assertTrue(bus.recent(0L, null, 10).isEmpty());
        }
    }

    @Test
    void taskManagerTickEmptyFastPathAndMindContextNoopFlag() {
        MindContext ctx = MindContext.get();
        Assertions.assertFalse(ctx.hasEventSink());
        TaskManager tm = new TaskManager(ctx, 10, true);
        Assertions.assertDoesNotThrow(() -> tm.tick(null));
        Assertions.assertEquals(0, tm.activeCount());

        try (EventBusStream bus = new EventBusStream(8, 8, ctx)) {
            Assertions.assertTrue(ctx.hasEventSink());
        }
    }

    @Test
    void logAppenderZeroRegexInfoSignatureAndNoRawDupWithoutDedupe() {
        String infoSig = OalgoMindLogAppender.normalizeSignature("INFO", 400, "ModA", "  Hello   World\t42  ");
        Assertions.assertEquals("INFO|moda|hello world 42", infoSig);

        String warnSig = OalgoMindLogAppender.normalizeSignature("WARN", 300, "ModA", "Error at BlockPos{x=1, y=2, z=3} code 99");
        Assertions.assertEquals("WARN|moda|error at blockpos{*} code #", warnSig);

        OalgoMindLogAppender appender = new OalgoMindLogAppender(16, false, 0L);
        appender.record("INFO", "mod.a", "main", "line-1", null);
        appender.record("INFO", "mod.a", "main", "line-2", null);

        JsonObject raw = appender.queryRecent(0L, 10, null, false, null, null, true, false);
        Assertions.assertEquals(2, raw.get("count").getAsInt());
        Assertions.assertEquals(2L, raw.get("lastSeq").getAsLong());

        appender.clear();
        Assertions.assertEquals(0, appender.size());
    }

    @Test
    void crashShieldSetMaxEntriesTrimsOldestEntries() {
        CrashShieldState shield = new CrashShieldState(32, 3);
        for (int i = 0; i < 25; i++) {
            shield.record("mod.Test" + i, "render", "testmod", "d" + i, new RuntimeException("e" + i));
        }
        Assertions.assertEquals(25, shield.bufferedCount());
        shield.setMaxEntries(16);
        Assertions.assertEquals(16, shield.bufferedCount());
    }

    @Test
    void survivalReflexEngineSubscribesOnlyToAlertTopicAndStopsCleanly() throws Exception {
        MindContext ctx = MindContext.get();
        try (EventBusStream bus = new EventBusStream(64, 32, ctx)) {
            SurvivalReflexEngine engine = new SurvivalReflexEngine();
            Assertions.assertFalse(engine.isEnabled());
            engine.setEnabled(true);
            Method ensureSub = SurvivalReflexEngine.class.getDeclaredMethod("ensureAudioSubscription");
            ensureSub.setAccessible(true);
            ensureSub.invoke(engine);
            Assertions.assertEquals(1, bus.subscriberCount());

            // Non-alert topics must not trigger lastAudioDanger.
            JsonObject nonDanger = new JsonObject();
            nonDanger.addProperty("soundId", "minecraft:entity.creeper.primed");
            nonDanger.addProperty("category", "DANGER");
            bus.publishOwned("log", "INFO", nonDanger.deepCopy());
            bus.publishOwned("audio", "WARN", nonDanger.deepCopy());
            Thread.sleep(30L);

            Field dangerField = SurvivalReflexEngine.class.getDeclaredField("lastAudioDanger");
            dangerField.setAccessible(true);
            Assertions.assertNull(dangerField.get(engine));

            // "alert" topic DOES wake the filtered subscriber.
            nonDanger.addProperty("ts", System.currentTimeMillis());
            nonDanger.addProperty("distance", 3.0);
            nonDanger.addProperty("relativeBearingDeg", 90.0);
            bus.publishOwned("alert", "WARN", nonDanger);

            long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(2);
            while (dangerField.get(engine) == null && System.nanoTime() < deadline) {
                Thread.sleep(10L);
            }
            Assertions.assertNotNull(dangerField.get(engine));

            engine.shutdown();
            deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(2);
            while (bus.subscriberCount() > 0 && System.nanoTime() < deadline) {
                Thread.sleep(10L);
            }
            Assertions.assertEquals(0, bus.subscriberCount());
            Assertions.assertNull(dangerField.get(engine));
        }
    }

    @Test
    void audioSenseEngineBoundsTrackedSoundsAndClearsOnShutdown() {
        AudioSenseEngine engine = new AudioSenseEngine(64, 0L);
        for (int i = 0; i < 600; i++) {
            engine.recordSound("testmod:snd_" + i, "master", "", 0, 0, 0, 1.0f, 1.0f, true, false, 0, 0, 0, 0f, i + 1);
        }
        engine.shutdown();
        JsonObject stats = engine.statsJson();
        Assertions.assertEquals(0, stats.get("buffered").getAsInt());
        Assertions.assertEquals(0L, stats.get("totalCaptured").getAsLong());
    }

    @Test
    void shutdownMethodsExistAndNoDuplicatePanoramaInit() throws Exception {
        Field optField = OalgoMindMod.class.getDeclaredField("OPTIONAL_SUBSYSTEMS");
        optField.setAccessible(true);
        @SuppressWarnings("unchecked")
        List<String> optional = (List<String>) optField.get(null);
        Assertions.assertFalse(optional.contains("com.oalgocraft.mind.perception.PanoramaScanner"),
                "PanoramaScanner is already registered by VisionCaptureService.install()");

        Field shutField = OalgoMindMod.class.getDeclaredField("SHUTDOWN_TARGET_CLASSES");
        shutField.setAccessible(true);
        @SuppressWarnings("unchecked")
        List<String> targets = (List<String>) shutField.get(null);
        Assertions.assertTrue(targets.contains("com.oalgocraft.mind.perception.PanoramaScanner"));
        Assertions.assertTrue(targets.contains("com.oalgocraft.mind.perception.VisionCaptureService"));
        Assertions.assertTrue(targets.contains("com.oalgocraft.mind.knowledge.RegistryKnowledgeIndex"));

        Assertions.assertDoesNotThrow(PanoramaScanner::shutdown);
        Assertions.assertDoesNotThrow(VisionCaptureService::shutdown);
        RegistryKnowledgeIndex reg = new RegistryKnowledgeIndex();
        Assertions.assertDoesNotThrow(reg::shutdown);
    }

    @Test
    void packKnowledgeReaderFixesTagDimAndUsesBucketedGlobs(@TempDir Path tempDir) throws Exception {
        Path cfgDir = tempDir.resolve("config").resolve("oalgocraft");
        Files.createDirectories(cfgDir);
        String agesJson = """
                {
                  "version": 1,
                  "fallback_age": 16,
                  "exempt_items": ["guide_book", "patchouli:*_guide"],
                  "ages": [
                    { "id": 1, "key": "stone", "name": "Stone Age" },
                    { "id": 5, "key": "iron", "name": "Iron Age" },
                    { "id": 10, "key": "end", "name": "End Age" }
                  ],
                  "namespaces": { "minecraft": 1, "testmod": 5 },
                  "items": { "minecraft:diamond": 5 },
                  "patterns": [
                    { "pattern": "*_pickaxe", "age": 5 },
                    { "pattern": "testmod:exact_tool", "age": 10 },
                    { "pattern": "testmod:special_*", "age": 6 }
                  ],
                  "tags": { "c:ingots/test": 5, "testmod:weird_item": 12 },
                  "dimensions": { "minecraft:the_end": 10 },
                  "structures": {
                    "enabled": true,
                    "fallback_age": 2,
                    "ids": { "minecraft:stronghold": 6 },
                    "patterns": [{ "pattern": "testmod:citadel_*", "age": 10 }],
                    "namespaces": { "testmod": 4 }
                  }
                }
                """;
        Files.writeString(cfgDir.resolve("ages.json"), agesJson, StandardCharsets.UTF_8);

        PackKnowledgeReader reader = new PackKnowledgeReader(tempDir);
        // Normalized exempt literal + exempt glob
        Assertions.assertEquals(0, reader.resolveItemAge("minecraft:guide_book").ageId());
        Assertions.assertEquals(0, reader.resolveItemAge("patchouli:intro_guide").ageId());
        // Namespace-less glob normalized to *:*_pickaxe
        Assertions.assertEquals(5, reader.resolveItemAge("minecraft:iron_pickaxe").ageId());
        // Literal + namespace pattern precedence
        Assertions.assertEquals(10, reader.resolveItemAge("testmod:exact_tool").ageId());
        Assertions.assertEquals(6, reader.resolveItemAge("testmod:special_rod").ageId());
        // Bug fix: item ID must NOT match tag map key directly (falls back to namespace 5, not tag 12)
        Assertions.assertEquals(5, reader.resolveItemAge("testmod:weird_item").ageId());
        Assertions.assertEquals("namespaces", reader.resolveItemAge("testmod:weird_item").rule());
        // Explicit #tag lookup still resolves tags
        Assertions.assertEquals(5, reader.resolveItemAge("#c:ingots/test").ageId());
        // Bug fix: dimension goes straight to fallback_age (16), never namespace age (5)
        Assertions.assertEquals(10, reader.resolveDimensionAge("minecraft:the_end").ageId());
        Assertions.assertEquals(16, reader.resolveDimensionAge("testmod:unknown_dim").ageId());
        Assertions.assertEquals("fallback_age", reader.resolveDimensionAge("testmod:unknown_dim").rule());
        // Structure patterns use bucketed zero-regex matcher
        Assertions.assertEquals(6, reader.resolveStructureAge("minecraft:stronghold").ageId());
        Assertions.assertEquals(10, reader.resolveStructureAge("testmod:citadel_north").ageId());
        Assertions.assertEquals(4, reader.resolveStructureAge("testmod:village").ageId());
    }

    @Test
    void httpApiServerCachesStaticAssetsAndReturns304OnEtag() throws Exception {
        try (HttpApiServer server = new HttpApiServer(0, TEST_TOKEN, "oalgomind", "1.0.0-mc26.4")) {
            server.start();
            HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).build();
            URI uri = URI.create("http://127.0.0.1:" + server.port() + "/console/index.html");

            HttpResponse<String> first = client.send(
                    HttpRequest.newBuilder(uri).GET().build(),
                    HttpResponse.BodyHandlers.ofString());
            Assertions.assertEquals(200, first.statusCode());
            String etag = first.headers().firstValue("ETag").orElse("");
            Assertions.assertFalse(etag.isEmpty());

            HttpResponse<String> second = client.send(
                    HttpRequest.newBuilder(uri).header("If-None-Match", etag).GET().build(),
                    HttpResponse.BodyHandlers.ofString());
            Assertions.assertEquals(304, second.statusCode());
        }
    }

    @Test
    void audioSenseEngineDeduplicatesWithinWindowAndCountsDuplicates() {
        AudioSenseEngine engine = new AudioSenseEngine(16, 100L);
        Assertions.assertNotNull(engine.recordSound(
                "minecraft:entity.creeper.primed", "hostile", "",
                1.0, 64.0, 2.0, 1.0f, 1.0f, false, false,
                0.0, 64.0, 0.0, 0.0f, 1000L));
        Assertions.assertNull(engine.recordSound(
                "minecraft:entity.creeper.primed", "hostile", "",
                1.0, 64.0, 2.0, 1.0f, 1.0f, false, false,
                0.0, 64.0, 0.0, 0.0f, 1050L));
        Assertions.assertEquals(1L, engine.statsJson().get("totalCaptured").getAsLong());
        Assertions.assertEquals(1L, engine.statsJson().get("totalDeduplicated").getAsLong());
        Assertions.assertNotNull(engine.recordSound(
                "minecraft:entity.creeper.primed", "hostile", "",
                1.0, 64.0, 2.0, 1.0f, 1.0f, false, false,
                0.0, 64.0, 0.0, 0.0f, 1150L));
        Assertions.assertEquals(2L, engine.statsJson().get("totalCaptured").getAsLong());
    }
}
