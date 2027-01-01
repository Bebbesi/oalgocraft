package com.oalgocraft.mind;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindEvent;
import com.oalgocraft.mind.api.MindTask;
import com.oalgocraft.mind.bridge.CommandRegistry;
import com.oalgocraft.mind.bridge.EventBusStream;
import com.oalgocraft.mind.bridge.HttpApiServer;
import com.oalgocraft.mind.bridge.JsonRpcDispatcher;
import com.oalgocraft.mind.bridge.SseStreamHandler;
import com.oalgocraft.mind.bridge.TcpNdjsonServer;
import com.oalgocraft.mind.core.MacroScriptRunner;
import com.oalgocraft.mind.core.MindMainThreadExecutor;
import com.oalgocraft.mind.core.OalgoMindConfig;
import com.oalgocraft.mind.core.SessionDiscovery;
import com.oalgocraft.mind.core.TaskManager;
import com.oalgocraft.mind.core.WorldSessionController;
import com.oalgocraft.mind.guard.CrashShieldState;
import com.oalgocraft.mind.guard.MindMixinPlugin;
import com.oalgocraft.mind.perception.OalgoMindLogAppender;
import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.client.Minecraft;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * Comprehensive JUnit 5 verification suite for Thread 1 (core, bridge, SSE/NDJSON, log stream,
 * crash guard, task scheduler, macro runner).
 */
class CoreBridgeTest {
    private static final String TEST_TOKEN = "a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90";
    private final List<String> savedPropKeys = new ArrayList<>();
    private final Map<String, String> savedProps = new HashMap<>();

    @BeforeEach
    void setUp() {
        MindContext.get().resetForTests();
        savedPropKeys.clear();
        savedProps.clear();
    }

    @AfterEach
    void tearDown() {
        for (String key : savedPropKeys) {
            String prev = savedProps.get(key);
            if (prev == null) {
                System.clearProperty(key);
            } else {
                System.setProperty(key, prev);
            }
        }
        CrashShieldState.get().clear();
        MindContext.get().resetForTests();
    }

    private void setTempProp(String key, String value) {
        if (!savedProps.containsKey(key)) {
            savedPropKeys.add(key);
            savedProps.put(key, System.getProperty(key));
        }
        if (value == null) {
            System.clearProperty(key);
        } else {
            System.setProperty(key, value);
        }
    }

    // -------------------------------------------------------------------------
    // OalgoMindConfig
    // -------------------------------------------------------------------------

    @Test
    void configDefaultsAndSystemPropertyOverrides() {
        OalgoMindConfig def = OalgoMindConfig.defaults();
        Assertions.assertEquals("127.0.0.1", def.bindHost());
        Assertions.assertEquals(28765, def.httpPort());
        Assertions.assertEquals(28766, def.tcpPort());
        Assertions.assertTrue(def.enabled());
        Assertions.assertFalse(def.autoStart());
        Assertions.assertFalse(def.consoleAuto());
        Assertions.assertFalse(def.crashShield());
        Assertions.assertFalse(def.serverBridge());
        Assertions.assertTrue(def.companionOpOnly());
        Assertions.assertEquals(8192, def.eventRingSize());
        Assertions.assertEquals(10000, def.logRingSize());

        setTempProp(OalgoMindConfig.PROP_ENABLED, "false");
        setTempProp(OalgoMindConfig.PROP_AUTO_START, "true");
        setTempProp(OalgoMindConfig.PROP_CRASH_SHIELD, "true");
        setTempProp(OalgoMindConfig.PROP_HTTP_PORT, "29100");
        setTempProp(OalgoMindConfig.PROP_TCP_PORT, "99999"); // out of range -> default
        setTempProp(OalgoMindConfig.PROP_CONSOLE_AUTO, "1");
        setTempProp(OalgoMindConfig.PROP_SPATIAL_RADIUS_X, "99"); // clamped to 24
        setTempProp(OalgoMindConfig.PROP_SPATIAL_RADIUS_Y, "0");  // clamped to 1
        setTempProp(OalgoMindConfig.PROP_EVENT_RING_SIZE, "128");
        setTempProp(OalgoMindConfig.PROP_MAIN_THREAD_TIMEOUT_MS, "50"); // clamped to 100

        OalgoMindConfig cfg = OalgoMindConfig.loadFromSystemProperties();
        Assertions.assertFalse(cfg.enabled());
        Assertions.assertTrue(cfg.autoStart());
        Assertions.assertTrue(cfg.crashShield());
        Assertions.assertEquals("127.0.0.1", cfg.bindHost());
        Assertions.assertEquals(29100, cfg.httpPort());
        Assertions.assertEquals(OalgoMindConfig.DEFAULT_TCP_PORT, cfg.tcpPort());
        Assertions.assertTrue(cfg.consoleAuto());
        Assertions.assertEquals(24, cfg.spatialRadiusX());
        Assertions.assertEquals(1, cfg.spatialRadiusY());
        Assertions.assertEquals(128, cfg.eventRingSize());
        Assertions.assertEquals(100L, cfg.mainThreadTimeoutMs());

        JsonObject json = cfg.toJson();
        Assertions.assertEquals("127.0.0.1", json.get("bindHost").getAsString());
        Assertions.assertEquals(29100, json.get("httpPort").getAsInt());
    }

    // -------------------------------------------------------------------------
    // MindMainThreadExecutor
    // -------------------------------------------------------------------------

    @Test
    void mainThreadExecutorInlineOffThreadTimeoutAndShutdown() throws Exception {
        ExecutorService worker = Executors.newSingleThreadExecutor(r -> new Thread(r, "fake-mc-main"));
        AtomicReference<Thread> mcThreadRef = new AtomicReference<>();
        try {
            worker.submit(() -> mcThreadRef.set(Thread.currentThread())).get(5, TimeUnit.SECONDS);
            MindMainThreadExecutor exec = new MindMainThreadExecutor(
                    worker,
                    () -> Thread.currentThread() == mcThreadRef.get(),
                    500L
            );

            // Inline execution on the simulated MC thread (must not deadlock).
            String inline = worker.submit(() -> exec.call(() -> exec.call(() -> "inline-ok"))).get(5, TimeUnit.SECONDS);
            Assertions.assertEquals("inline-ok", inline);

            // Off-thread execution.
            String offThread = exec.call(() -> Thread.currentThread().getName());
            Assertions.assertEquals("fake-mc-main", offThread);

            // Timeout behavior.
            CountDownLatch block = new CountDownLatch(1);
            Assertions.assertThrows(TimeoutException.class, () -> exec.call(() -> {
                block.await(5, TimeUnit.SECONDS);
                return "late";
            }, 100L));
            block.countDown();

            // Shutdown cancels future submissions.
            exec.shutdown();
            Assertions.assertTrue(exec.isShutdown());
            Assertions.assertThrows(Exception.class, () -> exec.call(() -> "after-stop"));
        } finally {
            worker.shutdownNow();
        }
    }

    // -------------------------------------------------------------------------
    // SessionDiscovery
    // -------------------------------------------------------------------------

    @Test
    void sessionDiscoveryGeneratesWritesRedactsAndCleans(@TempDir Path tempDir) throws Exception {
        OalgoMindConfig cfg = OalgoMindConfig.builder().httpPort(0).tcpPort(0).build();
        SessionDiscovery sd = new SessionDiscovery(tempDir, cfg);

        Assertions.assertEquals(64, sd.token().length());
        Assertions.assertTrue(sd.token().matches("^[0-9a-f]{64}$"));
        Assertions.assertTrue(sd.verifyToken(sd.token()));
        Assertions.assertFalse(sd.verifyToken("wrong"));
        Assertions.assertFalse(sd.verifyToken(""));
        Assertions.assertFalse(sd.verifyToken(null));

        JsonObject pub = sd.toPublicJson();
        Assertions.assertFalse(pub.has("token"), "Public JSON must redact Bearer token");

        Path file = sd.write(28881, 28882);
        Assertions.assertTrue(Files.exists(file));
        Assertions.assertTrue(sd.isWritten());

        JsonObject disk = JsonParser.parseString(Files.readString(file, StandardCharsets.UTF_8)).getAsJsonObject();
        Assertions.assertEquals(28881, disk.get("httpPort").getAsInt());
        Assertions.assertEquals(28882, disk.get("tcpPort").getAsInt());
        Assertions.assertEquals(sd.token(), disk.get("token").getAsString());
        Assertions.assertEquals("26.4", disk.get("mcVersion").getAsString());
        Assertions.assertEquals("1.0.0-mc26.4", disk.get("modVersion").getAsString());
        Assertions.assertEquals("127.0.0.1", disk.get("host").getAsString());
        Assertions.assertTrue(disk.getAsJsonObject("endpoints").has("events"));
        Assertions.assertTrue(disk.getAsJsonObject("endpoints").has("console"));
        Assertions.assertEquals("tcp://127.0.0.1:28882",
                disk.getAsJsonObject("endpoints").get("tcp").getAsString());

        sd.cleanup();
        Assertions.assertFalse(Files.exists(file));
        Assertions.assertFalse(sd.isWritten());
        // Cleanup is idempotent.
        Assertions.assertDoesNotThrow(sd::cleanup);
    }

    // -------------------------------------------------------------------------
    // EventBusStream
    // -------------------------------------------------------------------------

    @Test
    void eventBusMonotonicRingTopicsAndNonBlockingFanout() throws Exception {
        MindContext ctx = MindContext.get();
        try (EventBusStream bus = new EventBusStream(5, 2, ctx)) {
            for (int i = 1; i <= 7; i++) {
                JsonObject d = new JsonObject();
                d.addProperty("i", i);
                bus.publish(i % 2 == 0 ? "chat" : "log", "INFO", d);
            }

            Assertions.assertEquals(7L, bus.latestSeq());
            Assertions.assertEquals(3L, bus.oldestSeq());
            Assertions.assertEquals(5, bus.size());
            Assertions.assertEquals(2L, bus.totalEvicted());

            // Forward cursor replay (sinceSeq=3 -> 4,5,6,7 filtered to chat -> 4,6).
            List<MindEvent> chatReplay = bus.recent(3L, Set.of("chat"), 10);
            Assertions.assertEquals(List.of(4L, 6L), chatReplay.stream().map(MindEvent::seq).toList());

            // Tail mode (sinceSeq=0).
            List<MindEvent> tail = bus.recent(0L, null, 2);
            Assertions.assertEquals(List.of(6L, 7L), tail.stream().map(MindEvent::seq).toList());

            // Wildcard topic parsing.
            Assertions.assertTrue(EventBusStream.parseTopics("log,*").isEmpty());
            Assertions.assertEquals(Set.of("chat", "audio"), EventBusStream.parseTopics(" Chat , AUDIO "));

            // Slow subscriber must NEVER stall publisher and drops oldest items.
            CountDownLatch subEntered = new CountDownLatch(1);
            CountDownLatch releaseSub = new CountDownLatch(1);
            List<Long> received = new CopyOnWriteArrayList<>();
            try (AutoCloseable handle = bus.subscribe(Set.of("log"), 2, ev -> {
                received.add(ev.seq());
                subEntered.countDown();
                try {
                    releaseSub.await(5, TimeUnit.SECONDS);
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                }
            })) {
                bus.publish("log", "INFO", new JsonObject()); // seq 8 -> picked up and blocks subscriber
                Assertions.assertTrue(subEntered.await(3, TimeUnit.SECONDS));
                // Publish 5 more quickly into queue capacity 2 -> publisher finishes immediately.
                for (int i = 0; i < 5; i++) {
                    bus.publish("log", "INFO", new JsonObject()); // seq 9..13
                }
                Assertions.assertTrue(bus.totalSubscriberDrops() >= 3L);
                releaseSub.countDown();
                // Wait briefly for tail delivery (seq 12, 13 kept).
                long deadline = System.currentTimeMillis() + 3000;
                while (!received.contains(13L) && System.currentTimeMillis() < deadline) {
                    Thread.sleep(15);
                }
                Assertions.assertTrue(received.contains(8L));
                Assertions.assertTrue(received.contains(13L));
            }

            // RPCs events.recent and events.stats.
            JsonObject recentReq = new JsonObject();
            recentReq.addProperty("since", 10L);
            recentReq.addProperty("limit", 2);
            JsonObject recentRes = ctx.getRpc("events.recent").orElseThrow().handle(recentReq);
            Assertions.assertTrue(recentRes.get("ok").getAsBoolean());
            Assertions.assertTrue(recentRes.get("truncated").getAsBoolean());
            Assertions.assertEquals(2, recentRes.getAsJsonArray("events").size());

            JsonObject stats = ctx.getRpc("events.stats").orElseThrow().handle(new JsonObject());
            Assertions.assertTrue(stats.get("ok").getAsBoolean());
            Assertions.assertEquals(13L, stats.get("totalPublished").getAsLong());
        }
    }

    // -------------------------------------------------------------------------
    // JsonRpcDispatcher & CommandRegistry
    // -------------------------------------------------------------------------

    @Test
    void jsonRpcDispatcherHandlesStandardErrorsBatchesAndMetrics() {
        MindContext ctx = MindContext.get();
        JsonRpcDispatcher dispatcher = new JsonRpcDispatcher(ctx);
        ctx.registerRpc("math.double", params -> {
            if (!params.has("n")) {
                throw new IllegalArgumentException("missing n");
            }
            JsonObject o = JsonUtil.ok();
            o.addProperty("value", params.get("n").getAsInt() * 2);
            return o;
        });
        ctx.registerRpc("boom", params -> {
            throw new IllegalStateException("exploded");
        });

        // Parse error (-32700).
        JsonObject parseErr = JsonParser.parseString(dispatcher.dispatch("{bad json")).getAsJsonObject();
        Assertions.assertEquals(-32700, parseErr.getAsJsonObject("error").get("code").getAsInt());

        // Invalid request (-32600).
        JsonObject invErr = JsonParser.parseString(dispatcher.dispatch("[]")).getAsJsonObject();
        Assertions.assertEquals(-32600, invErr.getAsJsonObject("error").get("code").getAsInt());

        // Method not found (-32601).
        JsonObject nfErr = JsonParser.parseString(
                dispatcher.dispatch("{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"no.such\"}")).getAsJsonObject();
        Assertions.assertEquals(-32601, nfErr.getAsJsonObject("error").get("code").getAsInt());

        // Invalid params (-32602).
        JsonObject ipErr = JsonParser.parseString(
                dispatcher.dispatch("{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"math.double\",\"params\":{}}"))
                .getAsJsonObject();
        Assertions.assertEquals(-32602, ipErr.getAsJsonObject("error").get("code").getAsInt());

        // Non-object params (-32602).
        JsonObject ipArr = JsonParser.parseString(
                dispatcher.dispatch("{\"jsonrpc\":\"2.0\",\"id\":3,\"method\":\"math.double\",\"params\":[1]}"))
                .getAsJsonObject();
        Assertions.assertEquals(-32602, ipArr.getAsJsonObject("error").get("code").getAsInt());

        // Internal error (-32000) with trace snippet.
        JsonObject intErr = JsonParser.parseString(
                dispatcher.dispatch("{\"jsonrpc\":\"2.0\",\"id\":4,\"method\":\"boom\"}")).getAsJsonObject();
        Assertions.assertEquals(-32000, intErr.getAsJsonObject("error").get("code").getAsInt());
        Assertions.assertTrue(intErr.getAsJsonObject("error").getAsJsonObject("data")
                .get("trace").getAsString().contains("exploded"));

        // Simplified request format.
        JsonObject simple = JsonParser.parseString(
                dispatcher.dispatch("{\"method\":\"math.double\",\"params\":{\"n\":21}}")).getAsJsonObject();
        Assertions.assertEquals(42, simple.getAsJsonObject("result").get("value").getAsInt());

        // Batch with strict JSON-RPC 2.0 notification omitted.
        String batchRaw = "["
                + "{\"jsonrpc\":\"2.0\",\"method\":\"math.double\",\"params\":{\"n\":5}},"
                + "{\"jsonrpc\":\"2.0\",\"id\":\"a\",\"method\":\"math.double\",\"params\":{\"n\":7}}"
                + "]";
        JsonArray batchResp = JsonParser.parseString(dispatcher.dispatch(batchRaw)).getAsJsonArray();
        Assertions.assertEquals(1, batchResp.size());
        Assertions.assertEquals("a", batchResp.get(0).getAsJsonObject().get("id").getAsString());
        Assertions.assertEquals(14, batchResp.get(0).getAsJsonObject().getAsJsonObject("result").get("value").getAsInt());

        // Metrics.
        JsonObject stats = dispatcher.statsJson();
        Assertions.assertTrue(stats.getAsJsonObject("methods").getAsJsonObject("math.double")
                .get("calls").getAsLong() >= 4L);
        dispatcher.resetStats();
        Assertions.assertEquals(0L, dispatcher.totalCalls());
    }

    @Test
    void commandRegistryPreservesExistingHandlersAndBuildsCatalog() throws Exception {
        MindContext ctx = MindContext.get();
        ctx.registerRpc("ping", params -> {
            JsonObject o = JsonUtil.ok();
            o.addProperty("source", "custom");
            return o;
        });
        ctx.registerRpc("custom.undocumented", params -> JsonUtil.ok());

        CommandRegistry registry = new CommandRegistry(ctx);
        JsonObject pingRes = ctx.getRpc("ping").orElseThrow().handle(new JsonObject());
        Assertions.assertEquals("custom", pingRes.get("source").getAsString(),
                "CommandRegistry must never overwrite existing handlers");

        registry.describeMethod("custom.test", "Test desc", "{x:int}");
        JsonObject cat = registry.catalogJson();
        Assertions.assertTrue(cat.get("ok").getAsBoolean());
        Assertions.assertTrue(cat.get("count").getAsInt() >= 60);
        Assertions.assertTrue(cat.getAsJsonObject("namespaces").has("vision"));
        Assertions.assertTrue(cat.getAsJsonObject("namespaces").has("world"));
        Assertions.assertTrue(cat.getAsJsonArray("undocumentedRegistered").toString().contains("custom.undocumented"));

        JsonObject filter = new JsonObject();
        filter.addProperty("namespace", "world");
        JsonObject worldCat = registry.catalogJson(filter);
        Assertions.assertTrue(worldCat.get("returned").getAsInt() >= 8);
    }

    // -------------------------------------------------------------------------
    // HttpApiServer + SseStreamHandler (auth, /health, /rpc, /frame.png, /events replay + live)
    // -------------------------------------------------------------------------

    @Test
    void httpApiServerAuthRoutesFrameAndSseReplayAndLivePush() throws Exception {
        MindContext ctx = MindContext.get();
        JsonRpcDispatcher dispatcher = new JsonRpcDispatcher(ctx);
        new CommandRegistry(ctx, dispatcher);

        ctx.registerRpc("state.snapshot", params -> {
            JsonObject o = JsonUtil.ok();
            o.addProperty("inWorld", true);
            return o;
        });
        byte[] fakePng = new byte[]{(byte) 0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A};
        ctx.registerRpc("vision.capture", params -> {
            JsonObject o = JsonUtil.ok();
            o.addProperty("base64", Base64.getEncoder().encodeToString(fakePng));
            o.addProperty("contentType", "image/png");
            o.addProperty("width", 16);
            o.addProperty("height", 16);
            return o;
        });
        ctx.registerRpc("logs.recent", params -> JsonUtil.ok("entries", new JsonArray()));
        ctx.registerRpc("task.list", params -> JsonUtil.ok("tasks", new JsonArray()));
        ctx.registerRpc("task.cancel", params -> {
            JsonObject o = JsonUtil.ok();
            o.addProperty("cancelledId", JsonUtil.getString(params, "id", ""));
            return o;
        });

        try (EventBusStream bus = new EventBusStream(64, 64, ctx);
             SseStreamHandler sse = new SseStreamHandler(bus, 10_000L, 64, null, ctx);
             HttpApiServer server = new HttpApiServer(0, TEST_TOKEN, "oalgomind", "1.0.0-mc26.4")) {

            server.start();
            String base = "http://127.0.0.1:" + server.port();
            HttpClient client = HttpClient.newBuilder()
                    .connectTimeout(Duration.ofSeconds(3))
                    .build();

            // /health is exempt from auth and contains no secrets.
            HttpResponse<String> health = client.send(
                    HttpRequest.newBuilder(URI.create(base + "/health")).GET().build(),
                    HttpResponse.BodyHandlers.ofString());
            Assertions.assertEquals(200, health.statusCode());
            Assertions.assertFalse(health.body().contains(TEST_TOKEN));
            JsonObject healthJson = JsonParser.parseString(health.body()).getAsJsonObject();
            Assertions.assertTrue(healthJson.get("ok").getAsBoolean());
            Assertions.assertEquals("1.0.0-mc26.4", healthJson.get("version").getAsString());

            // /console is exempt from auth (200 if assets on classpath, or 404 — never 401).
            HttpResponse<String> console = client.send(
                    HttpRequest.newBuilder(URI.create(base + "/console")).GET().build(),
                    HttpResponse.BodyHandlers.ofString());
            Assertions.assertNotEquals(401, console.statusCode());

            // Traversal blocked.
            HttpResponse<String> trav = client.send(
                    HttpRequest.newBuilder(URI.create(base + "/console/../health")).GET().build(),
                    HttpResponse.BodyHandlers.ofString());
            Assertions.assertEquals(400, trav.statusCode());

            // Protected endpoints reject missing/invalid token with 401.
            for (String path : List.of("/state", "/rpc/methods", "/logs", "/tasks", "/events")) {
                HttpResponse<String> unauth = client.send(
                        HttpRequest.newBuilder(URI.create(base + path)).GET().build(),
                        HttpResponse.BodyHandlers.ofString());
                Assertions.assertEquals(401, unauth.statusCode(), "Expected 401 for " + path);
            }
            HttpResponse<String> badRpc = client.send(
                    HttpRequest.newBuilder(URI.create(base + "/rpc"))
                            .header("Authorization", "Bearer invalid-token")
                            .POST(HttpRequest.BodyPublishers.ofString("{\"method\":\"ping\"}"))
                            .build(),
                    HttpResponse.BodyHandlers.ofString());
            Assertions.assertEquals(401, badRpc.statusCode());

            // Loopback CORS allowed, evil origin rejected on OPTIONS.
            HttpResponse<String> corsOk = client.send(
                    HttpRequest.newBuilder(URI.create(base + "/rpc"))
                            .header("Origin", "http://127.0.0.1:28765")
                            .method("OPTIONS", HttpRequest.BodyPublishers.noBody())
                            .build(),
                    HttpResponse.BodyHandlers.ofString());
            Assertions.assertEquals(204, corsOk.statusCode());
            Assertions.assertEquals("http://127.0.0.1:28765",
                    corsOk.headers().firstValue("Access-Control-Allow-Origin").orElse(""));

            HttpResponse<String> corsBad = client.send(
                    HttpRequest.newBuilder(URI.create(base + "/rpc"))
                            .header("Origin", "https://evil.example")
                            .method("OPTIONS", HttpRequest.BodyPublishers.noBody())
                            .build(),
                    HttpResponse.BodyHandlers.ofString());
            Assertions.assertEquals(403, corsBad.statusCode());

            // Authorized POST /rpc via Bearer header.
            HttpResponse<String> rpcResp = client.send(
                    HttpRequest.newBuilder(URI.create(base + "/rpc"))
                            .header("Authorization", "Bearer " + TEST_TOKEN)
                            .header("Content-Type", "application/json")
                            .POST(HttpRequest.BodyPublishers.ofString(
                                    "{\"jsonrpc\":\"2.0\",\"id\":7,\"method\":\"ping\"}"))
                            .build(),
                    HttpResponse.BodyHandlers.ofString());
            Assertions.assertEquals(200, rpcResp.statusCode());
            JsonObject rpcJson = JsonParser.parseString(rpcResp.body()).getAsJsonObject();
            Assertions.assertEquals(7, rpcJson.get("id").getAsInt());
            Assertions.assertTrue(rpcJson.getAsJsonObject("result").get("ok").getAsBoolean());

            // Authorized via X-OalgoMind-Token header.
            HttpResponse<byte[]> frameResp = client.send(
                    HttpRequest.newBuilder(URI.create(base + "/frame.png?width=16&height=16"))
                            .header(HttpApiServer.TOKEN_HEADER, TEST_TOKEN)
                            .GET()
                            .build(),
                    HttpResponse.BodyHandlers.ofByteArray());
            Assertions.assertEquals(200, frameResp.statusCode());
            Assertions.assertEquals("image/png", frameResp.headers().firstValue("Content-Type").orElse(""));
            Assertions.assertArrayEquals(fakePng, frameResp.body());

            // POST /tasks/cancel.
            HttpResponse<String> cancelResp = client.send(
                    HttpRequest.newBuilder(URI.create(base + "/tasks/cancel"))
                            .header("Authorization", "Bearer " + TEST_TOKEN)
                            .POST(HttpRequest.BodyPublishers.ofString("{\"id\":\"t-99\"}"))
                            .build(),
                    HttpResponse.BodyHandlers.ofString());
            Assertions.assertEquals(200, cancelResp.statusCode());
            Assertions.assertEquals("t-99",
                    JsonParser.parseString(cancelResp.body()).getAsJsonObject().get("cancelledId").getAsString());

            // Seed historical events BEFORE opening SSE stream.
            JsonObject d1 = new JsonObject();
            d1.addProperty("msg", "skip-me");
            bus.publish("log", "INFO", d1); // seq 1
            JsonObject d2 = new JsonObject();
            d2.addProperty("msg", "replay-chat");
            bus.publish("chat", "INFO", d2); // seq 2
            JsonObject d3 = new JsonObject();
            d3.addProperty("msg", "ignored-topic");
            bus.publish("audio", "INFO", d3); // seq 3

            // Open SSE /events?since=1&topics=chat&token=... and verify replay + live push.
            try (Socket raw = new Socket()) {
                raw.connect(new InetSocketAddress("127.0.0.1", server.port()), 3000);
                raw.setSoTimeout(4000);
                BufferedWriter out = new BufferedWriter(
                        new OutputStreamWriter(raw.getOutputStream(), StandardCharsets.UTF_8));
                out.write("GET /events?since=1&topics=chat&token=" + TEST_TOKEN + " HTTP/1.1\r\n");
                out.write("Host: 127.0.0.1:" + server.port() + "\r\n");
                out.write("Accept: text/event-stream\r\n\r\n");
                out.flush();

                BufferedReader in = new BufferedReader(
                        new InputStreamReader(raw.getInputStream(), StandardCharsets.UTF_8));
                String statusLine = in.readLine();
                Assertions.assertNotNull(statusLine);
                Assertions.assertTrue(statusLine.contains("200"), "Expected 200 SSE, got " + statusLine);
                String hdr;
                while ((hdr = in.readLine()) != null && !hdr.isEmpty()) {
                    // consume headers
                }

                // Wait for replay frame (seq 2, chat).
                String replayData = readUntilEventData(in, 4000);
                Assertions.assertNotNull(replayData, "Expected SSE replay frame");
                Assertions.assertTrue(replayData.contains("replay-chat"));

                // Publish live chat event (seq 4) and verify live delivery.
                JsonObject d4 = new JsonObject();
                d4.addProperty("msg", "live-chat-push");
                bus.publish("chat", "INFO", d4);

                String liveData = readUntilEventData(in, 4000);
                Assertions.assertNotNull(liveData, "Expected live SSE push frame");
                Assertions.assertTrue(liveData.contains("live-chat-push"));
            }
        }
    }

    private static String readUntilEventData(BufferedReader in, long timeoutMs) throws Exception {
        long deadline = System.currentTimeMillis() + timeoutMs;
        while (System.currentTimeMillis() < deadline) {
            String line = in.readLine();
            if (line == null) {
                return null;
            }
            if (line.startsWith("data:")) {
                return line.substring(5).trim();
            }
        }
        return null;
    }

    // -------------------------------------------------------------------------
    // TcpNdjsonServer
    // -------------------------------------------------------------------------

    @Test
    void tcpNdjsonServerAuthCommandsAndLiveSubscribe() throws Exception {
        MindContext ctx = MindContext.get();
        ctx.registerRpc("echo.tcp", params -> JsonUtil.ok("echo", params));

        Assertions.assertThrows(IllegalArgumentException.class,
                () -> new TcpNdjsonServer(0, "   ", null));

        try (EventBusStream bus = new EventBusStream(64, 64, ctx);
             TcpNdjsonServer tcp = new TcpNdjsonServer(0, () -> TEST_TOKEN, bus, ctx, 64)) {
            tcp.start();
            Assertions.assertTrue(tcp.isRunning());
            Assertions.assertTrue(tcp.port() > 0);

            // Bad token rejected and disconnected.
            try (Socket bad = new Socket("127.0.0.1", tcp.port())) {
                bad.setSoTimeout(3000);
                BufferedWriter w = new BufferedWriter(new OutputStreamWriter(bad.getOutputStream(), StandardCharsets.UTF_8));
                BufferedReader r = new BufferedReader(new InputStreamReader(bad.getInputStream(), StandardCharsets.UTF_8));
                w.write("{\"token\":\"bad\",\"cmd\":\"echo.tcp\"}\n");
                w.flush();
                String errLine = r.readLine();
                Assertions.assertNotNull(errLine);
                Assertions.assertTrue(errLine.contains("UNAUTHORIZED"));
            }

            // Authenticated session: handshake, cmd/args, JSON-RPC 2.0, subscribe replay + live push.
            JsonObject seed = new JsonObject();
            seed.addProperty("msg", "tcp-replay");
            bus.publish("alert", "WARN", seed);

            try (Socket ok = new Socket("127.0.0.1", tcp.port())) {
                ok.setSoTimeout(4000);
                BufferedWriter w = new BufferedWriter(new OutputStreamWriter(ok.getOutputStream(), StandardCharsets.UTF_8));
                BufferedReader r = new BufferedReader(new InputStreamReader(ok.getInputStream(), StandardCharsets.UTF_8));

                // Auth-only handshake.
                w.write("{\"token\":\"" + TEST_TOKEN + "\"}\n");
                w.flush();
                JsonObject authResp = JsonParser.parseString(r.readLine()).getAsJsonObject();
                Assertions.assertTrue(authResp.get("authenticated").getAsBoolean());

                // OalgoCraft cmd/args style.
                w.write("{\"cmd\":\"echo.tcp\",\"id\":1,\"args\":{\"hello\":\"world\"}}\n");
                w.flush();
                JsonObject cmdResp = JsonParser.parseString(r.readLine()).getAsJsonObject();
                Assertions.assertTrue(cmdResp.get("ok").getAsBoolean());
                Assertions.assertEquals("world", cmdResp.getAsJsonObject("echo").get("hello").getAsString());

                // JSON-RPC 2.0 style.
                w.write("{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"echo.tcp\",\"params\":{\"n\":9}}\n");
                w.flush();
                JsonObject rpcResp = JsonParser.parseString(r.readLine()).getAsJsonObject();
                Assertions.assertEquals(2, rpcResp.get("id").getAsInt());
                Assertions.assertEquals(9, rpcResp.getAsJsonObject("result").getAsJsonObject("echo").get("n").getAsInt());

                // Subscribe with since=0 replays seq 1.
                w.write("{\"cmd\":\"subscribe\",\"topics\":[\"alert\"],\"since\":0}\n");
                w.flush();
                JsonObject subAck = JsonParser.parseString(r.readLine()).getAsJsonObject();
                Assertions.assertTrue(subAck.get("subscribed").getAsBoolean());
                JsonObject replayEv = JsonParser.parseString(r.readLine()).getAsJsonObject();
                Assertions.assertEquals("event", replayEv.get("type").getAsString());
                Assertions.assertEquals("tcp-replay", replayEv.getAsJsonObject("data").get("msg").getAsString());

                // Live event push.
                JsonObject live = new JsonObject();
                live.addProperty("msg", "tcp-live");
                bus.publish("alert", "WARN", live);
                JsonObject liveEv = JsonParser.parseString(r.readLine()).getAsJsonObject();
                Assertions.assertEquals("tcp-live", liveEv.getAsJsonObject("data").get("msg").getAsString());

                // Unsubscribe.
                w.write("{\"cmd\":\"unsubscribe\"}\n");
                w.flush();
                JsonObject unsub = JsonParser.parseString(r.readLine()).getAsJsonObject();
                Assertions.assertTrue(unsub.get("unsubscribed").getAsBoolean());
            }
        }
    }

    // -------------------------------------------------------------------------
    // OalgoMindLogAppender
    // -------------------------------------------------------------------------

    @Test
    void logAppenderFiltersGuardsRecursionTruncatesAndPublishesErrors() throws Exception {
        MindContext ctx = MindContext.get();
        List<String> topics = new CopyOnWriteArrayList<>();
        ctx.setEventSink((topic, severity, data) -> topics.add(topic + ":" + severity));

        OalgoMindLogAppender appender = new OalgoMindLogAppender(5, false);
        appender.register();

        // DEBUG skipped by default.
        Assertions.assertNull(appender.record("DEBUG", "com.test", "main", "debug-msg", null));
        // Recursion guard ignores oalgomind.sse and child loggers.
        Assertions.assertTrue(OalgoMindLogAppender.isIgnoredLogger("oalgomind.sse"));
        Assertions.assertTrue(OalgoMindLogAppender.isIgnoredLogger("oalgomind.sse.client"));
        Assertions.assertNull(appender.record("ERROR", "oalgomind.sse", "sse-1", "must-ignore", null));

        // Capture INFO, WARN, ERROR (publishes both "log" and "error" for ERROR/FATAL).
        appender.record("INFO", "mod.a", "main", "hello world", null);
        appender.record("WARN", "mod.b", "worker", "careful now", null);
        RuntimeException deepEx = new RuntimeException("X".repeat(20_000));
        OalgoMindLogAppender.LogEntry errEntry = appender.record("ERROR", "mod.err", "main", "kaboom", deepEx);
        Assertions.assertNotNull(errEntry);
        Assertions.assertTrue(errEntry.stacktrace().getBytes(StandardCharsets.UTF_8).length
                <= OalgoMindLogAppender.MAX_STACKTRACE_BYTES);
        Assertions.assertTrue(errEntry.stacktrace().contains("truncated"));

        Assertions.assertTrue(topics.contains("log:INFO"));
        Assertions.assertTrue(topics.contains("log:ERROR"));
        Assertions.assertTrue(topics.contains("error:ERROR"));

        // UTF-8 multi-byte truncation safety (must not corrupt code points).
        String emojiStr = "\uD83D\uDE00".repeat(3000);
        String truncated = OalgoMindLogAppender.truncateUtf8(emojiStr, 100);
        Assertions.assertTrue(truncated.getBytes(StandardCharsets.UTF_8).length <= 100);

        // Ring eviction.
        for (int i = 0; i < 6; i++) {
            appender.record("INFO", "mod.ring", "t", "entry-" + i, null);
        }
        Assertions.assertEquals(5, appender.size());
        Assertions.assertTrue(appender.getDropped() >= 4L);

        // RPC queryRecent filters.
        JsonObject query = new JsonObject();
        query.addProperty("search", "entry-5");
        JsonObject recent = ctx.getRpc("logs.recent").orElseThrow().handle(query);
        Assertions.assertEquals(1, recent.get("count").getAsInt());

        JsonObject stats = ctx.getRpc("logs.stats").orElseThrow().handle(new JsonObject());
        Assertions.assertTrue(stats.get("ok").getAsBoolean());
        Assertions.assertTrue(stats.has("lastError"));

        JsonObject cleared = ctx.getRpc("logs.clear").orElseThrow().handle(new JsonObject());
        Assertions.assertEquals(5, cleared.get("cleared").getAsInt());
        Assertions.assertEquals(0, appender.size());
    }

    // -------------------------------------------------------------------------
    // CrashShieldState & MindMixinPlugin
    // -------------------------------------------------------------------------

    @Test
    void crashShieldDedupesInfersModChecksFatalAndTracksScreenClose() throws Exception {
        Assertions.assertTrue(MindMixinPlugin.parseEnabledFlag(null, true));
        Assertions.assertFalse(MindMixinPlugin.parseEnabledFlag(null, false));
        Assertions.assertFalse(MindMixinPlugin.parseEnabledFlag("false", true));
        Assertions.assertFalse(MindMixinPlugin.parseEnabledFlag("0", true));
        Assertions.assertTrue(MindMixinPlugin.parseEnabledFlag("yes", false));

        // Crash shield mixins and survival reflexes MUST be disabled by default for players
        String prevCrashShield = System.getProperty(MindMixinPlugin.SYS_PROP_ENABLED);
        try {
            System.clearProperty(MindMixinPlugin.SYS_PROP_ENABLED);
            Assertions.assertFalse(MindMixinPlugin.isCrashShieldEnabled());
            MindMixinPlugin plugin = new MindMixinPlugin();
            plugin.onLoad("com.oalgocraft.mind.guard.mixin");
            Assertions.assertFalse(plugin.shouldApplyMixin(
                    "net.minecraft.client.gui.screens.Screen",
                    "com.oalgocraft.mind.guard.mixin.ScreenGuardMixin"));
            System.setProperty(MindMixinPlugin.SYS_PROP_ENABLED, "true");
            Assertions.assertTrue(MindMixinPlugin.isCrashShieldEnabled());
            plugin.onLoad("com.oalgocraft.mind.guard.mixin");
            Assertions.assertTrue(plugin.shouldApplyMixin(
                    "net.minecraft.client.gui.screens.Screen",
                    "com.oalgocraft.mind.guard.mixin.ScreenGuardMixin"));
        } finally {
            if (prevCrashShield == null) {
                System.clearProperty(MindMixinPlugin.SYS_PROP_ENABLED);
            } else {
                System.setProperty(MindMixinPlugin.SYS_PROP_ENABLED, prevCrashShield);
            }
        }
        Assertions.assertFalse(new com.oalgocraft.mind.autonomy.SurvivalReflexEngine().isEnabled());

        MindContext ctx = MindContext.get();
        List<String> errorEvents = new CopyOnWriteArrayList<>();
        ctx.setEventSink((topic, severity, data) -> {
            if ("errors".equals(topic)) {
                errorEvents.add(severity + ":" + JsonUtil.getString(data, "modHint", ""));
            }
        });

        CrashShieldState shield = new CrashShieldState(16, 3);
        shield.clear();
        shield.registerRpcs();

        RuntimeException ex = new RuntimeException("bad render");
        ex.setStackTrace(new StackTraceElement[]{
                new StackTraceElement("com.example.oritech.client.GuiRenderer", "draw", "GuiRenderer.java", 42)
        });
        CrashShieldState.ErrorRecord r1 = shield.record("net.minecraft.client.gui.screens.Screen",
                "screen.extractRenderState", null, "TestScreen", ex);
        CrashShieldState.ErrorRecord r2 = shield.record("net.minecraft.client.gui.screens.Screen",
                "screen.extractRenderState", null, "TestScreen", ex);

        Assertions.assertEquals("oritech", r1.modHint());
        Assertions.assertEquals(1L, r1.count());
        Assertions.assertEquals(2L, r2.count());
        Assertions.assertEquals(1L, shield.totalUnique());
        Assertions.assertEquals(2L, shield.totalCaught());
        Assertions.assertFalse(errorEvents.isEmpty());

        // Fatal error policy: OutOfMemoryError is fatal, StackOverflowError is recoverable.
        Assertions.assertTrue(CrashShieldState.isFatalError(new OutOfMemoryError("oom")));
        Assertions.assertFalse(CrashShieldState.isFatalError(new StackOverflowError("so")));
        Assertions.assertThrows(OutOfMemoryError.class,
                () -> CrashShieldState.rethrowIfFatal(new OutOfMemoryError("oom")));

        // Screen auto-close threshold = 3.
        Object screenObj = new Object();
        Assertions.assertFalse(shield.shouldCloseScreen(screenObj));
        Assertions.assertFalse(shield.shouldCloseScreen(screenObj));
        Assertions.assertTrue(shield.shouldCloseScreen(screenObj));

        // RPCs.
        JsonObject recent = ctx.getRpc("errors.recent").orElseThrow().handle(new JsonObject());
        Assertions.assertEquals(1, recent.get("returned").getAsInt());
        JsonObject stats = ctx.getRpc("errors.stats").orElseThrow().handle(new JsonObject());
        Assertions.assertEquals(2L, stats.get("totalCaught").getAsLong());
        JsonObject clr = ctx.getRpc("errors.clear").orElseThrow().handle(new JsonObject());
        Assertions.assertEquals(1, clr.get("cleared").getAsInt());
    }

    @Test
    void crashShieldUnwindsLeakedPoseStackDepthSafely() throws Exception {
        // Real MC 26.4 PoseStack check: confirms exact internal field name "lastIndex" used by PoseStackAccessor.
        com.mojang.blaze3d.vertex.PoseStack poseStack = new com.mojang.blaze3d.vertex.PoseStack();
        java.lang.reflect.Field lastIndexField = com.mojang.blaze3d.vertex.PoseStack.class.getDeclaredField("lastIndex");
        lastIndexField.setAccessible(true);
        java.util.function.IntSupplier realDepth = () -> {
            try {
                return lastIndexField.getInt(poseStack);
            } catch (IllegalAccessException e) {
                throw new AssertionError(e);
            }
        };

        // Single leaked push (mirrors ClocheRenderer NPE after pushPose).
        poseStack.pushPose();
        Assertions.assertFalse(poseStack.isEmpty());
        Assertions.assertEquals(1, CrashShieldState.unwindDepth(0, realDepth, poseStack::popPose));
        Assertions.assertTrue(poseStack.isEmpty());

        // Multiple nested leaked pushes above a non-zero caller depth.
        poseStack.pushPose();
        int savedDepth = realDepth.getAsInt();
        Assertions.assertEquals(1, savedDepth);
        poseStack.pushPose();
        poseStack.pushPose();
        poseStack.pushPose();
        Assertions.assertEquals(3, CrashShieldState.unwindDepth(savedDepth, realDepth, poseStack::popPose));
        Assertions.assertEquals(1, realDepth.getAsInt());
        poseStack.popPose();
        Assertions.assertTrue(poseStack.isEmpty());

        // Normal/balanced depth: zero pops executed.
        int[] depth = {2};
        int[] pops = {0};
        Assertions.assertEquals(0, CrashShieldState.unwindDepth(2, () -> depth[0], () -> {
            depth[0]--;
            pops[0]++;
        }));
        Assertions.assertEquals(0, pops[0]);

        // Over-popped depth: does not underflow or call popPose.
        depth[0] = 1;
        pops[0] = 0;
        Assertions.assertEquals(0, CrashShieldState.unwindDepth(2, () -> depth[0], () -> {
            depth[0]--;
            pops[0]++;
        }));
        Assertions.assertEquals(0, pops[0]);

        // Unknown/disabled depth (-1) or null callbacks: safe no-op.
        Assertions.assertEquals(0, CrashShieldState.unwindDepth(-1, () -> 5, () -> pops[0]++));
        Assertions.assertEquals(0, CrashShieldState.unwindDepth(0, null, () -> pops[0]++));
        Assertions.assertEquals(0, CrashShieldState.unwindDepth(0, () -> 5, null));
        Assertions.assertEquals(0, pops[0]);

        // Faulty popAction that never decrements depth terminates cleanly at initial excess.
        int[] stuckPops = {0};
        Assertions.assertEquals(3, CrashShieldState.unwindDepth(1, () -> 4, () -> stuckPops[0]++));
        Assertions.assertEquals(3, stuckPops[0]);

        // Multi-frame pop stops immediately once depth <= savedDepth.
        depth[0] = 5;
        int[] multiPops = {0};
        Assertions.assertEquals(2, CrashShieldState.unwindDepth(1, () -> depth[0], () -> {
            depth[0] -= 2;
            multiPops[0]++;
        }));
        Assertions.assertEquals(1, depth[0]);
        Assertions.assertEquals(2, multiPops[0]);
    }

    // -------------------------------------------------------------------------
    // TaskManager
    // -------------------------------------------------------------------------

    @Test
    void taskManagerLifecycleReplaceIsolationHistoryAndRpcs() throws Exception {
        MindContext ctx = MindContext.get();
        List<String> events = new CopyOnWriteArrayList<>();
        ctx.setEventSink((topic, severity, data) -> {
            if ("task".equals(topic)) {
                events.add(JsonUtil.getString(data, "event", "") + ":" + JsonUtil.getString(data, "id", ""));
            }
        });

        TaskManager tm = new TaskManager(ctx, 2, true);
        StubTask t1 = new StubTask("t1", "walk", 2, false);
        StubTask t2 = new StubTask("t2", "walk", 2, false);
        tm.submit(t1, true);
        tm.submit(t2, true); // replaces t1 of same type

        Assertions.assertEquals(MindTask.Status.CANCELLED, t1.status());
        Assertions.assertEquals(1, tm.activeCount());

        // Tick t2 to completion.
        tm.tick(null);
        tm.tick(null);
        Assertions.assertEquals(MindTask.Status.SUCCEEDED, t2.status());
        Assertions.assertEquals(0, tm.activeCount());
        Assertions.assertTrue(events.contains("start:t2"));
        Assertions.assertTrue(events.contains("finish:t2"));

        // Throwing task is isolated and does not block sibling tasks.
        StubTask boom = new StubTask("boom", "danger", 1, true);
        StubTask healthy = new StubTask("ok1", "safe", 1, false);
        tm.submit(boom);
        tm.submit(healthy);
        tm.tick(null);
        Assertions.assertEquals(MindTask.Status.FAILED, tm.get("boom").orElseThrow().status());
        Assertions.assertEquals(MindTask.Status.SUCCEEDED, tm.get("ok1").orElseThrow().status());

        // History bounded to 2.
        Assertions.assertEquals(2, tm.historyCount());

        JsonObject listRes = ctx.getRpc("task.list").orElseThrow().handle(new JsonObject());
        Assertions.assertEquals(2, listRes.get("count").getAsInt());

        StubTask longTask = new StubTask("long", "stay", 50, false);
        tm.submit(longTask);
        JsonObject cancelParams = new JsonObject();
        cancelParams.addProperty("id", "long");
        JsonObject cancelRes = ctx.getRpc("task.cancel").orElseThrow().handle(cancelParams);
        Assertions.assertTrue(cancelRes.get("cancelled").getAsBoolean());

        JsonObject clrRes = ctx.getRpc("task.clear_history").orElseThrow().handle(new JsonObject());
        Assertions.assertTrue(clrRes.get("cleared").getAsInt() >= 1);
    }

    // -------------------------------------------------------------------------
    // MacroScriptRunner
    // -------------------------------------------------------------------------

    @Test
    void macroScriptRunnerInterpolatesLoopsRetriesSkipsAndWaits() throws Exception {
        MindContext ctx = MindContext.get();
        TaskManager tm = new TaskManager(ctx, 50, true);
        MacroScriptRunner runner = new MacroScriptRunner(ctx, true);

        // Pure helper interpolation tests.
        Map<String, JsonElement> vars = new HashMap<>();
        JsonObject nested = new JsonObject();
        nested.addProperty("count", 42);
        vars.put("item", JsonParser.parseString("\"minecraft:diamond\""));
        vars.put("prev", nested);

        JsonElement exactNum = MacroScriptRunner.interpolate(JsonParser.parseString("\"${prev.count}\""), vars);
        Assertions.assertTrue(exactNum.getAsJsonPrimitive().isNumber());
        Assertions.assertEquals(42, exactNum.getAsInt());
        Assertions.assertEquals("give minecraft:diamond 42",
                MacroScriptRunner.interpolateString("give ${item} ${prev.count}", vars));

        // Pure condition checks safe with mc == null.
        JsonObject varCond = JsonParser.parseString(
                "{\"type\":\"var_equals\",\"var\":\"prev.count\",\"equals\":42}").getAsJsonObject();
        Assertions.assertTrue(MacroScriptRunner.evaluateCondition(varCond, null, ctx, vars));
        JsonObject screenCond = JsonParser.parseString("{\"type\":\"screen_open\"}").getAsJsonObject();
        Assertions.assertFalse(MacroScriptRunner.evaluateCondition(screenCond, null, ctx, vars));

        // Live macro execution: saveAs, repeat, retry, onError=skip, waitTicks.
        AtomicInteger flakyAttempts = new AtomicInteger();
        List<String> calls = new CopyOnWriteArrayList<>();
        ctx.registerRpc("demo.init", params -> {
            calls.add("init:" + JsonUtil.getString(params, "who", ""));
            JsonObject o = JsonUtil.ok();
            o.addProperty("tag", "alpha");
            return o;
        });
        ctx.registerRpc("demo.flaky", params -> {
            int n = flakyAttempts.incrementAndGet();
            calls.add("flaky:" + n);
            if (n < 2) {
                return JsonUtil.err("transient");
            }
            return JsonUtil.ok();
        });
        ctx.registerRpc("demo.skip_me", params -> {
            calls.add("skip_me");
            return JsonUtil.err("ignored");
        });
        ctx.registerRpc("demo.loop", params -> {
            calls.add("loop:" + JsonUtil.getString(params, "tag", "") + ":" + JsonUtil.getInt(params, "idx", -1));
            return JsonUtil.ok();
        });

        String scriptJson = """
                {
                  "name": "verify-macro",
                  "vars": { "who": "tester" },
                  "steps": [
                    { "name": "init", "method": "demo.init", "params": { "who": "${who}" }, "saveAs": "initOut", "waitTicks": 1 },
                    { "name": "flaky", "method": "demo.flaky", "onError": "retry", "retry": 2 },
                    { "name": "skip", "method": "demo.skip_me", "onError": "skip" },
                    {
                      "repeat": 2,
                      "steps": [
                        { "name": "loop", "method": "demo.loop", "params": { "tag": "${initOut.tag}", "idx": "${_stepIndex}" } }
                      ]
                    }
                  ]
                }
                """;
        JsonObject runRes = ctx.getRpc("macro.run").orElseThrow()
                .handle(JsonParser.parseString(scriptJson).getAsJsonObject());
        Assertions.assertTrue(runRes.get("ok").getAsBoolean());
        String macroId = runRes.get("id").getAsString();

        for (int i = 0; i < 30; i++) {
            tm.tick(null);
            if (tm.get(macroId).orElseThrow().isDone()) {
                break;
            }
        }
        MindTask done = tm.get(macroId).orElseThrow();
        Assertions.assertEquals(MindTask.Status.SUCCEEDED, done.status(), done.errorMessage());
        Assertions.assertEquals(5, done.resultJson().get("executedSteps").getAsInt());
        Assertions.assertEquals(4, done.resultJson().get("succeededSteps").getAsInt());
        Assertions.assertEquals(1, done.resultJson().get("skippedSteps").getAsInt());
        Assertions.assertTrue(calls.contains("init:tester"));
        Assertions.assertTrue(calls.contains("flaky:2"));
        Assertions.assertTrue(calls.contains("skip_me"));
        Assertions.assertTrue(calls.stream().anyMatch(c -> c.startsWith("loop:alpha:")));

        JsonObject statusParams = new JsonObject();
        statusParams.addProperty("id", macroId);
        JsonObject st = ctx.getRpc("macro.status").orElseThrow().handle(statusParams);
        Assertions.assertTrue(st.get("ok").getAsBoolean());
        Assertions.assertEquals("SUCCEEDED", st.getAsJsonObject("task").get("status").getAsString());

        // Validation error on empty steps.
        Assertions.assertThrows(IllegalArgumentException.class,
                () -> MacroScriptRunner.parseScript(JsonParser.parseString("{\"steps\":[]}").getAsJsonObject()));
        Assertions.assertNotNull(runner);
    }

    // -------------------------------------------------------------------------
    // WorldSessionController (pure static helpers & RPC registration)
    // -------------------------------------------------------------------------

    @Test
    void worldSessionControllerValidatesSavesCommandsFillsAndRegistersRpcs(@TempDir Path tempDir) throws Exception {
        MindContext ctx = MindContext.get();
        MindMainThreadExecutor exec = new MindMainThreadExecutor(Runnable::run, () -> true, 1000L);
        new WorldSessionController(ctx, exec, true);

        for (String method : List.of(
                "world.status", "world.list_saves", "world.open", "world.create_flat",
                "world.join_server", "world.disconnect", "world.command", "world.set_state",
                "world.reset_arena", "world.respawn", "world.dismiss_pause")) {
            Assertions.assertTrue(ctx.getRpc(method).isPresent(), "Missing RPC: " + method);
        }

        // Safe world name validation.
        Assertions.assertEquals("qa_arena", WorldSessionController.validateWorldName("  qa_arena  "));
        Assertions.assertNull(WorldSessionController.validateWorldName("../escape"));
        Assertions.assertNull(WorldSessionController.validateWorldName("a/b"));
        Assertions.assertNull(WorldSessionController.validateWorldName("CON"));
        Assertions.assertNull(WorldSessionController.validateWorldName("bad."));

        // Command sanitization.
        Assertions.assertEquals("say hi", WorldSessionController.sanitizeCommand("///say hi"));
        Assertions.assertNull(WorldSessionController.sanitizeCommand("line1\nline2"));
        Assertions.assertNull(WorldSessionController.sanitizeCommand("   /  "));

        // Preset normalization & server address extraction.
        Assertions.assertEquals("flat", WorldSessionController.normalizePresetName("superflat"));
        Assertions.assertEquals("flat_all_dimensions", WorldSessionController.normalizePresetName("test"));
        JsonObject addrParams = JsonParser.parseString("{\"host\":\"127.0.0.1\",\"port\":25565}").getAsJsonObject();
        Assertions.assertEquals("127.0.0.1:25565", WorldSessionController.extractServerAddress(addrParams));

        // Save listing.
        Path saveA = tempDir.resolve("world_a");
        Path saveB = tempDir.resolve("world_b");
        Files.createDirectories(saveA);
        Files.createDirectories(saveB);
        Files.writeString(saveA.resolve("level.dat"), "stub");
        List<WorldSessionController.SaveEntry> saves = WorldSessionController.listSavesInDirectory(tempDir);
        Assertions.assertEquals(2, saves.size());
        Assertions.assertTrue(saves.stream().anyMatch(s -> s.name().equals("world_a") && s.hasLevelDat()));
        Assertions.assertTrue(saves.stream().anyMatch(s -> s.name().equals("world_b") && !s.hasLevelDat()));

        // Chunked fill planning stays within vanilla volume limit.
        List<String> fills = WorldSessionController.planChunkedFillCommands(0, 0, 0, 99, 9, 99, "minecraft:stone", 32_000);
        Assertions.assertTrue(fills.size() >= 4, "Expected chunked fill split for 100k blocks");
        List<String> arena = WorldSessionController.planArenaFillCommands(
                0, -60, 0, 31, 31, 4, "minecraft:smooth_stone", null, 0, "minecraft:air", "minecraft:glass", 32_000);
        Assertions.assertTrue(arena.stream().anyMatch(c -> c.contains("minecraft:smooth_stone")));
        Assertions.assertTrue(arena.stream().anyMatch(c -> c.contains("minecraft:glass")));

        // buildSetStateCommands validation.
        JsonObject stateParams = JsonParser.parseString(
                "{\"gameMode\":\"creative\",\"time\":\"noon\",\"weather\":\"clear\",\"tp\":[10,64,-5,90,0]}"
        ).getAsJsonObject();
        List<String> cmds = WorldSessionController.buildSetStateCommands(stateParams);
        Assertions.assertTrue(cmds.contains("gamemode creative @s"));
        Assertions.assertTrue(cmds.contains("time set noon"));
        Assertions.assertTrue(cmds.contains("weather clear"));
        Assertions.assertTrue(cmds.stream().anyMatch(c -> c.startsWith("tp @s 10.0000 64.0000 -5.0000")));
        Assertions.assertThrows(IllegalArgumentException.class, () -> WorldSessionController.buildSetStateCommands(
                JsonParser.parseString("{\"gameMode\":\"godmode\"}").getAsJsonObject()));
    }

    private static final class StubTask implements MindTask {
        private final String id;
        private final String type;
        private final int maxTicks;
        private final boolean throwOnTick;
        private int ticks;
        private final AtomicBoolean cancelled = new AtomicBoolean(false);
        private volatile Status status = Status.PENDING;
        private String error = "";

        StubTask(String id, String type, int maxTicks, boolean throwOnTick) {
            this.id = id;
            this.type = type;
            this.maxTicks = maxTicks;
            this.throwOnTick = throwOnTick;
        }

        @Override
        public String id() {
            return id;
        }

        @Override
        public String type() {
            return type;
        }

        @Override
        public Status status() {
            return status;
        }

        @Override
        public double progress() {
            return maxTicks <= 0 ? 1.0 : Math.min(1.0, (double) ticks / maxTicks);
        }

        @Override
        public void tick(Minecraft mc) {
            if (cancelled.get()) {
                status = Status.CANCELLED;
                return;
            }
            status = Status.RUNNING;
            if (throwOnTick) {
                throw new IllegalStateException("task boom");
            }
            ticks++;
            if (ticks >= maxTicks) {
                status = Status.SUCCEEDED;
            }
        }

        @Override
        public void cancel() {
            cancelled.set(true);
            if (!isDone()) {
                status = Status.CANCELLED;
                error = "cancelled";
            }
        }

        @Override
        public String errorMessage() {
            return error;
        }

        @Override
        public JsonObject resultJson() {
            JsonObject o = new JsonObject();
            o.addProperty("ticks", ticks);
            return o;
        }
    }
}
