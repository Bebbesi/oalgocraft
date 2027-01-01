package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.ai.CompanionPovFrameBus.PovFrame;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads.PovFrameChunkPayload;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Base64;
import java.util.Collections;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Pure-Java JUnit 5 tests for {@link CompanionPovFrameBus}: multi-chunk and out-of-order
 * reassembly, TTL expiry, bounded assembly/byte caps, JPEG header validation, pending request
 * futures/timeouts/cancellation, latest-frame freshness, JSON serialization, SSE publishing,
 * sender isolation, and multi-threaded safety.
 */
class CompanionPovFrameBusTest {
    private static final UUID PLAYER_A = UUID.fromString("11111111-1111-1111-1111-111111111111");
    private static final UUID PLAYER_B = UUID.fromString("22222222-2222-2222-2222-222222222222");
    private static final String AZY_UUID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";

    private CompanionPovFrameBus bus;
    private AtomicLong fakeClock;

    @BeforeEach
    void setUp() {
        bus = CompanionPovFrameBus.get();
        bus.resetForTests();
        fakeClock = new AtomicLong(1_700_000_000_000L);
        bus.setClockForTests(fakeClock::get);
    }

    @AfterEach
    void tearDown() {
        bus.resetForTests();
    }

    private static byte[] makeValidJpeg(int totalBytes, int seed) {
        assertTrue(totalBytes >= 4, "JPEG test payload must be >= 4 bytes");
        byte[] bytes = new byte[totalBytes];
        bytes[0] = (byte) 0xFF;
        bytes[1] = (byte) 0xD8;
        bytes[2] = (byte) 0xFF;
        bytes[3] = (byte) 0xE0;
        for (int i = 4; i < totalBytes - 2; i++) {
            bytes[i] = (byte) ((i * 31 + seed) & 0xFF);
        }
        if (totalBytes >= 6) {
            bytes[totalBytes - 2] = (byte) 0xFF;
            bytes[totalBytes - 1] = (byte) 0xD9;
        }
        return bytes;
    }

    @Test
    void multiChunkReassemblyViaPayloadsReconstructsExactJpegAndMetadata() {
        byte[] original = makeValidJpeg(70_000, 7); // 3 chunks (32 KiB + 32 KiB + 4464)
        List<PovFrameChunkPayload> chunks = CompanionPovPayloads.splitFrameToChunks(
                "req-multi-1",
                AZY_UUID,
                640,
                360,
                "client_dda_textured",
                18,
                135.5f,
                -12.25f,
                original
        );
        assertEquals(3, chunks.size());

        bus.acceptChunk(PLAYER_A, chunks.get(0));
        assertTrue(bus.getLatestFrame(AZY_UUID, 5_000L).isEmpty());
        assertEquals(1, bus.statusJson().get("inFlightAssemblies").getAsInt());

        bus.acceptChunk(PLAYER_A, chunks.get(1));
        assertTrue(bus.getLatestFrame(AZY_UUID, 5_000L).isEmpty());

        bus.acceptChunk(PLAYER_A, chunks.get(2));

        Optional<PovFrame> latestOpt = bus.getLatestFrame(AZY_UUID, 5_000L);
        assertTrue(latestOpt.isPresent());
        PovFrame frame = latestOpt.get();
        assertEquals("req-multi-1", frame.requestId());
        assertEquals(AZY_UUID, frame.companionUuid());
        assertEquals(640, frame.width());
        assertEquals(360, frame.height());
        assertEquals("client_dda_textured", frame.engine());
        assertEquals(18, frame.captureMs());
        assertEquals(135.5f, frame.yaw(), 0.001f);
        assertEquals(-12.25f, frame.pitch(), 0.001f);
        assertEquals(PLAYER_A, frame.senderPlayerUuid());
        assertEquals(fakeClock.get(), frame.receivedAtMs());
        assertArrayEquals(original, frame.jpegBytes());

        JsonObject status = bus.statusJson();
        assertEquals(0, status.get("inFlightAssemblies").getAsInt());
        assertEquals(3, status.get("acceptedChunks").getAsLong());
        assertEquals(1, status.get("completedFrames").getAsLong());
    }

    @Test
    void outOfOrderAndDuplicateChunksReassembleCorrectlyWithChunkZeroMetadata() {
        byte[] original = makeValidJpeg(900, 19);
        byte[] c0 = Arrays.copyOfRange(original, 0, 300);
        byte[] c1 = Arrays.copyOfRange(original, 300, 600);
        byte[] c2 = Arrays.copyOfRange(original, 600, 900);

        // Send chunk 2 first (with sparse metadata), duplicate chunk 2, then chunk 0 (full metadata), then chunk 1
        bus.acceptRawChunk(PLAYER_A, "req-ooo", AZY_UUID, 2, 3, 0, 0, "", 0, 0f, 0f, c2);
        bus.acceptRawChunk(PLAYER_A, "req-ooo", AZY_UUID, 2, 3, 0, 0, "", 0, 0f, 0f, c2);
        bus.acceptRawChunk(PLAYER_A, "req-ooo", AZY_UUID, 0, 3, 512, 288, "client_dda_textured", 11, -45.0f, 10.5f, c0);
        assertTrue(bus.getLatestFrame(AZY_UUID, 5_000L).isEmpty(), "Should not complete until all 3 unique chunks arrive");

        bus.acceptRawChunk(PLAYER_A, "req-ooo", AZY_UUID, 1, 3, 512, 288, "client_dda_textured", 11, -45.0f, 10.5f, c1);

        PovFrame frame = bus.getLatestFrame(AZY_UUID, 5_000L).orElseThrow();
        assertArrayEquals(original, frame.jpegBytes());
        assertEquals(512, frame.width());
        assertEquals(288, frame.height());
        assertEquals("client_dda_textured", frame.engine());
        assertEquals(11, frame.captureMs());
        assertEquals(-45.0f, frame.yaw(), 0.001f);
        assertEquals(10.5f, frame.pitch(), 0.001f);
    }

    @Test
    void assemblyTtlExpiryDropsIncompleteFramesAndPreventsStaleCompletion() {
        byte[] original = makeValidJpeg(400, 3);
        byte[] c0 = Arrays.copyOfRange(original, 0, 200);
        byte[] c1 = Arrays.copyOfRange(original, 200, 400);

        bus.acceptRawChunk(PLAYER_A, "req-ttl", AZY_UUID, 0, 2, 320, 180, "client_dda_textured", 9, 0f, 0f, c0);
        assertEquals(1, bus.statusJson().get("inFlightAssemblies").getAsInt());

        // Still valid right at TTL boundary
        fakeClock.addAndGet(CompanionPovFrameBus.ASSEMBLY_TTL_MS);
        assertEquals(1, bus.statusJson().get("inFlightAssemblies").getAsInt());

        // 1 ms past TTL -> expired!
        fakeClock.addAndGet(1L);
        bus.acceptRawChunk(PLAYER_A, "req-ttl", AZY_UUID, 1, 2, 320, 180, "client_dda_textured", 9, 0f, 0f, c1);

        assertTrue(bus.getLatestFrame(AZY_UUID, 60_000L).isEmpty(), "Expired assembly must not complete");
        JsonObject status = bus.statusJson();
        assertEquals(1, status.get("expiredAssemblies").getAsLong());
        assertEquals(1, status.get("inFlightAssemblies").getAsInt(), "Late chunk started fresh incomplete 1/2 assembly");

        // Advance past TTL again and verify statusJson sweeps it cleanly
        fakeClock.addAndGet(CompanionPovFrameBus.ASSEMBLY_TTL_MS + 5L);
        status = bus.statusJson();
        assertEquals(0, status.get("inFlightAssemblies").getAsInt());
        assertEquals(2, status.get("expiredAssemblies").getAsLong());
    }

    @Test
    void oversizedFramesInvalidBoundsAndBadJpegHeadersAreRejected() {
        // 1. Single chunk exceeding MAX_FRAME_BYTES
        byte[] tooBigSingle = makeValidJpeg(CompanionPovFrameBus.MAX_FRAME_BYTES + 1, 1);
        bus.acceptRawChunk(PLAYER_A, "req-big-1", AZY_UUID, 0, 1, 640, 360, "client_dda_textured", 10, 0f, 0f, tooBigSingle);
        assertTrue(bus.getLatestFrame(AZY_UUID, 5_000L).isEmpty());

        // 2. Multi-chunk cumulative total exceeding MAX_FRAME_BYTES (300 KiB + 300 KiB > 512 KiB)
        byte[] part0 = makeValidJpeg(300 * 1024, 2);
        byte[] part1 = new byte[300 * 1024];
        bus.acceptRawChunk(PLAYER_A, "req-big-2", AZY_UUID, 0, 2, 640, 360, "client_dda_textured", 10, 0f, 0f, part0);
        bus.acceptRawChunk(PLAYER_A, "req-big-2", AZY_UUID, 1, 2, 640, 360, "client_dda_textured", 10, 0f, 0f, part1);
        assertTrue(bus.getLatestFrame(AZY_UUID, 5_000L).isEmpty());
        assertEquals(0, bus.statusJson().get("inFlightAssemblies").getAsInt());
        assertEquals(2, bus.statusJson().get("oversizedRejections").getAsLong());

        // 3. Out-of-range chunkIndex / totalChunks / null / empty / blank companion
        byte[] tinyJpeg = makeValidJpeg(32, 5);
        bus.acceptRawChunk(PLAYER_A, "req-bad-1", AZY_UUID, -1, 2, 320, 180, "e", 1, 0f, 0f, tinyJpeg);
        bus.acceptRawChunk(PLAYER_A, "req-bad-2", AZY_UUID, 2, 2, 320, 180, "e", 1, 0f, 0f, tinyJpeg);
        bus.acceptRawChunk(PLAYER_A, "req-bad-3", AZY_UUID, 0, 0, 320, 180, "e", 1, 0f, 0f, tinyJpeg);
        bus.acceptRawChunk(PLAYER_A, "req-bad-4", AZY_UUID, 0, CompanionPovFrameBus.MAX_CHUNKS + 1, 320, 180, "e", 1, 0f, 0f, tinyJpeg);
        bus.acceptRawChunk(PLAYER_A, "req-bad-5", AZY_UUID, 0, 1, 320, 180, "e", 1, 0f, 0f, new byte[0]);
        bus.acceptRawChunk(PLAYER_A, "req-bad-6", "  ", 0, 1, 320, 180, "e", 1, 0f, 0f, tinyJpeg);
        bus.acceptChunk(PLAYER_A, null);

        // 4. Non-JPEG header bytes (e.g. PNG magic 89 50 4E 47)
        CompletableFuture<PovFrame> pending = bus.registerPendingRequest("req-png", 5_000L);
        byte[] pngMagic = new byte[]{(byte) 0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A};
        bus.acceptRawChunk(PLAYER_A, "req-png", AZY_UUID, 0, 1, 320, 180, "client_dda_textured", 5, 0f, 0f, pngMagic);

        assertFalse(pending.isDone(), "Invalid JPEG must not complete pending request");
        assertTrue(bus.getLatestFrame(AZY_UUID, 5_000L).isEmpty(), "Invalid JPEG must not overwrite latest frame");
        assertEquals(1, bus.statusJson().get("invalidJpegFrames").getAsLong());
        bus.cancelPending("req-png");

        assertFalse(CompanionPovFrameBus.isValidJpegHeader(null));
        assertFalse(CompanionPovFrameBus.isValidJpegHeader(new byte[]{(byte) 0xFF}));
        assertFalse(CompanionPovFrameBus.isValidJpegHeader(pngMagic));
        assertTrue(CompanionPovFrameBus.isValidJpegHeader(tinyJpeg));
    }

    @Test
    void maxConcurrentAssembliesCapEvictsOldestInFlightAssembly() {
        byte[] jpeg = makeValidJpeg(128, 11);
        byte[] c0 = Arrays.copyOfRange(jpeg, 0, 64);
        byte[] c1 = Arrays.copyOfRange(jpeg, 64, 128);

        int cap = CompanionPovFrameBus.MAX_CONCURRENT_ASSEMBLIES;
        for (int i = 0; i < cap + 2; i++) {
            bus.acceptRawChunk(PLAYER_A, "req-cap-" + i, AZY_UUID, 0, 2, 320, 180, "client_dda_textured", 5, 0f, 0f, c0);
        }

        JsonObject status = bus.statusJson();
        assertEquals(cap, status.get("inFlightAssemblies").getAsInt());
        assertEquals(2, status.get("evictedAssemblies").getAsLong());

        // Oldest ("req-cap-0") was evicted, so its second chunk will not complete it
        bus.acceptRawChunk(PLAYER_A, "req-cap-0", AZY_UUID, 1, 2, 320, 180, "client_dda_textured", 5, 0f, 0f, c1);
        assertTrue(bus.getLatestFrame(AZY_UUID, 5_000L).isEmpty());

        // Newest ("req-cap-17") is still present and completes cleanly
        bus.acceptRawChunk(PLAYER_A, "req-cap-" + (cap + 1), AZY_UUID, 1, 2, 320, 180, "client_dda_textured", 5, 0f, 0f, c1);
        PovFrame completed = bus.getLatestFrame(AZY_UUID, 5_000L).orElseThrow();
        assertEquals("req-cap-" + (cap + 1), completed.requestId());
        assertArrayEquals(jpeg, completed.jpegBytes());
    }

    @Test
    void pendingRequestCompletesOnAssemblyAndHandlesTimeoutAndCancel() throws Exception {
        // 1. Successful completion
        CompletableFuture<PovFrame> f1 = bus.registerPendingRequest("req-ok", 5_000L);
        byte[] jpeg = makeValidJpeg(256, 42);
        bus.acceptRawChunk(PLAYER_A, "req-ok", AZY_UUID, 0, 1, 640, 360, "client_dda_textured", 12, 90f, 0f, jpeg);

        PovFrame got = f1.get(1, TimeUnit.SECONDS);
        assertEquals("req-ok", got.requestId());
        assertArrayEquals(jpeg, got.jpegBytes());
        assertEquals(0, bus.statusJson().get("pendingRequests").getAsInt());

        // 2. Explicit cancellation
        CompletableFuture<PovFrame> f2 = bus.registerPendingRequest("req-cancel", 5_000L);
        bus.cancelPending("req-cancel");
        assertTrue(f2.isCancelled());
        assertEquals(0, bus.statusJson().get("pendingRequests").getAsInt());

        // 3. Timeout expiration
        CompletableFuture<PovFrame> f3 = bus.registerPendingRequest("req-timeout", 50L);
        ExecutionException ex = assertThrows(ExecutionException.class, () -> f3.get(2, TimeUnit.SECONDS));
        assertInstanceOf(TimeoutException.class, ex.getCause());
        assertEquals(0, bus.statusJson().get("pendingRequests").getAsInt());
        assertEquals(1, bus.statusJson().get("pendingTimeouts").getAsLong());

        // 4. Blank requestId fails immediately
        CompletableFuture<PovFrame> fBlank = bus.registerPendingRequest("  ", 1_000L);
        assertTrue(fBlank.isCompletedExceptionally());
    }

    @Test
    void latestFrameFreshnessAndCaseInsensitiveUuidLookupAndFrameToJson() {
        byte[] jpeg = makeValidJpeg(512, 99);
        bus.acceptRawChunk(PLAYER_A, "req-fresh", AZY_UUID.toUpperCase(), 0, 1, 640, 360, "client_dda_textured", 15, 42.5f, -7.5f, jpeg);

        // Exact timestamp -> ageMs == 0
        assertTrue(bus.getLatestFrame(AZY_UUID, 0L).isPresent());
        assertTrue(bus.getLatestFrame(AZY_UUID, 1_500L).isPresent());

        // Advance 1200ms -> still within 1500ms, stale for 1000ms
        fakeClock.addAndGet(1_200L);
        Optional<PovFrame> freshOpt = bus.getLatestFrame(AZY_UUID, 1_500L);
        assertTrue(freshOpt.isPresent());
        assertTrue(bus.getLatestFrame(AZY_UUID, 1_000L).isEmpty());
        assertTrue(bus.getLatestFrame(AZY_UUID, -1L).isEmpty());
        assertTrue(bus.getLatestFrame(AZY_UUID).isPresent());

        // Verify frameToJson with includeBase64=true
        JsonObject withB64 = bus.frameToJson(freshOpt.get(), true);
        assertTrue(withB64.get("ok").getAsBoolean());
        assertEquals("client_pov", withB64.get("mode").getAsString());
        assertEquals("client_dda_textured", withB64.get("engine").getAsString());
        assertEquals(640, withB64.get("width").getAsInt());
        assertEquals(360, withB64.get("height").getAsInt());
        assertEquals(512, withB64.get("bytes").getAsInt());
        assertEquals(15, withB64.get("captureMs").getAsInt());
        assertEquals(1_200L, withB64.get("ageMs").getAsLong());
        assertEquals(42.5f, withB64.get("yaw").getAsFloat(), 0.001f);
        assertEquals(-7.5f, withB64.get("pitch").getAsFloat(), 0.001f);
        assertEquals("jpeg", withB64.get("format").getAsString());
        assertEquals("image/jpeg", withB64.get("contentType").getAsString());
        assertTrue(withB64.has("base64"));
        assertArrayEquals(jpeg, Base64.getDecoder().decode(withB64.get("base64").getAsString()));

        // Verify frameToJson with includeBase64=false omits base64
        JsonObject noB64 = bus.frameToJson(freshOpt.get(), false);
        assertTrue(noB64.get("ok").getAsBoolean());
        assertFalse(noB64.has("base64"));

        // Null frame returns error envelope
        JsonObject errJson = bus.frameToJson(null, true);
        assertFalse(errJson.get("ok").getAsBoolean());
    }

    @Test
    void sseEventCallbackReceivesCompanionPovFrameAndIsolatesExceptions() throws Exception {
        AtomicReference<String> receivedTopic = new AtomicReference<>();
        AtomicReference<JsonObject> receivedPayload = new AtomicReference<>();
        AtomicInteger callCount = new AtomicInteger();

        bus.setEventPublisher((topic, payload) -> {
            receivedTopic.set(topic);
            receivedPayload.set(payload);
            callCount.incrementAndGet();
        });

        byte[] jpeg = makeValidJpeg(160, 55);
        bus.acceptRawChunk(PLAYER_A, "req-sse-1", AZY_UUID, 0, 1, 640, 360, "client_dda_textured", 14, 180f, -5f, jpeg);

        assertEquals(1, callCount.get());
        assertEquals(CompanionPovFrameBus.EVENT_TOPIC, receivedTopic.get());
        assertNotNull(receivedPayload.get());
        assertEquals("client_pov", receivedPayload.get().get("mode").getAsString());
        assertEquals(AZY_UUID, receivedPayload.get().get("companionUuid").getAsString());
        assertTrue(receivedPayload.get().has("base64"));
        assertArrayEquals(jpeg, Base64.getDecoder().decode(receivedPayload.get().get("base64").getAsString()));

        // Toggle emitBase64InSse=false
        bus.setEmitBase64InSse(false);
        bus.acceptRawChunk(PLAYER_A, "req-sse-2", AZY_UUID, 0, 1, 640, 360, "client_dda_textured", 13, 180f, -5f, jpeg);
        assertEquals(2, callCount.get());
        assertFalse(receivedPayload.get().has("base64"));

        // Throwing listener must NOT break pending future completion or latest-frame cache
        bus.setEventListener((topic, payload) -> {
            throw new IllegalStateException("Simulated SSE failure");
        });
        CompletableFuture<PovFrame> pending = bus.registerPendingRequest("req-sse-throw", 2_000L);
        byte[] jpeg2 = makeValidJpeg(192, 77);
        bus.acceptRawChunk(PLAYER_A, "req-sse-throw", AZY_UUID, 0, 1, 320, 180, "client_dda_textured", 8, 10f, 2f, jpeg2);

        PovFrame completed = pending.get(1, TimeUnit.SECONDS);
        assertArrayEquals(jpeg2, completed.jpegBytes());
        assertArrayEquals(jpeg2, bus.getLatestFrame(AZY_UUID, 5_000L).orElseThrow().jpegBytes());
    }

    @Test
    void senderIsolationPreventsCrossPlayerAssemblyPoisoningAndClearAllCancelsPending() {
        byte[] realJpeg = makeValidJpeg(300, 10);
        byte[] fakeChunk = new byte[150];
        Arrays.fill(fakeChunk, (byte) 0x42);

        // Player A sends chunk 0, Player B sends spoofed chunk 1 with same requestId, Player A sends real chunk 1
        bus.acceptRawChunk(PLAYER_A, "req-iso", AZY_UUID, 0, 2, 320, 180, "client_dda_textured", 10, 0f, 0f,
                Arrays.copyOfRange(realJpeg, 0, 150));
        bus.acceptRawChunk(PLAYER_B, "req-iso", AZY_UUID, 1, 2, 320, 180, "spoof", 99, 0f, 0f, fakeChunk);
        assertTrue(bus.getLatestFrame(AZY_UUID, 5_000L).isEmpty(), "Player B chunk must not complete Player A assembly");

        bus.acceptRawChunk(PLAYER_A, "req-iso", AZY_UUID, 1, 2, 320, 180, "client_dda_textured", 10, 0f, 0f,
                Arrays.copyOfRange(realJpeg, 150, 300));
        PovFrame frame = bus.getLatestFrame(AZY_UUID, 5_000L).orElseThrow();
        assertEquals(PLAYER_A, frame.senderPlayerUuid());
        assertArrayEquals(realJpeg, frame.jpegBytes());

        // clearAll wipes assemblies, latestFrames, and cancels pending futures while keeping eventPublisher
        AtomicInteger sseCount = new AtomicInteger();
        bus.setEventPublisher((t, j) -> sseCount.incrementAndGet());
        CompletableFuture<PovFrame> pending = bus.registerPendingRequest("req-shutdown", 5_000L);
        bus.clearAll();

        assertTrue(pending.isCancelled());
        assertTrue(bus.getLatestFrame(AZY_UUID, 60_000L).isEmpty());
        assertEquals(0, bus.statusJson().get("inFlightAssemblies").getAsInt());
        assertEquals(0, bus.statusJson().get("pendingRequests").getAsInt());
        assertTrue(bus.statusJson().get("hasEventPublisher").getAsBoolean());
    }

    @Test
    void concurrentMultiThreadedChunkIngestionCompletesAllFramesCleanly() throws Exception {
        int frameCount = 12;
        ExecutorService pool = Executors.newFixedThreadPool(6);
        try {
            List<CompletableFuture<PovFrame>> futures = new ArrayList<>();
            List<byte[]> expected = new ArrayList<>();
            List<Runnable> tasks = new ArrayList<>();

            for (int f = 0; f < frameCount; f++) {
                String reqId = "req-conc-" + f;
                byte[] jpeg = makeValidJpeg(4_000 + f * 137, f + 100);
                expected.add(jpeg);
                futures.add(bus.registerPendingRequest(reqId, 5_000L));

                int chunkSize = 1_000;
                int totalChunks = (jpeg.length + chunkSize - 1) / chunkSize;
                for (int c = 0; c < totalChunks; c++) {
                    int start = c * chunkSize;
                    int end = Math.min(jpeg.length, start + chunkSize);
                    byte[] slice = Arrays.copyOfRange(jpeg, start, end);
                    final int chunkIdx = c;
                    final int total = totalChunks;
                    tasks.add(() -> bus.acceptRawChunk(
                            PLAYER_A, reqId, AZY_UUID, chunkIdx, total, 640, 360,
                            "client_dda_textured", 10, 0f, 0f, slice));
                }
            }
            Collections.shuffle(tasks);

            CountDownLatch startGate = new CountDownLatch(1);
            List<CompletableFuture<Void>> workers = new ArrayList<>();
            for (Runnable task : tasks) {
                workers.add(CompletableFuture.runAsync(() -> {
                    try {
                        startGate.await(2, TimeUnit.SECONDS);
                    } catch (InterruptedException e) {
                        Thread.currentThread().interrupt();
                    }
                    task.run();
                }, pool));
            }
            startGate.countDown();
            CompletableFuture.allOf(workers.toArray(new CompletableFuture[0])).get(5, TimeUnit.SECONDS);

            for (int f = 0; f < frameCount; f++) {
                PovFrame frame = futures.get(f).get(2, TimeUnit.SECONDS);
                assertEquals("req-conc-" + f, frame.requestId());
                assertArrayEquals(expected.get(f), frame.jpegBytes());
            }
            assertEquals(0, bus.statusJson().get("inFlightAssemblies").getAsInt());
            assertEquals(frameCount, bus.statusJson().get("completedFrames").getAsLong());
        } finally {
            pool.shutdownNow();
        }
    }
}
