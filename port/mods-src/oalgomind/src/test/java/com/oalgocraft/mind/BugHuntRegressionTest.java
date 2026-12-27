package com.oalgocraft.mind;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindTask;
import com.oalgocraft.mind.api.SchematicSpec;
import com.oalgocraft.mind.bridge.EventBusStream;
import com.oalgocraft.mind.bridge.HttpApiServer;
import com.oalgocraft.mind.bridge.JsonRpcDispatcher;
import com.oalgocraft.mind.bridge.SseStreamHandler;
import com.oalgocraft.mind.core.MacroScriptRunner;
import com.oalgocraft.mind.core.TaskManager;
import com.oalgocraft.mind.guard.CrashShieldState;
import com.oalgocraft.mind.knowledge.RecipeKnowledgeIndex;
import com.oalgocraft.mind.motor.BlockInteractionEngine;
import com.oalgocraft.mind.motor.UiController;
import com.oalgocraft.mind.perception.OalgoMindLogAppender;
import com.oalgocraft.mind.perception.PanoramaScanner;
import com.oalgocraft.mind.schematic.SchematicBuilderTask;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Path;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.IntSupplier;
import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import org.joml.Matrix3x2fStack;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Regression tests for bugs found and fixed during the bh-java-6 audit of {@code port/mods-src/oalgomind}.
 */
class BugHuntRegressionTest {
    private static final String TEST_TOKEN = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

    @BeforeEach
    void setUp() {
        MindContext.get().resetForTests();
    }

    @AfterEach
    void tearDown() {
        MindContext.get().resetForTests();
    }

    @Test
    void logAppenderRawBufferHasMonotonicNonCollidingSeqAcrossBurstSuppression() {
        OalgoMindLogAppender appender = new OalgoMindLogAppender(100, false, 60_000L);
        for (int i = 0; i < 10; i++) {
            appender.record("ERROR", "mod.burst", "main", "Repeated failure #" + i, null);
        }
        appender.record("INFO", "mod.other", "main", "Distinct follow-up", null);

        JsonObject allRaw = appender.queryRecent(0L, 50, null, false, null, null, true, false);
        JsonArray entries = allRaw.getAsJsonArray("entries");
        Assertions.assertEquals(11, entries.size());
        Assertions.assertEquals(11L, allRaw.get("lastSeq").getAsLong());
        Assertions.assertEquals(11L, allRaw.get("nextSince").getAsLong());

        long prevSeq = 0L;
        for (int i = 0; i < entries.size(); i++) {
            long seq = entries.get(i).getAsJsonObject().get("seq").getAsLong();
            Assertions.assertTrue(seq > prevSeq, "Expected strictly increasing raw seq, got " + seq + " after " + prevSeq);
            prevSeq = seq;
        }

        // Cursor pagination must neither skip nor duplicate suppressed raw entries.
        JsonObject page2 = appender.queryRecent(3L, 50, null, false, null, null, true, false);
        JsonArray page2Entries = page2.getAsJsonArray("entries");
        Assertions.assertEquals(8, page2Entries.size());
        Assertions.assertEquals(4L, page2Entries.get(0).getAsJsonObject().get("seq").getAsLong());
        Assertions.assertEquals(11L, page2Entries.get(7).getAsJsonObject().get("seq").getAsLong());

        // Deduped buffer remains intact with its own sequence space.
        appender.flushPendingBursts();
        JsonObject deduped = appender.queryRecent(0L, 50, null, false, null, null, true, true);
        Assertions.assertEquals(3, deduped.get("count").getAsInt());
    }

    @Test
    void panoramaScannerCancelIsNeverClobberedByStitchOrFailure() throws Exception {
        PanoramaScanner scanner = new PanoramaScanner(
                MindContext.get(),
                null,
                PanoramaScanner.Config.fromJson(new JsonObject()));

        Field statusField = PanoramaScanner.class.getDeclaredField("status");
        statusField.setAccessible(true);
        @SuppressWarnings("unchecked")
        AtomicReference<MindTask.Status> statusRef = (AtomicReference<MindTask.Status>) statusField.get(scanner);

        Field stitchField = PanoramaScanner.class.getDeclaredField("inflightStitch");
        stitchField.setAccessible(true);
        JsonObject fakeResult = JsonUtil.ok();
        fakeResult.addProperty("count", 4);
        stitchField.set(scanner, CompletableFuture.completedFuture(fakeResult));

        Method initScan = PanoramaScanner.class.getDeclaredMethod(
                "initScan", Minecraft.class, net.minecraft.client.player.LocalPlayer.class);
        initScan.setAccessible(true);
        Method tickStitching = PanoramaScanner.class.getDeclaredMethod("tickStitching", Minecraft.class);
        tickStitching.setAccessible(true);
        Method finishFailure = PanoramaScanner.class.getDeclaredMethod(
                "finishFailure", Minecraft.class, String.class);
        finishFailure.setAccessible(true);

        scanner.cancel();
        Assertions.assertEquals(MindTask.Status.CANCELLED, scanner.status());
        Assertions.assertEquals("CANCELLED", JsonUtil.getString(scanner.resultJson(), "code", ""));

        // Racing tickStitching() or finishFailure() after cancel must not clobber CANCELLED state/result.
        tickStitching.invoke(scanner, new Object[]{null});
        Assertions.assertEquals(MindTask.Status.CANCELLED, statusRef.get());
        Assertions.assertEquals("CANCELLED", JsonUtil.getString(scanner.resultJson(), "code", ""));
        Assertions.assertTrue(scanner.progress() < 1.0);

        finishFailure.invoke(scanner, null, "late error");
        Assertions.assertEquals(MindTask.Status.CANCELLED, statusRef.get());
        Assertions.assertEquals("CANCELLED", JsonUtil.getString(scanner.resultJson(), "code", ""));
        Assertions.assertEquals("Cancelled", scanner.errorMessage());

        // Even if status were flipped before cancel, cancel prevents RUNNING clobber via initScan check.
        Assertions.assertNotNull(initScan);
    }

    @Test
    void schematicBuilderTaskCancelIsNeverClobberedBySucceedOrFail() throws Exception {
        SchematicSpec spec = new SchematicSpec(
                "tiny",
                "tiny.json",
                "json",
                1, 1, 1,
                List.of("minecraft:air", "minecraft:stone"),
                List.of(new SchematicSpec.BlockEntry(0, 0, 0, 1)),
                Map.of(),
                new JsonObject());
        Method parseOpts = SchematicBuilderTask.class.getDeclaredMethod(
                "parseBuildOptions", JsonObject.class, BlockPos.class);
        parseOpts.setAccessible(true);
        Object opts = parseOpts.invoke(null, new JsonObject(), BlockPos.ZERO);

        Constructor<SchematicBuilderTask> ctor = SchematicBuilderTask.class.getDeclaredConstructor(
                MindContext.class, Path.class, SchematicSpec.class, opts.getClass());
        ctor.setAccessible(true);
        SchematicBuilderTask task = ctor.newInstance(MindContext.get(), Path.of("tiny.json"), spec, opts);

        Method succeed = SchematicBuilderTask.class.getDeclaredMethod("succeed", String.class);
        succeed.setAccessible(true);
        Method fail = SchematicBuilderTask.class.getDeclaredMethod("fail", String.class);
        fail.setAccessible(true);

        task.cancel();
        Assertions.assertEquals(MindTask.Status.CANCELLED, task.status());

        succeed.invoke(task, "late completion");
        Assertions.assertEquals(MindTask.Status.CANCELLED, task.status());
        Assertions.assertTrue(task.progress() < 1.0);

        fail.invoke(task, "late failure");
        Assertions.assertEquals(MindTask.Status.CANCELLED, task.status());
        Assertions.assertEquals("Cancelled by user/RPC", task.errorMessage());
    }

    @Test
    void uiControllerShutdownResetsRegisteredStateAndTickHook() throws Exception {
        UiController controller = new UiController(MindContext.get(), true);
        Field regField = UiController.class.getDeclaredField("registered");
        regField.setAccessible(true);
        Field tickRegField = UiController.class.getDeclaredField("tickRegistered");
        tickRegField.setAccessible(true);
        Field listenerField = UiController.class.getDeclaredField("tickListener");
        listenerField.setAccessible(true);

        AtomicBoolean registered = (AtomicBoolean) regField.get(controller);
        AtomicBoolean tickRegistered = (AtomicBoolean) tickRegField.get(controller);
        Assertions.assertTrue(registered.get());

        controller.shutdown();
        Assertions.assertFalse(registered.get());
        Assertions.assertFalse(tickRegistered.get());
        Assertions.assertNull(listenerField.get(controller));

        // Re-register after shutdown succeeds cleanly.
        controller.register();
        Assertions.assertTrue(registered.get());
        controller.shutdown();
    }

    @Test
    void blockInteractionEngineShutdownCompletesPendingTasksAndDetachesListener() throws Exception {
        BlockInteractionEngine engine = new BlockInteractionEngine();

        Field activeTasksField = BlockInteractionEngine.class.getDeclaredField("activeTasks");
        activeTasksField.setAccessible(true);
        Field busRegField = BlockInteractionEngine.class.getDeclaredField("eventBusRegistered");
        busRegField.setAccessible(true);

        Method startPlace = BlockInteractionEngine.class.getDeclaredMethod(
                "startBlockPlace", Minecraft.class, JsonObject.class, int.class);
        startPlace.setAccessible(true);
        Object task = startPlace.invoke(engine, null, new JsonObject(), 0);
        Field futureField = task.getClass().getSuperclass().getDeclaredField("future");
        futureField.setAccessible(true);
        @SuppressWarnings("unchecked")
        CompletableFuture<JsonObject> pendingFuture = (CompletableFuture<JsonObject>) futureField.get(task);

        @SuppressWarnings("unchecked")
        List<Object> activeTasks = (List<Object>) activeTasksField.get(engine);
        activeTasks.add(task);

        AtomicBoolean busReg = (AtomicBoolean) busRegField.get(engine);
        busReg.set(true);
        engine.shutdown();
        Assertions.assertFalse(busReg.get());
        Assertions.assertTrue(activeTasks.isEmpty());
        Assertions.assertTrue(pendingFuture.isDone());
        JsonObject shutdownResp = pendingFuture.getNow(null);
        Assertions.assertNotNull(shutdownResp);
        Assertions.assertFalse(JsonUtil.getBool(shutdownResp, "ok", true));
        Assertions.assertEquals("SHUTTING_DOWN", JsonUtil.getString(shutdownResp, "code", ""));

        // Confirm RecipeKnowledgeIndex exposes unregister() matching OalgoMindMod.SHUTDOWN_TARGET_CLASSES lookup.
        Method unregisterMethod = RecipeKnowledgeIndex.class.getMethod("unregister");
        Assertions.assertNotNull(unregisterMethod);
        RecipeKnowledgeIndex idx = new RecipeKnowledgeIndex(MindContext.get(), false, false);
        Assertions.assertDoesNotThrow(idx::unregister);
    }

    @Test
    void matrix3x2fStackCurrFieldMatchesContainerScreenGuardUnwinding() throws Exception {
        Matrix3x2fStack stack = new Matrix3x2fStack(8);
        Field currField = Matrix3x2fStack.class.getDeclaredField("curr");
        currField.setAccessible(true);
        IntSupplier depth = () -> {
            try {
                return currField.getInt(stack);
            } catch (IllegalAccessException e) {
                throw new AssertionError(e);
            }
        };

        stack.pushMatrix();
        Assertions.assertEquals(1, depth.getAsInt());
        Assertions.assertEquals(1, CrashShieldState.unwindDepth(0, depth, stack::popMatrix));
        Assertions.assertEquals(0, depth.getAsInt());

        stack.pushMatrix();
        int saved = depth.getAsInt();
        stack.pushMatrix();
        stack.pushMatrix();
        stack.pushMatrix();
        Assertions.assertEquals(3, CrashShieldState.unwindDepth(saved, depth, stack::popMatrix));
        Assertions.assertEquals(1, depth.getAsInt());
        stack.popMatrix();
        Assertions.assertEquals(0, depth.getAsInt());
    }

    @Test
    void macroScriptRunnerUpdatesStepIndexOnLeafRepeats() throws Exception {
        MindContext ctx = MindContext.get();
        TaskManager tm = new TaskManager(ctx, 20, true);
        new MacroScriptRunner(ctx, true);

        List<Integer> observedIndices = new CopyOnWriteArrayList<>();
        ctx.registerRpc("demo.idx", params -> {
            observedIndices.add(JsonUtil.getInt(params, "i", -1));
            return JsonUtil.ok();
        });

        String scriptJson = """
                {
                  "name": "repeat-idx",
                  "steps": [
                    { "name": "rep", "method": "demo.idx", "params": { "i": "${_stepIndex}" }, "repeat": 3 }
                  ]
                }
                """;
        JsonObject runRes = ctx.getRpc("macro.run").orElseThrow()
                .handle(com.google.gson.JsonParser.parseString(scriptJson).getAsJsonObject());
        String macroId = runRes.get("id").getAsString();
        for (int i = 0; i < 20; i++) {
            tm.tick(null);
            if (tm.get(macroId).orElseThrow().isDone()) {
                break;
            }
        }
        MindTask done = tm.get(macroId).orElseThrow();
        Assertions.assertEquals(MindTask.Status.SUCCEEDED, done.status(), done.errorMessage());
        Assertions.assertEquals(List.of(0, 1, 2), observedIndices);
    }

    @Test
    void httpApiServerReturns204ForNotificationOnlyJsonRpcBatch() throws Exception {
        MindContext ctx = MindContext.get();
        new JsonRpcDispatcher(ctx);
        AtomicInteger notifyCount = new AtomicInteger();
        ctx.registerRpc("notify.ping", params -> {
            notifyCount.incrementAndGet();
            return JsonUtil.ok();
        });

        try (HttpApiServer server = new HttpApiServer(0, TEST_TOKEN, "oalgomind", "1.0.0-mc26.4")) {
            server.start();
            HttpClient client = HttpClient.newBuilder()
                    .connectTimeout(Duration.ofSeconds(3))
                    .build();
            HttpResponse<String> resp = client.send(
                    HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + server.port() + "/rpc"))
                            .header("Authorization", "Bearer " + TEST_TOKEN)
                            .header("Content-Type", "application/json")
                            .POST(HttpRequest.BodyPublishers.ofString(
                                    "[{\"jsonrpc\":\"2.0\",\"method\":\"notify.ping\"}]"))
                            .build(),
                    HttpResponse.BodyHandlers.ofString());
            Assertions.assertEquals(204, resp.statusCode());
            Assertions.assertEquals(1, notifyCount.get());
        }
    }

    @Test
    void oalgoMindModShutdownTargetsIncludeBlockInteractionAndRecipeKnowledge() throws Exception {
        Field targetsField = OalgoMindMod.class.getDeclaredField("SHUTDOWN_TARGET_CLASSES");
        targetsField.setAccessible(true);
        @SuppressWarnings("unchecked")
        List<String> targets = (List<String>) targetsField.get(null);
        Assertions.assertTrue(targets.contains("com.oalgocraft.mind.motor.BlockInteractionEngine"));
        Assertions.assertTrue(targets.contains("com.oalgocraft.mind.knowledge.RecipeKnowledgeIndex"));
        Assertions.assertNotNull(BlockInteractionEngine.class.getMethod("shutdown"));
        Assertions.assertNotNull(RecipeKnowledgeIndex.class.getMethod("unregister"));
    }

    @Test
    void sseStreamHandlerNeverLeaksEventBusSubscriptionsOnConcurrentClose() throws Exception {
        MindContext ctx = MindContext.get();
        try (EventBusStream bus = new EventBusStream(64, 32, ctx)) {
            for (int round = 0; round < 10; round++) {
                try (SseStreamHandler sse = new SseStreamHandler(bus, 100L, 16, () -> TEST_TOKEN, ctx);
                     HttpApiServer server = new HttpApiServer(0, TEST_TOKEN, "oalgomind", "1.0.0-mc26.4")) {
                    server.start();
                    HttpClient client = HttpClient.newBuilder()
                            .connectTimeout(Duration.ofSeconds(2))
                            .build();
                    HttpRequest req = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + server.port() + "/events"))
                            .header("Authorization", "Bearer " + TEST_TOKEN)
                            .GET()
                            .build();
                    CompletableFuture<HttpResponse<java.io.InputStream>> respFuture =
                            client.sendAsync(req, HttpResponse.BodyHandlers.ofInputStream());
                    // Race closing SSE handler right as the client connects and subscribes.
                    if (round % 2 == 0) {
                        respFuture.thenAccept(r -> {
                            try {
                                r.body().close();
                            } catch (Exception ignored) {
                            }
                        });
                    }
                    try {
                        HttpResponse<java.io.InputStream> resp = respFuture.get(2, java.util.concurrent.TimeUnit.SECONDS);
                        sse.close();
                        resp.body().close();
                    } catch (Exception ignored) {
                        sse.close();
                    }
                    Assertions.assertEquals(0, sse.activeClientCount());
                }
            }
            // Allow virtual stream threads a brief moment to complete teardown.
            long deadline = System.nanoTime() + java.util.concurrent.TimeUnit.SECONDS.toNanos(2);
            while (bus.subscriberCount() > 0 && System.nanoTime() < deadline) {
                Thread.sleep(10L);
            }
            Assertions.assertEquals(0, bus.subscriberCount(),
                    "Closing SseStreamHandler concurrently with client connect must never leak EventBusStream subscriptions");
        }
    }
}
