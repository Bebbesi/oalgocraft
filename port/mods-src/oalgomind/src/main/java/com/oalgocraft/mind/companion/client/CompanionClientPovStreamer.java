package com.oalgocraft.mind.companion.client;

import com.oalgocraft.mind.companion.client.AzyOffscreenGpuPovRenderer.CapturedPovImage;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.client.Minecraft;
import net.minecraft.world.entity.Entity;
import net.neoforged.neoforge.client.network.ClientPacketDistributor;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Client-side POV capture controller and throttled continuous streamer for AI companions.
 *
 * <p>Handles S2C {@link CompanionPovPayloads.PovCaptureRequestPayload} and
 * {@link CompanionPovPayloads.PovStreamConfigPayload}, routes every capture cleanly through
 * Engine A ({@link AzyOffscreenGpuPovRenderer}, only when Iris/Sodium/RenderPearl-safe) and
 * Engine B ({@link AzyClientTexturedPovRenderer}, primary shader-safe zero-flicker raymarcher on
 * OalgoCraft), chunks JPEGs into {@code <= 32 KiB} {@link CompanionPovPayloads.PovFrameChunkPayload}
 * packets via {@link ClientPacketDistributor#sendToServer}, and maintains a lightweight read-only
 * preview/status snapshot for {@code CompanionPovHudPreview}.
 *
 * <p>Never touches the player's camera entity, main swapchain, or raw GPU/shader state.
 */
public final class CompanionClientPovStreamer {
    public static final float MIN_STREAM_FPS = 0.1f;
    public static final float MAX_STREAM_FPS = 1.0f;
    public static final float DEFAULT_STREAM_FPS = 0.5f;

    public static final long MIN_CAPTURE_INTERVAL_MS = 1_000L;
    public static final long MAX_CAPTURE_INTERVAL_MS = 10_000L;
    public static final long MISSING_ENTITY_BACKOFF_MS = 2_000L;
    public static final int ADAPTIVE_SLOW_CAPTURE_THRESHOLD_MS = 40;
    public static final int ADAPTIVE_SLOW_CAPTURE_MULTIPLIER = 4;

    public static final int DEFAULT_WIDTH = AzyClientTexturedPovRenderer.DEFAULT_WIDTH;
    public static final int DEFAULT_HEIGHT = AzyClientTexturedPovRenderer.DEFAULT_HEIGHT;
    public static final float DEFAULT_QUALITY = AzyClientTexturedPovRenderer.DEFAULT_QUALITY;

    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.pov.streamer");

    private static final AtomicReference<StreamConfigState> STREAM_CONFIG =
            new AtomicReference<>(StreamConfigState.DISABLED);
    private static final AtomicBoolean CAPTURE_IN_FLIGHT = new AtomicBoolean(false);
    private static final AtomicLong NEXT_STREAM_DUE_MS = new AtomicLong(0L);
    private static final AtomicLong STREAM_SEQ = new AtomicLong(0L);
    private static final AtomicLong TOTAL_FRAMES_CAPTURED = new AtomicLong(0L);
    private static final AtomicLong TOTAL_FRAMES_SENT = new AtomicLong(0L);
    private static final AtomicReference<byte[]> LATEST_PREVIEW_JPEG = new AtomicReference<>(new byte[0]);
    private static final AtomicReference<PovStreamStatus> STREAM_STATUS =
            new AtomicReference<>(PovStreamStatus.IDLE);

    private CompanionClientPovStreamer() {
    }

    /**
     * Immutable, zero-allocation-to-read client POV stream &amp; last-frame status snapshot
     * designed for per-frame HUD badge rendering ({@code CompanionPovHudPreview}).
     */
    public record PovStreamStatus(
            boolean streamingActive,
            boolean captureInFlight,
            String companionUuid,
            String companionName,
            String engine,
            int width,
            int height,
            int captureMs,
            long lastCaptureEpochMs,
            float targetFps,
            long totalFramesCaptured,
            long totalFramesSent
    ) {
        public static final PovStreamStatus IDLE = new PovStreamStatus(
                false, false, "", "", "", 0, 0, 0, 0L, 0.0f, 0L, 0L
        );

        public PovStreamStatus {
            companionUuid = companionUuid != null ? companionUuid : "";
            companionName = companionName != null ? companionName : "";
            engine = engine != null ? engine : "";
            width = Math.max(0, width);
            height = Math.max(0, height);
            captureMs = Math.max(0, captureMs);
            lastCaptureEpochMs = Math.max(0L, lastCaptureEpochMs);
            targetFps = Float.isFinite(targetFps) ? Math.max(0.0f, targetFps) : 0.0f;
            totalFramesCaptured = Math.max(0L, totalFramesCaptured);
            totalFramesSent = Math.max(0L, totalFramesSent);
        }

        /** Returns {@code true} when at least one valid POV frame has been captured in this session. */
        public boolean hasFrame() {
            return width > 0 && height > 0 && lastCaptureEpochMs > 0L;
        }
    }

    private record StreamConfigState(
            String companionUuid,
            boolean enabled,
            float targetFps,
            int width,
            int height,
            float quality
    ) {
        static final StreamConfigState DISABLED = new StreamConfigState(
                "", false, 0.0f, DEFAULT_WIDTH, DEFAULT_HEIGHT, DEFAULT_QUALITY
        );
    }

    /**
     * Handles an S2C one-shot POV capture request by capturing from the requested companion's eye
     * POV via Engine A -&gt; Engine B and uploading chunked JPEG packets back to the server.
     */
    public static void handleCaptureRequest(CompanionPovPayloads.PovCaptureRequestPayload req) {
        if (req == null) {
            return;
        }
        Minecraft mc;
        try {
            mc = Minecraft.getInstance();
        } catch (Throwable t) {
            LOG.debug("[oalgomind] Ignoring POV capture request; Minecraft client unavailable: {}", t.getMessage());
            return;
        }
        if (mc == null || mc.level == null) {
            return;
        }
        if (!mc.isSameThread()) {
            mc.execute(() -> handleCaptureRequest(req));
            return;
        }
        if (!CAPTURE_IN_FLIGHT.compareAndSet(false, true)) {
            LOG.debug("[oalgomind] Skipping overlapping POV capture request {}", req.requestId());
            return;
        }
        updateCaptureInFlightFlag(true);
        try {
            Entity companion = findClientCompanionEntity(mc, req.companionUuid(), req.companionName());
            if (companion == null) {
                LOG.debug("[oalgomind] POV capture request {} skipped: companion not loaded (uuid={}, name={})",
                        req.requestId(), req.companionUuid(), req.companionName());
                return;
            }

            Optional<CapturedPovImage> capturedOpt = captureCompanionPov(
                    mc,
                    companion,
                    req.width(),
                    req.height(),
                    req.quality(),
                    req.overrideYaw(),
                    req.overridePitch(),
                    req.useOverrideAngles()
            );
            if (capturedOpt.isEmpty()) {
                LOG.debug("[oalgomind] POV capture request {} produced no valid JPEG frame", req.requestId());
                return;
            }

            CapturedPovImage image = ensureWithinWireLimit(
                    mc,
                    companion,
                    capturedOpt.get(),
                    req.overrideYaw(),
                    req.overridePitch(),
                    req.useOverrideAngles()
            );
            if (image == null || !image.isValidJpeg()) {
                return;
            }

            String resolvedUuid = companion.getUUID().toString();
            String resolvedName = resolveEntityDisplayName(companion, req.companionName());
            recordLocalPreview(resolvedUuid, resolvedName, image);

            boolean uploaded = sendFrameChunks(mc, req.requestId(), resolvedUuid, image);
            if (uploaded) {
                refreshStatusCounters(resolvedUuid, resolvedName, image);
            }

            // Gently space out any active continuous stream tick after a manual one-shot capture.
            StreamConfigState streamCfg = STREAM_CONFIG.get();
            if (streamCfg.enabled()) {
                long spacingMs = Math.max(500L, computeAdaptiveDelayMs(streamCfg.targetFps(), image.captureMs()));
                NEXT_STREAM_DUE_MS.set(System.currentTimeMillis() + spacingMs);
            }
        } catch (Throwable t) {
            LOG.warn("[oalgomind] POV capture request {} failed: {}", req.requestId(), t.getMessage());
        } finally {
            CAPTURE_IN_FLIGHT.set(false);
            updateCaptureInFlightFlag(false);
        }
    }

    /**
     * Handles an S2C continuous POV stream configuration update (start, adjust cadence, or stop).
     */
    public static void handleStreamConfig(CompanionPovPayloads.PovStreamConfigPayload cfg) {
        if (cfg == null) {
            return;
        }
        if (!cfg.enabled()) {
            STREAM_CONFIG.set(StreamConfigState.DISABLED);
            NEXT_STREAM_DUE_MS.set(0L);
            updateStreamConfigStatus(StreamConfigState.DISABLED, "");
            return;
        }

        float clampedFps = clampStreamFps(cfg.targetFps());
        int clampedW = AzyClientTexturedPovRenderer.clampWidth(cfg.width());
        int clampedH = AzyClientTexturedPovRenderer.clampHeight(cfg.height());
        float clampedQ = AzyClientTexturedPovRenderer.clampQuality(cfg.quality());
        String targetUuid = safeTrim(cfg.companionUuid());

        StreamConfigState nextState = new StreamConfigState(
                targetUuid, true, clampedFps, clampedW, clampedH, clampedQ
        );
        STREAM_CONFIG.set(nextState);
        NEXT_STREAM_DUE_MS.set(0L);

        String rosterName = resolveRosterName(targetUuid);
        updateStreamConfigStatus(nextState, rosterName);
    }

    /**
     * Client post-tick hook invoked by {@link CompanionClientSetup}.
     * Zero-allocation fast path when continuous POV streaming is disabled; strictly throttled to
     * {@code 0.1..1.0 FPS} with non-overlapping execution and adaptive slow-frame backoff when active.
     */
    public static void onClientTick(Minecraft mc) {
        StreamConfigState cfg = STREAM_CONFIG.get();
        if (!cfg.enabled()) {
            return;
        }
        if (mc == null || mc.level == null || mc.player == null || mc.getConnection() == null || mc.isPaused()) {
            return;
        }
        long now = System.currentTimeMillis();
        if (now < NEXT_STREAM_DUE_MS.get()) {
            return;
        }
        if (!CAPTURE_IN_FLIGHT.compareAndSet(false, true)) {
            return;
        }
        updateCaptureInFlightFlag(true);
        try {
            long baseIntervalMs = computeStreamIntervalMs(cfg.targetFps());
            Entity companion = findClientCompanionEntity(mc, cfg.companionUuid(), "");
            if (companion == null) {
                NEXT_STREAM_DUE_MS.set(now + Math.max(baseIntervalMs, MISSING_ENTITY_BACKOFF_MS));
                return;
            }

            Optional<CapturedPovImage> capturedOpt = captureCompanionPov(
                    mc,
                    companion,
                    cfg.width(),
                    cfg.height(),
                    cfg.quality(),
                    0.0f,
                    0.0f,
                    false
            );
            if (capturedOpt.isEmpty()) {
                NEXT_STREAM_DUE_MS.set(System.currentTimeMillis() + baseIntervalMs);
                return;
            }

            CapturedPovImage image = ensureWithinWireLimit(mc, companion, capturedOpt.get(), 0.0f, 0.0f, false);
            if (image == null || !image.isValidJpeg()) {
                NEXT_STREAM_DUE_MS.set(System.currentTimeMillis() + baseIntervalMs);
                return;
            }

            String resolvedUuid = companion.getUUID().toString();
            String resolvedName = resolveEntityDisplayName(companion, "");
            recordLocalPreview(resolvedUuid, resolvedName, image);

            String streamReqId = "stream-" + STREAM_SEQ.incrementAndGet();
            boolean uploaded = sendFrameChunks(mc, streamReqId, resolvedUuid, image);
            if (uploaded) {
                refreshStatusCounters(resolvedUuid, resolvedName, image);
            }

            long nextDelayMs = computeAdaptiveDelayMs(cfg.targetFps(), image.captureMs());
            NEXT_STREAM_DUE_MS.set(System.currentTimeMillis() + nextDelayMs);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] Continuous POV stream tick error: {}", t.getMessage());
            NEXT_STREAM_DUE_MS.set(System.currentTimeMillis() + computeStreamIntervalMs(cfg.targetFps()));
        } finally {
            CAPTURE_IN_FLIGHT.set(false);
            updateCaptureInFlightFlag(false);
        }
    }

    /**
     * Resets all client-side POV streaming config, throttle state, preview buffers, and renderer
     * caches on logout/disconnect.
     */
    public static void resetClientState() {
        STREAM_CONFIG.set(StreamConfigState.DISABLED);
        CAPTURE_IN_FLIGHT.set(false);
        NEXT_STREAM_DUE_MS.set(0L);
        STREAM_SEQ.set(0L);
        TOTAL_FRAMES_CAPTURED.set(0L);
        TOTAL_FRAMES_SENT.set(0L);
        LATEST_PREVIEW_JPEG.set(new byte[0]);
        STREAM_STATUS.set(PovStreamStatus.IDLE);
        AzyClientTexturedPovRenderer.clearCaches();
        CompanionPovRenderGuard.clearAll();
    }

    /**
     * Shared zero-flicker Engine A -&gt; Engine B capture pipeline used by both
     * {@link CompanionClientPovStreamer} and local {@link CompanionPovCapture}.
     *
     * <p>Attempts Engine A ({@link AzyOffscreenGpuPovRenderer}) strictly when
     * {@link AzyOffscreenGpuPovRenderer#isGpuOffscreenSafe()} holds; otherwise (and always on
     * OalgoCraft clients with Iris/Bliss or Sodium) executes Engine B
     * ({@link AzyClientTexturedPovRenderer}).
     */
    public static Optional<CapturedPovImage> captureCompanionPov(
            Minecraft mc,
            Entity companion,
            int width,
            int height,
            float quality,
            float overrideYaw,
            float overridePitch,
            boolean useOverrideAngles
    ) {
        if (mc == null || mc.level == null || companion == null || companion.isRemoved()) {
            return Optional.empty();
        }
        int w = AzyClientTexturedPovRenderer.clampWidth(width);
        int h = AzyClientTexturedPovRenderer.clampHeight(height);
        float q = AzyClientTexturedPovRenderer.clampQuality(quality);

        float effYaw = useOverrideAngles && Float.isFinite(overrideYaw)
                ? overrideYaw
                : companion.getYHeadRot();
        float effPitch = useOverrideAngles && Float.isFinite(overridePitch)
                ? Math.max(-90.0f, Math.min(90.0f, overridePitch))
                : companion.getXRot();

        // Engine A: Iris/Sodium/RenderPearl-guarded off-screen GPU renderer (only if strictly safe).
        if (AzyOffscreenGpuPovRenderer.isGpuOffscreenSafe()) {
            Optional<CapturedPovImage> gpuResult = AzyOffscreenGpuPovRenderer.tryCaptureOffscreenGpu(
                    mc, companion, w, h, q, effYaw, effPitch
            );
            if (gpuResult.isPresent() && gpuResult.get().isValidJpeg()) {
                return gpuResult;
            }
        }

        // Engine B: Primary shader-safe, zero-flicker Client Textured 3D Perspective DDA Raymarcher.
        CapturedPovImage raymarchResult = AzyClientTexturedPovRenderer.renderPov(
                mc, companion, w, h, q, overrideYaw, overridePitch, useOverrideAngles
        );
        if (raymarchResult != null && raymarchResult.isValidJpeg()) {
            return Optional.of(raymarchResult);
        }
        return Optional.empty();
    }

    /**
     * Locates a loaded client-side companion entity inside {@code mc.level.entitiesForRendering()}
     * by UUID or name (also resolving roster UUIDs via {@link CompanionClientBridge}). Never falls
     * back to {@code mc.player}.
     */
    public static Entity findClientCompanionEntity(Minecraft mc, String companionUuid, String companionName) {
        if (mc == null || mc.level == null) {
            return null;
        }
        String uuidNeedle = safeTrim(companionUuid);
        String nameNeedle = safeTrim(companionName);

        String rosterUuid = "";
        if (uuidNeedle.isEmpty() && !nameNeedle.isEmpty()) {
            rosterUuid = CompanionClientBridge.findByNameOrUuid(nameNeedle)
                    .map(CompanionClientBridge.CompanionRosterEntry::uuid)
                    .orElse("");
        }

        Entity companionNameMatch = null;
        Entity genericNameMatch = null;
        OalgoCompanionEntity firstCompanion = null;

        for (Entity entity : mc.level.entitiesForRendering()) {
            if (entity == null || entity.isRemoved() || !entity.isAlive()) {
                continue;
            }
            String entityUuid = entity.getUUID().toString();
            if (!uuidNeedle.isEmpty() && entityUuid.equalsIgnoreCase(uuidNeedle)) {
                return entity;
            }
            if (!rosterUuid.isEmpty() && entityUuid.equalsIgnoreCase(rosterUuid)) {
                return entity;
            }
            if (entity instanceof OalgoCompanionEntity comp) {
                if (firstCompanion == null) {
                    firstCompanion = comp;
                }
                if (!nameNeedle.isEmpty() && companionNameMatch == null
                        && comp.getCompanionName().equalsIgnoreCase(nameNeedle)) {
                    companionNameMatch = comp;
                }
            }
            if (!nameNeedle.isEmpty() && genericNameMatch == null && entity != mc.player) {
                String displayName = entity.getName() != null ? entity.getName().getString() : "";
                if (!displayName.isEmpty() && displayName.equalsIgnoreCase(nameNeedle)) {
                    genericNameMatch = entity;
                }
            }
        }

        if (companionNameMatch != null) {
            return companionNameMatch;
        }
        if (genericNameMatch != null) {
            return genericNameMatch;
        }
        if (uuidNeedle.isEmpty() && nameNeedle.isEmpty()) {
            return firstCompanion;
        }
        return null;
    }

    /** Records a locally captured POV frame into the preview JPEG buffer and HUD status snapshot. */
    public static void recordLocalPreview(Entity companion, CapturedPovImage image) {
        if (image == null || !image.isValidJpeg()) {
            return;
        }
        String uuid = companion != null ? companion.getUUID().toString() : "";
        String name = resolveEntityDisplayName(companion, "");
        recordLocalPreview(uuid, name, image);
    }

    private static void recordLocalPreview(String companionUuid, String companionName, CapturedPovImage image) {
        if (image == null || !image.isValidJpeg()) {
            return;
        }
        LATEST_PREVIEW_JPEG.set(image.jpegBytes().clone());
        long capturedCount = TOTAL_FRAMES_CAPTURED.incrementAndGet();
        long now = System.currentTimeMillis();
        StreamConfigState cfg = STREAM_CONFIG.get();
        String normUuid = safeTrim(companionUuid);
        String normName = safeTrim(companionName);
        STREAM_STATUS.updateAndGet(prev -> new PovStreamStatus(
                cfg.enabled(),
                CAPTURE_IN_FLIGHT.get(),
                !normUuid.isEmpty() ? normUuid : prev.companionUuid(),
                !normName.isEmpty() ? normName : prev.companionName(),
                image.engine(),
                image.width(),
                image.height(),
                image.captureMs(),
                now,
                cfg.enabled() ? cfg.targetFps() : 0.0f,
                capturedCount,
                TOTAL_FRAMES_SENT.get()
        ));
    }

    private static void refreshStatusCounters(String companionUuid, String companionName, CapturedPovImage image) {
        StreamConfigState cfg = STREAM_CONFIG.get();
        String normUuid = safeTrim(companionUuid);
        String normName = safeTrim(companionName);
        STREAM_STATUS.updateAndGet(prev -> new PovStreamStatus(
                cfg.enabled(),
                CAPTURE_IN_FLIGHT.get(),
                !normUuid.isEmpty() ? normUuid : prev.companionUuid(),
                !normName.isEmpty() ? normName : prev.companionName(),
                image != null ? image.engine() : prev.engine(),
                image != null ? image.width() : prev.width(),
                image != null ? image.height() : prev.height(),
                image != null ? image.captureMs() : prev.captureMs(),
                prev.lastCaptureEpochMs() > 0L ? prev.lastCaptureEpochMs() : System.currentTimeMillis(),
                cfg.enabled() ? cfg.targetFps() : 0.0f,
                TOTAL_FRAMES_CAPTURED.get(),
                TOTAL_FRAMES_SENT.get()
        ));
    }

    private static void updateStreamConfigStatus(StreamConfigState cfg, String fallbackName) {
        String normFallbackName = safeTrim(fallbackName);
        STREAM_STATUS.updateAndGet(prev -> {
            String uuid = cfg.enabled() && !cfg.companionUuid().isEmpty()
                    ? cfg.companionUuid()
                    : prev.companionUuid();
            String name = !normFallbackName.isEmpty() ? normFallbackName : prev.companionName();
            return new PovStreamStatus(
                    cfg.enabled(),
                    CAPTURE_IN_FLIGHT.get(),
                    uuid,
                    name,
                    prev.engine(),
                    prev.width(),
                    prev.height(),
                    prev.captureMs(),
                    prev.lastCaptureEpochMs(),
                    cfg.enabled() ? cfg.targetFps() : 0.0f,
                    TOTAL_FRAMES_CAPTURED.get(),
                    TOTAL_FRAMES_SENT.get()
            );
        });
    }

    private static void updateCaptureInFlightFlag(boolean inFlight) {
        STREAM_STATUS.updateAndGet(prev -> new PovStreamStatus(
                prev.streamingActive(),
                inFlight,
                prev.companionUuid(),
                prev.companionName(),
                prev.engine(),
                prev.width(),
                prev.height(),
                prev.captureMs(),
                prev.lastCaptureEpochMs(),
                prev.targetFps(),
                prev.totalFramesCaptured(),
                prev.totalFramesSent()
        ));
    }

    static boolean tryAcquireCaptureSlot() {
        if (CAPTURE_IN_FLIGHT.compareAndSet(false, true)) {
            updateCaptureInFlightFlag(true);
            return true;
        }
        return false;
    }

    static void releaseCaptureSlot() {
        CAPTURE_IN_FLIGHT.set(false);
        updateCaptureInFlightFlag(false);
    }

    // -------------------------------------------------------------------------
    // Read-only status & preview getters (for CompanionPovHudPreview)
    // -------------------------------------------------------------------------

    /** Returns the latest immutable POV stream &amp; frame status snapshot (zero allocation). */
    public static PovStreamStatus getStreamStatus() {
        return STREAM_STATUS.get();
    }

    /** Returns {@code true} when continuous POV streaming is currently enabled. */
    public static boolean isStreamingActive() {
        return STREAM_CONFIG.get().enabled();
    }

    /** Returns a defensive copy of the most recently captured POV JPEG bytes, or empty array if none. */
    public static byte[] getLatestPreviewJpeg() {
        byte[] bytes = LATEST_PREVIEW_JPEG.get();
        return bytes != null && bytes.length > 0 ? bytes.clone() : new byte[0];
    }

    /** Returns epoch milliseconds when the latest preview frame was captured, or {@code 0} if none. */
    public static long getLatestPreviewEpochMs() {
        return STREAM_STATUS.get().lastCaptureEpochMs();
    }

    /** Returns the display name of the companion for the active stream or latest captured frame. */
    public static String getLatestCompanionName() {
        return STREAM_STATUS.get().companionName();
    }

    /** Returns the POV engine ID that rendered the latest captured frame (e.g. {@code client_textured_raymarch}). */
    public static String getLatestEngine() {
        return STREAM_STATUS.get().engine();
    }

    /** Returns the pixel width of the latest captured POV frame, or {@code 0} if none. */
    public static int getLatestWidth() {
        return STREAM_STATUS.get().width();
    }

    /** Returns the pixel height of the latest captured POV frame, or {@code 0} if none. */
    public static int getLatestHeight() {
        return STREAM_STATUS.get().height();
    }

    /** Returns the render/encode duration in milliseconds of the latest captured POV frame. */
    public static int getLatestCaptureMs() {
        return STREAM_STATUS.get().captureMs();
    }

    /** Returns the active continuous stream target FPS ({@code 0.1..1.0}), or {@code 0.0} when stopped. */
    public static float getTargetFps() {
        StreamConfigState cfg = STREAM_CONFIG.get();
        return cfg.enabled() ? cfg.targetFps() : 0.0f;
    }

    // -------------------------------------------------------------------------
    // Pure-Java throttling & chunk-splitting helpers (unit-testable)
    // -------------------------------------------------------------------------

    /** Clamps continuous stream FPS to {@code [0.1, 1.0]}, defaulting non-positive/NaN to {@code 0.5}. */
    public static float clampStreamFps(float rawFps) {
        if (!Float.isFinite(rawFps) || rawFps <= 0.0f) {
            return DEFAULT_STREAM_FPS;
        }
        return Math.max(MIN_STREAM_FPS, Math.min(MAX_STREAM_FPS, rawFps));
    }

    /** Converts a target FPS into a bounded capture interval in milliseconds ({@code 1000..10000 ms}). */
    public static long computeStreamIntervalMs(float targetFps) {
        float fps = clampStreamFps(targetFps);
        long intervalMs = Math.round(1000.0 / fps);
        return Math.max(MIN_CAPTURE_INTERVAL_MS, Math.min(MAX_CAPTURE_INTERVAL_MS, intervalMs));
    }

    /**
     * Computes the next stream capture delay, adding adaptive backoff whenever a frame render took
     * longer than {@link #ADAPTIVE_SLOW_CAPTURE_THRESHOLD_MS} so client FPS is never starved.
     */
    public static long computeAdaptiveDelayMs(float targetFps, int lastCaptureMs) {
        long baseMs = computeStreamIntervalMs(targetFps);
        if (lastCaptureMs > ADAPTIVE_SLOW_CAPTURE_THRESHOLD_MS) {
            long adaptiveMs = (long) lastCaptureMs * ADAPTIVE_SLOW_CAPTURE_MULTIPLIER;
            return Math.max(baseMs, Math.min(MAX_CAPTURE_INTERVAL_MS, adaptiveMs));
        }
        return baseMs;
    }

    /**
     * Slices a valid {@link CapturedPovImage} into ordered {@code <= 32 KiB}
     * {@link CompanionPovPayloads.PovFrameChunkPayload} packets ready for C2S transmission.
     * Returns an empty list if the image is invalid or exceeds {@link CompanionPovPayloads#MAX_FRAME_BYTES}.
     */
    public static List<CompanionPovPayloads.PovFrameChunkPayload> sliceFrameForUpload(
            String requestId,
            String companionUuid,
            CapturedPovImage image
    ) {
        if (image == null || !image.isValidJpeg()) {
            return List.of();
        }
        byte[] bytes = image.jpegBytes();
        if (bytes.length > CompanionPovPayloads.MAX_FRAME_BYTES) {
            return List.of();
        }
        return CompanionPovPayloads.splitFrameToChunks(
                requestId != null ? requestId : "",
                companionUuid != null ? companionUuid : "",
                image.width(),
                image.height(),
                image.engine(),
                image.captureMs(),
                image.yaw(),
                image.pitch(),
                bytes
        );
    }

    private static CapturedPovImage ensureWithinWireLimit(
            Minecraft mc,
            Entity companion,
            CapturedPovImage image,
            float overrideYaw,
            float overridePitch,
            boolean useOverrideAngles
    ) {
        if (image == null || !image.isValidJpeg()) {
            return null;
        }
        if (image.jpegBytes().length <= CompanionPovPayloads.MAX_FRAME_BYTES) {
            return image;
        }
        LOG.warn("[oalgomind] POV JPEG exceeded {} bytes ({}); retrying compact quality",
                CompanionPovPayloads.MAX_FRAME_BYTES, image.jpegBytes().length);
        int retryW = Math.min(image.width(), 512);
        int retryH = Math.min(image.height(), 288);
        Optional<CapturedPovImage> compact = captureCompanionPov(
                mc, companion, retryW, retryH, 0.50f, overrideYaw, overridePitch, useOverrideAngles
        );
        if (compact.isPresent()
                && compact.get().isValidJpeg()
                && compact.get().jpegBytes().length <= CompanionPovPayloads.MAX_FRAME_BYTES) {
            return compact.get();
        }
        return null;
    }

    private static boolean sendFrameChunks(
            Minecraft mc,
            String requestId,
            String companionUuid,
            CapturedPovImage image
    ) {
        if (mc == null || mc.getConnection() == null) {
            return false;
        }
        List<CompanionPovPayloads.PovFrameChunkPayload> chunks =
                sliceFrameForUpload(requestId, companionUuid, image);
        if (chunks.isEmpty()) {
            return false;
        }
        for (CompanionPovPayloads.PovFrameChunkPayload chunk : chunks) {
            ClientPacketDistributor.sendToServer(chunk);
        }
        TOTAL_FRAMES_SENT.incrementAndGet();
        return true;
    }

    private static String resolveEntityDisplayName(Entity entity, String fallbackName) {
        if (entity instanceof OalgoCompanionEntity comp) {
            String cname = safeTrim(comp.getCompanionName());
            if (!cname.isEmpty()) {
                return cname;
            }
        }
        if (entity != null && entity.getName() != null) {
            String ename = safeTrim(entity.getName().getString());
            if (!ename.isEmpty()) {
                return ename;
            }
        }
        String fb = safeTrim(fallbackName);
        if (!fb.isEmpty()) {
            return fb;
        }
        if (entity != null) {
            return resolveRosterName(entity.getUUID().toString());
        }
        return "";
    }

    private static String resolveRosterName(String uuidOrName) {
        if (uuidOrName == null || uuidOrName.isBlank()) {
            return "";
        }
        return CompanionClientBridge.findByNameOrUuid(uuidOrName)
                .map(CompanionClientBridge.CompanionRosterEntry::name)
                .orElse("");
    }

    private static String safeTrim(String s) {
        return s == null ? "" : s.trim();
    }
}
