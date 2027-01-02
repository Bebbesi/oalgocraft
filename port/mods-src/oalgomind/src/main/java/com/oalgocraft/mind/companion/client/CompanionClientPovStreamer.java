package com.oalgocraft.mind.companion.client;

import com.oalgocraft.mind.companion.client.AzyOffscreenGpuPovRenderer.CapturedPovImage;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.Vec3;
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
 * <p>Continuous streaming uses adaptive static-scene skipping: when camera pose (quantized to
 * {@code 0.02} blocks / {@code 0.25} degrees) and a zero-GC lightweight scene hash (forward
 * view-cone blocks/lights, nearby entities, weather/time) are unchanged, redundant captures and
 * uploads are skipped while still emitting fresh periodic keepalive keyframes so distant scene
 * changes and server frame caches stay alive with zero visual degradation.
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

    /** Minimum interval between periodic keepalive keyframes on a completely static scene. */
    public static final long DEFAULT_KEEPALIVE_INTERVAL_MS = 6_000L;
    /** Maximum interval between periodic keepalive keyframes on a completely static scene. */
    public static final long MAX_KEEPALIVE_INTERVAL_MS = 15_000L;
    /** Position quantization factor (50 = 0.02 blocks) for static-scene pose matching. */
    public static final double POSE_POS_QUANTUM = 50.0;
    /** Angle quantization factor (4 = 0.25 degrees) for static-scene gaze matching. */
    public static final float POSE_ANGLE_QUANTUM = 4.0f;
    /** Maximum entity radius squared (32 blocks) sampled in the lightweight scene hash. */
    public static final double SCENE_ENTITY_RADIUS_SQ = 32.0 * 32.0;

    public static final int DEFAULT_WIDTH = AzyClientTexturedPovRenderer.DEFAULT_WIDTH;
    public static final int DEFAULT_HEIGHT = AzyClientTexturedPovRenderer.DEFAULT_HEIGHT;
    public static final float DEFAULT_QUALITY = AzyClientTexturedPovRenderer.DEFAULT_QUALITY;

    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.pov.streamer");
    private static final byte[] EMPTY_BYTES = new byte[0];

    // 5 symmetric forward view-cone probe rays (rightOffset, upOffset) x 3 distances = 15 probes.
    private static final double[] PROBE_RIGHT = {0.0, -0.45, 0.45, 0.0, 0.0};
    private static final double[] PROBE_UP = {0.0, 0.0, 0.0, 0.30, -0.30};
    private static final double[] PROBE_DISTS = {2.0, 6.0, 14.0};

    private static final ThreadLocal<BlockPos.MutableBlockPos> SCENE_PROBE_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private static final AtomicReference<StreamConfigState> STREAM_CONFIG =
            new AtomicReference<>(StreamConfigState.DISABLED);
    private static final AtomicBoolean CAPTURE_IN_FLIGHT = new AtomicBoolean(false);
    private static final AtomicLong NEXT_STREAM_DUE_MS = new AtomicLong(0L);
    private static final AtomicLong STREAM_SEQ = new AtomicLong(0L);
    private static final AtomicLong TOTAL_FRAMES_CAPTURED = new AtomicLong(0L);
    private static final AtomicLong TOTAL_FRAMES_SENT = new AtomicLong(0L);
    private static final AtomicLong TOTAL_STATIC_SKIPS = new AtomicLong(0L);
    private static final AtomicLong TOTAL_KEEPALIVE_KEYFRAMES = new AtomicLong(0L);
    private static final AtomicReference<byte[]> LATEST_PREVIEW_JPEG = new AtomicReference<>(EMPTY_BYTES);
    private static final AtomicReference<PovStreamStatus> STREAM_STATUS =
            new AtomicReference<>(PovStreamStatus.IDLE);
    private static final StaticSceneTracker STATIC_SCENE_TRACKER = new StaticSceneTracker();

    private CompanionClientPovStreamer() {
    }

    /** Outcome of evaluating adaptive static-scene skip for a continuous POV stream tick. */
    public enum CaptureDecision {
        CAPTURE_INITIAL,
        CAPTURE_CONFIG_CHANGED,
        CAPTURE_POSE_CHANGED,
        CAPTURE_SCENE_CHANGED,
        CAPTURE_KEEPALIVE_KEYFRAME,
        SKIP_STATIC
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
     * Pure-Java, thread-safe, zero-allocation-on-steady-state tracker for adaptive static-scene
     * skipping with periodic keepalive keyframes.
     */
    public static final class StaticSceneTracker {
        private boolean hasBaseline;
        private UUID lastCompanionUuid;
        private int lastDimHash;
        private long lastQx;
        private long lastQy;
        private long lastQz;
        private int lastQYaw;
        private int lastQPitch;
        private int lastWidth;
        private int lastHeight;
        private int lastQQuality;
        private long lastSceneHash;
        private long lastSentEpochMs;

        public synchronized CaptureDecision evaluate(
                UUID companionUuid,
                int dimHash,
                double eyeX,
                double eyeY,
                double eyeZ,
                float yawDeg,
                float pitchDeg,
                int width,
                int height,
                float quality,
                long sceneHash,
                long nowMs,
                long keepaliveIntervalMs
        ) {
            if (!hasBaseline) {
                return CaptureDecision.CAPTURE_INITIAL;
            }
            int qQuality = quantizeQuality(quality);
            if (!equalsUuid(lastCompanionUuid, companionUuid)
                    || dimHash != lastDimHash
                    || width != lastWidth
                    || height != lastHeight
                    || qQuality != lastQQuality) {
                return CaptureDecision.CAPTURE_CONFIG_CHANGED;
            }
            long qx = quantizeCoord(eyeX);
            long qy = quantizeCoord(eyeY);
            long qz = quantizeCoord(eyeZ);
            int qYaw = quantizeYaw(yawDeg);
            int qPitch = quantizePitch(pitchDeg);
            if (qx != lastQx || qy != lastQy || qz != lastQz || qYaw != lastQYaw || qPitch != lastQPitch) {
                return CaptureDecision.CAPTURE_POSE_CHANGED;
            }
            if (sceneHash != lastSceneHash) {
                return CaptureDecision.CAPTURE_SCENE_CHANGED;
            }
            long effectiveKeepalive = Math.max(MIN_CAPTURE_INTERVAL_MS, keepaliveIntervalMs);
            long elapsedMs = nowMs - lastSentEpochMs;
            if (elapsedMs < 0L || elapsedMs >= effectiveKeepalive) {
                return CaptureDecision.CAPTURE_KEEPALIVE_KEYFRAME;
            }
            return CaptureDecision.SKIP_STATIC;
        }

        public synchronized void commit(
                UUID companionUuid,
                int dimHash,
                double eyeX,
                double eyeY,
                double eyeZ,
                float yawDeg,
                float pitchDeg,
                int width,
                int height,
                float quality,
                long sceneHash,
                long sentEpochMs
        ) {
            this.hasBaseline = true;
            this.lastCompanionUuid = companionUuid;
            this.lastDimHash = dimHash;
            this.lastQx = quantizeCoord(eyeX);
            this.lastQy = quantizeCoord(eyeY);
            this.lastQz = quantizeCoord(eyeZ);
            this.lastQYaw = quantizeYaw(yawDeg);
            this.lastQPitch = quantizePitch(pitchDeg);
            this.lastWidth = width;
            this.lastHeight = height;
            this.lastQQuality = quantizeQuality(quality);
            this.lastSceneHash = sceneHash;
            this.lastSentEpochMs = sentEpochMs;
        }

        public synchronized void reset() {
            this.hasBaseline = false;
            this.lastCompanionUuid = null;
            this.lastDimHash = 0;
            this.lastQx = 0L;
            this.lastQy = 0L;
            this.lastQz = 0L;
            this.lastQYaw = 0;
            this.lastQPitch = 0;
            this.lastWidth = 0;
            this.lastHeight = 0;
            this.lastQQuality = 0;
            this.lastSceneHash = 0L;
            this.lastSentEpochMs = 0L;
        }

        public synchronized boolean hasBaseline() {
            return hasBaseline;
        }

        public synchronized long lastSentEpochMs() {
            return lastSentEpochMs;
        }

        private static boolean equalsUuid(UUID a, UUID b) {
            return a == b || (a != null && a.equals(b));
        }

        private static long quantizeCoord(double v) {
            return Double.isFinite(v) ? Math.round(v * POSE_POS_QUANTUM) : 0L;
        }

        private static int quantizeYaw(float yawDeg) {
            if (!Float.isFinite(yawDeg)) {
                return 0;
            }
            float wrapped = yawDeg % 360.0f;
            if (wrapped < 0.0f) {
                wrapped += 360.0f;
            }
            int buckets = Math.round(360.0f * POSE_ANGLE_QUANTUM);
            int q = Math.round(wrapped * POSE_ANGLE_QUANTUM) % buckets;
            return q < 0 ? q + buckets : q;
        }

        private static int quantizePitch(float pitchDeg) {
            if (!Float.isFinite(pitchDeg)) {
                return 0;
            }
            float clamped = Math.max(-90.0f, Math.min(90.0f, pitchDeg));
            return Math.round(clamped * POSE_ANGLE_QUANTUM);
        }

        private static int quantizeQuality(float quality) {
            return Float.isFinite(quality) ? Math.round(quality * 100.0f) : 0;
        }
    }

    /**
     * Handles an S2C one-shot POV capture request by capturing from the requested companion's eye
     * POV via Engine A -&gt; Engine B and uploading chunked JPEG packets back to the server.
     * Explicit one-shot capture requests are never skipped by static-scene tracking.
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
            boolean uploaded = sendFrameChunks(mc, req.requestId(), resolvedUuid, image);
            recordFrameAndStatus(resolvedUuid, resolvedName, image, false);

            long doneMs = System.currentTimeMillis();
            if (uploaded && !req.useOverrideAngles()) {
                Vec3 eye = companion.getEyePosition();
                int dimHash = mc.level.dimension().identifier().hashCode();
                long sceneHash = computeLightweightSceneHash(
                        mc.level, companion, eye.x, eye.y, eye.z, image.yaw(), image.pitch());
                STATIC_SCENE_TRACKER.commit(
                        companion.getUUID(),
                        dimHash,
                        eye.x, eye.y, eye.z,
                        image.yaw(), image.pitch(),
                        image.width(), image.height(),
                        req.quality(),
                        sceneHash,
                        doneMs
                );
            }

            // Gently space out any active continuous stream tick after a manual one-shot capture.
            StreamConfigState streamCfg = STREAM_CONFIG.get();
            if (streamCfg.enabled()) {
                long spacingMs = Math.max(500L, computeAdaptiveDelayMs(streamCfg.targetFps(), image.captureMs()));
                NEXT_STREAM_DUE_MS.set(doneMs + spacingMs);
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
            STATIC_SCENE_TRACKER.reset();
            updateStreamConfigStatus(StreamConfigState.DISABLED, "");
            return;
        }

        float clampedFps = clampStreamFps(cfg.targetFps());
        int clampedW = AzyClientTexturedPovRenderer.clampWidth(cfg.width());
        int clampedH = AzyClientTexturedPovRenderer.clampHeight(cfg.height());
        float clampedQ = AzyClientTexturedPovRenderer.clampQuality(cfg.quality());
        String targetUuid = safeTrim(cfg.companionUuid());

        StreamConfigState prevState = STREAM_CONFIG.get();
        StreamConfigState nextState = new StreamConfigState(
                targetUuid, true, clampedFps, clampedW, clampedH, clampedQ
        );
        STREAM_CONFIG.set(nextState);
        NEXT_STREAM_DUE_MS.set(0L);
        if (!prevState.enabled()
                || !prevState.companionUuid().equalsIgnoreCase(targetUuid)
                || prevState.width() != clampedW
                || prevState.height() != clampedH
                || Math.abs(prevState.quality() - clampedQ) > 0.005f) {
            STATIC_SCENE_TRACKER.reset();
        }

        String rosterName = resolveRosterName(targetUuid);
        updateStreamConfigStatus(nextState, rosterName);
    }

    /**
     * Client post-tick hook invoked by {@link CompanionClientSetup}.
     * Zero-allocation fast path when continuous POV streaming is disabled or when the scene is
     * static between keepalive keyframes; strictly throttled to {@code 0.1..1.0 FPS} with
     * non-overlapping execution and adaptive slow-frame backoff when active.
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
        boolean markedInFlight = false;
        try {
            long baseIntervalMs = computeStreamIntervalMs(cfg.targetFps());
            Entity companion = findClientCompanionEntity(mc, cfg.companionUuid(), "");
            if (companion == null) {
                NEXT_STREAM_DUE_MS.set(now + Math.max(baseIntervalMs, MISSING_ENTITY_BACKOFF_MS));
                return;
            }

            float effYaw = companion.getYHeadRot();
            float effPitch = Math.max(-90.0f, Math.min(90.0f, companion.getXRot()));
            Vec3 eye = companion.getEyePosition();
            int dimHash = mc.level.dimension().identifier().hashCode();
            long sceneHash = computeLightweightSceneHash(
                    mc.level, companion, eye.x, eye.y, eye.z, effYaw, effPitch);
            long keepaliveMs = computeKeepaliveIntervalMs(cfg.targetFps());

            CaptureDecision decision = STATIC_SCENE_TRACKER.evaluate(
                    companion.getUUID(),
                    dimHash,
                    eye.x, eye.y, eye.z,
                    effYaw, effPitch,
                    cfg.width(), cfg.height(), cfg.quality(),
                    sceneHash,
                    now,
                    keepaliveMs
            );
            if (decision == CaptureDecision.SKIP_STATIC) {
                TOTAL_STATIC_SKIPS.incrementAndGet();
                NEXT_STREAM_DUE_MS.set(now + baseIntervalMs);
                return;
            }

            markedInFlight = true;
            updateCaptureInFlightFlag(true);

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
            String streamReqId = "stream-" + STREAM_SEQ.incrementAndGet();
            boolean uploaded = sendFrameChunks(mc, streamReqId, resolvedUuid, image);
            recordFrameAndStatus(resolvedUuid, resolvedName, image, false);

            long doneMs = System.currentTimeMillis();
            if (uploaded) {
                if (decision == CaptureDecision.CAPTURE_KEEPALIVE_KEYFRAME) {
                    TOTAL_KEEPALIVE_KEYFRAMES.incrementAndGet();
                }
                STATIC_SCENE_TRACKER.commit(
                        companion.getUUID(),
                        dimHash,
                        eye.x, eye.y, eye.z,
                        effYaw, effPitch,
                        cfg.width(), cfg.height(), cfg.quality(),
                        sceneHash,
                        doneMs
                );
            }

            long nextDelayMs = computeAdaptiveDelayMs(cfg.targetFps(), image.captureMs());
            NEXT_STREAM_DUE_MS.set(doneMs + nextDelayMs);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] Continuous POV stream tick error: {}", t.getMessage());
            NEXT_STREAM_DUE_MS.set(System.currentTimeMillis() + computeStreamIntervalMs(cfg.targetFps()));
        } finally {
            CAPTURE_IN_FLIGHT.set(false);
            if (markedInFlight) {
                updateCaptureInFlightFlag(false);
            }
        }
    }

    /**
     * Resets all client-side POV streaming config, throttle state, static-scene tracker, preview
     * buffers, and renderer caches on logout/disconnect.
     */
    public static void resetClientState() {
        STREAM_CONFIG.set(StreamConfigState.DISABLED);
        CAPTURE_IN_FLIGHT.set(false);
        NEXT_STREAM_DUE_MS.set(0L);
        STREAM_SEQ.set(0L);
        TOTAL_FRAMES_CAPTURED.set(0L);
        TOTAL_FRAMES_SENT.set(0L);
        TOTAL_STATIC_SKIPS.set(0L);
        TOTAL_KEEPALIVE_KEYFRAMES.set(0L);
        LATEST_PREVIEW_JPEG.set(EMPTY_BYTES);
        STREAM_STATUS.set(PovStreamStatus.IDLE);
        STATIC_SCENE_TRACKER.reset();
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
     * back to {@code mc.player}. Parses target UUIDs once to avoid per-entity {@code UUID.toString}
     * allocations on the hot tick path.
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

        UUID parsedNeedleUuid = tryParseUuid(uuidNeedle);
        UUID parsedRosterUuid = tryParseUuid(rosterUuid);
        boolean fallbackStringUuidMatch = !uuidNeedle.isEmpty() && parsedNeedleUuid == null;
        boolean fallbackStringRosterMatch = !rosterUuid.isEmpty() && parsedRosterUuid == null;

        Entity companionNameMatch = null;
        Entity genericNameMatch = null;
        OalgoCompanionEntity firstCompanion = null;

        for (Entity entity : mc.level.entitiesForRendering()) {
            if (entity == null || entity.isRemoved() || !entity.isAlive()) {
                continue;
            }
            UUID entityUuid = entity.getUUID();
            if (parsedNeedleUuid != null && parsedNeedleUuid.equals(entityUuid)) {
                return entity;
            }
            if (parsedRosterUuid != null && parsedRosterUuid.equals(entityUuid)) {
                return entity;
            }
            if (fallbackStringUuidMatch || fallbackStringRosterMatch) {
                String entityUuidStr = entityUuid.toString();
                if (fallbackStringUuidMatch && entityUuidStr.equalsIgnoreCase(uuidNeedle)) {
                    return entity;
                }
                if (fallbackStringRosterMatch && entityUuidStr.equalsIgnoreCase(rosterUuid)) {
                    return entity;
                }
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
        recordFrameAndStatus(uuid, name, image, true);
    }

    private static void recordFrameAndStatus(
            String companionUuid,
            String companionName,
            CapturedPovImage image,
            boolean defensiveCloneBytes
    ) {
        if (image == null || !image.isValidJpeg()) {
            return;
        }
        byte[] raw = image.jpegBytes();
        LATEST_PREVIEW_JPEG.set(defensiveCloneBytes ? raw.clone() : raw);
        long capturedCount = TOTAL_FRAMES_CAPTURED.incrementAndGet();
        long sentCount = TOTAL_FRAMES_SENT.get();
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
                sentCount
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
        STREAM_STATUS.updateAndGet(prev -> {
            if (prev.captureInFlight() == inFlight) {
                return prev;
            }
            return new PovStreamStatus(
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
            );
        });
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
        return bytes != null && bytes.length > 0 ? bytes.clone() : EMPTY_BYTES;
    }

    /** Returns the byte length of the latest captured POV JPEG without allocating a copy. */
    public static int getLatestPreviewJpegLength() {
        byte[] bytes = LATEST_PREVIEW_JPEG.get();
        return bytes != null ? bytes.length : 0;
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

    /** Returns how many continuous stream ticks were skipped due to unchanged pose &amp; scene hash. */
    public static long getTotalStaticSkips() {
        return TOTAL_STATIC_SKIPS.get();
    }

    /** Returns how many periodic keepalive keyframes were sent while on a static scene. */
    public static long getTotalKeepaliveKeyframes() {
        return TOTAL_KEEPALIVE_KEYFRAMES.get();
    }

    // -------------------------------------------------------------------------
    // Pure-Java throttling, static-scene hashing & chunk-splitting helpers (unit-testable)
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
     * Computes the periodic keepalive keyframe interval for a given stream FPS so completely static
     * scenes skip redundant raymarches while still refreshing the server bus and distant scene.
     */
    public static long computeKeepaliveIntervalMs(float targetFps) {
        long baseMs = computeStreamIntervalMs(targetFps);
        return Math.max(DEFAULT_KEEPALIVE_INTERVAL_MS, Math.min(MAX_KEEPALIVE_INTERVAL_MS, baseMs * 4L));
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
     * Zero-allocation lightweight scene hash combining weather/sky-darken/day-clock bucket, 15
     * forward view-cone block/light probes, and an order-independent fingerprint of nearby entities
     * within 32 blocks. Runs in ~1 microsecond on the client thread.
     */
    private static long computeLightweightSceneHash(
            ClientLevel level,
            Entity companion,
            double eyeX,
            double eyeY,
            double eyeZ,
            float yawDeg,
            float pitchDeg
    ) {
        long hash = 0x9E3779B97F4A7C15L;
        hash = mix64(hash ^ level.getSkyDarken());
        int rainQ = Math.round(level.getRainLevel(1.0f) * 20.0f);
        int thunderQ = Math.round(level.getThunderLevel(1.0f) * 20.0f);
        hash = mix64(hash ^ ((long) rainQ << 16) ^ thunderQ);
        hash = mix64(hash ^ (level.getOverworldClockTime() / 200L));

        // Camera forward/right/up basis in primitives (zero allocation).
        double yawRad = Math.toRadians(yawDeg);
        double pitchRad = Math.toRadians(pitchDeg);
        double cosPitch = Math.cos(pitchRad);
        double fwdX = -Math.sin(yawRad) * cosPitch;
        double fwdY = -Math.sin(pitchRad);
        double fwdZ = Math.cos(yawRad) * cosPitch;

        double rightX = -Math.cos(yawRad);
        double rightZ = -Math.sin(yawRad);
        // up = right x fwd (with rightY = 0)
        double upX = -rightZ * fwdY;
        double upY = rightZ * fwdX - rightX * fwdZ;
        double upZ = rightX * fwdY;

        BlockPos.MutableBlockPos probePos = SCENE_PROBE_POS.get();
        for (int r = 0; r < PROBE_RIGHT.length; r++) {
            double rOff = PROBE_RIGHT[r];
            double uOff = PROBE_UP[r];
            double dx = fwdX + rightX * rOff + upX * uOff;
            double dy = fwdY + upY * uOff;
            double dz = fwdZ + rightZ * rOff + upZ * uOff;
            double invLen = 1.0 / Math.sqrt(dx * dx + dy * dy + dz * dz);
            dx *= invLen;
            dy *= invLen;
            dz *= invLen;
            for (int d = 0; d < PROBE_DISTS.length; d++) {
                double dist = PROBE_DISTS[d];
                int bx = (int) Math.floor(eyeX + dx * dist);
                int by = (int) Math.floor(eyeY + dy * dist);
                int bz = (int) Math.floor(eyeZ + dz * dist);
                probePos.set(bx, by, bz);
                BlockState state = level.getBlockState(probePos);
                int blockId = Block.getId(state);
                int blockLight = level.getBrightness(LightLayer.BLOCK, probePos);
                hash = mix64(hash ^ (((long) blockId << 8) | (blockLight & 0xFFL)));
            }
        }

        // Order-independent fingerprint of nearby alive entities (players, mobs, items, etc.).
        long entSum = 0L;
        long entXor = 0L;
        int entCount = 0;
        for (Entity entity : level.entitiesForRendering()) {
            if (entity == null || entity == companion || entity.isRemoved() || !entity.isAlive()) {
                continue;
            }
            double ex = entity.getX() - eyeX;
            double ey = entity.getY() - eyeY;
            double ez = entity.getZ() - eyeZ;
            if (ex * ex + ey * ey + ez * ez > SCENE_ENTITY_RADIUS_SQ) {
                continue;
            }
            long fp = mix64(entity.getId());
            fp = mix64(fp ^ Math.round(entity.getX() * 10.0));
            fp = mix64(fp ^ Math.round(entity.getY() * 10.0));
            fp = mix64(fp ^ Math.round(entity.getZ() * 10.0));
            int flags = (entity.isInvisible() ? 1 : 0)
                    | (entity.isOnFire() ? 2 : 0)
                    | (entity.isShiftKeyDown() ? 4 : 0);
            long rotFlags = (((long) Math.round(entity.getYRot() * 0.5f)) << 24)
                    ^ (((long) Math.round(entity.getXRot() * 0.5f)) << 8)
                    ^ flags;
            if (entity instanceof LivingEntity living) {
                rotFlags ^= ((long) (living.getPose().ordinal() & 0xF) << 40)
                        ^ ((living.hurtTime > 0 ? 1L : 0L) << 45)
                        ^ ((living.isUsingItem() ? 1L : 0L) << 46)
                        ^ (((long) Math.round(living.getYHeadRot() * 0.5f) & 0x3FFL) << 47);
            }
            fp = mix64(fp ^ rotFlags);
            entSum += fp;
            entXor ^= mix64(fp ^ 0xBF58476D1CE4E5B9L);
            entCount++;
        }
        return mix64(hash ^ entSum ^ Long.rotateLeft(entXor, 17) ^ entCount);
    }

    /**
     * Fast strided 64-bit content hash over JPEG payload bytes (samples up to 64 evenly-spaced
     * positions plus exact length in O(1) time).
     */
    public static long computeFastFrameContentHash(byte[] jpegBytes) {
        if (jpegBytes == null || jpegBytes.length == 0) {
            return 0L;
        }
        int len = jpegBytes.length;
        long h = mix64(len);
        int step = Math.max(1, len >>> 6);
        for (int i = 0; i < len; i += step) {
            h = mix64(h ^ ((jpegBytes[i] & 0xFFL) << ((i & 7) * 8)) ^ i);
        }
        return mix64(h ^ (jpegBytes[len - 1] & 0xFFL));
    }

    static long mix64(long z) {
        z = (z ^ (z >>> 30)) * 0xBF58476D1CE4E5B9L;
        z = (z ^ (z >>> 27)) * 0x94D049BB133111EBL;
        return z ^ (z >>> 31);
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

    private static UUID tryParseUuid(String raw) {
        if (raw == null || raw.length() != 36
                || raw.charAt(8) != '-' || raw.charAt(13) != '-'
                || raw.charAt(18) != '-' || raw.charAt(23) != '-') {
            return null;
        }
        try {
            return UUID.fromString(raw);
        } catch (IllegalArgumentException ignored) {
            return null;
        }
    }

    private static String safeTrim(String s) {
        if (s == null || s.isEmpty()) {
            return "";
        }
        int len = s.length();
        if (s.charAt(0) > ' ' && s.charAt(len - 1) > ' ') {
            return s;
        }
        return s.trim();
    }
}
