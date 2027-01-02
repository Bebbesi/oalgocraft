package com.oalgocraft.mind.bridge;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindEvent;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler;
import com.oalgocraft.mind.core.MindMainThreadExecutor;
import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executor;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import java.util.regex.Pattern;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

/**
 * Comprehensive contract, concurrency, backpressure, and parity tests for Wave 13 Track 3
 * bridge / JSON-RPC / SSE / NDJSON / main-thread executor optimizations.
 */
class BridgeRpcOptTest {
    private static final String TEST_TOKEN = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
    private static final Gson GSON_NULLS = new GsonBuilder()
            .disableHtmlEscaping()
            .serializeNulls()
            .create();
    private static final Gson GSON_NO_NULLS = new GsonBuilder()
            .disableHtmlEscaping()
            .create();
    private static final Pattern ORIG_HOST_REGEX = Pattern.compile(
            "^(?:127\\.0\\.0\\.1|localhost|\\[::1\\])(?::\\d{1,5})?$",
            Pattern.CASE_INSENSITIVE
    );

    @BeforeEach
    void setUp() {
        MindContext.get().resetForTests();
    }

    @AfterEach
    void tearDown() {
        MindContext.get().resetForTests();
    }

    @Test
    void streamingJsonAndSseFrameMatchGsonByteForByte() {
        JsonObject complex = new JsonObject();
        complex.addProperty("ascii", "hello world 123");
        complex.addProperty("escapes", "quote\" slash\\ tab\t nl\n cr\r bs\b ff\f nul\u0000 ctrl\u001f");
        complex.addProperty("htmlChars", "<div class='x'>a & b = c</div>");
        complex.addProperty("lineSep", "a\u2028b\u2029c");
        complex.addProperty("italian", "Ciao Azy! È tutto pronto: caffè, città, più, perché, così.");
        complex.addProperty("cjkEmoji", "日本語テスト 😀🚀✨");
        complex.addProperty("unpairedHigh", "x\uD83Dy");
        complex.addProperty("unpairedLow", "x\uDE00y");
        complex.addProperty("intVal", -42);
        complex.addProperty("longVal", 9_000_000_000_123L);
        complex.addProperty("doubleVal", 3.1415926535);
        complex.addProperty("floatVal", 0.25f);
        complex.addProperty("boolTrue", true);
        complex.addProperty("boolFalse", false);
        complex.add("nullField", JsonNull.INSTANCE);

        JsonArray arr = new JsonArray();
        arr.add(1);
        arr.add("two");
        arr.add(JsonNull.INSTANCE);
        arr.add(true);
        arr.add(JsonParser.parseString("{\"lazyNum\":12345678901234567890,\"neg\":-0.5e2}"));
        complex.add("arr", arr);
        complex.add("emptyObj", new JsonObject());
        complex.add("emptyArr", new JsonArray());

        // Exact string parity with serializeNulls = true and false.
        Assertions.assertEquals(
                GSON_NULLS.toJson(complex),
                JsonRpcDispatcher.toJsonString(complex, true)
        );
        Assertions.assertEquals(
                GSON_NO_NULLS.toJson(complex),
                JsonRpcDispatcher.toJsonString(complex, false)
        );

        // Exact UTF-8 byte parity including multi-byte, 4-byte emoji, and unpaired surrogates.
        Assertions.assertArrayEquals(
                GSON_NULLS.toJson(complex).getBytes(StandardCharsets.UTF_8),
                JsonRpcDispatcher.toUtf8Bytes(complex, true)
        );
        Assertions.assertArrayEquals(
                GSON_NO_NULLS.toJson(complex).getBytes(StandardCharsets.UTF_8),
                JsonRpcDispatcher.toUtf8Bytes(complex, false)
        );

        // SSE frame byte-for-byte parity for both clean and control-char topic names.
        MindEvent evClean = new MindEvent(42L, 1_700_000_000_000L, "companion.pov_frame", "INFO", complex);
        String expectedClean = "id: 42\nevent: companion.pov_frame\ndata: "
                + GSON_NO_NULLS.toJson(evClean.toJson()) + "\n\n";
        Assertions.assertArrayEquals(
                expectedClean.getBytes(StandardCharsets.UTF_8),
                SseStreamHandler.formatSseFrame(evClean)
        );

        MindEvent evDirty = new MindEvent(7L, 999L, "bad\r\ntopic\0x", "WARN", new JsonObject());
        String expectedDirty = "id: 7\nevent: bad__topic_x\ndata: "
                + GSON_NO_NULLS.toJson(evDirty.toJson()) + "\n\n";
        Assertions.assertArrayEquals(
                expectedDirty.getBytes(StandardCharsets.UTF_8),
                SseStreamHandler.formatSseFrame(evDirty)
        );
    }

    @Test
    void jsonRpcDispatcherStreamingMatchesDomContractsAndProtectsCallerParams() {
        MindContext ctx = MindContext.get();
        JsonRpcDispatcher dispatcher = new JsonRpcDispatcher(ctx);
        ctx.registerRpc("mutator.echo", params -> {
            params.addProperty("mutated", true);
            JsonObject out = JsonUtil.ok();
            out.addProperty("got", JsonUtil.getString(params, "k", ""));
            return out;
        });
        ctx.registerRpc("null.ret", params -> null);
        ctx.registerRpc("app.fail", params -> JsonUtil.err("E_FAIL", "soft fail"));
        ctx.registerRpc("bad.param", params -> {
            throw new JsonRpcDispatcher.InvalidParamsException("nope");
        });

        // Trailing tokens strictly rejected.
        JsonObject trail = JsonParser.parseString(
                dispatcher.dispatch("{\"method\":\"null.ret\"} extra")).getAsJsonObject();
        Assertions.assertEquals(JsonRpcDispatcher.ERR_PARSE, trail.getAsJsonObject("error").get("code").getAsInt());

        // Null handler return synthesizes {"ok":true}.
        JsonObject nullRet = JsonParser.parseString(
                dispatcher.dispatch("{\"jsonrpc\":\"2.0\",\"id\":\"n1\",\"method\":\"null.ret\"}")).getAsJsonObject();
        Assertions.assertEquals("n1", nullRet.get("id").getAsString());
        Assertions.assertTrue(nullRet.getAsJsonObject("result").get("ok").getAsBoolean());

        // InvalidParamsException -> -32602.
        JsonObject badParam = JsonParser.parseString(
                dispatcher.dispatch("{\"jsonrpc\":\"2.0\",\"id\":9,\"method\":\"bad.param\"}")).getAsJsonObject();
        Assertions.assertEquals(JsonRpcDispatcher.ERR_INVALID_PARAMS,
                badParam.getAsJsonObject("error").get("code").getAsInt());

        // App failure records appFailures counter while returning result envelope.
        JsonObject softFail = JsonParser.parseString(
                dispatcher.dispatch("{\"jsonrpc\":\"2.0\",\"id\":10,\"method\":\"app.fail\"}")).getAsJsonObject();
        Assertions.assertFalse(softFail.getAsJsonObject("result").get("ok").getAsBoolean());
        Assertions.assertEquals(1L, dispatcher.statsJson()
                .getAsJsonObject("methods").getAsJsonObject("app.fail").get("appFailures").getAsLong());

        // Direct dispatchObject / invoke must NOT mutate caller's JsonObject params.
        JsonObject callerParams = new JsonObject();
        callerParams.addProperty("k", "v");
        JsonObject req = new JsonObject();
        req.addProperty("jsonrpc", "2.0");
        req.addProperty("id", 5);
        req.addProperty("method", "mutator.echo");
        req.add("params", callerParams);
        JsonObject resp = dispatcher.dispatchObject(req);
        Assertions.assertEquals("v", resp.getAsJsonObject("result").get("got").getAsString());
        Assertions.assertFalse(callerParams.has("mutated"), "dispatchObject must protect caller params from mutation");

        // Notification-only batch returns "[]" on dispatch and EMPTY_ARRAY_BYTES on dispatchToUtf8Bytes.
        String notifyBatch = "[{\"jsonrpc\":\"2.0\",\"method\":\"null.ret\"}]";
        Assertions.assertEquals("[]", dispatcher.dispatch(notifyBatch));
        Assertions.assertArrayEquals(
                "[]".getBytes(StandardCharsets.UTF_8),
                dispatcher.dispatchToUtf8Bytes(notifyBatch)
        );
    }

    @Test
    void eventBusLockFreeRecentAndMultiProducerBurstBackpressure() throws Exception {
        MindContext ctx = MindContext.get();
        // Non-power-of-two capacity exercises logical bound vs power-of-two backing array.
        try (EventBusStream bus = new EventBusStream(7, 8, ctx)) {
            for (int i = 1; i <= 10; i++) {
                JsonObject d = new JsonObject();
                d.addProperty("n", i);
                bus.publishOwned("TopicA", "info", d);
            }
            Assertions.assertEquals(10L, bus.latestSeq());
            Assertions.assertEquals(4L, bus.oldestSeq());
            Assertions.assertEquals(7, bus.size());
            Assertions.assertEquals(3L, bus.totalEvicted());
            Assertions.assertEquals(List.of(8L, 9L, 10L),
                    bus.recent(7L, Set.of("topica"), 10).stream().map(MindEvent::seq).toList());

            bus.clear();
            Assertions.assertEquals(0, bus.size());
            Assertions.assertEquals(0L, bus.oldestSeq());
            Assertions.assertEquals(10L, bus.latestSeq());
            Assertions.assertTrue(bus.recent(0L, null, 10).isEmpty());
        }

        // Concurrent 8-producer burst + 4 lock-free readers + fast & slow subscribers.
        try (EventBusStream bus = new EventBusStream(512, 16, ctx)) {
            AtomicLong fastReceived = new AtomicLong();
            AtomicLong fastLastSeq = new AtomicLong();
            AtomicInteger fastOrderViolations = new AtomicInteger();
            CountDownLatch slowEntered = new CountDownLatch(1);
            CountDownLatch slowRelease = new CountDownLatch(1);

            AutoCloseable fastSub = bus.subscribe(Set.of("burst"), 1024, ev -> {
                long prev = fastLastSeq.getAndSet(ev.seq());
                if (ev.seq() <= prev) {
                    fastOrderViolations.incrementAndGet();
                }
                fastReceived.incrementAndGet();
            });
            AutoCloseable slowSub = bus.subscribe(Set.of("burst"), 4, ev -> {
                slowEntered.countDown();
                try {
                    slowRelease.await(5, TimeUnit.SECONDS);
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                }
            });

            int publishers = 8;
            int perPublisher = 500;
            ExecutorService pool = Executors.newFixedThreadPool(publishers + 4);
            CountDownLatch startLatch = new CountDownLatch(1);
            CountDownLatch donePublishers = new CountDownLatch(publishers);
            List<Throwable> readerErrors = new CopyOnWriteArrayList<>();

            try {
                for (int r = 0; r < 4; r++) {
                    pool.submit(() -> {
                        try {
                            startLatch.await();
                            while (donePublishers.getCount() > 0) {
                                List<MindEvent> tail = bus.recent(0L, Set.of("burst"), 32);
                                long prev = 0L;
                                for (MindEvent e : tail) {
                                    if (e.seq() <= prev) {
                                        throw new AssertionError("Non-ascending seq in lock-free recent()");
                                    }
                                    prev = e.seq();
                                }
                                Assertions.assertTrue(bus.size() <= 512);
                            }
                        } catch (Throwable t) {
                            readerErrors.add(t);
                        }
                    });
                }
                for (int p = 0; p < publishers; p++) {
                    final int pid = p;
                    pool.submit(() -> {
                        try {
                            startLatch.await();
                            for (int i = 0; i < perPublisher; i++) {
                                JsonObject data = new JsonObject();
                                data.addProperty("p", pid);
                                data.addProperty("i", i);
                                bus.publishOwned("burst", "INFO", data);
                            }
                        } catch (Throwable t) {
                            readerErrors.add(t);
                        } finally {
                            donePublishers.countDown();
                        }
                    });
                }

                startLatch.countDown();
                Assertions.assertTrue(donePublishers.await(10, TimeUnit.SECONDS));
                Assertions.assertTrue(slowEntered.await(5, TimeUnit.SECONDS));
                slowRelease.countDown();

                long deadline = System.currentTimeMillis() + 5000L;
                while (fastLastSeq.get() < (long) publishers * perPublisher && System.currentTimeMillis() < deadline) {
                    Thread.sleep(10L);
                }

                Assertions.assertTrue(readerErrors.isEmpty(), "Reader/publisher errors: " + readerErrors);
                Assertions.assertEquals((long) publishers * perPublisher, bus.latestSeq());
                Assertions.assertEquals((long) publishers * perPublisher, bus.totalPublished());
                Assertions.assertEquals(512, bus.size());
                Assertions.assertEquals(0, fastOrderViolations.get());
                Assertions.assertTrue(bus.totalSubscriberDrops() > 0L,
                        "Expected slow subscriber backpressure drops");
            } finally {
                fastSub.close();
                slowSub.close();
                pool.shutdownNow();
            }
            Assertions.assertEquals(0, bus.subscriberCount());
        }
    }

    @Test
    void httpApiServerFastValidatorsHealthAndOversizedBodyRejection() throws Exception {
        // Host header parity with original regex across 20 cases.
        List<String> hostCases = List.of(
                "127.0.0.1", "127.0.0.1:28765", " 127.0.0.1:80 ",
                "localhost", "LOCALHOST:8080", "LocalHost:1",
                "[::1]", "[::1]:28765", "[::1]:65535",
                "", "   ", "127.0.0.2", "localhost:", "localhost:123456",
                "localhost:abc", "evil.com", "127.0.0.1.evil.com",
                "localhost.evil.com", "[::1]extra", "0.0.0.0:28765"
        );
        for (String h : hostCases) {
            boolean expected = ORIG_HOST_REGEX.matcher(h.trim()).matches();
            Assertions.assertEquals(expected, HttpApiServer.isLoopbackHostHeader(h),
                    "Host validation mismatch for: '" + h + "'");
        }

        // Traversal check parity.
        Assertions.assertTrue(HttpApiServer.containsTraversal("/console/../health"));
        Assertions.assertTrue(HttpApiServer.containsTraversal("/console/%2e%2e/health"));
        Assertions.assertTrue(HttpApiServer.containsTraversal("/console/%2E/x"));
        Assertions.assertTrue(HttpApiServer.containsTraversal("/a%2fb"));
        Assertions.assertTrue(HttpApiServer.containsTraversal("/a%5Cb"));
        Assertions.assertTrue(HttpApiServer.containsTraversal("/a\\b"));
        Assertions.assertTrue(HttpApiServer.containsTraversal("/a\0b"));
        Assertions.assertTrue(HttpApiServer.containsTraversal("/a%00b"));
        Assertions.assertFalse(HttpApiServer.containsTraversal("/console/index.html"));
        Assertions.assertFalse(HttpApiServer.containsTraversal("/rpc"));

        MindContext ctx = MindContext.get();
        new JsonRpcDispatcher(ctx);
        ctx.registerRpc("fast.echo", params -> {
            JsonObject out = JsonUtil.ok();
            out.addProperty("n", JsonUtil.getInt(params, "n", 0));
            return out;
        });

        try (HttpApiServer server = new HttpApiServer(0, TEST_TOKEN, "oalgomind", "1.0.0-mc26.4")) {
            server.start();
            HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).build();
            String base = "http://127.0.0.1:" + server.port();

            // Streaming /health JSON contract.
            HttpResponse<String> health = client.send(
                    HttpRequest.newBuilder(URI.create(base + "/health")).GET().build(),
                    HttpResponse.BodyHandlers.ofString());
            Assertions.assertEquals(200, health.statusCode());
            JsonObject hj = JsonParser.parseString(health.body()).getAsJsonObject();
            Assertions.assertTrue(hj.get("ok").getAsBoolean());
            Assertions.assertEquals("oalgomind", hj.get("mod").getAsString());
            Assertions.assertEquals("1.0.0-mc26.4", hj.get("version").getAsString());
            Assertions.assertTrue(hj.get("pid").getAsLong() > 0L);

            // Direct UTF-8 streaming /rpc path.
            HttpResponse<String> rpc = client.send(
                    HttpRequest.newBuilder(URI.create(base + "/rpc"))
                            .header("Authorization", "Bearer " + TEST_TOKEN)
                            .POST(HttpRequest.BodyPublishers.ofString(
                                    "{\"jsonrpc\":\"2.0\",\"id\":77,\"method\":\"fast.echo\",\"params\":{\"n\":123}}"))
                            .build(),
                    HttpResponse.BodyHandlers.ofString());
            Assertions.assertEquals(200, rpc.statusCode());
            JsonObject rj = JsonParser.parseString(rpc.body()).getAsJsonObject();
            Assertions.assertEquals(77, rj.get("id").getAsInt());
            Assertions.assertEquals(123, rj.getAsJsonObject("result").get("n").getAsInt());
            Assertions.assertEquals(1L, server.rpcCount());

            // /rpc/methods fallback streaming.
            HttpResponse<String> methodsResp = client.send(
                    HttpRequest.newBuilder(URI.create(base + "/rpc/methods"))
                            .header("Authorization", "Bearer " + TEST_TOKEN)
                            .GET()
                            .build(),
                    HttpResponse.BodyHandlers.ofString());
            Assertions.assertEquals(200, methodsResp.statusCode());
            JsonObject mj = JsonParser.parseString(methodsResp.body()).getAsJsonObject();
            Assertions.assertTrue(mj.get("ok").getAsBoolean());
            Assertions.assertTrue(mj.getAsJsonArray("methods").toString().contains("fast.echo"));
        }
    }

    @Test
    void sseKeepaliveAndBurstDeliveryAndTcpPipelinedCrlf() throws Exception {
        MindContext ctx = MindContext.get();
        ctx.registerRpc("sum", params -> {
            JsonObject o = JsonUtil.ok();
            o.addProperty("s", JsonUtil.getInt(params, "a", 0) + JsonUtil.getInt(params, "b", 0));
            return o;
        });

        try (EventBusStream bus = new EventBusStream(256, 256, ctx);
             SseStreamHandler sse = new SseStreamHandler(bus, 80L, 64, null, ctx);
             HttpApiServer http = new HttpApiServer(0, TEST_TOKEN, "oalgomind", "1.0.0-mc26.4");
             TcpNdjsonServer tcp = new TcpNdjsonServer(0, TEST_TOKEN, bus)) {
            http.start();
            tcp.start();

            // SSE keepalive + burst batch delivery.
            try (Socket raw = new Socket()) {
                raw.connect(new InetSocketAddress("127.0.0.1", http.port()), 3000);
                raw.setSoTimeout(4000);
                BufferedWriter out = new BufferedWriter(
                        new OutputStreamWriter(raw.getOutputStream(), StandardCharsets.UTF_8));
                out.write("GET /events?topics=chat&token=" + TEST_TOKEN + " HTTP/1.1\r\n");
                out.write("Host: 127.0.0.1:" + http.port() + "\r\n\r\n");
                out.flush();

                BufferedReader in = new BufferedReader(
                        new InputStreamReader(raw.getInputStream(), StandardCharsets.UTF_8));
                String status = in.readLine();
                Assertions.assertNotNull(status);
                Assertions.assertTrue(status.contains("200"));
                String line;
                while ((line = in.readLine()) != null && !line.isEmpty()) {
                    // skip headers
                }

                // Wait for ": connected" and then ": keepalive" within 1s.
                boolean sawKeepalive = false;
                long deadline = System.currentTimeMillis() + 2000L;
                while (System.currentTimeMillis() < deadline) {
                    String l = in.readLine();
                    if (l != null && l.contains(": keepalive")) {
                        sawKeepalive = true;
                        break;
                    }
                }
                Assertions.assertTrue(sawKeepalive, "Expected SSE keepalive frame");

                // Publish a burst of 20 chat events and confirm all 20 arrive in order.
                for (int i = 1; i <= 20; i++) {
                    JsonObject d = new JsonObject();
                    d.addProperty("idx", i);
                    bus.publishOwned("chat", "INFO", d);
                }
                int received = 0;
                long lastSeq = 0L;
                deadline = System.currentTimeMillis() + 4000L;
                while (received < 20 && System.currentTimeMillis() < deadline) {
                    String l = in.readLine();
                    if (l != null && l.startsWith("data:")) {
                        JsonObject ev = JsonParser.parseString(l.substring(5).trim()).getAsJsonObject();
                        long seq = ev.get("seq").getAsLong();
                        Assertions.assertTrue(seq > lastSeq);
                        lastSeq = seq;
                        received++;
                    }
                }
                Assertions.assertEquals(20, received);
            }

            // TCP NDJSON pipelined CRLF requests + batch subscribe ordering.
            try (Socket s = new Socket("127.0.0.1", tcp.port())) {
                s.setSoTimeout(3000);
                BufferedWriter w = new BufferedWriter(
                        new OutputStreamWriter(s.getOutputStream(), StandardCharsets.UTF_8));
                BufferedReader r = new BufferedReader(
                        new InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8));

                // Send 3 pipelined CRLF frames in a single write.
                w.write("{\"token\":\"" + TEST_TOKEN + "\"}\r\n"
                        + "{\"cmd\":\"sum\",\"id\":1,\"args\":{\"a\":10,\"b\":32}}\r\n"
                        + "[{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"subscribe\",\"params\":{\"topics\":[\"chat\"],\"since\":18}}]\r\n");
                w.flush();

                JsonObject r1 = JsonParser.parseString(r.readLine()).getAsJsonObject();
                Assertions.assertTrue(r1.get("authenticated").getAsBoolean());
                JsonObject r2 = JsonParser.parseString(r.readLine()).getAsJsonObject();
                Assertions.assertEquals(42, r2.get("s").getAsInt());
                // Batch subscribe response MUST arrive BEFORE deferred replay events!
                JsonArray r3 = JsonParser.parseString(r.readLine()).getAsJsonArray();
                Assertions.assertTrue(r3.get(0).getAsJsonObject().getAsJsonObject("result")
                        .get("subscribed").getAsBoolean());
                JsonObject ev19 = JsonParser.parseString(r.readLine()).getAsJsonObject();
                Assertions.assertEquals("event", ev19.get("type").getAsString());
                Assertions.assertEquals(19L, ev19.get("seq").getAsLong());
            }
        }
    }

    @Test
    void mindMainThreadExecutorBurstCoalescingFairnessAndShutdown() throws Exception {
        ExecutorService singleMain = Executors.newSingleThreadExecutor(r -> new Thread(r, "sim-mc-main"));
        AtomicReference<Thread> mainThreadRef = new AtomicReference<>();
        AtomicInteger dispatchWakeups = new AtomicInteger();
        Executor countingDispatcher = r -> {
            dispatchWakeups.incrementAndGet();
            singleMain.execute(r);
        };

        try {
            singleMain.submit(() -> mainThreadRef.set(Thread.currentThread())).get(5, TimeUnit.SECONDS);
            MindMainThreadExecutor exec = new MindMainThreadExecutor(
                    countingDispatcher,
                    () -> Thread.currentThread() == mainThreadRef.get(),
                    2_000L
            );

            // Burst test: 16 concurrent callers x 500 RPCs = 8,000 tasks across slice boundary (256).
            int threads = 16;
            int perThread = 500;
            int total = threads * perThread;
            ExecutorService callers = Executors.newFixedThreadPool(threads);
            CountDownLatch gate = new CountDownLatch(1);
            AtomicInteger executedOnMain = new AtomicInteger();
            List<CompletableFuture<Integer>> futures = new CopyOnWriteArrayList<>();

            try {
                List<CompletableFuture<Void>> workers = new ArrayList<>();
                for (int t = 0; t < threads; t++) {
                    final int tid = t;
                    workers.add(CompletableFuture.runAsync(() -> {
                        try {
                            gate.await();
                        } catch (InterruptedException e) {
                            Thread.currentThread().interrupt();
                            return;
                        }
                        for (int i = 0; i < perThread; i++) {
                            final int expected = tid * 1000 + i;
                            futures.add(exec.submit(() -> {
                                Assertions.assertEquals(mainThreadRef.get(), Thread.currentThread());
                                executedOnMain.incrementAndGet();
                                return expected;
                            }));
                        }
                    }, callers));
                }
                gate.countDown();
                CompletableFuture.allOf(workers.toArray(new CompletableFuture[0])).get(10, TimeUnit.SECONDS);
                CompletableFuture.allOf(futures.toArray(new CompletableFuture[0])).get(10, TimeUnit.SECONDS);

                Assertions.assertEquals(total, executedOnMain.get());
                Assertions.assertEquals(0, exec.pendingCount());
                // Coalescing should invoke the underlying executor far fewer times than total tasks.
                Assertions.assertTrue(dispatchWakeups.get() < total,
                        "Expected coalesced handoff wakeups < " + total + ", got " + dispatchWakeups.get());
            } finally {
                callers.shutdownNow();
            }

            // Timeout cancellation decrements pendingCount promptly.
            CountDownLatch block = new CountDownLatch(1);
            Assertions.assertThrows(TimeoutException.class, () -> exec.call(() -> {
                block.await(5, TimeUnit.SECONDS);
                return "late";
            }, 80L));
            Assertions.assertEquals(0, exec.pendingCount());
            block.countDown();

            // Wait briefly for blocked task to exit before testing shutdown.
            exec.call(() -> "synced");
            Assertions.assertEquals(0, exec.pendingCount());

            // Shutdown cancels queued + active futures.
            CountDownLatch activeStarted = new CountDownLatch(1);
            CountDownLatch activeRelease = new CountDownLatch(1);
            CompletableFuture<String> activeF = exec.submit(() -> {
                activeStarted.countDown();
                activeRelease.await(5, TimeUnit.SECONDS);
                return "active";
            });
            Assertions.assertTrue(activeStarted.await(3, TimeUnit.SECONDS));
            CompletableFuture<String> queuedF = exec.submit(() -> "queued");
            exec.shutdown();
            Assertions.assertTrue(activeF.isCancelled());
            Assertions.assertTrue(queuedF.isCancelled());
            Assertions.assertEquals(0, exec.pendingCount());
            activeRelease.countDown();

            // Failing underlying dispatcher immediately fails submitted future instead of hanging.
            MindMainThreadExecutor broken = new MindMainThreadExecutor(
                    r -> {
                        throw new RejectedExecutionException("executor full");
                    },
                    () -> false,
                    500L
            );
            CompletableFuture<String> failF = broken.submit(() -> "never");
            Assertions.assertTrue(failF.isCompletedExceptionally());
            Assertions.assertEquals(0, broken.pendingCount());
        } finally {
            singleMain.shutdownNow();
        }
    }

    @Test
    void companionRpcHandlerPreservesAllRpcsAndZeroClientOrFbxSkinsBytecodeRefs() throws Exception {
        // Verify fast-path classification matches uppercase & whitespace inputs identically.
        Assertions.assertTrue(CompanionRpcHandler.requiresOp("debug.test_block"));
        Assertions.assertTrue(CompanionRpcHandler.requiresOp("  DEBUG.TEST_BLOCK  "));
        Assertions.assertFalse(CompanionRpcHandler.requiresOp("companion.status"));
        Assertions.assertFalse(CompanionRpcHandler.isMutating("companion.status"));
        Assertions.assertFalse(CompanionRpcHandler.isMutating("  COMPANION.STATUS "));
        Assertions.assertFalse(CompanionRpcHandler.isMutating("DEBUG.INSPECT_CROSSHAIR"));
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.mine"));
        Assertions.assertTrue(CompanionRpcHandler.allowsDestructiveRespawn("companion.recover"));
        Assertions.assertTrue(CompanionRpcHandler.allowsDestructiveRespawn(" COMPANION.RECOVER "));
        Assertions.assertFalse(CompanionRpcHandler.allowsDestructiveRespawn("companion.status"));

        // Verify full 100+ RPC catalog parity with CommandRegistry.
        MindContext ctx = MindContext.get();
        CommandRegistry registry = new CommandRegistry(ctx);
        Assertions.assertTrue(registry.listDescriptors().size() >= 100,
                "Expected >= 100 cataloged RPC methods, got " + registry.listDescriptors().size());
        Assertions.assertEquals(85, CompanionRpcHandler.ALL_METHODS.size());
        for (String method : CompanionRpcHandler.ALL_METHODS) {
            Assertions.assertTrue(registry.getDescriptor(method).isPresent(),
                    "Missing CommandRegistry descriptor: " + method);
        }

        // Bytecode audit: 0 dev/fbxskins references across all 7 target classes, and 0 net/minecraft/client
        // references in all 6 server-safe classes (MindMainThreadExecutor isolates Minecraft in ClientMinecraftBridge).
        List<String> serverSafeClasses = List.of(
                "com/oalgocraft/mind/bridge/JsonRpcDispatcher",
                "com/oalgocraft/mind/bridge/HttpApiServer",
                "com/oalgocraft/mind/bridge/TcpNdjsonServer",
                "com/oalgocraft/mind/bridge/SseStreamHandler",
                "com/oalgocraft/mind/bridge/EventBusStream",
                "com/oalgocraft/mind/companion/bridge/CompanionRpcHandler"
        );
        for (String internalName : serverSafeClasses) {
            List<String> refs = collectBytecodeTypeRefs(internalName);
            for (String ref : refs) {
                Assertions.assertFalse(ref.contains("dev/fbxskins"),
                        internalName + " must have zero dev/fbxskins bytecode refs, found: " + ref);
                Assertions.assertFalse(ref.contains("net/minecraft/client"),
                        internalName + " must have zero net/minecraft/client bytecode refs, found: " + ref);
            }
        }
        List<String> execOuterRefs = collectBytecodeTypeRefs("com/oalgocraft/mind/core/MindMainThreadExecutor");
        for (String ref : execOuterRefs) {
            Assertions.assertFalse(ref.contains("dev/fbxskins"),
                    "MindMainThreadExecutor must have zero dev/fbxskins refs, found: " + ref);
            Assertions.assertFalse(ref.contains("net/minecraft/client"),
                    "MindMainThreadExecutor outer class must isolate net/minecraft/client inside ClientMinecraftBridge, found: " + ref);
        }
    }

    @Test
    void steadyStateHotPathsZeroAllocAndStreamingBeatsGson() {
        // Measure steady-state zero-alloc hot predicates/accessors via com.sun.management.ThreadMXBean.
        var mx = java.lang.management.ManagementFactory.getThreadMXBean();
        com.sun.management.ThreadMXBean sunMx = (mx instanceof com.sun.management.ThreadMXBean s
                && s.isThreadAllocatedMemorySupported() && s.isThreadAllocatedMemoryEnabled()) ? s : null;

        // Warmup hot zero-alloc helpers.
        try (EventBusStream bus = new EventBusStream(128, 32, false)) {
            for (int i = 0; i < 64; i++) {
                JsonObject d = new JsonObject();
                d.addProperty("i", i);
                bus.publishOwned("chat", "INFO", d);
            }
            int sink = 0;
            for (int i = 0; i < 20_000; i++) {
                if (HttpApiServer.isLoopbackHostHeader("127.0.0.1:28765")) sink++;
                if (HttpApiServer.containsTraversal("/rpc/methods")) sink++;
                if (CompanionRpcHandler.requiresOp("companion.status")) sink++;
                if (CompanionRpcHandler.isMutating("companion.status")) sink++;
                if (CompanionRpcHandler.allowsDestructiveRespawn("companion.status")) sink++;
                sink += bus.size();
                sink += (int) bus.oldestSeq();
            }
            if (sunMx != null) {
                // Warm up ThreadMXBean allocation counter before timed measurement to avoid
                // one-time cold-JMX/OSR allocations on Linux CI runners.
                sunMx.getCurrentThreadAllocatedBytes();
            }
            long minAlloc = Long.MAX_VALUE;
            for (int round = 0; round < 5; round++) {
                long b0 = sunMx != null ? sunMx.getCurrentThreadAllocatedBytes() : -1L;
                for (int i = 0; i < 50_000; i++) {
                    if (HttpApiServer.isLoopbackHostHeader("127.0.0.1:28765")) sink++;
                    if (HttpApiServer.containsTraversal("/rpc/methods")) sink++;
                    if (CompanionRpcHandler.requiresOp("companion.status")) sink++;
                    if (CompanionRpcHandler.isMutating("companion.status")) sink++;
                    if (CompanionRpcHandler.allowsDestructiveRespawn("companion.status")) sink++;
                    sink += bus.size();
                    sink += (int) bus.oldestSeq();
                }
                long b1 = sunMx != null ? sunMx.getCurrentThreadAllocatedBytes() : -1L;
                if (sunMx != null) {
                    minAlloc = Math.min(minAlloc, b1 - b0);
                    if (minAlloc == 0L) {
                        break;
                    }
                }
            }
            Assertions.assertTrue(sink > 0);
            if (sunMx != null) {
                Assertions.assertEquals(0L, minAlloc,
                        "Expected 0 B steady-state allocation across 50k hot validator/bus-meta calls");
            }

            // Compare streaming JSON + SSE frame serialization against Gson baseline (alloc & ns).
            JsonObject payload = new JsonObject();
            payload.addProperty("ok", true);
            payload.addProperty("companionName", "Azy");
            payload.addProperty("uuid", "12345678-1234-1234-1234-1234567890ab");
            payload.addProperty("dimension", "minecraft:overworld");
            payload.addProperty("x", 128.5);
            payload.addProperty("y", 64.0);
            payload.addProperty("z", -42.25);
            payload.addProperty("status", "Following owner nearby");
            payload.addProperty("health", 200.0);
            payload.addProperty("mood", "happy");
            MindEvent ev = new MindEvent(1024L, 1_700_000_000_000L, "companion.status", "INFO", payload);

            // Warmup both paths.
            int lenSink = 0;
            for (int i = 0; i < 5_000; i++) {
                lenSink += GSON_NULLS.toJson(payload).getBytes(StandardCharsets.UTF_8).length;
                lenSink += JsonRpcDispatcher.toUtf8Bytes(payload, true).length;
                lenSink += ("id: " + ev.seq() + "\nevent: " + ev.topic() + "\ndata: "
                        + GSON_NO_NULLS.toJson(ev.toJson()) + "\n\n").getBytes(StandardCharsets.UTF_8).length;
                lenSink += SseStreamHandler.formatSseFrame(ev).length;
            }

            int iters = 20_000;
            long gAlloc0 = sunMx != null ? sunMx.getCurrentThreadAllocatedBytes() : 0L;
            long gT0 = System.nanoTime();
            for (int i = 0; i < iters; i++) {
                lenSink += GSON_NULLS.toJson(payload).getBytes(StandardCharsets.UTF_8).length;
            }
            long gNs = System.nanoTime() - gT0;
            long gAlloc = sunMx != null ? sunMx.getCurrentThreadAllocatedBytes() - gAlloc0 : 0L;

            long fAlloc0 = sunMx != null ? sunMx.getCurrentThreadAllocatedBytes() : 0L;
            long fT0 = System.nanoTime();
            for (int i = 0; i < iters; i++) {
                lenSink += JsonRpcDispatcher.toUtf8Bytes(payload, true).length;
            }
            long fNs = System.nanoTime() - fT0;
            long fAlloc = sunMx != null ? sunMx.getCurrentThreadAllocatedBytes() - fAlloc0 : 0L;

            long sgAlloc0 = sunMx != null ? sunMx.getCurrentThreadAllocatedBytes() : 0L;
            long sgT0 = System.nanoTime();
            for (int i = 0; i < iters; i++) {
                lenSink += ("id: " + ev.seq() + "\nevent: " + ev.topic() + "\ndata: "
                        + GSON_NO_NULLS.toJson(ev.toJson()) + "\n\n").getBytes(StandardCharsets.UTF_8).length;
            }
            long sgNs = System.nanoTime() - sgT0;
            long sgAlloc = sunMx != null ? sunMx.getCurrentThreadAllocatedBytes() - sgAlloc0 : 0L;

            long sfAlloc0 = sunMx != null ? sunMx.getCurrentThreadAllocatedBytes() : 0L;
            long sfT0 = System.nanoTime();
            for (int i = 0; i < iters; i++) {
                lenSink += SseStreamHandler.formatSseFrame(ev).length;
            }
            long sfNs = System.nanoTime() - sfT0;
            long sfAlloc = sunMx != null ? sunMx.getCurrentThreadAllocatedBytes() - sfAlloc0 : 0L;

            Assertions.assertTrue(lenSink > 0);
            if (sunMx != null) {
                Assertions.assertTrue(fAlloc < gAlloc / 2,
                        "Expected streaming JSON UTF-8 to cut allocations >50%: fast=" + fAlloc + " gson=" + gAlloc);
                Assertions.assertTrue(sfAlloc < sgAlloc / 3,
                        "Expected streaming SSE frame to cut allocations >66%: fast=" + sfAlloc + " gson=" + sgAlloc);
            }
            System.out.printf(
                    "[BridgeRpcOptBench] jsonUtf8: gson=%.1f ns (%d B) -> fast=%.1f ns (%d B) [%.2fx, -%.1f%% alloc]; "
                            + "sseFrame: gson=%.1f ns (%d B) -> fast=%.1f ns (%d B) [%.2fx, -%.1f%% alloc]%n",
                    (double) gNs / iters, gAlloc / iters,
                    (double) fNs / iters, fAlloc / iters,
                    (double) gNs / Math.max(1L, fNs),
                    gAlloc > 0 ? (100.0 * (gAlloc - fAlloc) / gAlloc) : 0.0,
                    (double) sgNs / iters, sgAlloc / iters,
                    (double) sfNs / iters, sfAlloc / iters,
                    (double) sgNs / Math.max(1L, sfNs),
                    sgAlloc > 0 ? (100.0 * (sgAlloc - sfAlloc) / sgAlloc) : 0.0
            );
        }
    }

    private static List<String> collectBytecodeTypeRefs(String internalName) throws Exception {
        List<String> refs = new ArrayList<>();
        try (InputStream in = BridgeRpcOptTest.class.getClassLoader()
                .getResourceAsStream(internalName + ".class")) {
            Assertions.assertNotNull(in, "Missing class bytecode for " + internalName);
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                    refs.add(desc);
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int op, String owner, String mName, String mDesc, boolean itf) {
                            refs.add(owner);
                            refs.add(mDesc);
                        }

                        @Override
                        public void visitFieldInsn(int op, String owner, String fName, String fDesc) {
                            refs.add(owner);
                            refs.add(fDesc);
                        }

                        @Override
                        public void visitTypeInsn(int op, String type) {
                            refs.add(type);
                        }
                    };
                }
            }, 0);
        }
        return refs;
    }
}
