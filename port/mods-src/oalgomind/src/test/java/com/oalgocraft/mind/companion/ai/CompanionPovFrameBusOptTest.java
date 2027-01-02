package com.oalgocraft.mind.companion.ai;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.ai.CompanionPovFrameBus.PovFrame;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads.PovFrameChunkPayload;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Unit tests for Wave 14 {@link CompanionPovFrameBus} optimizations: reusable chunk byte buffer
 * pool, bounded pixel buffer pool, zero-hitch async RGB->JPEG encode &amp; handoff, cached Base64
 * reuse, zero-hitch coalescing async SSE dispatch, and server-side import hygiene.
 */
class CompanionPovFrameBusOptTest {
    private static final UUID PLAYER_A = UUID.fromString("11111111-1111-4111-8111-111111111111");
    private static final String AZY_UUID = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee";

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

    private static byte[] makeJpeg(int totalBytes, int seed) {
        byte[] bytes = new byte[totalBytes];
        bytes[0] = (byte) 0xFF;
        bytes[1] = (byte) 0xD8;
        bytes[2] = (byte) 0xFF;
        bytes[3] = (byte) 0xE0;
        for (int i = 4; i < totalBytes - 2; i++) {
            bytes[i] = (byte) ((i * 37 + seed) & 0xFF);
        }
        bytes[totalBytes - 2] = (byte) 0xFF;
        bytes[totalBytes - 1] = (byte) 0xD9;
        return bytes;
    }

    @Test
    void chunkBufferPoolReusesStagingBuffersAcrossMultiChunkFramesWithoutLeaks() {
        for (int i = 0; i < 6; i++) {
            byte[] jpeg = makeJpeg(70_000 + i * 17, i + 1);
            List<PovFrameChunkPayload> chunks = CompanionPovPayloads.splitFrameToChunks(
                    "req-pool-" + i, AZY_UUID, 640, 360, "client_textured_raymarch", 10, 0f, 0f, jpeg
            );
            assertEquals(3, chunks.size());
            for (PovFrameChunkPayload c : chunks) {
                bus.acceptChunk(PLAYER_A, c);
            }
            PovFrame assembled = bus.getLatestFrame(AZY_UUID, 5_000L).orElseThrow();
            assertArrayEquals(jpeg, assembled.jpegBytes());
        }

        JsonObject status = bus.statusJson();
        assertEquals(0, status.get("inFlightAssemblies").getAsInt());
        assertTrue(status.get("chunkBufferPoolHits").getAsLong() >= 15L,
                "Expected chunk staging buffers to be reused across multi-chunk frames: " + status);
        assertTrue(status.get("pooledChunkBuffers").getAsInt() >= 3,
                "Expected recycled staging buffers retained in pool: " + status);

        bus.clearAll();
        assertEquals(0, bus.statusJson().get("pooledChunkBuffers").getAsInt());
    }

    @Test
    void externalPovFrameRemainsDefensivelyCopiedAndBase64IsCached() {
        byte[] mutable = makeJpeg(256, 7);
        byte[] expected = mutable.clone();
        PovFrame external = new PovFrame(
                "req-ext", AZY_UUID, 320, 180, "client_textured_raymarch",
                8, 0f, 0f, mutable, fakeClock.get(), PLAYER_A
        );
        mutable[10] ^= (byte) 0xFF;
        assertArrayEquals(expected, external.jpegBytes(), "External PovFrame constructor must defensively copy");

        // Internal bus frame caches Base64 across repeated frameToJson calls
        byte[] jpeg = makeJpeg(1_024, 21);
        bus.acceptRawChunk(PLAYER_A, "req-b64", AZY_UUID, 0, 1, 640, 360, "client_textured_raymarch", 9, 10f, -2f, jpeg);
        PovFrame frame = bus.getLatestFrame(AZY_UUID, 5_000L).orElseThrow();

        JsonObject j1 = bus.frameToJson(frame, true);
        JsonObject j2 = bus.frameToJson(frame, true);
        JsonObject j3 = bus.frameToJson(frame, true);
        assertEquals(j1.get("base64").getAsString(), j2.get("base64").getAsString());
        assertEquals(j1.get("base64").getAsString(), j3.get("base64").getAsString());
        assertEquals(2L, bus.statusJson().get("base64CacheHits").getAsLong());
    }

    @Test
    void zeroHitchAsyncSseDispatchDoesNotBlockCallerAndCoalescesBursts() throws Exception {
        bus.setAsyncEventDispatch(true);
        assertTrue(bus.isAsyncEventDispatch());

        CountDownLatch enteredFirstPublish = new CountDownLatch(1);
        CountDownLatch releaseFirstPublish = new CountDownLatch(1);
        AtomicInteger deliveredCount = new AtomicInteger();
        AtomicReference<String> lastRequestId = new AtomicReference<>();

        bus.setEventPublisher((topic, payload) -> {
            int n = deliveredCount.incrementAndGet();
            lastRequestId.set(payload.get("requestId").getAsString());
            if (n == 1) {
                enteredFirstPublish.countDown();
                try {
                    releaseFirstPublish.await(3, TimeUnit.SECONDS);
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                }
            }
        });

        // Frame 0 starts the async publisher and blocks the handoff thread
        long startNanos = System.nanoTime();
        bus.acceptRawChunk(PLAYER_A, "req-async-0", AZY_UUID, 0, 1, 640, 360,
                "client_textured_raymarch", 10, 0f, 0f, makeJpeg(512, 0));
        long callMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startNanos);
        assertTrue(callMs < 150L, "Async SSE handoff must return without waiting for blocked subscriber");
        assertTrue(enteredFirstPublish.await(2, TimeUnit.SECONDS), "Worker should have entered publisher");

        // While worker is blocked on frame 0, burst 8 newer frames -> must coalesce to latest!
        for (int i = 1; i <= 8; i++) {
            fakeClock.addAndGet(10L);
            bus.acceptRawChunk(PLAYER_A, "req-async-" + i, AZY_UUID, 0, 1, 640, 360,
                    "client_textured_raymarch", 10, i, 0f, makeJpeg(512, i));
        }

        // Latest frame cache is already updated immediately on calling thread
        assertEquals("req-async-8", bus.getLatestFrame(AZY_UUID, 5_000L).orElseThrow().requestId());

        // Release blocked publisher and wait for async handoff queue to drain
        releaseFirstPublish.countDown();
        assertTrue(bus.awaitAsyncIdle(3_000L));

        assertEquals("req-async-8", lastRequestId.get(), "Coalesced async handoff must deliver newest frame");
        assertTrue(deliveredCount.get() <= 3, "Intermediate frames should have coalesced, delivered=" + deliveredCount.get());
        JsonObject status = bus.statusJson();
        assertTrue(status.get("asyncCoalescedEvents").getAsLong() >= 6L,
                "Expected coalesced burst events in status: " + status);
        assertTrue(status.get("asyncDispatchedEvents").getAsLong() >= 2L);
    }

    @Test
    void submitRawRgbFrameAsyncEncodesCrispJpegAndRecyclesPixelBuffer() throws Exception {
        int w = 320;
        int h = 180;
        int[] buf1 = bus.acquirePixelBuffer(w * h);
        assertTrue(buf1.length >= w * h);

        // Paint crisp split color bands (left red-ish, right blue-ish) to verify visual fidelity
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                buf1[y * w + x] = (x < w / 2) ? 0xD82828 : 0x2850D8;
            }
        }

        AtomicReference<JsonObject> sseEvent = new AtomicReference<>();
        CountDownLatch sseLatch = new CountDownLatch(1);
        bus.setEventPublisher((topic, payload) -> {
            sseEvent.set(payload);
            sseLatch.countDown();
        });

        CompletableFuture<PovFrame> pending = bus.registerPendingRequest("req-rgb-1", 5_000L);
        CompletableFuture<PovFrame> future = bus.submitRawRgbFrameAsync(
                PLAYER_A, "req-rgb-1", AZY_UUID,
                buf1, true, w, h, 0.85f, "server_dda_rgb", 4, 15.0f, -3.0f
        );

        PovFrame frame = future.get(5, TimeUnit.SECONDS);
        PovFrame fromPending = pending.get(2, TimeUnit.SECONDS);
        assertSame(frame, fromPending);
        assertTrue(CompanionPovFrameBus.isValidJpegHeader(frame.jpegBytes()));
        assertEquals(w, frame.width());
        assertEquals(h, frame.height());
        assertEquals("server_dda_rgb", frame.engine());

        // Decode JPEG back and verify crisp color fidelity (zero visual degradation)
        BufferedImage decoded = ImageIO.read(new ByteArrayInputStream(frame.jpegBytes()));
        assertNotNull(decoded);
        assertEquals(w, decoded.getWidth());
        assertEquals(h, decoded.getHeight());
        int leftRgb = decoded.getRGB(w / 4, h / 2);
        int rightRgb = decoded.getRGB((3 * w) / 4, h / 2);
        assertTrue(((leftRgb >> 16) & 0xFF) > 170 && ((leftRgb & 0xFF) < 80), "Left band must stay crisp red");
        assertTrue((rightRgb & 0xFF) > 170 && (((rightRgb >> 16) & 0xFF) < 80), "Right band must stay crisp blue");

        assertTrue(sseLatch.await(3, TimeUnit.SECONDS));
        assertNotNull(sseEvent.get());
        assertEquals("req-rgb-1", sseEvent.get().get("requestId").getAsString());

        // Pixel buffer was recycled back into the pool and can be reused with zero allocation
        assertTrue(bus.awaitAsyncIdle(2_000L));
        int[] buf2 = bus.acquirePixelBuffer(w * h);
        assertSame(buf1, buf2, "PixelBufferPool must reuse recycled int[] pixel buffer");
        assertEquals(1L, bus.statusJson().get("pixelBufferPoolHits").getAsLong());
        assertEquals(1L, bus.statusJson().get("asyncEncodedFrames").getAsLong());
        bus.releasePixelBuffer(buf2);
    }

    @Test
    void normalizeCompanionKeyFastPathAvoidsAllocationAndNoClientImports() throws Exception {
        String lowerUuid = AZY_UUID;
        assertSame(lowerUuid, CompanionPovFrameBus.normalizeCompanionKey(lowerUuid));
        assertEquals(lowerUuid, CompanionPovFrameBus.normalizeCompanionKey("  " + lowerUuid.toUpperCase() + " "));

        Path sourcePath = Path.of("src/main/java/com/oalgocraft/mind/companion/ai/CompanionPovFrameBus.java");
        if (Files.isRegularFile(sourcePath)) {
            String src = Files.readString(sourcePath);
            assertFalse(src.contains("import net.minecraft.client."),
                    "CompanionPovFrameBus must have zero net.minecraft.client.* imports");
            assertFalse(src.contains("import dev.fbxskins."),
                    "CompanionPovFrameBus must have zero dev.fbxskins.* imports");
        }
    }
}
