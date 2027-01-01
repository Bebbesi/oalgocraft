package com.oalgocraft.mind;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindEvent;
import com.oalgocraft.mind.bridge.CommandRegistry;
import com.oalgocraft.mind.bridge.EventBusStream;
import com.oalgocraft.mind.companion.ai.CompanionPovFrameBus;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler.PermissionDecision;
import com.oalgocraft.mind.companion.debug.DebugReportFormatter;
import com.oalgocraft.mind.companion.debug.ModSmokeTester;
import com.oalgocraft.mind.companion.debug.ServerPerfWatchdog;
import com.oalgocraft.mind.companion.debug.ServerPerfWatchdog.PerfStats;
import com.oalgocraft.mind.companion.debug.WorldInspector;
import com.oalgocraft.mind.core.OalgoMindConfig;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java JUnit 5 tests for {@link ServerPerfWatchdog}, {@link DebugReportFormatter},
 * {@link WorldInspector} helpers, {@link ModSmokeTester#isMutationAllowed},
 * {@link CompanionRpcHandler} permission rules, and {@link OalgoMindConfig} companion/server props.
 */
class CompanionDebugAndBridgeTest {
    private final List<String> savedKeys = new ArrayList<>();
    private final Map<String, String> savedProps = new HashMap<>();

    @BeforeEach
    void setUp() {
        savedKeys.clear();
        savedProps.clear();
    }

    @AfterEach
    void tearDown() {
        for (String k : savedKeys) {
            String prev = savedProps.get(k);
            if (prev == null) {
                System.clearProperty(k);
            } else {
                System.setProperty(k, prev);
            }
        }
    }

    private void setTempProp(String key, String value) {
        if (!savedProps.containsKey(key)) {
            savedKeys.add(key);
            savedProps.put(key, System.getProperty(key));
        }
        if (value == null) {
            System.clearProperty(key);
        } else {
            System.setProperty(key, value);
        }
    }

    // -------------------------------------------------------------------------
    // ServerPerfWatchdog math & ring buffer
    // -------------------------------------------------------------------------

    @Test
    void perfWatchdogTpsPercentileHealthAndRollingWindow() {
        // TPS calculation.
        Assertions.assertEquals(20.0, ServerPerfWatchdog.computeTps(0.0), 1e-6);
        Assertions.assertEquals(20.0, ServerPerfWatchdog.computeTps(-5.0), 1e-6);
        Assertions.assertEquals(20.0, ServerPerfWatchdog.computeTps(Double.NaN), 1e-6);
        Assertions.assertEquals(20.0, ServerPerfWatchdog.computeTps(12.5), 1e-6);
        Assertions.assertEquals(20.0, ServerPerfWatchdog.computeTps(50.0), 1e-6);
        Assertions.assertEquals(10.0, ServerPerfWatchdog.computeTps(100.0), 1e-6);
        Assertions.assertEquals(5.0, ServerPerfWatchdog.computeTps(200.0), 1e-6);

        // Percentiles (linear interpolation).
        Assertions.assertEquals(0.0, ServerPerfWatchdog.percentile(null, 95.0));
        Assertions.assertEquals(0.0, ServerPerfWatchdog.percentile(new double[0], 50.0));
        Assertions.assertEquals(42.0, ServerPerfWatchdog.percentile(new double[]{42.0}, 95.0));
        double[] sorted = new double[]{10.0, 20.0, 30.0, 40.0, 50.0};
        Assertions.assertEquals(10.0, ServerPerfWatchdog.percentile(sorted, -10.0), 1e-6);
        Assertions.assertEquals(30.0, ServerPerfWatchdog.percentile(sorted, 50.0), 1e-6);
        Assertions.assertEquals(48.0, ServerPerfWatchdog.percentile(sorted, 95.0), 1e-6);
        Assertions.assertEquals(50.0, ServerPerfWatchdog.percentile(sorted, 120.0), 1e-6);

        // Health classification.
        Assertions.assertEquals("HEALTHY", ServerPerfWatchdog.classifyHealth(20.0, 15.0));
        Assertions.assertEquals("BUSY", ServerPerfWatchdog.classifyHealth(20.0, 40.0));
        Assertions.assertEquals("LAGGING", ServerPerfWatchdog.classifyHealth(16.0, 45.0));
        Assertions.assertEquals("LAGGING", ServerPerfWatchdog.classifyHealth(19.0, 55.0));
        Assertions.assertEquals("CRITICAL", ServerPerfWatchdog.classifyHealth(10.0, 40.0));
        Assertions.assertEquals("CRITICAL", ServerPerfWatchdog.classifyHealth(18.0, 90.0));

        // computeStats filters invalid values and computes exact stats.
        PerfStats empty = ServerPerfWatchdog.computeStats(new double[]{Double.NaN, -1.0});
        Assertions.assertEquals(0, empty.sampleCount());
        Assertions.assertEquals(20.0, empty.tps());
        Assertions.assertEquals("HEALTHY", empty.health());

        PerfStats stats = ServerPerfWatchdog.computeStats(
                new double[]{10.0, 100.0, Double.NaN, 20.0, 30.0, 40.0, -5.0});
        Assertions.assertEquals(5, stats.sampleCount());
        Assertions.assertEquals(10.0, stats.minMspt(), 1e-6);
        Assertions.assertEquals(40.0, stats.meanMspt(), 1e-6);
        Assertions.assertEquals(30.0, stats.p50Mspt(), 1e-6);
        Assertions.assertEquals(88.0, stats.p95Mspt(), 1e-6);
        Assertions.assertEquals(100.0, stats.maxMspt(), 1e-6);
        Assertions.assertEquals(20.0, stats.tps(), 1e-6);
        Assertions.assertEquals("CRITICAL", stats.health());

        JsonObject json = stats.toJson();
        Assertions.assertEquals(5, json.get("sampleCount").getAsInt());
        Assertions.assertEquals(88.0, json.get("p95Mspt").getAsDouble(), 1e-6);
        Assertions.assertEquals("CRITICAL", json.get("health").getAsString());

        // Rolling ring buffer bounds & nanosecond recording.
        Assertions.assertThrows(IllegalArgumentException.class, () -> new ServerPerfWatchdog(0));
        ServerPerfWatchdog wd = new ServerPerfWatchdog(5);
        for (int i = 1; i <= 8; i++) {
            wd.recordSampleMs(i * 10.0);
        }
        Assertions.assertEquals(5, wd.getWindowSize());
        Assertions.assertEquals(5, wd.sampleCount());
        Assertions.assertEquals(8L, wd.totalTicks());
        PerfStats rolled = wd.computeCurrentStats();
        Assertions.assertEquals(40.0, rolled.minMspt(), 1e-6);
        Assertions.assertEquals(80.0, rolled.maxMspt(), 1e-6);
        Assertions.assertEquals(60.0, rolled.meanMspt(), 1e-6);
        Assertions.assertEquals(1000.0 / 60.0, rolled.tps(), 1e-4);

        wd.clear();
        Assertions.assertEquals(0, wd.sampleCount());
        wd.recordSampleNanos(25_000_000L);
        Assertions.assertEquals(25.0, wd.computeCurrentStats().meanMspt(), 1e-6);
    }

    // -------------------------------------------------------------------------
    // DebugReportFormatter (Italian + English)
    // -------------------------------------------------------------------------

    @Test
    void debugReportFormatterItalianAndEnglish() {
        Assertions.assertTrue(DebugReportFormatter.isItalian("it"));
        Assertions.assertTrue(DebugReportFormatter.isItalian("it_IT"));
        Assertions.assertTrue(DebugReportFormatter.isItalian("it-CH"));
        Assertions.assertTrue(DebugReportFormatter.isItalian("italiano"));
        Assertions.assertFalse(DebugReportFormatter.isItalian("en"));
        Assertions.assertFalse(DebugReportFormatter.isItalian("en_US"));
        Assertions.assertFalse(DebugReportFormatter.isItalian(null));
        Assertions.assertEquals("it", DebugReportFormatter.normalizeLang("it_IT"));
        Assertions.assertEquals("en", DebugReportFormatter.normalizeLang(""));

        // Block inspection.
        JsonObject block = new JsonObject();
        block.addProperty("ok", true);
        block.addProperty("reportType", "block_inspect");
        block.addProperty("blockId", "mekanism:basic_cube");
        block.addProperty("modId", "mekanism");
        JsonObject pos = new JsonObject();
        pos.addProperty("x", 10);
        pos.addProperty("y", 64);
        pos.addProperty("z", -5);
        block.add("pos", pos);
        block.addProperty("blockLight", 4);
        block.addProperty("skyLight", 15);
        block.addProperty("hardness", 3.5);
        JsonObject caps = new JsonObject();
        JsonObject energy = new JsonObject();
        energy.addProperty("stored", 5000);
        energy.addProperty("capacity", 4000000);
        caps.add("energy", energy);
        block.add("capabilities", caps);
        String blockIt = DebugReportFormatter.formatReport(block, "it");
        String blockEn = DebugReportFormatter.formatReport(block, "en");
        Assertions.assertTrue(blockIt.contains("[Blocco] mekanism:basic_cube"));
        Assertions.assertTrue(blockIt.contains("FE(5000/4000000)"));
        Assertions.assertTrue(blockIt.contains("Luce 4/15"));
        Assertions.assertTrue(blockEn.contains("[Block] mekanism:basic_cube"));
        Assertions.assertTrue(blockEn.contains("Light 4/15"));

        // Entity inspection.
        JsonObject entity = new JsonObject();
        entity.addProperty("ok", true);
        entity.addProperty("reportType", "entity_inspect");
        entity.addProperty("entityType", "minecraft:zombie");
        entity.addProperty("modId", "minecraft");
        entity.addProperty("uuid", "12345678-aaaa-bbbb-cccc-1234567890ab");
        entity.add("pos", pos);
        entity.addProperty("health", 15.0);
        entity.addProperty("maxHealth", 20.0);
        Assertions.assertTrue(DebugReportFormatter.formatReport(entity, "it").contains("[Entità] minecraft:zombie (12345678"));
        Assertions.assertTrue(DebugReportFormatter.formatReport(entity, "en").contains("HP 15/20"));

        // Area inspection with mob hotspot & hazard.
        JsonObject area = new JsonObject();
        area.addProperty("ok", true);
        area.addProperty("reportType", "area_inspect");
        area.addProperty("radius", 16);
        area.addProperty("dimension", "minecraft:overworld");
        area.addProperty("totalEntities", 40);
        area.addProperty("droppedItems", 12);
        area.addProperty("tickingBlockEntitiesInArea", 7);
        area.addProperty("loadedChunks", 9);
        JsonArray hotspots = new JsonArray();
        JsonObject hs = new JsonObject();
        hs.addProperty("type", "minecraft:skeleton");
        hs.addProperty("count", 30);
        hotspots.add(hs);
        area.add("mobHotspots", hotspots);
        JsonObject hazards = new JsonObject();
        hazards.addProperty("lava", 3);
        hazards.addProperty("fire", 1);
        hazards.addProperty("voidAir", 0);
        area.add("hazards", hazards);
        String areaIt = DebugReportFormatter.formatReport(area, "it");
        String areaEn = DebugReportFormatter.formatReport(area, "en");
        Assertions.assertTrue(areaIt.contains("Oggetti a terra: 12"));
        Assertions.assertTrue(areaIt.contains("minecraft:skeleton x30"));
        Assertions.assertTrue(areaIt.contains("Rischi: lava=3 fire=1 void=0"));
        Assertions.assertTrue(areaEn.contains("Dropped items: 12"));
        Assertions.assertTrue(areaEn.contains("Hazards: lava=3 fire=1 void=0"));

        // Smoke test PASS / FAIL.
        JsonObject test = new JsonObject();
        test.addProperty("ok", true);
        test.addProperty("reportType", "test_block");
        test.addProperty("testType", "test_block");
        test.addProperty("target", "minecraft:chest");
        test.addProperty("verdict", "PASS");
        test.addProperty("elapsedMs", 14);
        test.addProperty("cleanedUp", true);
        Assertions.assertTrue(DebugReportFormatter.formatReport(test, "it").contains("[Test PASS]"));
        Assertions.assertTrue(DebugReportFormatter.formatReport(test, "it").contains("Ripristinato"));
        Assertions.assertTrue(DebugReportFormatter.formatReport(test, "en").contains("Cleaned up"));

        // Mod audit.
        JsonObject audit = new JsonObject();
        audit.addProperty("ok", true);
        audit.addProperty("reportType", "mod_audit");
        audit.addProperty("modId", "mekanism");
        JsonObject reg = new JsonObject();
        reg.addProperty("blocks", 100);
        reg.addProperty("items", 250);
        reg.addProperty("entities", 4);
        reg.addProperty("recipes", 300);
        audit.add("registered", reg);
        audit.add("issues", new JsonArray());
        Assertions.assertTrue(DebugReportFormatter.formatReport(audit, "it").contains("Nessuna anomalia"));
        Assertions.assertTrue(DebugReportFormatter.formatReport(audit, "en").contains("No issues flagged"));

        // Server perf.
        JsonObject perf = new JsonObject();
        perf.addProperty("ok", true);
        perf.addProperty("reportType", "server_perf");
        perf.addProperty("tps", 20.0);
        perf.addProperty("meanMspt", 18.5);
        perf.addProperty("p95Mspt", 24.0);
        perf.addProperty("maxMspt", 31.0);
        perf.addProperty("health", "HEALTHY");
        perf.addProperty("totalLoadedChunks", 200);
        perf.addProperty("totalEntities", 90);
        perf.addProperty("totalBlockEntities", 45);
        JsonObject jvm = new JsonObject();
        jvm.addProperty("heapUsedMb", 2048);
        jvm.addProperty("heapMaxMb", 8192);
        jvm.addProperty("threadCount", 64);
        perf.add("jvm", jvm);
        Assertions.assertTrue(DebugReportFormatter.formatReport(perf, "it").contains("[Perf OTTIMO]"));
        Assertions.assertTrue(DebugReportFormatter.formatReport(perf, "en").contains("[Perf HEALTHY]"));

        // Server logs + null handling.
        JsonObject logs = new JsonObject();
        logs.addProperty("ok", true);
        logs.addProperty("reportType", "server_logs");
        logs.addProperty("count", 1);
        logs.addProperty("warnCount", 0);
        logs.addProperty("errorCount", 1);
        logs.addProperty("fatalCount", 0);
        JsonArray entries = new JsonArray();
        JsonObject e0 = new JsonObject();
        e0.addProperty("level", "ERROR");
        e0.addProperty("message", "tick boom");
        entries.add(e0);
        logs.add("entries", entries);
        Assertions.assertTrue(DebugReportFormatter.formatReport(logs, "it").contains("[Log Server]"));
        Assertions.assertTrue(DebugReportFormatter.formatReport(logs, "en").contains("[Server Logs]"));
        Assertions.assertTrue(DebugReportFormatter.formatReport(null, "it").contains("vuoto"));
        Assertions.assertTrue(DebugReportFormatter.formatReport(null, "en").contains("Empty"));
    }

    // -------------------------------------------------------------------------
    // WorldInspector pure helpers & ModSmokeTester mutation gate
    // -------------------------------------------------------------------------

    @Test
    void worldInspectorHelpersAndSmokeTesterMutationGate() {
        Assertions.assertEquals("mekanism", WorldInspector.extractNamespace("mekanism:pipe"));
        Assertions.assertEquals("minecraft", WorldInspector.extractNamespace("stone"));
        Assertions.assertEquals("abc", WorldInspector.capString("abcdef", 3).substring(0, 3));
        Assertions.assertTrue(WorldInspector.capString("a".repeat(100), 20).length() <= 45);
        Assertions.assertFalse(WorldInspector.findMobHotspots(
                Map.of("minecraft:zombie", 30, "minecraft:cow", 5), 25).isEmpty());

        Assertions.assertTrue(ModSmokeTester.isMutationAllowed(true, false));
        Assertions.assertTrue(ModSmokeTester.isMutationAllowed(false, true));
        Assertions.assertFalse(ModSmokeTester.isMutationAllowed(false, false));
    }

    // -------------------------------------------------------------------------
    // CompanionRpcHandler owner / OP permission helper
    // -------------------------------------------------------------------------

    @Test
    void rpcHandlerPermissionHelperAndMethodClassification() {
        Assertions.assertEquals(84, CompanionRpcHandler.ALL_METHODS.size());
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.spawn"));
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.look_around"));
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.look_at"));
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.pov"));
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.pov_stream"));
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.voice_profile"));
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.voice_test"));
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.set_avatar"));
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.list_avatars"));
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.set_outfit"));
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.list_outfits"));
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.set_pose"));
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.speak_audio"));
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("debug.server_perf"));
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("debug.test_block"));

        Assertions.assertTrue(CompanionRpcHandler.requiresOp("debug.test_block"));
        Assertions.assertTrue(CompanionRpcHandler.requiresOp("debug.test_item"));
        Assertions.assertTrue(CompanionRpcHandler.requiresOp("debug.test_entity"));
        Assertions.assertTrue(CompanionRpcHandler.requiresOp("debug.server_logs"));
        Assertions.assertFalse(CompanionRpcHandler.requiresOp("companion.spawn"));
        Assertions.assertFalse(CompanionRpcHandler.requiresOp("debug.inspect_block"));

        Assertions.assertFalse(CompanionRpcHandler.isMutating("companion.list"));
        Assertions.assertFalse(CompanionRpcHandler.isMutating("companion.look_around"));
        Assertions.assertFalse(CompanionRpcHandler.isMutating("companion.pov"));
        Assertions.assertFalse(CompanionRpcHandler.isMutating("debug.inspect_area"));
        Assertions.assertFalse(CompanionRpcHandler.isMutating("debug.inspect_crosshair"));
        Assertions.assertFalse(CompanionRpcHandler.isMutating("debug.server_perf"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.look_at"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.pov_stream"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.mine"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.dismiss"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("debug.test_block"));

        UUID owner = UUID.randomUUID();
        UUID stranger = UUID.randomUUID();

        // Singleplayer and OP bypass restrictions.
        Assertions.assertTrue(CompanionRpcHandler.checkPermission(true, false, stranger, owner, true, true).allowed());
        Assertions.assertTrue(CompanionRpcHandler.checkPermission(false, true, stranger, owner, true, true).allowed());

        // Non-OP denied on OP-only actions.
        PermissionDecision opDenied = CompanionRpcHandler.checkPermission(false, false, owner, owner, true, true);
        Assertions.assertFalse(opDenied.allowed());
        Assertions.assertEquals("OP_REQUIRED", opDenied.code());

        // Non-OP allowed on read-only non-OP actions.
        Assertions.assertTrue(CompanionRpcHandler.checkPermission(false, false, stranger, owner, false, false).allowed());

        // Non-OP owner allowed on mutating own companion; stranger denied NOT_OWNER.
        Assertions.assertTrue(CompanionRpcHandler.checkPermission(false, false, owner, owner, false, true).allowed());
        PermissionDecision notOwner = CompanionRpcHandler.checkPermission(false, false, stranger, owner, false, true);
        Assertions.assertFalse(notOwner.allowed());
        Assertions.assertEquals("NOT_OWNER", notOwner.code());

        // Null requester denied NOT_OWNER on owned companion.
        Assertions.assertEquals("NOT_OWNER",
                CompanionRpcHandler.checkPermission(false, false, null, owner, false, true).code());

        // Unowned companion mutation requires OP.
        PermissionDecision unowned = CompanionRpcHandler.checkPermission(false, false, owner, null, false, true);
        Assertions.assertFalse(unowned.allowed());
        Assertions.assertEquals("OP_REQUIRED", unowned.code());
    }

    // -------------------------------------------------------------------------
    // OalgoMindConfig new companion / serverBridge / voice properties
    // -------------------------------------------------------------------------

    @Test
    void configNewCompanionServerAndVoicePropertiesAndClamping() {
        OalgoMindConfig def = OalgoMindConfig.defaults();
        Assertions.assertFalse(def.serverBridge());
        Assertions.assertEquals(28767, def.serverHttpPort());
        Assertions.assertEquals(4, def.maxCompanionsPerPlayer());
        Assertions.assertTrue(def.companionAutoChat());
        Assertions.assertEquals(4000L, def.companionExternalReplyGraceMs());
        Assertions.assertTrue(def.companionVoiceEnabled());
        Assertions.assertEquals(28.0, def.companionVoiceHearingRadius(), 1e-6);
        Assertions.assertEquals(32.0, def.companionVoiceDistance(), 1e-6);

        setTempProp(OalgoMindConfig.PROP_SERVER_BRIDGE, "true");
        setTempProp(OalgoMindConfig.PROP_SERVER_HTTP_PORT, "29876");
        setTempProp(OalgoMindConfig.PROP_MAX_COMPANIONS_PER_PLAYER, "99"); // clamped to 16
        setTempProp(OalgoMindConfig.PROP_COMPANION_AUTO_CHAT, "false");
        setTempProp(OalgoMindConfig.PROP_COMPANION_EXTERNAL_REPLY_GRACE_MS, "-500"); // clamped to 0
        setTempProp(OalgoMindConfig.PROP_COMPANION_VOICE_ENABLED, "0");
        setTempProp(OalgoMindConfig.PROP_COMPANION_VOICE_HEARING_RADIUS, "0.5"); // clamped to 2.0
        setTempProp(OalgoMindConfig.PROP_COMPANION_VOICE_DISTANCE, "500.0"); // clamped to 128.0

        OalgoMindConfig cfg = OalgoMindConfig.loadFromSystemProperties();
        Assertions.assertTrue(cfg.serverBridge());
        Assertions.assertEquals(29876, cfg.serverHttpPort());
        Assertions.assertEquals(16, cfg.maxCompanionsPerPlayer());
        Assertions.assertFalse(cfg.companionAutoChat());
        Assertions.assertEquals(0L, cfg.companionExternalReplyGraceMs());
        Assertions.assertFalse(cfg.companionVoiceEnabled());
        Assertions.assertEquals(2.0, cfg.companionVoiceHearingRadius(), 1e-6);
        Assertions.assertEquals(128.0, cfg.companionVoiceDistance(), 1e-6);

        // Invalid port falls back to default 28767.
        setTempProp(OalgoMindConfig.PROP_SERVER_HTTP_PORT, "99999");
        OalgoMindConfig badPort = OalgoMindConfig.loadFromSystemProperties();
        Assertions.assertEquals(OalgoMindConfig.DEFAULT_SERVER_HTTP_PORT, badPort.serverHttpPort());

        // JSON serialization exposes new keys.
        JsonObject json = cfg.toJson();
        Assertions.assertTrue(json.get("serverBridge").getAsBoolean());
        Assertions.assertEquals(29876, json.get("serverHttpPort").getAsInt());
        Assertions.assertEquals(16, json.get("maxCompanionsPerPlayer").getAsInt());
        Assertions.assertFalse(json.get("companionAutoChat").getAsBoolean());
        Assertions.assertFalse(json.get("companionVoiceEnabled").getAsBoolean());
        Assertions.assertEquals(2.0, json.get("companionVoiceHearingRadius").getAsDouble(), 1e-6);
        Assertions.assertEquals(128.0, json.get("companionVoiceDistance").getAsDouble(), 1e-6);
    }

    @Test
    void povRpcsCatalogParityAndFrameBusSseEventWiring() {
        MindContext ctx = MindContext.get();
        ctx.resetForTests();
        CompanionPovFrameBus.get().resetForTests();
        try (EventBusStream bus = new EventBusStream(64, 64, ctx)) {
            CommandRegistry registry = new CommandRegistry(ctx);
            for (String method : CompanionRpcHandler.ALL_METHODS) {
                Assertions.assertTrue(registry.getDescriptor(method).isPresent(),
                        "Missing CommandRegistry descriptor for " + method);
            }

            CompanionRpcHandler.registerAll(ctx);
            Assertions.assertTrue(ctx.getRpc("companion.look_around").isPresent());
            Assertions.assertTrue(ctx.getRpc("companion.look_at").isPresent());
            Assertions.assertTrue(ctx.getRpc("companion.pov").isPresent());
            Assertions.assertTrue(ctx.getRpc("companion.pov_stream").isPresent());
            Assertions.assertNotNull(CompanionPovFrameBus.get().getEventPublisher());

            byte[] jpeg = new byte[]{(byte) 0xFF, (byte) 0xD8, (byte) 0xFF, (byte) 0xE0, 0x00, 0x10, (byte) 0xFF, (byte) 0xD9};
            UUID compUuid = UUID.randomUUID();
            CompanionPovFrameBus.get().acceptRawChunk(
                    UUID.randomUUID(),
                    "req-sse-1",
                    compUuid.toString(),
                    0,
                    1,
                    320,
                    180,
                    "client_textured_raymarch",
                    12,
                    45.0f,
                    -10.0f,
                    jpeg
            );

            List<MindEvent> events = bus.recent(0L, java.util.Set.of(CompanionPovFrameBus.EVENT_TOPIC), 10);
            Assertions.assertEquals(1, events.size(), "Expected companion.pov_frame SSE event on EventBusStream");
            JsonObject data = events.get(0).data();
            Assertions.assertEquals(compUuid.toString(), data.get("companionUuid").getAsString());
            Assertions.assertEquals("client_textured_raymarch", data.get("engine").getAsString());
            Assertions.assertTrue(data.has("base64"));
        } finally {
            CompanionPovFrameBus.get().resetForTests();
            ctx.resetForTests();
        }
    }
}
