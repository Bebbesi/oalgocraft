package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads;
import java.util.ArrayList;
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
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.BiConsumer;
import java.util.function.LongSupplier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Pure-Java, thread-safe server-side POV frame chunk reassembly, latest-frame cache,
 * pending request/response correlation, and SSE event publication bus.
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

    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.companion.pov");
    private static final CompanionPovFrameBus INSTANCE = new CompanionPovFrameBus();
    private static final ScheduledExecutorService TIMEOUT_SCHEDULER =
            Executors.newSingleThreadScheduledExecutor(r -> {
                Thread t = new Thread(r, "oalgomind-pov-frame-timeout");
                t.setDaemon(true);
                return t;
            });

    private final Object assemblyLock = new Object();
    private final Map<String, FrameAssembly> assemblies = new LinkedHashMap<>();
    private final ConcurrentHashMap<String, PovFrame> latestFrames = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<String, PendingRequest> pendingRequests = new ConcurrentHashMap<>();

    private final AtomicLong acceptedChunks = new AtomicLong(0L);
    private final AtomicLong rejectedChunks = new AtomicLong(0L);
    private final AtomicLong completedFrames = new AtomicLong(0L);
    private final AtomicLong invalidJpegFrames = new AtomicLong(0L);
    private final AtomicLong expiredAssemblies = new AtomicLong(0L);
    private final AtomicLong evictedAssemblies = new AtomicLong(0L);
    private final AtomicLong oversizedRejections = new AtomicLong(0L);
    private final AtomicLong pendingTimeouts = new AtomicLong(0L);

    private volatile BiConsumer<String, JsonObject> eventPublisher;
    private volatile boolean emitBase64InSse = true;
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
            requestId = requestId == null ? "" : requestId.trim();
            companionUuid = companionUuid == null ? "" : companionUuid.trim();
            width = Math.max(0, width);
            height = Math.max(0, height);
            engine = (engine == null || engine.isBlank()) ? "unknown" : engine.trim();
            captureMs = Math.max(0, captureMs);
            yaw = Float.isFinite(yaw) ? yaw : 0.0f;
            pitch = Float.isFinite(pitch) ? pitch : 0.0f;
            jpegBytes = jpegBytes == null ? new byte[0] : jpegBytes.clone();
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
     * Overrides the millisecond clock (unit tests only). Pass {@code null} to restore system time.
     */
    public void setClockForTests(LongSupplier clock) {
        this.clockMs = clock != null ? clock : System::currentTimeMillis;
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
     * {@link #MAX_CHUNKS}, {@link #ASSEMBLY_TTL_MS}), validates JPEG header ({@code 0xFF 0xD8}) on
     * completion, stores the latest frame per companion, completes matching pending futures, and
     * notifies any configured SSE event publisher outside internal locks.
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
        String normCompanionUuid = companionUuid == null ? "" : companionUuid.trim();
        String normRequestId = requestId == null ? "" : requestId.trim();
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
        String assemblyKey = buildAssemblyKey(senderUuid, normCompanionUuid, normRequestId);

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
                if (!normRequestId.isEmpty()) {
                    assemblies.remove(assemblyKey);
                }
                acceptedChunks.incrementAndGet();
                assembled = data.clone();
            } else {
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
                } else if (asm.totalChunks != totalChunks) {
                    assemblies.remove(assemblyKey);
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

                byte[] existing = asm.chunks[chunkIndex];
                long nextTotal = asm.totalBytes - (existing == null ? 0L : existing.length) + data.length;
                if (nextTotal > MAX_FRAME_BYTES) {
                    assemblies.remove(assemblyKey);
                    rejectedChunks.incrementAndGet();
                    oversizedRejections.incrementAndGet();
                    return;
                }
                if (existing == null) {
                    asm.received++;
                }
                asm.chunks[chunkIndex] = data.clone();
                asm.totalBytes = nextTotal;
                acceptedChunks.incrementAndGet();

                if (asm.received == asm.totalChunks) {
                    assemblies.remove(assemblyKey);
                    assembled = new byte[(int) asm.totalBytes];
                    int offset = 0;
                    for (byte[] part : asm.chunks) {
                        if (part == null) {
                            rejectedChunks.incrementAndGet();
                            return;
                        }
                        System.arraycopy(part, 0, assembled, offset, part.length);
                        offset += part.length;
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

        PovFrame frame = new PovFrame(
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

        storeLatestFrame(frame);
        completedFrames.incrementAndGet();

        if (!normRequestId.isEmpty()) {
            PendingRequest pending = pendingRequests.remove(normRequestId);
            if (pending != null) {
                pending.cancelTimer();
                pending.future.complete(frame);
            }
        }

        BiConsumer<String, JsonObject> publisher = this.eventPublisher;
        if (publisher != null) {
            try {
                publisher.accept(EVENT_TOPIC, frameToJson(frame, emitBase64InSse));
            } catch (Throwable t) {
                LOG.debug("[oalgomind] POV SSE event publisher threw: {}", t.getMessage());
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
        String normReqId = requestId.trim();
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
        PendingRequest entry = pendingRequests.remove(requestId.trim());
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
        PovFrame frame = latestFrames.get(normalizeCompanionKey(companionUuid));
        if (frame == null) {
            return Optional.empty();
        }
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
     * Converts a {@link PovFrame} into the standard OalgoMind {@code companion.pov} JSON envelope.
     */
    public JsonObject frameToJson(PovFrame frame, boolean includeBase64) {
        if (frame == null) {
            return JsonUtil.err("NO_FRAME", "POV frame is null");
        }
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
            out.addProperty("base64", Base64.getEncoder().encodeToString(frame.jpegBytes()));
        }
        return out;
    }

    /**
     * Returns diagnostic status and counters for this POV frame bus.
     */
    public JsonObject statusJson() {
        long nowMs = clockMs.getAsLong();
        int inFlight;
        synchronized (assemblyLock) {
            evictExpiredAssembliesLocked(nowMs);
            inFlight = assemblies.size();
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
        out.addProperty("acceptedChunks", acceptedChunks.get());
        out.addProperty("rejectedChunks", rejectedChunks.get());
        out.addProperty("completedFrames", completedFrames.get());
        out.addProperty("invalidJpegFrames", invalidJpegFrames.get());
        out.addProperty("expiredAssemblies", expiredAssemblies.get());
        out.addProperty("evictedAssemblies", evictedAssemblies.get());
        out.addProperty("oversizedRejections", oversizedRejections.get());
        out.addProperty("pendingTimeouts", pendingTimeouts.get());

        JsonArray latestArr = new JsonArray();
        for (PovFrame f : latestFrames.values()) {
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
     * Clears all in-flight assemblies, cached latest frames, and pending requests (cancelling
     * timeout timers). Intended for server shutdown cleanup; preserves registered event publisher.
     */
    public void clearAll() {
        synchronized (assemblyLock) {
            assemblies.clear();
        }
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
     */
    public void resetForTests() {
        this.eventPublisher = null;
        this.emitBase64InSse = true;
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

    private void storeLatestFrame(PovFrame frame) {
        String key = normalizeCompanionKey(frame.companionUuid());
        latestFrames.compute(key, (k, prev) ->
                (prev == null || frame.receivedAtMs() >= prev.receivedAtMs()) ? frame : prev);
        if (latestFrames.size() > MAX_TRACKED_COMPANIONS) {
            evictOldestLatestFrame(key);
        }
    }

    private void evictOldestLatestFrame(String protectKey) {
        String oldestKey = null;
        long oldestTs = Long.MAX_VALUE;
        for (Map.Entry<String, PovFrame> e : latestFrames.entrySet()) {
            if (e.getKey().equals(protectKey)) {
                continue;
            }
            long ts = e.getValue().receivedAtMs();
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
        Iterator<Map.Entry<String, FrameAssembly>> it = assemblies.entrySet().iterator();
        while (it.hasNext()) {
            FrameAssembly asm = it.next().getValue();
            if (nowMs - asm.createdAtMs > ASSEMBLY_TTL_MS) {
                it.remove();
                expiredAssemblies.incrementAndGet();
            }
        }
    }

    private void evictOldestIfAtCapLocked() {
        while (assemblies.size() >= MAX_CONCURRENT_ASSEMBLIES) {
            Iterator<Map.Entry<String, FrameAssembly>> it = assemblies.entrySet().iterator();
            if (!it.hasNext()) {
                break;
            }
            it.next();
            it.remove();
            evictedAssemblies.incrementAndGet();
        }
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

    private static String normalizeCompanionKey(String companionUuid) {
        return companionUuid.trim().toLowerCase(Locale.ROOT);
    }

    private static String normalizeEngine(String engine) {
        return (engine == null || engine.isBlank()) ? "unknown" : engine.trim();
    }

    private static String buildAssemblyKey(UUID senderUuid, String companionUuid, String requestId) {
        String senderPart = senderUuid != null ? senderUuid.toString() : "anon";
        return senderPart + "|" + normalizeCompanionKey(companionUuid) + "|" + requestId;
    }

    private static final class FrameAssembly {
        final int totalChunks;
        final long createdAtMs;
        final byte[][] chunks;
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
            this.width = width;
            this.height = height;
            this.engine = engine;
            this.captureMs = captureMs;
            this.yaw = yaw;
            this.pitch = pitch;
            this.hasChunkZeroMeta = fromChunkZero;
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
                    this.engine = rawEngine.trim();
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
                    this.engine = rawEngine.trim();
                }
                if (this.captureMs == 0 && chunkCaptureMs > 0) {
                    this.captureMs = chunkCaptureMs;
                }
            }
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
