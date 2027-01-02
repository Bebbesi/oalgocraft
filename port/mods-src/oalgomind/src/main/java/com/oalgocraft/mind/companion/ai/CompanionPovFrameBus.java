package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads;
import java.awt.image.BufferedImage;
import java.awt.image.DataBufferInt;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Base64;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.BiConsumer;
import java.util.function.LongSupplier;
import javax.imageio.IIOImage;
import javax.imageio.ImageIO;
import javax.imageio.ImageWriteParam;
import javax.imageio.ImageWriter;
import javax.imageio.stream.MemoryCacheImageOutputStream;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Pure-Java, thread-safe server-side POV frame chunk reassembly, latest-frame cache,
 * pending request/response correlation, reusable byte/pixel buffer pooling, and zero-hitch
 * async JPEG/Base64/SSE handoff bus.
 *
 * <p>Contains strictly zero {@code net.minecraft.client.*} or client-side NeoForge imports so it
 * runs safely on dedicated servers and headless unit tests.
 */
public final class CompanionPovFrameBus {
    public static final String EVENT_TOPIC = "companion.pov_frame";
    public static final int MAX_CONCURRENT_ASSEMBLIES = 16;
    public static final int MAX_FRAME_BYTES = 512 * 1024;
    public static final int MAX_CHUNKS = 16;
    public static final long ASSEMBLY_TTL_MS = 10_000L;
    public static final long DEFAULT_PENDING_TIMEOUT_MS = 3_000L;
    public static final long MAX_PENDING_TIMEOUT_MS = 60_000L;
    public static final int MAX_PENDING_REQUESTS = 64;
    public static final int MAX_TRACKED_COMPANIONS = 64;

    private static final int SMALL_CHUNK_BUF_BYTES = 4 * 1024;
    private static final int STANDARD_CHUNK_BUF_BYTES = CompanionPovPayloads.MAX_CHUNK_BYTES;
    private static final int MAX_POOLED_CHUNKS_PER_TIER = 16;
    private static final int MAX_POOLED_PIXEL_BUFFERS = 4;
    private static final int MAX_POOLED_PIXELS = CompanionPovPayloads.MAX_WIDTH * CompanionPovPayloads.MAX_HEIGHT;
    private static final byte[] EMPTY_BYTES = new byte[0];

    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.companion.pov");
    private static final CompanionPovFrameBus INSTANCE = new CompanionPovFrameBus();
    private static final ThreadLocal<byte[]> OWNED_FRAME_BYTES = new ThreadLocal<>();

    private static final ScheduledExecutorService TIMEOUT_SCHEDULER =
            Executors.newSingleThreadScheduledExecutor(r -> {
                Thread t = new Thread(r, "oalgomind-pov-frame-timeout");
                t.setDaemon(true);
                return t;
            });

    private static final ExecutorService HANDOFF_EXECUTOR =
            Executors.newSingleThreadExecutor(r -> {
                Thread t = new Thread(r, "oalgomind-pov-handoff");
                t.setDaemon(true);
                t.setPriority(Math.max(Thread.MIN_PRIORITY, Thread.NORM_PRIORITY - 1));
                return t;
            });

    private final Object assemblyLock = new Object();
    private final Map<AssemblyKey, FrameAssembly> assemblies = new LinkedHashMap<>();
    private final ChunkBufferPool chunkBufferPool = new ChunkBufferPool();
    private final PixelBufferPool pixelBufferPool = new PixelBufferPool();
    private final ReusableJpegEncoder handoffJpegEncoder = new ReusableJpegEncoder();
    private long minAssemblyCreatedAtMs = Long.MAX_VALUE;

    private final ConcurrentHashMap<String, LatestFrameSlot> latestFrames = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<String, PendingRequest> pendingRequests = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<String, PendingSseHandoff> pendingAsyncSse = new ConcurrentHashMap<>();
    private final AtomicBoolean sseDrainScheduled = new AtomicBoolean(false);
    private final AtomicLong dispatchGeneration = new AtomicLong(0L);

    private final AtomicLong acceptedChunks = new AtomicLong(0L);
    private final AtomicLong rejectedChunks = new AtomicLong(0L);
    private final AtomicLong completedFrames = new AtomicLong(0L);
    private final AtomicLong invalidJpegFrames = new AtomicLong(0L);
    private final AtomicLong expiredAssemblies = new AtomicLong(0L);
    private final AtomicLong evictedAssemblies = new AtomicLong(0L);
    private final AtomicLong oversizedRejections = new AtomicLong(0L);
    private final AtomicLong pendingTimeouts = new AtomicLong(0L);
    private final AtomicLong asyncDispatchedEvents = new AtomicLong(0L);
    private final AtomicLong asyncCoalescedEvents = new AtomicLong(0L);
    private final AtomicLong asyncEncodedFrames = new AtomicLong(0L);
    private final AtomicLong base64CacheHits = new AtomicLong(0L);

    private volatile BiConsumer<String, JsonObject> eventPublisher;
    private volatile boolean emitBase64InSse = true;
    private volatile boolean asyncEventDispatch = true;
    private volatile LongSupplier clockMs = System::currentTimeMillis;

    /**
     * Immutable, defensively copied server-side representation of a completed POV JPEG frame.
     */
    public record PovFrame(
            String requestId,
            String companionUuid,
            int width,
            int height,
            String engine,
            int captureMs,
            float yaw,
            float pitch,
            byte[] jpegBytes,
            long receivedAtMs,
            UUID senderPlayerUuid
    ) {
        public PovFrame {
            requestId = requestId == null ? "" : fastTrim(requestId);
            companionUuid = companionUuid == null ? "" : fastTrim(companionUuid);
            width = Math.max(0, width);
            height = Math.max(0, height);
            engine = (engine == null || engine.isBlank()) ? "unknown" : fastTrim(engine);
            captureMs = Math.max(0, captureMs);
            yaw = Float.isFinite(yaw) ? yaw : 0.0f;
            pitch = Float.isFinite(pitch) ? pitch : 0.0f;
            if (jpegBytes == null) {
                jpegBytes = EMPTY_BYTES;
            } else if (jpegBytes != OWNED_FRAME_BYTES.get()) {
                jpegBytes = jpegBytes.clone();
            }
        }
    }

    private CompanionPovFrameBus() {
    }

    public static CompanionPovFrameBus get() {
        return INSTANCE;
    }

    // -------------------------------------------------------------------------
    // Configuration & hooks
    // -------------------------------------------------------------------------

    /**
     * Sets (or clears if {@code null}) the optional SSE event publisher invoked with
     * {@code ("companion.pov_frame", frameJson)} whenever a valid JPEG frame completes assembly.
     */
    public void setEventPublisher(BiConsumer<String, JsonObject> publisher) {
        this.eventPublisher = publisher;
    }

    public BiConsumer<String, JsonObject> getEventPublisher() {
        return this.eventPublisher;
    }

    /**
     * Alias for {@link #setEventPublisher(BiConsumer)}.
     */
    public void setEventListener(BiConsumer<String, JsonObject> listener) {
        setEventPublisher(listener);
    }

    /**
     * Controls whether emitted {@code "companion.pov_frame"} SSE events include base64-encoded JPEG
     * bytes (default {@code true} so live Python vision consumers can ingest SSE frames directly
     * without an extra RPC round-trip).
     */
    public void setEmitBase64InSse(boolean emitBase64) {
        this.emitBase64InSse = emitBase64;
    }

    public boolean isEmitBase64InSse() {
        return this.emitBase64InSse;
    }

    /**
     * Controls whether SSE Base64/JSON encoding and {@link #getEventPublisher()} notification run
     * asynchronously on the zero-hitch daemon handoff worker with latest-frame-per-companion
     * coalescing ({@code true} by default in live server operation).
     */
    public void setAsyncEventDispatch(boolean asyncDispatch) {
        this.asyncEventDispatch = asyncDispatch;
    }

    public boolean isAsyncEventDispatch() {
        return this.asyncEventDispatch;
    }

    /**
     * Waits up to {@code timeoutMs} for currently queued async handoff / encode tasks to drain.
     * Returns {@code true} if the handoff queue drained within the timeout.
     */
    public boolean awaitAsyncIdle(long timeoutMs) {
        long clampedMs = Math.max(1L, timeoutMs);
        CompletableFuture<Void> barrier = new CompletableFuture<>();
        HANDOFF_EXECUTOR.execute(() -> barrier.complete(null));
        try {
            barrier.get(clampedMs, TimeUnit.MILLISECONDS);
            return true;
        } catch (Throwable ignored) {
            return false;
        }
    }

    /**
     * Overrides the millisecond clock (unit tests only). Pass {@code null} to restore system time.
     */
    public void setClockForTests(LongSupplier clock) {
        this.clockMs = clock != null ? clock : System::currentTimeMillis;
    }

    // -------------------------------------------------------------------------
    // Reusable pixel & scratch byte buffer pool API
    // -------------------------------------------------------------------------

    /**
     * Acquires a reusable {@code int[]} RGB pixel buffer of at least {@code minPixels} length from
     * the bounded pool, or allocates a fresh one on cache miss.
     */
    public int[] acquirePixelBuffer(int minPixels) {
        return pixelBufferPool.acquire(Math.max(1, minPixels));
    }

    /**
     * Returns a previously acquired {@code int[]} RGB pixel buffer to the bounded pool for reuse.
     */
    public void releasePixelBuffer(int[] buffer) {
        pixelBufferPool.release(buffer);
    }

    /**
     * Zero-hitch asynchronous RGB-pixel-to-JPEG encode and frame bus handoff.
     *
     * <p>Immediately returns a {@link CompletableFuture} to the caller while the dedicated daemon
     * handoff worker encodes {@code rgbPixels} using reusable {@link BufferedImage},
     * {@link ImageWriter}, and output byte buffers, recycles {@code rgbPixels} back to the pixel
     * buffer pool (when {@code recyclePixelBuffer} is {@code true}), publishes the completed
     * {@link PovFrame} to {@link #getLatestFrame}, resolves any matching pending request, and emits
     * the SSE event without stalling the calling thread.
     */
    public CompletableFuture<PovFrame> submitRawRgbFrameAsync(
            UUID senderUuid,
            String requestId,
            String companionUuid,
            int[] rgbPixels,
            boolean recyclePixelBuffer,
            int width,
            int height,
            float quality,
            String engine,
            int captureMs,
            float yaw,
            float pitch
    ) {
        String normCompanionUuid = companionUuid == null ? "" : fastTrim(companionUuid);
        String normRequestId = requestId == null ? "" : fastTrim(requestId);
        int w = CompanionPovPayloads.clampWidth(width);
        int h = CompanionPovPayloads.clampHeight(height);
        long needed = (long) w * (long) h;
        if (normCompanionUuid.isEmpty() || rgbPixels == null || rgbPixels.length < needed) {
            if (recyclePixelBuffer && rgbPixels != null) {
                pixelBufferPool.release(rgbPixels);
            }
            return CompletableFuture.failedFuture(new IllegalArgumentException("Invalid RGB frame handoff arguments"));
        }
        float clampedQ = CompanionPovPayloads.normalizeQuality(quality);
        String normEngine = normalizeEngine(engine);
        int normCaptureMs = Math.max(0, captureMs);
        float normYaw = Float.isFinite(yaw) ? yaw : 0.0f;
        float normPitch = Float.isFinite(pitch) ? pitch : 0.0f;
        long gen = dispatchGeneration.get();

        CompletableFuture<PovFrame> result = new CompletableFuture<>();
        HANDOFF_EXECUTOR.execute(() -> {
            byte[] encoded;
            try {
                encoded = handoffJpegEncoder.encodeRgbToJpeg(rgbPixels, w, h, clampedQ);
            } catch (Throwable t) {
                result.completeExceptionally(t);
                return;
            } finally {
                if (recyclePixelBuffer) {
                    pixelBufferPool.release(rgbPixels);
                }
            }

            if (gen != dispatchGeneration.get()) {
                result.cancel(false);
                return;
            }
            if (encoded.length > MAX_FRAME_BYTES) {
                oversizedRejections.incrementAndGet();
                result.completeExceptionally(new IllegalStateException("Encoded JPEG exceeded MAX_FRAME_BYTES"));
                return;
            }
            if (!isValidJpegHeader(encoded)) {
                invalidJpegFrames.incrementAndGet();
                result.completeExceptionally(new IllegalStateException("Encoded JPEG header invalid"));
                return;
            }

            long nowMs = clockMs.getAsLong();
            PovFrame frame = createOwnedFrame(
                    normRequestId,
                    normCompanionUuid,
                    w,
                    h,
                    normEngine,
                    normCaptureMs,
                    normYaw,
                    normPitch,
                    encoded,
                    nowMs,
                    senderUuid
            );
            String companionKey = normalizeCompanionKey(normCompanionUuid);
            LatestFrameSlot slot = storeLatestFrame(companionKey, frame);
            completedFrames.incrementAndGet();
            asyncEncodedFrames.incrementAndGet();
            completePendingRequest(normRequestId, frame);
            result.complete(frame);

            BiConsumer<String, JsonObject> publisher = this.eventPublisher;
            if (publisher != null && gen == dispatchGeneration.get()) {
                publishSseNow(publisher, frame, slot, emitBase64InSse);
                asyncDispatchedEvents.incrementAndGet();
            }
        });
        return result;
    }

    // -------------------------------------------------------------------------
    // Chunk ingestion & reassembly
    // -------------------------------------------------------------------------

    /**
     * Accepts a NeoForge C2S {@link CompanionPovPayloads.PovFrameChunkPayload} chunk from a player.
     */
    public void acceptChunk(UUID senderUuid, CompanionPovPayloads.PovFrameChunkPayload chunk) {
        if (chunk == null) {
            rejectedChunks.incrementAndGet();
            return;
        }
        acceptRawChunk(
                senderUuid,
                chunk.requestId(),
                chunk.companionUuid(),
                chunk.chunkIndex(),
                chunk.totalChunks(),
                chunk.width(),
                chunk.height(),
                chunk.engine(),
                chunk.captureMs(),
                chunk.yaw(),
                chunk.pitch(),
                chunk.data()
        );
    }

    /**
     * Pure-Java chunk ingestion entry point (also used directly by unit tests).
     *
     * <p>Enforces bounded caps ({@link #MAX_CONCURRENT_ASSEMBLIES}, {@link #MAX_FRAME_BYTES},
     * {@link #MAX_CHUNKS}, {@link #ASSEMBLY_TTL_MS}), reuses pooled chunk staging buffers to
     * eliminate per-chunk allocations, validates JPEG header ({@code 0xFF 0xD8}) on completion,
     * constructs a zero-double-copy {@link PovFrame}, stores the latest frame per companion,
     * completes matching pending futures, and notifies any configured SSE event publisher outside
     * internal locks (asynchronously with latest-frame coalescing when {@link #isAsyncEventDispatch()}
     * is enabled).
     */
    public void acceptRawChunk(
            UUID senderUuid,
            String requestId,
            String companionUuid,
            int chunkIndex,
            int totalChunks,
            int width,
            int height,
            String engine,
            int captureMs,
            float yaw,
            float pitch,
            byte[] data
    ) {
        String normCompanionUuid = companionUuid == null ? "" : fastTrim(companionUuid);
        String normRequestId = requestId == null ? "" : fastTrim(requestId);
        if (normCompanionUuid.isEmpty()) {
            rejectedChunks.incrementAndGet();
            return;
        }
        if (totalChunks < 1 || totalChunks > MAX_CHUNKS || chunkIndex < 0 || chunkIndex >= totalChunks) {
            rejectedChunks.incrementAndGet();
            return;
        }
        if (totalChunks > 1 && normRequestId.isEmpty()) {
            rejectedChunks.incrementAndGet();
            return;
        }
        if (data == null || data.length == 0) {
            rejectedChunks.incrementAndGet();
            return;
        }
        if (data.length > MAX_FRAME_BYTES) {
            rejectedChunks.incrementAndGet();
            oversizedRejections.incrementAndGet();
            return;
        }

        long nowMs = clockMs.getAsLong();
        String companionKey = normalizeCompanionKey(normCompanionUuid);

        byte[] assembled = null;
        int finalWidth = Math.max(0, width);
        int finalHeight = Math.max(0, height);
        String finalEngine = normalizeEngine(engine);
        int finalCaptureMs = Math.max(0, captureMs);
        float finalYaw = Float.isFinite(yaw) ? yaw : 0.0f;
        float finalPitch = Float.isFinite(pitch) ? pitch : 0.0f;

        synchronized (assemblyLock) {
            evictExpiredAssembliesLocked(nowMs);

            if (totalChunks == 1) {
                if (!normRequestId.isEmpty() && !assemblies.isEmpty()) {
                    FrameAssembly stale = assemblies.remove(new AssemblyKey(senderUuid, companionKey, normRequestId));
                    if (stale != null) {
                        stale.releaseBuffers(chunkBufferPool);
                        recomputeMinCreatedAtLocked();
                    }
                }
                acceptedChunks.incrementAndGet();
                assembled = data.clone();
            } else {
                AssemblyKey assemblyKey = new AssemblyKey(senderUuid, companionKey, normRequestId);
                FrameAssembly asm = assemblies.get(assemblyKey);
                if (asm == null) {
                    evictOldestIfAtCapLocked();
                    asm = new FrameAssembly(
                            totalChunks,
                            nowMs,
                            finalWidth,
                            finalHeight,
                            finalEngine,
                            finalCaptureMs,
                            finalYaw,
                            finalPitch,
                            chunkIndex == 0
                    );
                    assemblies.put(assemblyKey, asm);
                    if (nowMs < minAssemblyCreatedAtMs) {
                        minAssemblyCreatedAtMs = nowMs;
                    }
                } else if (asm.totalChunks != totalChunks) {
                    assemblies.remove(assemblyKey);
                    asm.releaseBuffers(chunkBufferPool);
                    recomputeMinCreatedAtLocked();
                    rejectedChunks.incrementAndGet();
                    return;
                } else {
                    asm.mergeMetadata(
                            chunkIndex == 0,
                            finalWidth,
                            finalHeight,
                            engine,
                            finalCaptureMs,
                            finalYaw,
                            finalPitch
                    );
                }

                byte[] existingBuf = asm.chunks[chunkIndex];
                int existingLen = existingBuf == null ? 0 : asm.chunkLengths[chunkIndex];
                long nextTotal = asm.totalBytes - existingLen + data.length;
                if (nextTotal > MAX_FRAME_BYTES) {
                    assemblies.remove(assemblyKey);
                    asm.releaseBuffers(chunkBufferPool);
                    recomputeMinCreatedAtLocked();
                    rejectedChunks.incrementAndGet();
                    oversizedRejections.incrementAndGet();
                    return;
                }

                byte[] targetBuf = existingBuf;
                if (targetBuf == null) {
                    asm.received++;
                    targetBuf = chunkBufferPool.acquire(data.length);
                    asm.chunks[chunkIndex] = targetBuf;
                } else if (targetBuf.length < data.length) {
                    chunkBufferPool.release(targetBuf);
                    targetBuf = chunkBufferPool.acquire(data.length);
                    asm.chunks[chunkIndex] = targetBuf;
                }
                System.arraycopy(data, 0, targetBuf, 0, data.length);
                asm.chunkLengths[chunkIndex] = data.length;
                asm.totalBytes = nextTotal;
                acceptedChunks.incrementAndGet();

                if (asm.received == asm.totalChunks) {
                    assemblies.remove(assemblyKey);
                    recomputeMinCreatedAtLocked();
                    assembled = new byte[(int) asm.totalBytes];
                    int offset = 0;
                    boolean validParts = true;
                    for (int i = 0; i < asm.totalChunks; i++) {
                        byte[] part = asm.chunks[i];
                        int partLen = asm.chunkLengths[i];
                        if (part == null || partLen <= 0) {
                            validParts = false;
                            break;
                        }
                        System.arraycopy(part, 0, assembled, offset, partLen);
                        offset += partLen;
                    }
                    asm.releaseBuffers(chunkBufferPool);
                    if (!validParts) {
                        rejectedChunks.incrementAndGet();
                        return;
                    }
                    finalWidth = asm.width;
                    finalHeight = asm.height;
                    finalEngine = asm.engine;
                    finalCaptureMs = asm.captureMs;
                    finalYaw = asm.yaw;
                    finalPitch = asm.pitch;
                }
            }
        }

        if (assembled == null) {
            return;
        }

        if (!isValidJpegHeader(assembled)) {
            invalidJpegFrames.incrementAndGet();
            LOG.debug("[oalgomind] Rejected POV frame for {} (requestId={}): invalid JPEG header (len={})",
                    normCompanionUuid, normRequestId, assembled.length);
            return;
        }

        PovFrame frame = createOwnedFrame(
                normRequestId,
                normCompanionUuid,
                finalWidth,
                finalHeight,
                finalEngine,
                finalCaptureMs,
                finalYaw,
                finalPitch,
                assembled,
                nowMs,
                senderUuid
        );

        LatestFrameSlot slot = storeLatestFrame(companionKey, frame);
        completedFrames.incrementAndGet();
        completePendingRequest(normRequestId, frame);

        BiConsumer<String, JsonObject> publisher = this.eventPublisher;
        if (publisher != null) {
            boolean includeB64 = this.emitBase64InSse;
            if (this.asyncEventDispatch) {
                enqueueAsyncSse(companionKey, frame, slot, publisher, includeB64);
            } else {
                publishSseNow(publisher, frame, slot, includeB64);
            }
        }
    }

    // -------------------------------------------------------------------------
    // Pending request / response tracking
    // -------------------------------------------------------------------------

    /**
     * Registers a pending request awaiting a client POV frame matching {@code requestId}.
     * Completes exceptionally with {@link TimeoutException} if no valid frame arrives within
     * {@code timeoutMs}.
     */
    public CompletableFuture<PovFrame> registerPendingRequest(String requestId, long timeoutMs) {
        if (requestId == null || requestId.isBlank()) {
            return CompletableFuture.failedFuture(new IllegalArgumentException("requestId must not be blank"));
        }
        String normReqId = fastTrim(requestId);
        long effTimeoutMs = timeoutMs <= 0L
                ? DEFAULT_PENDING_TIMEOUT_MS
                : Math.min(MAX_PENDING_TIMEOUT_MS, timeoutMs);

        evictOverflowPendingRequests();

        CompletableFuture<PovFrame> future = new CompletableFuture<>();
        PendingRequest entry = new PendingRequest(normReqId, future, clockMs.getAsLong());
        PendingRequest previous = pendingRequests.put(normReqId, entry);
        if (previous != null) {
            previous.cancelTimer();
            previous.future.cancel(false);
        }

        ScheduledFuture<?> timer = TIMEOUT_SCHEDULER.schedule(() -> {
            if (pendingRequests.remove(normReqId, entry)) {
                pendingTimeouts.incrementAndGet();
                entry.future.completeExceptionally(
                        new TimeoutException("POV frame request timed out after " + effTimeoutMs + "ms: " + normReqId)
                );
            }
        }, effTimeoutMs, TimeUnit.MILLISECONDS);
        entry.setTimer(timer);

        future.whenComplete((frame, err) -> {
            pendingRequests.remove(normReqId, entry);
            entry.cancelTimer();
        });
        return future;
    }

    /**
     * Cancels and removes a pending request by {@code requestId}, if present.
     */
    public void cancelPending(String requestId) {
        if (requestId == null || requestId.isBlank()) {
            return;
        }
        PendingRequest entry = pendingRequests.remove(fastTrim(requestId));
        if (entry != null) {
            entry.cancelTimer();
            entry.future.cancel(false);
        }
    }

    // -------------------------------------------------------------------------
    // Latest frame lookup & JSON conversion
    // -------------------------------------------------------------------------

    /**
     * Returns the latest valid POV frame received for {@code companionUuid} if its age is
     * {@code <= maxAgeMs}.
     */
    public Optional<PovFrame> getLatestFrame(String companionUuid, long maxAgeMs) {
        if (companionUuid == null || companionUuid.isBlank() || maxAgeMs < 0L) {
            return Optional.empty();
        }
        LatestFrameSlot slot = latestFrames.get(normalizeCompanionKey(companionUuid));
        if (slot == null) {
            return Optional.empty();
        }
        PovFrame frame = slot.frame;
        long ageMs = Math.max(0L, clockMs.getAsLong() - frame.receivedAtMs());
        if (ageMs > maxAgeMs) {
            return Optional.empty();
        }
        return Optional.of(frame);
    }

    /**
     * Returns the latest valid POV frame received for {@code companionUuid}, regardless of age.
     */
    public Optional<PovFrame> getLatestFrame(String companionUuid) {
        return getLatestFrame(companionUuid, Long.MAX_VALUE);
    }

    /**
     * Converts a {@link PovFrame} into the standard OalgoMind {@code companion.pov} JSON envelope,
     * reusing cached Base64 encoding when {@code frame} is the cached latest frame.
     */
    public JsonObject frameToJson(PovFrame frame, boolean includeBase64) {
        if (frame == null) {
            return JsonUtil.err("NO_FRAME", "POV frame is null");
        }
        LatestFrameSlot slot = includeBase64 && !frame.companionUuid().isEmpty()
                ? latestFrames.get(normalizeCompanionKey(frame.companionUuid()))
                : null;
        return frameToJsonWithSlot(frame, slot != null && slot.frame == frame ? slot : null, includeBase64);
    }

    private JsonObject frameToJsonWithSlot(PovFrame frame, LatestFrameSlot slot, boolean includeBase64) {
        long ageMs = Math.max(0L, clockMs.getAsLong() - frame.receivedAtMs());
        JsonObject out = JsonUtil.ok();
        out.addProperty("mode", "client_pov");
        out.addProperty("engine", frame.engine());
        out.addProperty("width", frame.width());
        out.addProperty("height", frame.height());
        out.addProperty("bytes", frame.jpegBytes().length);
        out.addProperty("captureMs", frame.captureMs());
        out.addProperty("ageMs", ageMs);
        out.addProperty("yaw", frame.yaw());
        out.addProperty("pitch", frame.pitch());
        out.addProperty("format", "jpeg");
        out.addProperty("contentType", "image/jpeg");
        out.addProperty("companionUuid", frame.companionUuid());
        if (!frame.requestId().isEmpty()) {
            out.addProperty("requestId", frame.requestId());
        }
        out.addProperty("receivedAtMs", frame.receivedAtMs());
        if (frame.senderPlayerUuid() != null) {
            out.addProperty("senderPlayerUuid", frame.senderPlayerUuid().toString());
        }
        if (includeBase64) {
            String encoded = slot != null
                    ? slot.getOrEncodeBase64(base64CacheHits)
                    : Base64.getEncoder().encodeToString(frame.jpegBytes());
            out.addProperty("base64", encoded);
        }
        return out;
    }

    /**
     * Returns diagnostic status and counters for this POV frame bus.
     */
    public JsonObject statusJson() {
        long nowMs = clockMs.getAsLong();
        int inFlight;
        int pooledChunks;
        long poolHits;
        long poolMisses;
        synchronized (assemblyLock) {
            evictExpiredAssembliesLocked(nowMs);
            inFlight = assemblies.size();
            pooledChunks = chunkBufferPool.pooledCount();
            poolHits = chunkBufferPool.hits;
            poolMisses = chunkBufferPool.misses;
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("maxConcurrentAssemblies", MAX_CONCURRENT_ASSEMBLIES);
        out.addProperty("maxFrameBytes", MAX_FRAME_BYTES);
        out.addProperty("maxChunks", MAX_CHUNKS);
        out.addProperty("assemblyTtlMs", ASSEMBLY_TTL_MS);
        out.addProperty("inFlightAssemblies", inFlight);
        out.addProperty("pendingRequests", pendingRequests.size());
        out.addProperty("cachedCompanions", latestFrames.size());
        out.addProperty("hasEventPublisher", eventPublisher != null);
        out.addProperty("emitBase64InSse", emitBase64InSse);
        out.addProperty("asyncEventDispatch", asyncEventDispatch);
        out.addProperty("acceptedChunks", acceptedChunks.get());
        out.addProperty("rejectedChunks", rejectedChunks.get());
        out.addProperty("completedFrames", completedFrames.get());
        out.addProperty("invalidJpegFrames", invalidJpegFrames.get());
        out.addProperty("expiredAssemblies", expiredAssemblies.get());
        out.addProperty("evictedAssemblies", evictedAssemblies.get());
        out.addProperty("oversizedRejections", oversizedRejections.get());
        out.addProperty("pendingTimeouts", pendingTimeouts.get());
        out.addProperty("asyncDispatchedEvents", asyncDispatchedEvents.get());
        out.addProperty("asyncCoalescedEvents", asyncCoalescedEvents.get());
        out.addProperty("asyncEncodedFrames", asyncEncodedFrames.get());
        out.addProperty("base64CacheHits", base64CacheHits.get());
        out.addProperty("pooledChunkBuffers", pooledChunks);
        out.addProperty("chunkBufferPoolHits", poolHits);
        out.addProperty("chunkBufferPoolMisses", poolMisses);
        out.addProperty("pooledPixelBuffers", pixelBufferPool.pooledCount());
        out.addProperty("pixelBufferPoolHits", pixelBufferPool.hits());
        out.addProperty("pixelBufferPoolMisses", pixelBufferPool.misses());

        JsonArray latestArr = new JsonArray();
        for (LatestFrameSlot slot : latestFrames.values()) {
            PovFrame f = slot.frame;
            JsonObject item = new JsonObject();
            item.addProperty("companionUuid", f.companionUuid());
            item.addProperty("engine", f.engine());
            item.addProperty("width", f.width());
            item.addProperty("height", f.height());
            item.addProperty("bytes", f.jpegBytes().length);
            item.addProperty("captureMs", f.captureMs());
            item.addProperty("ageMs", Math.max(0L, nowMs - f.receivedAtMs()));
            item.addProperty("receivedAtMs", f.receivedAtMs());
            latestArr.add(item);
        }
        out.add("latestFrames", latestArr);
        return out;
    }

    /**
     * Clears all in-flight assemblies, pooled buffers, queued async SSE deliveries, cached latest
     * frames, and pending requests (cancelling timeout timers). Intended for server shutdown
     * cleanup; preserves registered event publisher.
     */
    public void clearAll() {
        dispatchGeneration.incrementAndGet();
        pendingAsyncSse.clear();
        synchronized (assemblyLock) {
            for (FrameAssembly asm : assemblies.values()) {
                asm.releaseBuffers(chunkBufferPool);
            }
            assemblies.clear();
            minAssemblyCreatedAtMs = Long.MAX_VALUE;
            chunkBufferPool.clear();
        }
        pixelBufferPool.clear();
        latestFrames.clear();
        List<PendingRequest> drained = new ArrayList<>(pendingRequests.values());
        pendingRequests.clear();
        for (PendingRequest entry : drained) {
            entry.cancelTimer();
            entry.future.cancel(false);
        }
    }

    /**
     * Full reset exclusively for unit tests: clears all state, hooks, test clock, and counters.
     * Restores deterministic synchronous SSE dispatch so unit tests can assert immediately after
     * {@link #acceptRawChunk}; call {@link #setAsyncEventDispatch(boolean)} with {@code true} to
     * exercise the zero-hitch async SSE handoff pipeline.
     */
    public void resetForTests() {
        this.eventPublisher = null;
        this.emitBase64InSse = true;
        this.asyncEventDispatch = false;
        this.clockMs = System::currentTimeMillis;
        clearAll();
        acceptedChunks.set(0L);
        rejectedChunks.set(0L);
        completedFrames.set(0L);
        invalidJpegFrames.set(0L);
        expiredAssemblies.set(0L);
        evictedAssemblies.set(0L);
        oversizedRejections.set(0L);
        pendingTimeouts.set(0L);
        asyncDispatchedEvents.set(0L);
        asyncCoalescedEvents.set(0L);
        asyncEncodedFrames.set(0L);
        base64CacheHits.set(0L);
        synchronized (assemblyLock) {
            chunkBufferPool.resetStats();
        }
        pixelBufferPool.resetStats();
    }

    /**
     * Checks that {@code bytes} starts with the standard JPEG SOI marker ({@code 0xFF 0xD8}).
     */
    public static boolean isValidJpegHeader(byte[] bytes) {
        return bytes != null
                && bytes.length >= 2
                && (bytes[0] & 0xFF) == 0xFF
                && (bytes[1] & 0xFF) == 0xD8;
    }

    // -------------------------------------------------------------------------
    // Internal helpers
    // -------------------------------------------------------------------------

    private static PovFrame createOwnedFrame(
            String requestId,
            String companionUuid,
            int width,
            int height,
            String engine,
            int captureMs,
            float yaw,
            float pitch,
            byte[] ownedJpegBytes,
            long receivedAtMs,
            UUID senderPlayerUuid
    ) {
        OWNED_FRAME_BYTES.set(ownedJpegBytes);
        try {
            return new PovFrame(
                    requestId,
                    companionUuid,
                    width,
                    height,
                    engine,
                    captureMs,
                    yaw,
                    pitch,
                    ownedJpegBytes,
                    receivedAtMs,
                    senderPlayerUuid
            );
        } finally {
            OWNED_FRAME_BYTES.set(null);
        }
    }

    private void completePendingRequest(String normRequestId, PovFrame frame) {
        if (!normRequestId.isEmpty()) {
            PendingRequest pending = pendingRequests.remove(normRequestId);
            if (pending != null) {
                pending.cancelTimer();
                pending.future.complete(frame);
            }
        }
    }

    private void enqueueAsyncSse(
            String companionKey,
            PovFrame frame,
            LatestFrameSlot slot,
            BiConsumer<String, JsonObject> publisher,
            boolean includeBase64
    ) {
        PendingSseHandoff handoff = new PendingSseHandoff(
                frame, slot, publisher, includeBase64, dispatchGeneration.get()
        );
        PendingSseHandoff superseded = pendingAsyncSse.put(companionKey, handoff);
        if (superseded != null) {
            asyncCoalescedEvents.incrementAndGet();
        }
        scheduleAsyncSseDrain();
    }

    private void scheduleAsyncSseDrain() {
        if (sseDrainScheduled.compareAndSet(false, true)) {
            HANDOFF_EXECUTOR.execute(this::drainAsyncSse);
        }
    }

    private void drainAsyncSse() {
        try {
            while (!pendingAsyncSse.isEmpty()) {
                for (String key : pendingAsyncSse.keySet()) {
                    PendingSseHandoff item = pendingAsyncSse.remove(key);
                    if (item == null || item.generation != dispatchGeneration.get()) {
                        continue;
                    }
                    publishSseNow(item.publisher, item.frame, item.slot, item.includeBase64);
                    asyncDispatchedEvents.incrementAndGet();
                }
            }
        } finally {
            sseDrainScheduled.set(false);
            if (!pendingAsyncSse.isEmpty()) {
                scheduleAsyncSseDrain();
            }
        }
    }

    private void publishSseNow(
            BiConsumer<String, JsonObject> publisher,
            PovFrame frame,
            LatestFrameSlot slot,
            boolean includeBase64
    ) {
        try {
            publisher.accept(EVENT_TOPIC, frameToJsonWithSlot(frame, slot, includeBase64));
        } catch (Throwable t) {
            LOG.debug("[oalgomind] POV SSE event publisher threw: {}", t.getMessage());
        }
    }

    private LatestFrameSlot storeLatestFrame(String key, PovFrame frame) {
        LatestFrameSlot nextSlot = new LatestFrameSlot(frame);
        LatestFrameSlot stored = latestFrames.compute(key, (k, prev) ->
                (prev == null || frame.receivedAtMs() >= prev.frame.receivedAtMs()) ? nextSlot : prev);
        if (latestFrames.size() > MAX_TRACKED_COMPANIONS) {
            evictOldestLatestFrame(key);
        }
        return stored;
    }

    private void evictOldestLatestFrame(String protectKey) {
        String oldestKey = null;
        long oldestTs = Long.MAX_VALUE;
        for (Map.Entry<String, LatestFrameSlot> e : latestFrames.entrySet()) {
            if (e.getKey().equals(protectKey)) {
                continue;
            }
            long ts = e.getValue().frame.receivedAtMs();
            if (ts < oldestTs) {
                oldestTs = ts;
                oldestKey = e.getKey();
            }
        }
        if (oldestKey != null) {
            latestFrames.remove(oldestKey);
        }
    }

    private void evictExpiredAssembliesLocked(long nowMs) {
        if (assemblies.isEmpty()) {
            minAssemblyCreatedAtMs = Long.MAX_VALUE;
            return;
        }
        if (nowMs >= minAssemblyCreatedAtMs && nowMs - minAssemblyCreatedAtMs <= ASSEMBLY_TTL_MS) {
            return;
        }
        long nextMin = Long.MAX_VALUE;
        Iterator<Map.Entry<AssemblyKey, FrameAssembly>> it = assemblies.entrySet().iterator();
        while (it.hasNext()) {
            FrameAssembly asm = it.next().getValue();
            if (nowMs - asm.createdAtMs > ASSEMBLY_TTL_MS) {
                it.remove();
                asm.releaseBuffers(chunkBufferPool);
                expiredAssemblies.incrementAndGet();
            } else if (asm.createdAtMs < nextMin) {
                nextMin = asm.createdAtMs;
            }
        }
        minAssemblyCreatedAtMs = nextMin;
    }

    private void evictOldestIfAtCapLocked() {
        boolean evictedAny = false;
        while (assemblies.size() >= MAX_CONCURRENT_ASSEMBLIES) {
            Iterator<Map.Entry<AssemblyKey, FrameAssembly>> it = assemblies.entrySet().iterator();
            if (!it.hasNext()) {
                break;
            }
            FrameAssembly oldest = it.next().getValue();
            it.remove();
            oldest.releaseBuffers(chunkBufferPool);
            evictedAssemblies.incrementAndGet();
            evictedAny = true;
        }
        if (evictedAny) {
            recomputeMinCreatedAtLocked();
        }
    }

    private void recomputeMinCreatedAtLocked() {
        if (assemblies.isEmpty()) {
            minAssemblyCreatedAtMs = Long.MAX_VALUE;
            return;
        }
        long min = Long.MAX_VALUE;
        for (FrameAssembly asm : assemblies.values()) {
            if (asm.createdAtMs < min) {
                min = asm.createdAtMs;
            }
        }
        minAssemblyCreatedAtMs = min;
    }

    private void evictOverflowPendingRequests() {
        if (pendingRequests.size() < MAX_PENDING_REQUESTS) {
            return;
        }
        pendingRequests.entrySet().removeIf(e -> {
            if (e.getValue().future.isDone()) {
                e.getValue().cancelTimer();
                return true;
            }
            return false;
        });
        while (pendingRequests.size() >= MAX_PENDING_REQUESTS) {
            PendingRequest oldest = null;
            for (PendingRequest req : pendingRequests.values()) {
                if (oldest == null || req.createdAtMs < oldest.createdAtMs) {
                    oldest = req;
                }
            }
            if (oldest == null) {
                break;
            }
            if (pendingRequests.remove(oldest.requestId, oldest)) {
                oldest.cancelTimer();
                oldest.future.completeExceptionally(
                        new TimeoutException("Evicted due to max pending POV requests (" + MAX_PENDING_REQUESTS + ")"));
            }
        }
    }

    /** Zero-allocation fast path when companionUuid is already trimmed lowercase ASCII (typical UUID). */
    static String normalizeCompanionKey(String companionUuid) {
        int len = companionUuid.length();
        if (len == 0) {
            return "";
        }
        if (companionUuid.charAt(0) > ' ' && companionUuid.charAt(len - 1) > ' ') {
            boolean hasUpper = false;
            for (int i = 0; i < len; i++) {
                char c = companionUuid.charAt(i);
                if (c >= 'A' && c <= 'Z') {
                    hasUpper = true;
                    break;
                }
            }
            if (!hasUpper) {
                return companionUuid;
            }
        }
        return companionUuid.trim().toLowerCase(Locale.ROOT);
    }

    private static String normalizeEngine(String engine) {
        return (engine == null || engine.isBlank()) ? "unknown" : fastTrim(engine);
    }

    private static String fastTrim(String s) {
        int len = s.length();
        if (len == 0) {
            return "";
        }
        if (s.charAt(0) > ' ' && s.charAt(len - 1) > ' ') {
            return s;
        }
        return s.trim();
    }

    private record AssemblyKey(UUID senderUuid, String companionKey, String requestId) {
    }

    private static final class LatestFrameSlot {
        final PovFrame frame;
        private volatile String cachedBase64;

        LatestFrameSlot(PovFrame frame) {
            this.frame = frame;
        }

        String getOrEncodeBase64(AtomicLong cacheHits) {
            String cached = this.cachedBase64;
            if (cached != null) {
                cacheHits.incrementAndGet();
                return cached;
            }
            String encoded = Base64.getEncoder().encodeToString(frame.jpegBytes());
            this.cachedBase64 = encoded;
            return encoded;
        }
    }

    private record PendingSseHandoff(
            PovFrame frame,
            LatestFrameSlot slot,
            BiConsumer<String, JsonObject> publisher,
            boolean includeBase64,
            long generation
    ) {
    }

    private static final class FrameAssembly {
        final int totalChunks;
        final long createdAtMs;
        final byte[][] chunks;
        final int[] chunkLengths;
        int width;
        int height;
        String engine;
        int captureMs;
        float yaw;
        float pitch;
        boolean hasChunkZeroMeta;
        int received;
        long totalBytes;

        FrameAssembly(
                int totalChunks,
                long createdAtMs,
                int width,
                int height,
                String engine,
                int captureMs,
                float yaw,
                float pitch,
                boolean fromChunkZero
        ) {
            this.totalChunks = totalChunks;
            this.createdAtMs = createdAtMs;
            this.chunks = new byte[totalChunks][];
            this.chunkLengths = new int[totalChunks];
            this.width = width;
            this.height = height;
            this.engine = engine;
            this.captureMs = captureMs;
            this.yaw = yaw;
            this.pitch = pitch;
            this.hasChunkZeroMeta = fromChunkZero;
        }

        void releaseBuffers(ChunkBufferPool pool) {
            for (int i = 0; i < chunks.length; i++) {
                byte[] buf = chunks[i];
                if (buf != null) {
                    chunks[i] = null;
                    chunkLengths[i] = 0;
                    pool.release(buf);
                }
            }
        }

        void mergeMetadata(
                boolean fromChunkZero,
                int chunkWidth,
                int chunkHeight,
                String rawEngine,
                int chunkCaptureMs,
                float chunkYaw,
                float chunkPitch
        ) {
            if (fromChunkZero) {
                if (chunkWidth > 0) {
                    this.width = chunkWidth;
                }
                if (chunkHeight > 0) {
                    this.height = chunkHeight;
                }
                if (rawEngine != null && !rawEngine.isBlank()) {
                    this.engine = fastTrim(rawEngine);
                }
                if (chunkCaptureMs > 0 || this.captureMs == 0) {
                    this.captureMs = chunkCaptureMs;
                }
                this.yaw = chunkYaw;
                this.pitch = chunkPitch;
                this.hasChunkZeroMeta = true;
            } else if (!this.hasChunkZeroMeta) {
                if (this.width == 0 && chunkWidth > 0) {
                    this.width = chunkWidth;
                }
                if (this.height == 0 && chunkHeight > 0) {
                    this.height = chunkHeight;
                }
                if ("unknown".equals(this.engine) && rawEngine != null && !rawEngine.isBlank()) {
                    this.engine = fastTrim(rawEngine);
                }
                if (this.captureMs == 0 && chunkCaptureMs > 0) {
                    this.captureMs = chunkCaptureMs;
                }
            }
        }
    }

    /**
     * Two-tier bounded {@code byte[]} staging buffer pool guarded by {@code assemblyLock}.
     */
    private static final class ChunkBufferPool {
        private final ArrayDeque<byte[]> smallPool = new ArrayDeque<>(MAX_POOLED_CHUNKS_PER_TIER);
        private final ArrayDeque<byte[]> standardPool = new ArrayDeque<>(MAX_POOLED_CHUNKS_PER_TIER);
        long hits;
        long misses;

        byte[] acquire(int minBytes) {
            if (minBytes <= SMALL_CHUNK_BUF_BYTES) {
                byte[] pooled = smallPool.pollFirst();
                if (pooled != null) {
                    hits++;
                    return pooled;
                }
                misses++;
                return new byte[SMALL_CHUNK_BUF_BYTES];
            }
            if (minBytes <= STANDARD_CHUNK_BUF_BYTES) {
                byte[] pooled = standardPool.pollFirst();
                if (pooled != null) {
                    hits++;
                    return pooled;
                }
                misses++;
                return new byte[STANDARD_CHUNK_BUF_BYTES];
            }
            misses++;
            return new byte[minBytes];
        }

        void release(byte[] buf) {
            if (buf == null) {
                return;
            }
            if (buf.length == SMALL_CHUNK_BUF_BYTES && smallPool.size() < MAX_POOLED_CHUNKS_PER_TIER) {
                smallPool.offerFirst(buf);
            } else if (buf.length == STANDARD_CHUNK_BUF_BYTES && standardPool.size() < MAX_POOLED_CHUNKS_PER_TIER) {
                standardPool.offerFirst(buf);
            }
        }

        int pooledCount() {
            return smallPool.size() + standardPool.size();
        }

        void clear() {
            smallPool.clear();
            standardPool.clear();
        }

        void resetStats() {
            hits = 0L;
            misses = 0L;
        }
    }

    /**
     * Thread-safe bounded {@code int[]} RGB pixel buffer pool for zero-GC frame handoff.
     */
    private static final class PixelBufferPool {
        private final ArrayList<int[]> buffers = new ArrayList<>(MAX_POOLED_PIXEL_BUFFERS);
        private long hits;
        private long misses;

        synchronized int[] acquire(int minPixels) {
            int bestIdx = -1;
            int bestLen = Integer.MAX_VALUE;
            int maxAcceptable = minPixels <= (Integer.MAX_VALUE / 2) ? minPixels * 2 : Integer.MAX_VALUE;
            for (int i = 0; i < buffers.size(); i++) {
                int[] candidate = buffers.get(i);
                int len = candidate.length;
                if (len == minPixels) {
                    hits++;
                    return buffers.remove(i);
                }
                if (len >= minPixels && len <= maxAcceptable && len < bestLen) {
                    bestLen = len;
                    bestIdx = i;
                }
            }
            if (bestIdx >= 0) {
                hits++;
                return buffers.remove(bestIdx);
            }
            misses++;
            return new int[minPixels];
        }

        synchronized void release(int[] buffer) {
            if (buffer == null || buffer.length == 0 || buffer.length > MAX_POOLED_PIXELS) {
                return;
            }
            if (buffers.size() < MAX_POOLED_PIXEL_BUFFERS) {
                buffers.add(buffer);
            }
        }

        synchronized int pooledCount() {
            return buffers.size();
        }

        synchronized long hits() {
            return hits;
        }

        synchronized long misses() {
            return misses;
        }

        synchronized void clear() {
            buffers.clear();
        }

        synchronized void resetStats() {
            hits = 0L;
            misses = 0L;
        }
    }

    /**
     * Single-thread-confined reusable JPEG encoder used on {@code HANDOFF_EXECUTOR}. Reuses its
     * {@link BufferedImage} (resized only on dimension change), {@link ImageWriter},
     * {@link ImageWriteParam}, and backing {@link ByteArrayOutputStream} buffer.
     */
    private static final class ReusableJpegEncoder {
        private BufferedImage reusableImage;
        private int imageWidth;
        private int imageHeight;
        private ImageWriter writer;
        private ImageWriteParam writeParam;
        private final ReusableByteOutputStream baos = new ReusableByteOutputStream(32 * 1024);

        byte[] encodeRgbToJpeg(int[] rgbPixels, int width, int height, float quality) throws IOException {
            if (reusableImage == null || imageWidth != width || imageHeight != height) {
                reusableImage = new BufferedImage(width, height, BufferedImage.TYPE_INT_RGB);
                imageWidth = width;
                imageHeight = height;
            }
            int[] dst = ((DataBufferInt) reusableImage.getRaster().getDataBuffer()).getData();
            System.arraycopy(rgbPixels, 0, dst, 0, width * height);

            if (writer == null) {
                Iterator<ImageWriter> writers = ImageIO.getImageWritersByFormatName("jpeg");
                if (!writers.hasNext()) {
                    throw new IOException("No JPEG ImageWriter available");
                }
                writer = writers.next();
                writeParam = writer.getDefaultWriteParam();
                if (writeParam.canWriteCompressed()) {
                    writeParam.setCompressionMode(ImageWriteParam.MODE_EXPLICIT);
                }
            }
            if (writeParam.canWriteCompressed()) {
                writeParam.setCompressionQuality(quality);
            }

            baos.reset();
            try (MemoryCacheImageOutputStream ios = new MemoryCacheImageOutputStream(baos)) {
                writer.setOutput(ios);
                writer.write(null, new IIOImage(reusableImage, null, null), writeParam);
                ios.flush();
            } finally {
                writer.setOutput(null);
            }
            byte[] exact = baos.toExactBytes();
            baos.trimIfOversized(MAX_FRAME_BYTES);
            return exact;
        }
    }

    private static final class ReusableByteOutputStream extends ByteArrayOutputStream {
        ReusableByteOutputStream(int initialSize) {
            super(initialSize);
        }

        byte[] toExactBytes() {
            return Arrays.copyOf(this.buf, this.count);
        }

        void trimIfOversized(int maxRetainBytes) {
            if (this.buf.length > maxRetainBytes) {
                this.buf = new byte[64 * 1024];
            }
            this.count = 0;
        }
    }

    private static final class PendingRequest {
        final String requestId;
        final CompletableFuture<PovFrame> future;
        final long createdAtMs;
        private volatile ScheduledFuture<?> timer;
        private volatile boolean cancelled;

        PendingRequest(String requestId, CompletableFuture<PovFrame> future, long createdAtMs) {
            this.requestId = requestId;
            this.future = future;
            this.createdAtMs = createdAtMs;
        }

        void setTimer(ScheduledFuture<?> timer) {
            this.timer = timer;
            if (cancelled || future.isDone()) {
                if (timer != null) {
                    timer.cancel(false);
                }
            }
        }

        void cancelTimer() {
            cancelled = true;
            ScheduledFuture<?> t = this.timer;
            if (t != null) {
                t.cancel(false);
            }
        }
    }
}
