package com.oalgocraft.mind.core;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindTask;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Consumer;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * Unit tests for Wave 16 Track 8 core optimizations across {@link OalgoMindConfig},
 * {@link SessionDiscovery}, {@link WorldSessionController}, and {@link MacroScriptRunner}.
 */
class Wave16CoreOptTest {

    @BeforeEach
    void setUp() {
        MindContext.get().resetForTests();
        OalgoMindConfig.resetActiveToDefaults();
        WorldSessionController.shutdownWatchdog();
    }

    @AfterEach
    void tearDown() {
        MindContext.get().resetForTests();
        OalgoMindConfig.resetActiveToDefaults();
        WorldSessionController.shutdownWatchdog();
    }

    // -------------------------------------------------------------------------
    // OalgoMindConfig volatile cache & reload
    // -------------------------------------------------------------------------

    @Test
    void configDefaultsAndEmptyLookupReuseSingletonAndVolatileHotFieldsUpdateOnReload() {
        Assertions.assertSame(OalgoMindConfig.defaults(), OalgoMindConfig.defaults());
        Assertions.assertSame(OalgoMindConfig.defaults(), OalgoMindConfig.loadFrom(key -> null));
        Assertions.assertSame(OalgoMindConfig.defaults(), OalgoMindConfig.loadFrom(null));

        // Cached toString() returns the exact same String instance on repeated calls.
        String firstStr = OalgoMindConfig.defaults().toString();
        Assertions.assertSame(firstStr, OalgoMindConfig.defaults().toString());

        long genBefore = OalgoMindConfig.reloadGeneration();
        Map<String, String> overrides = new HashMap<>();
        overrides.put(OalgoMindConfig.PROP_ENABLED, "false");
        overrides.put(OalgoMindConfig.PROP_AUTO_START, "true");
        overrides.put(OalgoMindConfig.PROP_HTTP_PORT, "29111");
        overrides.put(OalgoMindConfig.PROP_TCP_PORT, "29112");
        overrides.put(OalgoMindConfig.PROP_CONSOLE_AUTO, "yes");
        overrides.put(OalgoMindConfig.PROP_CRASH_SHIELD, "1");
        overrides.put(OalgoMindConfig.PROP_EVENT_RING_SIZE, "2048");
        overrides.put(OalgoMindConfig.PROP_LOG_RING_SIZE, "4096");
        overrides.put(OalgoMindConfig.PROP_CHAT_RING_SIZE, "512");
        overrides.put(OalgoMindConfig.PROP_AUDIO_RING_SIZE, "256");
        overrides.put(OalgoMindConfig.PROP_ERROR_RING_SIZE, "128");
        overrides.put(OalgoMindConfig.PROP_SPATIAL_RADIUS_X, "16");
        overrides.put(OalgoMindConfig.PROP_SPATIAL_RADIUS_Y, "10");
        overrides.put(OalgoMindConfig.PROP_SPATIAL_RADIUS_Z, "18");
        overrides.put(OalgoMindConfig.PROP_MAIN_THREAD_TIMEOUT_MS, "7500");
        overrides.put(OalgoMindConfig.PROP_SERVER_BRIDGE, "true");
        overrides.put(OalgoMindConfig.PROP_SERVER_HTTP_PORT, "29113");
        overrides.put(OalgoMindConfig.PROP_MAX_COMPANIONS_PER_PLAYER, "6");
        overrides.put(OalgoMindConfig.PROP_COMPANION_AUTO_CHAT, "false");
        overrides.put(OalgoMindConfig.PROP_COMPANION_OP_ONLY, "false");
        overrides.put(OalgoMindConfig.PROP_COMPANION_EXTERNAL_REPLY_GRACE_MS, "2500");
        overrides.put(OalgoMindConfig.PROP_COMPANION_VOICE_ENABLED, "false");
        overrides.put(OalgoMindConfig.PROP_COMPANION_VOICE_HEARING_RADIUS, "40.5");
        overrides.put(OalgoMindConfig.PROP_COMPANION_VOICE_DISTANCE, "64.25");
        overrides.put(OalgoMindConfig.PROP_DEFAULT_FBX_MODEL, "TestAvatar");

        List<OalgoMindConfig> observed = new ArrayList<>();
        Consumer<OalgoMindConfig> throwingListener = cfg -> {
            throw new RuntimeException("boom");
        };
        Consumer<OalgoMindConfig> goodListener = observed::add;
        OalgoMindConfig.addReloadListener(throwingListener);
        OalgoMindConfig.addReloadListener(goodListener);
        try {
            OalgoMindConfig loaded = OalgoMindConfig.reloadFrom(overrides::get);
            Assertions.assertSame(loaded, OalgoMindConfig.current());
            Assertions.assertEquals(genBefore + 1L, OalgoMindConfig.reloadGeneration());
            Assertions.assertEquals(1, observed.size());
            Assertions.assertSame(loaded, observed.get(0));

            // Every static volatile hot-field getter matches the reloaded snapshot.
            Assertions.assertFalse(OalgoMindConfig.isEnabled());
            Assertions.assertTrue(OalgoMindConfig.isAutoStart());
            Assertions.assertEquals(29111, OalgoMindConfig.getHttpPort());
            Assertions.assertEquals(29112, OalgoMindConfig.getTcpPort());
            Assertions.assertTrue(OalgoMindConfig.isConsoleAuto());
            Assertions.assertTrue(OalgoMindConfig.isCrashShield());
            Assertions.assertEquals(2048, OalgoMindConfig.getEventRingSize());
            Assertions.assertEquals(4096, OalgoMindConfig.getLogRingSize());
            Assertions.assertEquals(512, OalgoMindConfig.getChatRingSize());
            Assertions.assertEquals(256, OalgoMindConfig.getAudioRingSize());
            Assertions.assertEquals(128, OalgoMindConfig.getErrorRingSize());
            Assertions.assertEquals(16, OalgoMindConfig.getSpatialRadiusX());
            Assertions.assertEquals(10, OalgoMindConfig.getSpatialRadiusY());
            Assertions.assertEquals(18, OalgoMindConfig.getSpatialRadiusZ());
            Assertions.assertEquals(7500L, OalgoMindConfig.getMainThreadTimeoutMs());
            Assertions.assertTrue(OalgoMindConfig.isServerBridge());
            Assertions.assertEquals(29113, OalgoMindConfig.getServerHttpPort());
            Assertions.assertEquals(6, OalgoMindConfig.getMaxCompanionsPerPlayer());
            Assertions.assertFalse(OalgoMindConfig.isCompanionAutoChat());
            Assertions.assertFalse(OalgoMindConfig.isCompanionOpOnly());
            Assertions.assertEquals(2500L, OalgoMindConfig.getCompanionExternalReplyGraceMs());
            Assertions.assertFalse(OalgoMindConfig.isCompanionVoiceEnabled());
            Assertions.assertEquals(40.5, OalgoMindConfig.getCompanionVoiceHearingRadius(), 1e-9);
            Assertions.assertEquals(64.25, OalgoMindConfig.getCompanionVoiceDistance(), 1e-9);
            Assertions.assertEquals("TestAvatar", OalgoMindConfig.getDefaultFbxModel());
            Assertions.assertEquals(OalgoMindConfig.LOOPBACK_HOST, OalgoMindConfig.getBindHost());

            // Equality & hashCode consistency.
            OalgoMindConfig same = OalgoMindConfig.loadFrom(overrides::get);
            Assertions.assertEquals(loaded, same);
            Assertions.assertEquals(loaded.hashCode(), same.hashCode());
        } finally {
            OalgoMindConfig.removeReloadListener(throwingListener);
            OalgoMindConfig.removeReloadListener(goodListener);
        }

        OalgoMindConfig.resetActiveToDefaults();
        Assertions.assertTrue(OalgoMindConfig.isEnabled());
        Assertions.assertTrue(OalgoMindConfig.isCompanionOpOnly());
        Assertions.assertEquals(OalgoMindConfig.DEFAULT_HTTP_PORT, OalgoMindConfig.getHttpPort());
    }

    // -------------------------------------------------------------------------
    // SessionDiscovery zero-alloc token check, endpoint cache & shared hook
    // -------------------------------------------------------------------------

    @Test
    void sessionDiscoveryFastTokenCheckEndpointCacheAndBoundedSharedHook(@TempDir Path tempDir) throws Exception {
        int baselineHooks = SessionDiscovery.activeHookTargetCount();

        try (SessionDiscovery sd1 = new SessionDiscovery(tempDir.resolve("s1"), 28765, 28766);
             SessionDiscovery sd2 = new SessionDiscovery(tempDir.resolve("s2"), 28770, 28771)) {
            // Constant-time ASCII fast path.
            String tok = sd1.token();
            Assertions.assertTrue(sd1.verifyToken(tok));
            String flipped = (tok.charAt(0) == 'a' ? "b" : "a") + tok.substring(1);
            Assertions.assertFalse(sd1.verifyToken(flipped));
            Assertions.assertFalse(sd1.verifyToken(tok + "0"));
            Assertions.assertFalse(sd1.verifyToken(tok.substring(0, tok.length() - 1)));
            Assertions.assertFalse(sd1.verifyToken("token-with-unicode-\u00e9"));
            Assertions.assertFalse(sd1.verifyToken(""));
            Assertions.assertFalse(sd1.verifyToken(null));

            // Non-ASCII token fallback path.
            SessionDiscovery utf8Sd = new SessionDiscovery(
                    tempDir.resolve("s3"), 28775, 28776, "26.4", "1.0.0", "t\u00f6ken-\u2603");
            Assertions.assertTrue(utf8Sd.verifyToken("t\u00f6ken-\u2603"));
            Assertions.assertFalse(utf8Sd.verifyToken("token-?"));
            utf8Sd.close();

            // Endpoint cache refreshes cleanly when ports update.
            JsonObject ep1 = sd1.endpointsJson();
            Assertions.assertEquals("http://127.0.0.1:28765/health", ep1.get("health").getAsString());
            Assertions.assertEquals("tcp://127.0.0.1:28766", ep1.get("tcp").getAsString());
            sd1.updatePorts(29901, 29902);
            JsonObject ep2 = sd1.endpointsJson();
            Assertions.assertEquals("http://127.0.0.1:29901/health", ep2.get("health").getAsString());
            Assertions.assertEquals("tcp://127.0.0.1:29902", ep2.get("tcp").getAsString());

            // Shared bounded shutdown hook tracks active instances without leaking after close().
            sd1.write();
            sd1.installShutdownHook();
            sd2.write();
            sd2.installShutdownHook();
            Assertions.assertEquals(baselineHooks + 2, SessionDiscovery.activeHookTargetCount());
            Assertions.assertTrue(Files.isRegularFile(sd1.sessionFile()));
            Assertions.assertTrue(Files.isRegularFile(sd2.sessionFile()));

            // Simulate a leftover .tmp file and ensure cleanup removes it too.
            Path leftoverTmp = sd1.gameDir().resolve(OalgoMindConfig.SESSION_FILE_NAME + "." + sd1.pid() + ".tmp");
            Files.writeString(leftoverTmp, "stale", StandardCharsets.UTF_8);
            sd1.cleanup();
            Assertions.assertFalse(Files.exists(sd1.sessionFile()));
            Assertions.assertFalse(Files.exists(leftoverTmp));
            Assertions.assertEquals(baselineHooks + 1, SessionDiscovery.activeHookTargetCount());
        }

        Assertions.assertEquals(baselineHooks, SessionDiscovery.activeHookTargetCount());
    }

    // -------------------------------------------------------------------------
    // WorldSessionController bounded daemon watchdog & fast shutdown wakeup
    // -------------------------------------------------------------------------

    @Test
    void worldSessionControllerWatchdogExpiresStaleTransitionAndShutdownWakesWaitImmediately() throws Exception {
        MindContext ctx = MindContext.get();
        MindMainThreadExecutor exec = new MindMainThreadExecutor(Runnable::run, () -> true, 1_000L);
        WorldSessionController controller = new WorldSessionController(ctx, exec, true);

        // Zero watchdog threads spawned before any transition occurs.
        Assertions.assertFalse(WorldSessionController.isWatchdogRunning());
        Assertions.assertFalse(WorldSessionController.isTransitionInProgress());

        // Short-timeout transition auto-clears via bounded daemon watchdog.
        long token1 = WorldSessionController.beginTransitionWithWatchdogForTest("open", 60L);
        Assertions.assertTrue(token1 > 0L);
        Assertions.assertTrue(WorldSessionController.isTransitionInProgress());
        Assertions.assertEquals("open", WorldSessionController.getActiveTransition());
        Assertions.assertTrue(WorldSessionController.isWatchdogRunning());

        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(2);
        while (WorldSessionController.isTransitionInProgress() && System.nanoTime() < deadline) {
            Thread.sleep(10L);
        }
        Assertions.assertFalse(WorldSessionController.isTransitionInProgress(),
                "Watchdog must automatically clear hung world transition after timeout");

        // Stale token from previous transition must never clear a newer active transition.
        long token2 = WorldSessionController.beginTransitionWithWatchdogForTest("join_server", 5_000L);
        Assertions.assertTrue(token2 > token1);
        Assertions.assertFalse(WorldSessionController.clearTransitionForTest(token1));
        Assertions.assertTrue(WorldSessionController.isTransitionInProgress());
        Assertions.assertTrue(WorldSessionController.clearTransitionForTest(token2));
        Assertions.assertFalse(WorldSessionController.isTransitionInProgress());

        // Shutdown wakes blocked waitForTicks immediately (< 500 ms instead of sleeping 10 s).
        CountDownLatch entered = new CountDownLatch(1);
        CountDownLatch exited = new CountDownLatch(1);
        Thread waiter = new Thread(() -> {
            entered.countDown();
            controller.waitForTicksForTest(WorldSessionController.MAX_WAIT_TICKS);
            exited.countDown();
        }, "test-world-wait-wakeup");
        waiter.setDaemon(true);
        waiter.start();
        Assertions.assertTrue(entered.await(2, TimeUnit.SECONDS));
        Thread.sleep(25L);

        long t0 = System.nanoTime();
        controller.shutdown();
        Assertions.assertTrue(exited.await(1, TimeUnit.SECONDS),
                "WorldSessionController.shutdown() must wake blocked waitForTicks immediately");
        long wakeupMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - t0);
        Assertions.assertTrue(wakeupMs < 500L, "Expected sub-500ms shutdown wakeup, got " + wakeupMs + " ms");
        Assertions.assertTrue(controller.isClosed());
        Assertions.assertFalse(WorldSessionController.isWatchdogRunning());

        // Closed controller cleanly rejects new transitions.
        JsonObject openResp = ctx.getRpc("world.open").orElseThrow()
                .handle(JsonParser.parseString("{\"name\":\"qa_arena\"}").getAsJsonObject());
        Assertions.assertFalse(JsonUtil.getBool(openResp, "ok", true));
        Assertions.assertEquals("CONTROLLER_SHUTDOWN", JsonUtil.getString(openResp, "code", ""));
    }

    @Test
    void worldSessionControllerFastValidationAndCommandSanitizationEdgeCases() {
        Assertions.assertEquals(".hidden", WorldSessionController.validateWorldName(".hidden"));
        Assertions.assertEquals("a.b", WorldSessionController.validateWorldName("a.b"));
        Assertions.assertNull(WorldSessionController.validateWorldName("con.txt"));
        Assertions.assertNull(WorldSessionController.validateWorldName("LPT9"));
        Assertions.assertNull(WorldSessionController.validateWorldName("a..b"));
        Assertions.assertNull(WorldSessionController.validateWorldName("."));
        Assertions.assertNull(WorldSessionController.validateWorldName(".."));

        String cleanCmd = "time set noon";
        Assertions.assertSame(cleanCmd, WorldSessionController.sanitizeCommand(cleanCmd));
        Assertions.assertEquals("say hi", WorldSessionController.sanitizeCommand("  / /  say hi  "));
        Assertions.assertNull(WorldSessionController.sanitizeCommand("a\rb"));
        Assertions.assertNull(WorldSessionController.sanitizeCommand("a\0b"));
    }

    // -------------------------------------------------------------------------
    // MacroScriptRunner zero-regex interpolation, dot-path & COW tick snapshot
    // -------------------------------------------------------------------------

    @Test
    void macroScriptRunnerZeroRegexInterpolationDotPathAndWaitUntilOptimization() throws Exception {
        Map<String, JsonElement> vars = new HashMap<>();
        vars.put("a", JsonParser.parseString("\"A\""));
        vars.put("b", JsonParser.parseString("\"B\""));
        vars.put("nested", JsonParser.parseString("{\"items\":[{\"name\":\"iron\"},{\"name\":\"gold\"}]}"));

        // Nested / malformed placeholder edge cases match regex behavior identically.
        Assertions.assertEquals("${aB}", MacroScriptRunner.interpolateString("${a${b}}", vars));
        Assertions.assertEquals("${}", MacroScriptRunner.interpolateString("${}", vars));
        Assertions.assertEquals("${a b}", MacroScriptRunner.interpolateString("${a b}", vars));
        Assertions.assertEquals("${unknown}", MacroScriptRunner.interpolateString("${unknown}", vars));
        Assertions.assertEquals("gold", MacroScriptRunner.interpolateString("${nested.items.1.name}", vars));
        Assertions.assertNull(MacroScriptRunner.extractDotPath(vars.get("nested"), "items.9.name"));
        Assertions.assertNull(MacroScriptRunner.extractDotPath(vars.get("nested"), "items.abc.name"));

        // Plain string without placeholders avoids copying JsonPrimitive.
        JsonElement plain = JsonParser.parseString("\"plain_text\"");
        Assertions.assertSame(plain, MacroScriptRunner.interpolate(plain, vars));

        // Live task execution with saveAs + waitUntil (rpc_match with evalIntervalTicks + var_equals).
        MindContext ctx = MindContext.get();
        TaskManager tm = new TaskManager(ctx, 20, true);
        new MacroScriptRunner(ctx, true);

        AtomicInteger pollCalls = new AtomicInteger();
        List<String> observed = new CopyOnWriteArrayList<>();
        ctx.registerRpc("demo.produce", params -> {
            observed.add("produce:" + JsonUtil.getInt(params, "step", -1));
            JsonObject out = JsonUtil.ok();
            out.addProperty("readyTag", "go");
            return out;
        });
        ctx.registerRpc("demo.poll", params -> {
            int n = pollCalls.incrementAndGet();
            JsonObject out = JsonUtil.ok();
            out.addProperty("ready", n >= 2);
            return out;
        });
        ctx.registerRpc("demo.finish", params -> {
            observed.add("finish:" + JsonUtil.getString(params, "tag", "") + ":" + JsonUtil.getInt(params, "idx", -1));
            return JsonUtil.ok();
        });

        String scriptJson = """
                {
                  "name": "  --- Test Macro! 123 --- ",
                  "steps": [
                    {
                      "name": "step1",
                      "method": "demo.produce",
                      "params": { "step": "${_stepIndex}" },
                      "saveAs": "s1",
                      "waitUntil": [
                        { "type": "var_equals", "var": "s1.readyTag", "equals": "go" },
                        { "type": "rpc_match", "method": "demo.poll", "path": "ready", "equals": true, "evalIntervalTicks": 3 }
                      ],
                      "timeoutTicks": 20
                    },
                    {
                      "name": "step2",
                      "method": "demo.finish",
                      "params": { "tag": "${s1.readyTag}", "idx": "${_stepIndex}" }
                    }
                  ]
                }
                """;
        JsonObject runRes = ctx.getRpc("macro.run").orElseThrow()
                .handle(JsonParser.parseString(scriptJson).getAsJsonObject());
        Assertions.assertTrue(JsonUtil.getBool(runRes, "ok", false));
        String macroId = runRes.get("id").getAsString();
        Assertions.assertTrue(macroId.startsWith("macro-test-macro-123-"), "Unexpected task id: " + macroId);

        for (int i = 0; i < 30; i++) {
            tm.tick(null);
            if (tm.get(macroId).orElseThrow().isDone()) {
                break;
            }
        }
        MindTask task = tm.get(macroId).orElseThrow();
        Assertions.assertEquals(MindTask.Status.SUCCEEDED, task.status(), task.errorMessage());
        Assertions.assertEquals(2, pollCalls.get(), "evalIntervalTicks=3 should poll only on ticks 0 and 3");
        Assertions.assertEquals(List.of("produce:0", "finish:go:1"), observed);
    }
}
