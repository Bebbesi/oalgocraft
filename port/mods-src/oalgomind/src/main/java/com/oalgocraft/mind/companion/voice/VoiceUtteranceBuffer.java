package com.oalgocraft.mind.companion.voice;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Optional;
import java.util.RandomAccess;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Pure-Java per-player adaptive VAD, zero-allocation circular pre-roll ring buffer,
 * barge-in onset hook, and silence endpointing buffer for 48 kHz mono PCM16 frames.
 *
 * <p>Uses per-speaker striping ({@link ConcurrentHashMap}) with lock-free threshold &amp;
 * speaker-count queries, primitive circular pre-roll ring reuse (0 B/frame steady-state),
 * single-pass RMS/sum-of-squares computation, and lock-free out-of-lock WAV finalization.</p>
 */
public final class VoiceUtteranceBuffer {
    public static final long DEFAULT_SILENCE_END_MS = 650L;
    public static final long DEFAULT_MIN_SPEECH_MS = 250L;
    public static final long DEFAULT_MAX_UTTERANCE_MS = 15_000L;
    public static final double DEFAULT_RMS_THRESHOLD = 320.0;

    /** 160 ms pre-roll circular buffer (8 x 20 ms frames) prepended on speech onset. */
    public static final int DEFAULT_PRE_ROLL_FRAMES = 8;
    /** EMA smoothing factor for tracking ambient background noise floor during silence. */
    public static final double DEFAULT_NOISE_EMA_ALPHA = 0.05;
    /** Adaptive onset threshold multiplier over the tracked noise floor. */
    public static final double ONSET_NOISE_MULTIPLIER = 2.4;
    /** Release hysteresis multiplier over the base RMS threshold. */
    public static final double RELEASE_BASE_MULTIPLIER = 0.65;
    /** Release hysteresis multiplier over the tracked noise floor. */
    public static final double RELEASE_NOISE_MULTIPLIER = 1.5;
    /** Minimum consecutive strong speech frames (7 x 20 ms = 140 ms) required before firing barge-in onset. */
    public static final int DEFAULT_BARGE_IN_MIN_FRAMES = 7;
    /** Multiplier over the adaptive onset threshold required for a frame to count toward barge-in. */
    public static final double BARGE_IN_ONSET_MULTIPLIER = 1.4;
    /** Absolute minimum RMS floor required for a frame to count toward barge-in. */
    public static final double BARGE_IN_MIN_RMS = 420.0;

    private static final int INITIAL_UTTERANCE_CAPACITY = VoicePlaybackGuard.FRAME_SAMPLES * 16;
    private static final int MAX_RETAINED_UTTERANCE_CAPACITY = VoicePlaybackGuard.FRAME_SAMPLES * 64;

    private final long silenceEndMs;
    private final long minSpeechMs;
    private final long maxUtteranceMs;
    private final double rmsThreshold;
    private final int preRollFrames;
    private final double noiseEmaAlpha;
    private final int maxSamples;
    private final ConcurrentHashMap<UUID, SpeakerSlot> speakers = new ConcurrentHashMap<>();
    private final AtomicInteger activeSpeakers = new AtomicInteger(0);

    private volatile SpeechOnsetListener speechOnsetListener;
    private volatile int bargeInMinFrames = DEFAULT_BARGE_IN_MIN_FRAMES;

    /**
     * Lightweight barge-in callback fired immediately when a speaker transitions from silence
     * to active speech. Invoked outside any internal buffer lock so listeners can safely stop
     * companion playback without lock-ordering deadlocks.
     */
    @FunctionalInterface
    public interface SpeechOnsetListener {
        void onSpeechOnset(UUID speakerUuid, List<UUID> companionIds);
    }

    /**
     * Immutable completed utterance ready for STT dispatch or ring-buffer inspection.
     */
    public record CompletedUtterance(
            String utteranceId,
            UUID speakerUuid,
            String speakerName,
            byte[] wav16k,
            long durationMs,
            double rms,
            List<UUID> companionIds,
            boolean whispering,
            long timestampMs
    ) {
        public CompletedUtterance {
            if (utteranceId == null || utteranceId.isBlank()) {
                throw new IllegalArgumentException("utteranceId must not be blank");
            }
            if (speakerUuid == null) {
                throw new IllegalArgumentException("speakerUuid must not be null");
            }
            speakerName = speakerName == null ? "" : speakerName;
            wav16k = wav16k == null ? new byte[0] : wav16k.clone();
            companionIds = companionIds == null ? List.of() : List.copyOf(companionIds);
        }

        @Override
        public byte[] wav16k() {
            return wav16k.clone();
        }
    }

    public VoiceUtteranceBuffer() {
        this(DEFAULT_SILENCE_END_MS, DEFAULT_MIN_SPEECH_MS, DEFAULT_MAX_UTTERANCE_MS, DEFAULT_RMS_THRESHOLD);
    }

    public VoiceUtteranceBuffer(long silenceEndMs, long minSpeechMs, long maxUtteranceMs, double rmsThreshold) {
        this(silenceEndMs, minSpeechMs, maxUtteranceMs, rmsThreshold, DEFAULT_PRE_ROLL_FRAMES, DEFAULT_NOISE_EMA_ALPHA);
    }

    public VoiceUtteranceBuffer(
            long silenceEndMs,
            long minSpeechMs,
            long maxUtteranceMs,
            double rmsThreshold,
            int preRollFrames,
            double noiseEmaAlpha
    ) {
        if (silenceEndMs <= 0L) {
            throw new IllegalArgumentException("silenceEndMs must be > 0");
        }
        if (minSpeechMs < 0L) {
            throw new IllegalArgumentException("minSpeechMs must be >= 0");
        }
        if (maxUtteranceMs <= 0L || maxUtteranceMs < minSpeechMs) {
            throw new IllegalArgumentException("maxUtteranceMs must be > 0 and >= minSpeechMs");
        }
        if (rmsThreshold < 0.0 || !Double.isFinite(rmsThreshold)) {
            throw new IllegalArgumentException("rmsThreshold must be finite and >= 0");
        }
        if (preRollFrames < 0 || preRollFrames > 64) {
            throw new IllegalArgumentException("preRollFrames must be in [0, 64]");
        }
        if (!Double.isFinite(noiseEmaAlpha) || noiseEmaAlpha <= 0.0 || noiseEmaAlpha > 1.0) {
            throw new IllegalArgumentException("noiseEmaAlpha must be finite and in (0, 1]");
        }
        this.silenceEndMs = silenceEndMs;
        this.minSpeechMs = minSpeechMs;
        this.maxUtteranceMs = maxUtteranceMs;
        this.rmsThreshold = rmsThreshold;
        this.preRollFrames = preRollFrames;
        this.noiseEmaAlpha = noiseEmaAlpha;
        long computedMaxSamples = (maxUtteranceMs * PcmWavCodec.SAMPLE_RATE_SVC) / 1000L;
        this.maxSamples = (int) Math.min(Math.max(1L, computedMaxSamples), PcmWavCodec.MAX_PCM_SAMPLES);
    }

    public long silenceEndMs() {
        return silenceEndMs;
    }

    public long minSpeechMs() {
        return minSpeechMs;
    }

    public long maxUtteranceMs() {
        return maxUtteranceMs;
    }

    public double rmsThreshold() {
        return rmsThreshold;
    }

    public int preRollFrames() {
        return preRollFrames;
    }

    public double noiseEmaAlpha() {
        return noiseEmaAlpha;
    }

    /**
     * Registers (or clears when {@code null}) the lightweight barge-in callback fired on sustained speech onset.
     */
    public void setSpeechOnsetListener(SpeechOnsetListener listener) {
        this.speechOnsetListener = listener;
    }

    /**
     * Returns the minimum number of consecutive strong speech frames required before firing barge-in onset.
     */
    public int getBargeInMinFrames() {
        return bargeInMinFrames;
    }

    /**
     * Sets the minimum number of consecutive strong speech frames (clamped to {@code >= 1})
     * required before firing {@link SpeechOnsetListener#onSpeechOnset(UUID, List)}.
     */
    public void setBargeInMinFrames(int minFrames) {
        this.bargeInMinFrames = Math.max(1, minFrames);
    }

    /**
     * Returns the current adaptive background noise-floor EMA for the given speaker (lock-free).
     */
    public double getNoiseFloor(UUID speakerUuid) {
        if (speakerUuid == null) {
            return 0.0;
        }
        SpeakerSlot slot = speakers.get(speakerUuid);
        return slot == null ? 0.0 : slot.noiseFloor;
    }

    /**
     * Returns the effective speech onset threshold for the given speaker (lock-free):
     * {@code max(baseThreshold, noiseFloor * 2.4)}.
     */
    public double getOnsetThreshold(UUID speakerUuid) {
        return computeOnsetThreshold(getNoiseFloor(speakerUuid));
    }

    /**
     * Returns the effective speech release threshold (hysteresis) for the given speaker (lock-free):
     * {@code max(baseThreshold * 0.65, noiseFloor * 1.5)}.
     */
    public double getReleaseThreshold(UUID speakerUuid) {
        return computeReleaseThreshold(getNoiseFloor(speakerUuid));
    }

    /**
     * Pushes a decoded 48 kHz mono PCM16 frame for the given speaker.
     * Passing {@code null} or an empty array flushes the speaker immediately (SVC end-of-transmission marker).
     *
     * <p>Zero heap allocations on steady-state silence/pre-roll and active-speech 20 ms frames;
     * WAV resampling &amp; encoding executes strictly outside per-speaker locks.</p>
     */
    public Optional<CompletedUtterance> pushFrame(
            UUID speakerUuid,
            String speakerName,
            short[] pcm48k,
            boolean whispering,
            List<UUID> companionIds,
            long nowMs
    ) {
        if (speakerUuid == null) {
            return Optional.empty();
        }
        if (pcm48k == null || pcm48k.length == 0) {
            return flushPlayer(speakerUuid, nowMs);
        }

        // Single-pass sum-of-squares outside lock so append never rescans the 960 samples.
        double frameSumSq = computeSumSquares(pcm48k);
        double frameRms = Math.sqrt(frameSumSq / pcm48k.length);

        boolean fireOnset = false;
        List<UUID> onsetTargets = null;
        CompletedSnapshot finishedSnapshot = null;
        int minBargeInFrames = this.bargeInMinFrames;

        while (true) {
            SpeakerSlot slot = speakers.get(speakerUuid);
            if (slot == null) {
                SpeakerSlot created = new SpeakerSlot(speakerUuid, preRollFrames);
                SpeakerSlot raced = speakers.putIfAbsent(speakerUuid, created);
                slot = raced != null ? raced : created;
            }

            synchronized (slot) {
                if (slot.removed) {
                    continue;
                }

                double onsetThreshold = computeOnsetThreshold(slot.noiseFloor);
                double releaseThreshold = computeReleaseThreshold(slot.noiseFloor);
                double bargeInThreshold = computeBargeInThreshold(onsetThreshold);

                if (!slot.active) {
                    if (frameRms >= onsetThreshold) {
                        slot.beginUtterance(speakerName, nowMs);
                        activeSpeakers.incrementAndGet();

                        // Prepend up to 160 ms (8 x 20 ms) of pre-roll frames so first syllables are never clipped.
                        slot.drainPreRollIntoUtterance(maxSamples);

                        slot.updateMeta(speakerName, whispering, companionIds);
                        slot.lastSpeechMs = nowMs;
                        slot.appendFrame(pcm48k, pcm48k.length, frameSumSq, maxSamples, true);

                        if (frameRms >= bargeInThreshold) {
                            slot.consecutiveBargeInFrames = 1;
                            if (slot.consecutiveBargeInFrames >= minBargeInFrames) {
                                slot.bargeInFired = true;
                                fireOnset = true;
                                onsetTargets = resolveOnsetTargets(companionIds, slot);
                            }
                        } else {
                            slot.consecutiveBargeInFrames = 0;
                        }

                        long elapsedMs = nowMs - slot.startedAtMs;
                        if (slot.utteranceSize >= maxSamples || elapsedMs >= maxUtteranceMs) {
                            finishedSnapshot = slot.detachUtterance(minSpeechMs);
                            activeSpeakers.decrementAndGet();
                        }
                    } else {
                        // Ambient silence: update adaptive noise-floor EMA and write into circular pre-roll ring.
                        slot.updateNoiseFloor(frameRms, noiseEmaAlpha);
                        slot.pushPreRoll(pcm48k, frameSumSq);
                    }
                } else {
                    // Active utterance: apply hysteresis release threshold to preserve quieter trailing syllables.
                    boolean isSpeech = frameRms >= releaseThreshold;
                    slot.updateMeta(speakerName, whispering, companionIds);

                    if (isSpeech) {
                        slot.lastSpeechMs = nowMs;
                        slot.appendFrame(pcm48k, pcm48k.length, frameSumSq, maxSamples, true);

                        if (!slot.bargeInFired) {
                            if (frameRms >= bargeInThreshold) {
                                slot.consecutiveBargeInFrames++;
                                if (slot.consecutiveBargeInFrames >= minBargeInFrames) {
                                    slot.bargeInFired = true;
                                    fireOnset = true;
                                    onsetTargets = resolveOnsetTargets(companionIds, slot);
                                }
                            } else {
                                slot.consecutiveBargeInFrames = 0;
                            }
                        }

                        long elapsedMs = nowMs - slot.startedAtMs;
                        if (slot.utteranceSize >= maxSamples || elapsedMs >= maxUtteranceMs) {
                            finishedSnapshot = slot.detachUtterance(minSpeechMs);
                            activeSpeakers.decrementAndGet();
                        }
                    } else {
                        slot.consecutiveBargeInFrames = 0;
                        // Gently track background noise floor during intra/post-utterance silence frames.
                        slot.updateNoiseFloor(frameRms, noiseEmaAlpha * 0.5);

                        if (nowMs - slot.lastSpeechMs >= silenceEndMs) {
                            finishedSnapshot = slot.detachUtterance(minSpeechMs);
                            activeSpeakers.decrementAndGet();
                            slot.pushPreRoll(pcm48k, frameSumSq);
                        } else {
                            slot.appendFrame(pcm48k, pcm48k.length, frameSumSq, maxSamples, false);
                            long elapsedMs = nowMs - slot.startedAtMs;
                            if (slot.utteranceSize >= maxSamples || elapsedMs >= maxUtteranceMs) {
                                finishedSnapshot = slot.detachUtterance(minSpeechMs);
                                activeSpeakers.decrementAndGet();
                            }
                        }
                    }
                }
                break;
            }
        }

        if (fireOnset) {
            SpeechOnsetListener listener = this.speechOnsetListener;
            if (listener != null) {
                try {
                    listener.onSpeechOnset(speakerUuid, onsetTargets);
                } catch (Exception ignored) {
                    // Protect voice thread from listener exceptions
                }
            }
        }
        return finishedSnapshot == null ? Optional.empty() : finalizeSnapshot(finishedSnapshot, nowMs);
    }

    /**
     * Immediately flushes any in-progress utterance for a specific speaker.
     */
    public Optional<CompletedUtterance> flushPlayer(UUID speakerUuid, long nowMs) {
        if (speakerUuid == null) {
            return Optional.empty();
        }
        SpeakerSlot slot = speakers.get(speakerUuid);
        if (slot == null) {
            return Optional.empty();
        }
        CompletedSnapshot snapshot = null;
        synchronized (slot) {
            slot.clearPreRoll();
            if (slot.active) {
                snapshot = slot.detachUtterance(minSpeechMs);
                activeSpeakers.decrementAndGet();
            }
        }
        return snapshot == null ? Optional.empty() : finalizeSnapshot(snapshot, nowMs);
    }

    /**
     * Flushes speakers whose silence or max-duration window has elapsed at {@code nowMs}.
     */
    public List<CompletedUtterance> flushExpired(long nowMs) {
        if (activeSpeakers.get() <= 0) {
            return List.of();
        }
        List<CompletedSnapshot> toFinalize = null;
        for (SpeakerSlot slot : speakers.values()) {
            if (!slot.active) {
                continue;
            }
            CompletedSnapshot snap = null;
            synchronized (slot) {
                if (slot.active
                        && (nowMs - slot.lastSpeechMs >= silenceEndMs
                        || nowMs - slot.startedAtMs >= maxUtteranceMs)) {
                    snap = slot.detachUtterance(minSpeechMs);
                    activeSpeakers.decrementAndGet();
                }
            }
            if (snap != null) {
                if (toFinalize == null) {
                    toFinalize = new ArrayList<>(4);
                }
                toFinalize.add(snap);
            }
        }
        if (toFinalize == null) {
            return List.of();
        }
        List<CompletedUtterance> completed = new ArrayList<>(toFinalize.size());
        for (CompletedSnapshot snap : toFinalize) {
            finalizeSnapshot(snap, nowMs).ifPresent(completed::add);
        }
        return completed;
    }

    /**
     * Flushes all in-progress utterances regardless of silence duration.
     */
    public List<CompletedUtterance> flushAll(long nowMs) {
        if (activeSpeakers.get() <= 0) {
            return List.of();
        }
        List<CompletedSnapshot> toFinalize = null;
        for (SpeakerSlot slot : speakers.values()) {
            if (!slot.active) {
                continue;
            }
            CompletedSnapshot snap = null;
            synchronized (slot) {
                if (slot.active) {
                    snap = slot.detachUtterance(minSpeechMs);
                    activeSpeakers.decrementAndGet();
                }
            }
            if (snap != null) {
                if (toFinalize == null) {
                    toFinalize = new ArrayList<>(4);
                }
                toFinalize.add(snap);
            }
        }
        if (toFinalize == null) {
            return List.of();
        }
        List<CompletedUtterance> completed = new ArrayList<>(toFinalize.size());
        for (CompletedSnapshot snap : toFinalize) {
            finalizeSnapshot(snap, nowMs).ifPresent(completed::add);
        }
        return completed;
    }

    /**
     * Drops any buffered state (including pre-roll and noise floor) for a speaker without emitting an utterance.
     */
    public void removePlayer(UUID speakerUuid) {
        if (speakerUuid == null) {
            return;
        }
        SpeakerSlot slot = speakers.remove(speakerUuid);
        if (slot != null) {
            synchronized (slot) {
                if (slot.active) {
                    slot.resetUtteranceState();
                    activeSpeakers.decrementAndGet();
                }
                slot.clearPreRoll();
                slot.removed = true;
            }
        }
    }

    /**
     * Clears all buffered speaker state, pre-roll rings, and noise-floor trackers.
     */
    public void clear() {
        for (UUID speakerUuid : speakers.keySet()) {
            removePlayer(speakerUuid);
        }
    }

    /**
     * Returns the current number of active speakers (lock-free).
     */
    public int activeSpeakerCount() {
        return Math.max(0, activeSpeakers.get());
    }

    private double computeOnsetThreshold(double noiseFloor) {
        return Math.max(rmsThreshold, noiseFloor * ONSET_NOISE_MULTIPLIER);
    }

    private double computeReleaseThreshold(double noiseFloor) {
        return Math.max(rmsThreshold * RELEASE_BASE_MULTIPLIER, noiseFloor * RELEASE_NOISE_MULTIPLIER);
    }

    private static double computeBargeInThreshold(double onsetThreshold) {
        return Math.max(onsetThreshold * BARGE_IN_ONSET_MULTIPLIER, BARGE_IN_MIN_RMS);
    }

    private static double computeSumSquares(short[] samples) {
        double sumSq = 0.0;
        for (int i = 0; i < samples.length; i++) {
            double s = samples[i];
            sumSq += s * s;
        }
        return sumSq;
    }

    private static List<UUID> resolveOnsetTargets(List<UUID> frameIds, SpeakerSlot slot) {
        List<UUID> frameTargets = copyValidIds(frameIds);
        return frameTargets.isEmpty() ? slot.snapshotCompanionIds() : frameTargets;
    }

    private static List<UUID> copyValidIds(List<UUID> ids) {
        if (ids == null || ids.isEmpty()) {
            return List.of();
        }
        int n = ids.size();
        if (n == 1) {
            UUID single = ids.get(0);
            return single == null ? List.of() : List.of(single);
        }
        List<UUID> clean = new ArrayList<>(n);
        if (ids instanceof RandomAccess) {
            for (int i = 0; i < n; i++) {
                UUID id = ids.get(i);
                if (id != null) {
                    clean.add(id);
                }
            }
        } else {
            for (UUID id : ids) {
                if (id != null) {
                    clean.add(id);
                }
            }
        }
        return clean.isEmpty() ? List.of() : List.copyOf(clean);
    }

    private static Optional<CompletedUtterance> finalizeSnapshot(CompletedSnapshot snap, long nowMs) {
        if (snap == null || snap.pcm48k.length == 0) {
            return Optional.empty();
        }
        long durationMs = Math.round((snap.pcm48k.length * 1000.0) / PcmWavCodec.SAMPLE_RATE_SVC);
        byte[] wav16k = PcmWavCodec.mono48kToWav16k(snap.pcm48k);
        double rms = Math.sqrt(snap.sumSquares / snap.pcm48k.length);
        String id = UUID.randomUUID().toString();
        return Optional.of(new CompletedUtterance(
                id,
                snap.speakerUuid,
                snap.speakerName,
                wav16k,
                durationMs,
                rms,
                snap.companionIds,
                snap.whispering,
                nowMs
        ));
    }

    private record CompletedSnapshot(
            UUID speakerUuid,
            String speakerName,
            short[] pcm48k,
            double sumSquares,
            List<UUID> companionIds,
            boolean whispering
    ) {
    }

    /**
     * Per-speaker VAD + primitive circular pre-roll ring + reusable utterance accumulator.
     */
    private static final class SpeakerSlot {
        final UUID speakerUuid;
        final int preRollCapacity;
        final short[][] preRollSlots;
        final int[] preRollLens;
        final double[] preRollSumSq;

        int preRollHead;
        int preRollCount;

        volatile double noiseFloor;
        boolean noiseInitialized;

        volatile boolean active;
        boolean removed;

        String speakerName = "";
        long startedAtMs;
        long lastSpeechMs;
        boolean whispering;
        UUID[] companionIdBuf = new UUID[4];
        int companionIdCount;

        short[] utterancePcm = new short[INITIAL_UTTERANCE_CAPACITY];
        int utteranceSize;
        int speechSamples;
        double sumSquares;
        int consecutiveBargeInFrames;
        boolean bargeInFired;

        SpeakerSlot(UUID speakerUuid, int preRollCapacity) {
            this.speakerUuid = speakerUuid;
            this.preRollCapacity = preRollCapacity;
            if (preRollCapacity > 0) {
                this.preRollSlots = new short[preRollCapacity][];
                this.preRollLens = new int[preRollCapacity];
                this.preRollSumSq = new double[preRollCapacity];
            } else {
                this.preRollSlots = null;
                this.preRollLens = null;
                this.preRollSumSq = null;
            }
        }

        void updateNoiseFloor(double frameRms, double alpha) {
            if (!Double.isFinite(frameRms) || frameRms < 0.0) {
                return;
            }
            if (!noiseInitialized) {
                noiseFloor = frameRms;
                noiseInitialized = true;
            } else {
                noiseFloor = noiseFloor + alpha * (frameRms - noiseFloor);
            }
        }

        /**
         * Writes a silence/pre-roll frame into the fixed circular ring reusing slot buffers
         * (zero per-20ms-frame heap allocations once warmed up).
         */
        void pushPreRoll(short[] frame, double frameSumSq) {
            if (preRollCapacity <= 0 || frame == null || frame.length == 0) {
                return;
            }
            int writeIdx;
            if (preRollCount < preRollCapacity) {
                writeIdx = preRollHead + preRollCount;
                if (writeIdx >= preRollCapacity) {
                    writeIdx -= preRollCapacity;
                }
                preRollCount++;
            } else {
                writeIdx = preRollHead;
                preRollHead++;
                if (preRollHead >= preRollCapacity) {
                    preRollHead = 0;
                }
            }
            short[] slotBuf = preRollSlots[writeIdx];
            if (slotBuf == null || slotBuf.length < frame.length) {
                slotBuf = new short[frame.length];
                preRollSlots[writeIdx] = slotBuf;
            }
            System.arraycopy(frame, 0, slotBuf, 0, frame.length);
            preRollLens[writeIdx] = frame.length;
            preRollSumSq[writeIdx] = frameSumSq;
        }

        void drainPreRollIntoUtterance(int maxSamples) {
            if (preRollCount <= 0) {
                return;
            }
            int idx = preRollHead;
            for (int i = 0; i < preRollCount; i++) {
                short[] preFrame = preRollSlots[idx];
                int len = preRollLens[idx];
                if (preFrame != null && len > 0) {
                    appendFrame(preFrame, len, preRollSumSq[idx], maxSamples, false);
                }
                idx++;
                if (idx >= preRollCapacity) {
                    idx = 0;
                }
            }
            preRollHead = 0;
            preRollCount = 0;
        }

        void clearPreRoll() {
            preRollHead = 0;
            preRollCount = 0;
        }

        void beginUtterance(String name, long nowMs) {
            this.speakerName = name == null ? "" : name;
            this.startedAtMs = nowMs;
            this.lastSpeechMs = nowMs;
            this.whispering = false;
            clearCompanionIds();
            this.utteranceSize = 0;
            this.speechSamples = 0;
            this.sumSquares = 0.0;
            this.consecutiveBargeInFrames = 0;
            this.bargeInFired = false;
            this.active = true;
        }

        void updateMeta(String name, boolean frameWhispering, List<UUID> ids) {
            if (name != null && !name.isBlank()) {
                this.speakerName = name;
            }
            if (frameWhispering) {
                this.whispering = true;
            }
            if (ids == null || ids.isEmpty()) {
                return;
            }
            if (ids instanceof RandomAccess) {
                for (int i = 0, n = ids.size(); i < n; i++) {
                    addCompanionId(ids.get(i));
                }
            } else {
                for (UUID id : ids) {
                    addCompanionId(id);
                }
            }
        }

        private void addCompanionId(UUID id) {
            if (id == null) {
                return;
            }
            for (int i = 0; i < companionIdCount; i++) {
                if (companionIdBuf[i].equals(id)) {
                    return;
                }
            }
            if (companionIdCount == companionIdBuf.length) {
                companionIdBuf = Arrays.copyOf(companionIdBuf, companionIdBuf.length * 2);
            }
            companionIdBuf[companionIdCount++] = id;
        }

        private void clearCompanionIds() {
            for (int i = 0; i < companionIdCount; i++) {
                companionIdBuf[i] = null;
            }
            companionIdCount = 0;
        }

        List<UUID> snapshotCompanionIds() {
            if (companionIdCount == 0) {
                return List.of();
            }
            if (companionIdCount == 1) {
                return List.of(companionIdBuf[0]);
            }
            List<UUID> out = new ArrayList<>(companionIdCount);
            for (int i = 0; i < companionIdCount; i++) {
                out.add(companionIdBuf[i]);
            }
            return List.copyOf(out);
        }

        void appendFrame(short[] frame, int frameLen, double frameSumSq, int maxSamples, boolean isSpeech) {
            int remaining = maxSamples - utteranceSize;
            if (remaining <= 0 || frameLen <= 0) {
                return;
            }
            int copyLen = Math.min(frameLen, remaining);
            int required = utteranceSize + copyLen;
            if (required > utterancePcm.length) {
                int newCap = Math.min(maxSamples, Math.max(required, utterancePcm.length * 2));
                utterancePcm = Arrays.copyOf(utterancePcm, newCap);
            }
            System.arraycopy(frame, 0, utterancePcm, utteranceSize, copyLen);
            if (copyLen == frameLen) {
                sumSquares += frameSumSq;
            } else {
                double partialSumSq = 0.0;
                for (int i = 0; i < copyLen; i++) {
                    double d = frame[i];
                    partialSumSq += d * d;
                }
                sumSquares += partialSumSq;
            }
            utteranceSize += copyLen;
            if (isSpeech) {
                speechSamples += copyLen;
            }
        }

        CompletedSnapshot detachUtterance(long minSpeechMs) {
            CompletedSnapshot snap = null;
            if (utteranceSize > 0) {
                long speechDurationMs = Math.round((speechSamples * 1000.0) / PcmWavCodec.SAMPLE_RATE_SVC);
                if (speechDurationMs >= minSpeechMs) {
                    short[] pcmCopy = Arrays.copyOf(utterancePcm, utteranceSize);
                    snap = new CompletedSnapshot(
                            speakerUuid,
                            speakerName,
                            pcmCopy,
                            sumSquares,
                            snapshotCompanionIds(),
                            whispering
                    );
                }
            }
            resetUtteranceState();
            return snap;
        }

        void resetUtteranceState() {
            this.active = false;
            this.utteranceSize = 0;
            this.speechSamples = 0;
            this.sumSquares = 0.0;
            this.consecutiveBargeInFrames = 0;
            this.bargeInFired = false;
            this.whispering = false;
            clearCompanionIds();
            if (utterancePcm.length > MAX_RETAINED_UTTERANCE_CAPACITY) {
                utterancePcm = new short[INITIAL_UTTERANCE_CAPACITY];
            }
        }
    }
}
