package com.oalgocraft.mind.companion.voice;

import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.util.Arrays;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.BooleanSupplier;
import java.util.function.Supplier;

/**
 * Pure-Java playback gating, lock-free SPSC ring-buffer streaming, zero-allocation 20 ms
 * frame supply, and clickless 15 ms cosine/linear fade-out helpers for companion Simple Voice
 * Chat audio output.
 *
 * <p>Kept strictly free of {@code de.maxhenkel.voicechat.*} and client imports so unit tests
 * and non-SVC dedicated-server environments can exercise every guard deterministically.</p>
 */
public final class VoicePlaybackGuard {
    /** Simple Voice Chat 20 ms mono frame size at 48 kHz. */
    public static final int FRAME_SAMPLES = 960;

    /** Standard Simple Voice Chat playback sample rate (48 kHz). */
    public static final int SAMPLE_RATE_48K = 48_000;

    /** Default clickless barge-in / stop fade-out duration in milliseconds (720 samples @ 48 kHz). */
    public static final int DEFAULT_FADE_OUT_MS = 15;

    /** Default clickless fade-out sample count at 48 kHz (fits cleanly inside a single 20 ms frame). */
    public static final int DEFAULT_FADE_OUT_SAMPLES = (SAMPLE_RATE_48K * DEFAULT_FADE_OUT_MS) / 1000;

    /**
     * Number of pre-allocated 20 ms frame buffers rotated per supplier so steady-state playback
     * performs zero heap allocations per 20 ms tick while keeping consecutive frames distinct.
     */
    public static final int FRAME_RING_SLOTS = 4;

    /**
     * Simple Voice Chat wire cap for {@code PlayerSoundPacket} category strings
     * ({@code FriendlyByteBuf.writeUtf(category, 16)}).
     */
    public static final int MAX_VOLUME_CATEGORY_LENGTH = 16;

    /**
     * Default cadence (in 20 ms audio frames) for re-checking active voicechat listeners
     * during playback: 5 frames = 100 ms.
     */
    public static final int DEFAULT_LISTENER_CHECK_INTERVAL_FRAMES = 5;

    /** Short de-click tail length (samples) used if fade-out triggers on an empty streaming ring. */
    private static final int UNDERRUN_DECLICK_SAMPLES = 64;

    /** Precomputed 15 ms (720-sample) raised-cosine fade-out gains (1.0 -> 0.0, C1-smooth). */
    private static final float[] COSINE_FADE_720 = buildFadeLut(DEFAULT_FADE_OUT_SAMPLES, FadeCurve.COSINE);
    /** Precomputed 15 ms (720-sample) linear fade-out gains (1.0 -> 0.0). */
    private static final float[] LINEAR_FADE_720 = buildFadeLut(DEFAULT_FADE_OUT_SAMPLES, FadeCurve.LINEAR);
    /** Precomputed 64-sample raised-cosine de-click tail for streaming underrun stops. */
    private static final float[] COSINE_FADE_64 = buildFadeLut(UNDERRUN_DECLICK_SAMPLES, FadeCurve.COSINE);

    /**
     * Fade-out envelope curve applied when interrupting active speech.
     */
    public enum FadeCurve {
        /** Half-Hann raised cosine {@code 0.5 * (1 + cos(pi * i / N))}: C1-smooth zero slope at both ends. */
        COSINE,
        /** Linear ramp {@code (N - i) / N}: constant slope to digital zero. */
        LINEAR
    }

    private VoicePlaybackGuard() {
    }

    private static float[] buildFadeLut(int samples, FadeCurve curve) {
        float[] lut = new float[samples];
        for (int i = 0; i < samples; i++) {
            if (curve == FadeCurve.LINEAR) {
                lut[i] = (float) (samples - i) / (float) samples;
            } else {
                lut[i] = (float) (0.5 * (1.0 + Math.cos((Math.PI * i) / samples)));
            }
        }
        return lut;
    }

    /**
     * Converts a fade-out duration in milliseconds into 48 kHz sample count (clamped to {@code [0, 500] ms}).
     */
    public static int fadeSamplesForMs(int fadeMs) {
        if (fadeMs <= 0) {
            return 0;
        }
        int clampedMs = Math.min(fadeMs, 500);
        return (SAMPLE_RATE_48K * clampedMs) / 1000;
    }

    /**
     * Evaluates the clickless fade-out gain in {@code [0.0..1.0]} at sample {@code sampleIndex}
     * out of {@code totalFadeSamples}. Zero-allocation and LUT-accelerated for the default 15 ms ramp.
     */
    public static float fadeOutGain(int sampleIndex, int totalFadeSamples, FadeCurve curve) {
        if (totalFadeSamples <= 0 || sampleIndex >= totalFadeSamples) {
            return 0.0f;
        }
        if (totalFadeSamples == 1) {
            return 0.5f;
        }
        if (sampleIndex <= 0) {
            return 1.0f;
        }
        FadeCurve safeCurve = curve != null ? curve : FadeCurve.COSINE;
        if (totalFadeSamples == DEFAULT_FADE_OUT_SAMPLES) {
            return safeCurve == FadeCurve.LINEAR
                    ? LINEAR_FADE_720[sampleIndex]
                    : COSINE_FADE_720[sampleIndex];
        }
        if (totalFadeSamples == UNDERRUN_DECLICK_SAMPLES && safeCurve == FadeCurve.COSINE) {
            return COSINE_FADE_64[sampleIndex];
        }
        if (safeCurve == FadeCurve.LINEAR) {
            return (float) (totalFadeSamples - sampleIndex) / (float) totalFadeSamples;
        }
        return (float) (0.5 * (1.0 + Math.cos((Math.PI * sampleIndex) / totalFadeSamples)));
    }

    /**
     * Applies a clickless raised-cosine or linear fade-out in-place across the final
     * {@code min(length, fadeSamples)} samples of {@code pcm[offset .. offset + length)}.
     * Zero heap allocations.
     */
    public static void applyClicklessFadeOutInPlace(
            short[] pcm,
            int offset,
            int length,
            int fadeSamples,
            FadeCurve curve
    ) {
        if (pcm == null || length <= 0 || offset < 0 || offset >= pcm.length || fadeSamples <= 0) {
            return;
        }
        int safeLen = Math.min(length, pcm.length - offset);
        int effectiveFade = Math.min(safeLen, fadeSamples);
        int fadeStart = offset + safeLen - effectiveFade;
        FadeCurve safeCurve = curve != null ? curve : FadeCurve.COSINE;
        for (int i = 0; i < effectiveFade; i++) {
            float gain = fadeOutGain(i, effectiveFade, safeCurve);
            pcm[fadeStart + i] = scaleShort(pcm[fadeStart + i], gain);
        }
    }

    /**
     * Writes one 960-sample clickless fade-out frame into {@code dst}, smoothly ramping
     * {@code src[srcOffset ..]} down to digital zero and zero-padding any remaining tail samples.
     *
     * @return number of source samples consumed from {@code src}
     */
    public static int applyFadeOutFrame(
            short[] src,
            int srcOffset,
            int srcAvailable,
            short[] dst,
            int fadeStartIndex,
            int totalFadeSamples,
            FadeCurve curve
    ) {
        if (dst == null || dst.length < FRAME_SAMPLES) {
            throw new IllegalArgumentException("dst must have length >= " + FRAME_SAMPLES);
        }
        int remainingFade = Math.max(0, totalFadeSamples - fadeStartIndex);
        int toProcess = Math.min(FRAME_SAMPLES, Math.min(Math.max(0, srcAvailable), remainingFade));
        FadeCurve safeCurve = curve != null ? curve : FadeCurve.COSINE;
        if (src != null && toProcess > 0) {
            if (totalFadeSamples == DEFAULT_FADE_OUT_SAMPLES) {
                float[] lut = safeCurve == FadeCurve.LINEAR ? LINEAR_FADE_720 : COSINE_FADE_720;
                for (int i = 0; i < toProcess; i++) {
                    dst[i] = scaleShort(src[srcOffset + i], lut[fadeStartIndex + i]);
                }
            } else {
                for (int i = 0; i < toProcess; i++) {
                    float gain = fadeOutGain(fadeStartIndex + i, totalFadeSamples, safeCurve);
                    dst[i] = scaleShort(src[srcOffset + i], gain);
                }
            }
        }
        if (toProcess < FRAME_SAMPLES) {
            Arrays.fill(dst, toProcess, FRAME_SAMPLES, (short) 0);
        }
        return toProcess;
    }

    /**
     * Returns {@code true} only when a player's Simple Voice Chat connection is fully
     * connected over UDP, compatible/installed on the client, and not disabled.
     */
    public static boolean isListenerReady(boolean connected, boolean installed, boolean disabled) {
        return connected && installed && !disabled;
    }

    /**
     * Computes the effective broadcast lookup radius matching Simple Voice Chat's
     * {@code Server#getBroadcastRange(float)} semantics:
     * {@code max(apiBroadcastRange, voiceChatDistance + 1, channelDistance)}.
     */
    public static double effectiveBroadcastRange(
            double apiBroadcastRange,
            double voiceChatDistance,
            double channelDistance
    ) {
        double safeBroadcast = Double.isFinite(apiBroadcastRange) && apiBroadcastRange > 0.0
                ? apiBroadcastRange
                : 0.0;
        double safeVoiceDist = Double.isFinite(voiceChatDistance) && voiceChatDistance > 0.0
                ? voiceChatDistance + 1.0
                : 0.0;
        double safeChannelDist = Double.isFinite(channelDistance) && channelDistance > 0.0
                ? channelDistance
                : 0.0;
        return Math.max(Math.max(safeBroadcast, safeVoiceDist), safeChannelDist);
    }

    /**
     * Normalizes a Simple Voice Chat volume category identifier so it is guaranteed to satisfy
     * the {@code [a-z0-9_]{1,16}} wire limit enforced by {@code PlayerSoundPacket#toBytes}.
     * Returns {@code null} if {@code categoryId} is null or produces an empty identifier.
     */
    public static String sanitizeVolumeCategory(String categoryId) {
        if (categoryId == null || categoryId.isEmpty()) {
            return null;
        }
        int len = categoryId.length();
        // Zero-allocation fast path when already clean canonical [a-z0-9_]{1,16}.
        if (len <= MAX_VOLUME_CATEGORY_LENGTH) {
            boolean allValid = true;
            for (int i = 0; i < len; i++) {
                char c = categoryId.charAt(i);
                if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_')) {
                    allValid = false;
                    break;
                }
            }
            if (allValid) {
                return categoryId;
            }
        }
        if (categoryId.isBlank()) {
            return null;
        }
        String lower = categoryId.trim().toLowerCase(Locale.ROOT);
        StringBuilder sb = new StringBuilder(MAX_VOLUME_CATEGORY_LENGTH);
        for (int i = 0; i < lower.length() && sb.length() < MAX_VOLUME_CATEGORY_LENGTH; i++) {
            char c = lower.charAt(i);
            if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_') {
                sb.append(c);
            }
        }
        return sb.isEmpty() ? null : sb.toString();
    }

    /**
     * Creates a bounded 960-sample zero-steady-state-allocation frame supplier for Simple Voice
     * Chat's {@code AudioPlayer} that aborts playback cleanly (returning {@code null}) whenever
     * {@code abortSignal} is set or {@code hasConnectedListeners} becomes {@code false}.
     */
    public static GatedPcmFrameSupplier createFrameSupplier(
            short[] pcm48k,
            BooleanSupplier hasConnectedListeners,
            AtomicBoolean abortSignal,
            int checkIntervalFrames
    ) {
        return new GatedPcmFrameSupplier(
                pcm48k,
                hasConnectedListeners,
                abortSignal,
                null,
                checkIntervalFrames,
                DEFAULT_FADE_OUT_MS,
                FadeCurve.COSINE
        );
    }

    /**
     * Creates a zero-allocation 960-sample frame supplier with a clickless 15 ms raised-cosine
     * fade-out triggered by {@code fadeOutSignal} (or {@link GatedPcmFrameSupplier#requestFadeOut()}).
     */
    public static GatedPcmFrameSupplier createFadeCapableFrameSupplier(
            short[] pcm48k,
            BooleanSupplier hasConnectedListeners,
            AtomicBoolean abortSignal,
            AtomicBoolean fadeOutSignal,
            int checkIntervalFrames
    ) {
        return new GatedPcmFrameSupplier(
                pcm48k,
                hasConnectedListeners,
                abortSignal,
                fadeOutSignal,
                checkIntervalFrames,
                DEFAULT_FADE_OUT_MS,
                FadeCurve.COSINE
        );
    }

    /**
     * Creates a zero-allocation 960-sample frame supplier with configurable clickless fade-out
     * duration and curve ({@link FadeCurve#COSINE} or {@link FadeCurve#LINEAR}).
     */
    public static GatedPcmFrameSupplier createFrameSupplier(
            short[] pcm48k,
            BooleanSupplier hasConnectedListeners,
            AtomicBoolean abortSignal,
            AtomicBoolean fadeOutSignal,
            int checkIntervalFrames,
            int fadeOutMs,
            FadeCurve fadeCurve
    ) {
        return new GatedPcmFrameSupplier(
                pcm48k,
                hasConnectedListeners,
                abortSignal,
                fadeOutSignal,
                checkIntervalFrames,
                fadeOutMs,
                fadeCurve
        );
    }

    /**
     * Creates a zero-allocation 20 ms frame supplier reading directly from a lock-free SPSC
     * {@link PcmRingBuffer} with periodic listener gating and clickless 15 ms barge-in fade-out.
     */
    public static StreamingPcmFrameSupplier createStreamingFrameSupplier(
            PcmRingBuffer ringBuffer,
            BooleanSupplier hasConnectedListeners,
            AtomicBoolean abortSignal,
            AtomicBoolean fadeOutSignal,
            int checkIntervalFrames,
            int fadeOutMs,
            FadeCurve fadeCurve
    ) {
        return new StreamingPcmFrameSupplier(
                ringBuffer,
                hasConnectedListeners,
                abortSignal,
                fadeOutSignal,
                checkIntervalFrames,
                fadeOutMs,
                fadeCurve
        );
    }

    private static short scaleShort(short sample, float gain) {
        int scaled = Math.round(sample * gain);
        if (scaled > Short.MAX_VALUE) {
            return Short.MAX_VALUE;
        }
        if (scaled < Short.MIN_VALUE) {
            return Short.MIN_VALUE;
        }
        return (short) scaled;
    }

    private static int nextPowerOfTwo(int value) {
        int v = Math.max(2, value) - 1;
        v |= v >>> 1;
        v |= v >>> 2;
        v |= v >>> 4;
        v |= v >>> 8;
        v |= v >>> 16;
        return v + 1;
    }

    /**
     * Lock-free Single-Producer Single-Consumer (SPSC) primitive {@code short[]} audio ring buffer.
     *
     * <p>Uses Java 25 {@link VarHandle} acquire/release memory ordering on monotonically advancing
     * producer/consumer cursors with zero locks and zero steady-state heap allocations.</p>
     */
    public static final class PcmRingBuffer {
        /** Default streaming capacity: 32,768 samples (~682 ms @ 48 kHz, power-of-two). */
        public static final int DEFAULT_CAPACITY_SAMPLES = 32_768;

        private static final VarHandle WRITE_POS;
        private static final VarHandle READ_POS;

        static {
            try {
                MethodHandles.Lookup lookup = MethodHandles.lookup();
                WRITE_POS = lookup.findVarHandle(PcmRingBuffer.class, "writePos", long.class);
                READ_POS = lookup.findVarHandle(PcmRingBuffer.class, "readPos", long.class);
            } catch (ReflectiveOperationException e) {
                throw new ExceptionInInitializerError(e);
            }
        }

        private final short[] buffer;
        private final int capacity;
        private final int mask;

        // Producer-owned cursor (padded from consumer cursor to avoid false sharing).
        @SuppressWarnings("unused")
        private long p0, p1, p2, p3, p4, p5, p6;
        private long writePos;
        @SuppressWarnings("unused")
        private long p7, p8, p9, p10, p11, p12, p13;

        // Consumer-owned cursor.
        private long readPos;
        @SuppressWarnings("unused")
        private long c0, c1, c2, c3, c4, c5, c6;

        private volatile boolean endOfStream;
        private volatile boolean fadeOutRequested;

        public PcmRingBuffer() {
            this(DEFAULT_CAPACITY_SAMPLES);
        }

        public PcmRingBuffer(int minCapacitySamples) {
            int clamped = Math.max(FRAME_SAMPLES * 2, Math.min(minCapacitySamples, PcmWavCodec.MAX_RESAMPLED_SAMPLES));
            int pow2 = nextPowerOfTwo(clamped);
            if (pow2 <= 0) {
                pow2 = 1 << 21; // 2,097,152 samples safety cap
            }
            this.capacity = pow2;
            this.mask = pow2 - 1;
            this.buffer = new short[pow2];
        }

        public int capacity() {
            return capacity;
        }

        public int availableToRead() {
            long w = (long) WRITE_POS.getAcquire(this);
            long r = (long) READ_POS.getAcquire(this);
            long diff = w - r;
            return diff <= 0L ? 0 : (int) Math.min(capacity, diff);
        }

        public int availableToWrite() {
            long w = (long) WRITE_POS.getAcquire(this);
            long r = (long) READ_POS.getAcquire(this);
            long used = Math.max(0L, w - r);
            return used >= capacity ? 0 : (int) (capacity - used);
        }

        /**
         * Wait-free SPSC write of up to {@code length} samples from {@code src[offset..]}.
         * Allocates zero heap memory.
         */
        public int write(short[] src, int offset, int length) {
            if (src == null || length <= 0 || offset < 0 || offset >= src.length) {
                return 0;
            }
            int safeLen = Math.min(length, src.length - offset);
            long w = (long) WRITE_POS.getOpaque(this);
            long r = (long) READ_POS.getAcquire(this);
            long used = w - r;
            int free = used >= capacity ? 0 : (used <= 0L ? capacity : capacity - (int) used);
            if (free <= 0) {
                return 0;
            }
            int toWrite = Math.min(safeLen, free);
            int idx = (int) (w & mask);
            int firstPart = Math.min(toWrite, capacity - idx);
            System.arraycopy(src, offset, buffer, idx, firstPart);
            int secondPart = toWrite - firstPart;
            if (secondPart > 0) {
                System.arraycopy(src, offset + firstPart, buffer, 0, secondPart);
            }
            WRITE_POS.setRelease(this, w + toWrite);
            return toWrite;
        }

        /**
         * Wait-free SPSC read of up to {@code length} samples into {@code dst[offset..]}.
         * Allocates zero heap memory.
         */
        public int read(short[] dst, int offset, int length) {
            if (dst == null || length <= 0 || offset < 0 || offset >= dst.length) {
                return 0;
            }
            int safeLen = Math.min(length, dst.length - offset);
            long r = (long) READ_POS.getOpaque(this);
            long w = (long) WRITE_POS.getAcquire(this);
            int avail = (int) (w - r);
            if (avail <= 0) {
                return 0;
            }
            int toRead = Math.min(safeLen, avail);
            int idx = (int) (r & mask);
            int firstPart = Math.min(toRead, capacity - idx);
            System.arraycopy(buffer, idx, dst, offset, firstPart);
            int secondPart = toRead - firstPart;
            if (secondPart > 0) {
                System.arraycopy(buffer, 0, dst, offset + firstPart, secondPart);
            }
            READ_POS.setRelease(this, r + toRead);
            return toRead;
        }

        public void markEndOfStream() {
            this.endOfStream = true;
        }

        public boolean isEndOfStream() {
            return endOfStream;
        }

        public void requestFadeOut() {
            this.fadeOutRequested = true;
        }

        public boolean isFadeOutRequested() {
            return fadeOutRequested;
        }

        /**
         * Resets ring cursors and stream flags when idle/stopped (must not race with active writer).
         */
        public void reset() {
            this.endOfStream = false;
            this.fadeOutRequested = false;
            long w = (long) WRITE_POS.getAcquire(this);
            READ_POS.setRelease(this, w);
        }
    }

    /**
     * Pull-based 20 ms PCM frame supplier with pre-allocated frame-ring reuse (zero per-frame
     * heap allocations on steady-state playback ticks), periodic active-listener gating,
     * immediate external hard cancellation, and optional clickless 15 ms cosine/linear fade-out
     * on barge-in/stop.
     */
    public static final class GatedPcmFrameSupplier implements Supplier<short[]> {
        private final short[] pcm48k;
        private final BooleanSupplier hasConnectedListeners;
        private final AtomicBoolean abortSignal;
        private final AtomicBoolean fadeOutSignal;
        private final int checkIntervalFrames;
        private final int configuredFadeOutSamples;
        private final FadeCurve fadeCurve;
        private final short[][] frameRing;

        private int ringCursor;
        private int offset;
        private int framesEmitted;
        private boolean aborted;
        private boolean fadedOut;
        private volatile boolean fadeRequested;
        private boolean fadingOut;
        private int fadeTotalSamples;
        private int fadeIndex;

        GatedPcmFrameSupplier(
                short[] pcm48k,
                BooleanSupplier hasConnectedListeners,
                AtomicBoolean abortSignal,
                AtomicBoolean fadeOutSignal,
                int checkIntervalFrames,
                int fadeOutMs,
                FadeCurve fadeCurve
        ) {
            this.pcm48k = pcm48k == null ? new short[0] : pcm48k;
            this.hasConnectedListeners = hasConnectedListeners;
            this.abortSignal = abortSignal;
            this.fadeOutSignal = fadeOutSignal;
            this.checkIntervalFrames = Math.max(1, checkIntervalFrames);
            this.configuredFadeOutSamples = fadeSamplesForMs(fadeOutMs);
            this.fadeCurve = fadeCurve != null ? fadeCurve : FadeCurve.COSINE;

            if (this.pcm48k.length == 0) {
                this.frameRing = new short[0][];
            } else {
                int totalFrames = (this.pcm48k.length + FRAME_SAMPLES - 1) / FRAME_SAMPLES;
                int slots = Math.min(FRAME_RING_SLOTS, Math.max(1, totalFrames));
                this.frameRing = new short[slots][FRAME_SAMPLES];
            }
        }

        /**
         * Requests a clickless fade-out stop (default 15 ms raised-cosine) on the next audio tick.
         * Safe to call from any thread (e.g. barge-in voice thread).
         */
        public void requestFadeOut() {
            this.fadeRequested = true;
        }

        @Override
        public short[] get() {
            if (frameRing.length == 0) {
                return null;
            }
            short[] frame = frameRing[ringCursor];
            if (!fillNextFrame(frame)) {
                return null;
            }
            ringCursor++;
            if (ringCursor >= frameRing.length) {
                ringCursor = 0;
            }
            return frame;
        }

        /**
         * Fills a caller-provided {@code short[960]} frame buffer with zero heap allocations.
         *
         * @return {@code true} if a frame was written, {@code false} if playback has completed or aborted
         */
        public boolean fillNextFrame(short[] dst) {
            if (dst == null || dst.length < FRAME_SAMPLES) {
                throw new IllegalArgumentException("dst must have length >= " + FRAME_SAMPLES);
            }
            if (aborted || offset >= pcm48k.length) {
                return false;
            }
            if (abortSignal != null && abortSignal.get()) {
                aborted = true;
                return false;
            }
            if (hasConnectedListeners != null && (framesEmitted % checkIntervalFrames) == 0) {
                boolean active;
                try {
                    active = hasConnectedListeners.getAsBoolean();
                } catch (Exception ignored) {
                    active = false;
                }
                if (!active) {
                    aborted = true;
                    return false;
                }
            }

            // Check clickless barge-in / soft-stop fade-out request.
            if (!fadingOut && (fadeRequested || (fadeOutSignal != null && fadeOutSignal.get()))) {
                if (framesEmitted == 0 || configuredFadeOutSamples <= 0) {
                    aborted = true;
                    return false;
                }
                fadingOut = true;
                fadeTotalSamples = Math.min(pcm48k.length - offset, configuredFadeOutSamples);
                fadeIndex = 0;
            }

            if (fadingOut) {
                int remaining = pcm48k.length - offset;
                int consumed = applyFadeOutFrame(
                        pcm48k, offset, remaining, dst, fadeIndex, fadeTotalSamples, fadeCurve);
                offset += consumed;
                fadeIndex += consumed;
                framesEmitted++;
                if (fadeIndex >= fadeTotalSamples || offset >= pcm48k.length) {
                    aborted = true;
                    fadedOut = true;
                }
                return true;
            }

            int remaining = pcm48k.length - offset;
            if (remaining >= FRAME_SAMPLES) {
                System.arraycopy(pcm48k, offset, dst, 0, FRAME_SAMPLES);
                offset += FRAME_SAMPLES;
            } else {
                System.arraycopy(pcm48k, offset, dst, 0, remaining);
                Arrays.fill(dst, remaining, FRAME_SAMPLES, (short) 0);
                offset = pcm48k.length;
            }
            framesEmitted++;
            return true;
        }

        public int framesEmitted() {
            return framesEmitted;
        }

        public boolean wasAborted() {
            return aborted;
        }

        public boolean wasFadedOut() {
            return fadedOut;
        }
    }

    /**
     * Pull-based 20 ms streaming PCM frame supplier backed by a lock-free {@link PcmRingBuffer}.
     * Performs zero per-frame heap allocations on steady-state playback ticks and emits a
     * clickless 15 ms cosine/linear fade-out frame when interrupted by barge-in/stop.
     */
    public static final class StreamingPcmFrameSupplier implements Supplier<short[]> {
        private final PcmRingBuffer ring;
        private final BooleanSupplier hasConnectedListeners;
        private final AtomicBoolean abortSignal;
        private final AtomicBoolean fadeOutSignal;
        private final int checkIntervalFrames;
        private final int configuredFadeOutSamples;
        private final FadeCurve fadeCurve;
        private final short[][] frameRing;
        private final short[] scratchFade = new short[FRAME_SAMPLES];

        private int ringCursor;
        private int framesEmitted;
        private short lastEmittedSample;
        private boolean finished;
        private boolean aborted;
        private boolean fadedOut;
        private volatile boolean fadeRequested;
        private boolean fadingOut;
        private int fadeTotalSamples;
        private int fadeIndex;

        StreamingPcmFrameSupplier(
                PcmRingBuffer ring,
                BooleanSupplier hasConnectedListeners,
                AtomicBoolean abortSignal,
                AtomicBoolean fadeOutSignal,
                int checkIntervalFrames,
                int fadeOutMs,
                FadeCurve fadeCurve
        ) {
            if (ring == null) {
                throw new IllegalArgumentException("ring must not be null");
            }
            this.ring = ring;
            this.hasConnectedListeners = hasConnectedListeners;
            this.abortSignal = abortSignal;
            this.fadeOutSignal = fadeOutSignal;
            this.checkIntervalFrames = Math.max(1, checkIntervalFrames);
            this.configuredFadeOutSamples = fadeSamplesForMs(fadeOutMs);
            this.fadeCurve = fadeCurve != null ? fadeCurve : FadeCurve.COSINE;
            this.frameRing = new short[FRAME_RING_SLOTS][FRAME_SAMPLES];
        }

        public void requestFadeOut() {
            this.fadeRequested = true;
            this.ring.requestFadeOut();
        }

        @Override
        public short[] get() {
            short[] frame = frameRing[ringCursor];
            if (!fillNextFrame(frame)) {
                return null;
            }
            ringCursor = (ringCursor + 1) & (FRAME_RING_SLOTS - 1);
            return frame;
        }

        /**
         * Fills a caller-owned {@code short[960]} frame from the lock-free ring buffer with
         * zero heap allocations.
         */
        public boolean fillNextFrame(short[] dst) {
            if (dst == null || dst.length < FRAME_SAMPLES) {
                throw new IllegalArgumentException("dst must have length >= " + FRAME_SAMPLES);
            }
            if (finished || aborted) {
                return false;
            }
            if (abortSignal != null && abortSignal.get()) {
                aborted = true;
                finished = true;
                return false;
            }
            if (hasConnectedListeners != null && (framesEmitted % checkIntervalFrames) == 0) {
                boolean active;
                try {
                    active = hasConnectedListeners.getAsBoolean();
                } catch (Exception ignored) {
                    active = false;
                }
                if (!active) {
                    aborted = true;
                    finished = true;
                    return false;
                }
            }

            boolean softStop = fadeRequested
                    || ring.isFadeOutRequested()
                    || (fadeOutSignal != null && fadeOutSignal.get());
            if (!fadingOut && softStop) {
                if (framesEmitted == 0 || configuredFadeOutSamples <= 0) {
                    aborted = true;
                    finished = true;
                    return false;
                }
                int avail = ring.availableToRead();
                if (avail <= 0) {
                    if (lastEmittedSample == 0) {
                        aborted = true;
                        finished = true;
                        fadedOut = true;
                        return false;
                    }
                    // Smooth 64-sample cosine decay from last emitted sample to exact zero.
                    for (int i = 0; i < UNDERRUN_DECLICK_SAMPLES; i++) {
                        dst[i] = scaleShort(lastEmittedSample, COSINE_FADE_64[i]);
                    }
                    Arrays.fill(dst, UNDERRUN_DECLICK_SAMPLES, FRAME_SAMPLES, (short) 0);
                    lastEmittedSample = 0;
                    framesEmitted++;
                    aborted = true;
                    finished = true;
                    fadedOut = true;
                    return true;
                }
                fadingOut = true;
                fadeTotalSamples = Math.min(avail, configuredFadeOutSamples);
                fadeIndex = 0;
            }

            if (fadingOut) {
                int want = Math.min(FRAME_SAMPLES, fadeTotalSamples - fadeIndex);
                int read = ring.read(scratchFade, 0, want);
                int consumed = applyFadeOutFrame(
                        scratchFade, 0, read, dst, fadeIndex, fadeTotalSamples, fadeCurve);
                fadeIndex += consumed;
                lastEmittedSample = dst[FRAME_SAMPLES - 1];
                framesEmitted++;
                if (fadeIndex >= fadeTotalSamples || read < want) {
                    aborted = true;
                    finished = true;
                    fadedOut = true;
                }
                return true;
            }

            int read = ring.read(dst, 0, FRAME_SAMPLES);
            if (read == 0) {
                if (ring.isEndOfStream()) {
                    finished = true;
                    return false;
                }
                Arrays.fill(dst, 0, FRAME_SAMPLES, (short) 0);
                lastEmittedSample = 0;
                framesEmitted++;
                return true;
            }
            if (read < FRAME_SAMPLES) {
                Arrays.fill(dst, read, FRAME_SAMPLES, (short) 0);
                lastEmittedSample = 0;
            } else {
                lastEmittedSample = dst[FRAME_SAMPLES - 1];
            }
            framesEmitted++;
            return true;
        }

        public int framesEmitted() {
            return framesEmitted;
        }

        public boolean wasAborted() {
            return aborted;
        }

        public boolean wasFadedOut() {
            return fadedOut;
        }
    }
}
