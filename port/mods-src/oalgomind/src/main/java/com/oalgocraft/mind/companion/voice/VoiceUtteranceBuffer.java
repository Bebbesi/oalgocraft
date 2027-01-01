package com.oalgocraft.mind.companion.voice;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Deque;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;

/**
 * Pure-Java per-player adaptive VAD, pre-roll circular buffer, barge-in onset hook,
 * and silence endpointing buffer for 48 kHz mono PCM16 frames.
 * Emits immutable {@link CompletedUtterance} snapshots encoded as 16 kHz mono WAV bytes.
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

    private final Object lock = new Object();
    private final long silenceEndMs;
    private final long minSpeechMs;
    private final long maxUtteranceMs;
    private final double rmsThreshold;
    private final int preRollFrames;
    private final double noiseEmaAlpha;
    private final int maxSamples;
    private final Map<UUID, SpeakerAccumulator> active = new HashMap<>();
    private final Map<UUID, SpeakerVadState> vadStates = new HashMap<>();

    private volatile SpeechOnsetListener speechOnsetListener;
    private volatile int bargeInMinFrames = DEFAULT_BARGE_IN_MIN_FRAMES;

    /**
     * Lightweight barge-in callback fired immediately when a speaker transitions from silence
     * to active speech. Invoked outside the internal buffer lock so listeners can safely stop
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
     * Returns the current adaptive background noise-floor EMA for the given speaker.
     */
    public double getNoiseFloor(UUID speakerUuid) {
        if (speakerUuid == null) {
            return 0.0;
        }
        synchronized (lock) {
            SpeakerVadState vad = vadStates.get(speakerUuid);
            return vad == null ? 0.0 : vad.noiseFloor;
        }
    }

    /**
     * Returns the effective speech onset threshold for the given speaker:
     * {@code max(baseThreshold, noiseFloor * 2.4)}.
     */
    public double getOnsetThreshold(UUID speakerUuid) {
        return computeOnsetThreshold(getNoiseFloor(speakerUuid));
    }

    /**
     * Returns the effective speech release threshold (hysteresis) for the given speaker:
     * {@code max(baseThreshold * 0.65, noiseFloor * 1.5)}.
     */
    public double getReleaseThreshold(UUID speakerUuid) {
        return computeReleaseThreshold(getNoiseFloor(speakerUuid));
    }

    /**
     * Pushes a decoded 48 kHz mono PCM16 frame for the given speaker.
     * Passing {@code null} or an empty array flushes the speaker immediately (SVC end-of-transmission marker).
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

        double frameRms = PcmWavCodec.computeRms(pcm48k);
        boolean fireOnset = false;
        List<UUID> onsetTargets = null;
        Optional<CompletedUtterance> result;

        synchronized (lock) {
            SpeakerVadState vad = vadStates.computeIfAbsent(speakerUuid, id -> new SpeakerVadState());
            SpeakerAccumulator acc = active.get(speakerUuid);

            double onsetThreshold = computeOnsetThreshold(vad.noiseFloor);
            double releaseThreshold = computeReleaseThreshold(vad.noiseFloor);
            double bargeInThreshold = computeBargeInThreshold(onsetThreshold);
            int minBargeInFrames = this.bargeInMinFrames;

            if (acc == null) {
                if (frameRms >= onsetThreshold) {
                    acc = new SpeakerAccumulator(speakerUuid, speakerName, nowMs);
                    active.put(speakerUuid, acc);

                    // Prepend up to 160 ms (8 x 20 ms) of pre-roll frames so first syllables are never clipped.
                    while (!vad.preRoll.isEmpty()) {
                        short[] preFrame = vad.preRoll.pollFirst();
                        if (preFrame != null && preFrame.length > 0) {
                            acc.append(preFrame, maxSamples, false);
                        }
                    }

                    acc.updateMeta(speakerName, whispering, companionIds);
                    acc.lastSpeechMs = nowMs;
                    acc.append(pcm48k, maxSamples, true);

                    if (frameRms >= bargeInThreshold) {
                        acc.consecutiveBargeInFrames = 1;
                        if (acc.consecutiveBargeInFrames >= minBargeInFrames) {
                            acc.bargeInFired = true;
                            fireOnset = true;
                            List<UUID> frameTargets = copyValidIds(companionIds);
                            onsetTargets = frameTargets.isEmpty() ? List.copyOf(acc.companionIds) : frameTargets;
                        }
                    } else {
                        acc.consecutiveBargeInFrames = 0;
                    }

                    long elapsedMs = nowMs - acc.startedAtMs;
                    if (acc.size >= maxSamples || elapsedMs >= maxUtteranceMs) {
                        active.remove(speakerUuid);
                        result = finalizeAccumulator(acc, nowMs);
                    } else {
                        result = Optional.empty();
                    }
                } else {
                    // Ambient silence: update adaptive noise-floor EMA and maintain circular pre-roll ring.
                    vad.updateNoiseFloor(frameRms, noiseEmaAlpha);
                    vad.pushPreRoll(pcm48k, preRollFrames);
                    result = Optional.empty();
                }
            } else {
                // Active utterance: apply hysteresis release threshold to preserve quieter trailing syllables.
                boolean isSpeech = frameRms >= releaseThreshold;
                acc.updateMeta(speakerName, whispering, companionIds);

                if (isSpeech) {
                    acc.lastSpeechMs = nowMs;
                    acc.append(pcm48k, maxSamples, true);

                    if (!acc.bargeInFired) {
                        if (frameRms >= bargeInThreshold) {
                            acc.consecutiveBargeInFrames++;
                            if (acc.consecutiveBargeInFrames >= minBargeInFrames) {
                                acc.bargeInFired = true;
                                fireOnset = true;
                                List<UUID> frameTargets = copyValidIds(companionIds);
                                onsetTargets = frameTargets.isEmpty() ? List.copyOf(acc.companionIds) : frameTargets;
                            }
                        } else {
                            acc.consecutiveBargeInFrames = 0;
                        }
                    }

                    long elapsedMs = nowMs - acc.startedAtMs;
                    if (acc.size >= maxSamples || elapsedMs >= maxUtteranceMs) {
                        active.remove(speakerUuid);
                        result = finalizeAccumulator(acc, nowMs);
                    } else {
                        result = Optional.empty();
                    }
                } else {
                    acc.consecutiveBargeInFrames = 0;
                    // Gently track background noise floor during intra/post-utterance silence frames.
                    vad.updateNoiseFloor(frameRms, noiseEmaAlpha * 0.5);

                    if (nowMs - acc.lastSpeechMs >= silenceEndMs) {
                        active.remove(speakerUuid);
                        vad.pushPreRoll(pcm48k, preRollFrames);
                        result = finalizeAccumulator(acc, nowMs);
                    } else {
                        acc.append(pcm48k, maxSamples, false);
                        long elapsedMs = nowMs - acc.startedAtMs;
                        if (acc.size >= maxSamples || elapsedMs >= maxUtteranceMs) {
                            active.remove(speakerUuid);
                            result = finalizeAccumulator(acc, nowMs);
                        } else {
                            result = Optional.empty();
                        }
                    }
                }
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
        return result;
    }

    /**
     * Immediately flushes any in-progress utterance for a specific speaker.
     */
    public Optional<CompletedUtterance> flushPlayer(UUID speakerUuid, long nowMs) {
        if (speakerUuid == null) {
            return Optional.empty();
        }
        SpeakerAccumulator acc;
        synchronized (lock) {
            acc = active.remove(speakerUuid);
            SpeakerVadState vad = vadStates.get(speakerUuid);
            if (vad != null) {
                vad.preRoll.clear();
            }
        }
        if (acc == null) {
            return Optional.empty();
        }
        return finalizeAccumulator(acc, nowMs);
    }

    /**
     * Flushes speakers whose silence or max-duration window has elapsed at {@code nowMs}.
     */
    public List<CompletedUtterance> flushExpired(long nowMs) {
        List<SpeakerAccumulator> toFinalize = null;
        synchronized (lock) {
            if (active.isEmpty()) {
                return List.of();
            }
            Iterator<Map.Entry<UUID, SpeakerAccumulator>> it = active.entrySet().iterator();
            while (it.hasNext()) {
                SpeakerAccumulator acc = it.next().getValue();
                if (nowMs - acc.lastSpeechMs >= silenceEndMs || nowMs - acc.startedAtMs >= maxUtteranceMs) {
                    it.remove();
                    if (toFinalize == null) {
                        toFinalize = new ArrayList<>();
                    }
                    toFinalize.add(acc);
                }
            }
        }
        if (toFinalize == null) {
            return List.of();
        }
        List<CompletedUtterance> completed = new ArrayList<>(toFinalize.size());
        for (SpeakerAccumulator acc : toFinalize) {
            finalizeAccumulator(acc, nowMs).ifPresent(completed::add);
        }
        return completed;
    }

    /**
     * Flushes all in-progress utterances regardless of silence duration.
     */
    public List<CompletedUtterance> flushAll(long nowMs) {
        List<SpeakerAccumulator> snapshot;
        synchronized (lock) {
            if (active.isEmpty()) {
                return List.of();
            }
            snapshot = new ArrayList<>(active.values());
            active.clear();
        }
        List<CompletedUtterance> completed = new ArrayList<>(snapshot.size());
        for (SpeakerAccumulator acc : snapshot) {
            finalizeAccumulator(acc, nowMs).ifPresent(completed::add);
        }
        return completed;
    }

    /**
     * Drops any buffered state (including pre-roll and noise floor) for a speaker without emitting an utterance.
     */
    public void removePlayer(UUID speakerUuid) {
        if (speakerUuid != null) {
            synchronized (lock) {
                active.remove(speakerUuid);
                vadStates.remove(speakerUuid);
            }
        }
    }

    /**
     * Clears all buffered speaker state, pre-roll rings, and noise-floor trackers.
     */
    public void clear() {
        synchronized (lock) {
            active.clear();
            vadStates.clear();
        }
    }

    public int activeSpeakerCount() {
        synchronized (lock) {
            return active.size();
        }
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

    private static List<UUID> copyValidIds(List<UUID> ids) {
        if (ids == null || ids.isEmpty()) {
            return List.of();
        }
        List<UUID> clean = new ArrayList<>(ids.size());
        for (UUID id : ids) {
            if (id != null) {
                clean.add(id);
            }
        }
        return clean.isEmpty() ? List.of() : List.copyOf(clean);
    }

    private Optional<CompletedUtterance> finalizeAccumulator(SpeakerAccumulator acc, long nowMs) {
        if (acc.size <= 0) {
            return Optional.empty();
        }
        long speechDurationMs = Math.round((acc.speechSamples * 1000.0) / PcmWavCodec.SAMPLE_RATE_SVC);
        if (speechDurationMs < minSpeechMs) {
            return Optional.empty();
        }
        long durationMs = Math.round((acc.size * 1000.0) / PcmWavCodec.SAMPLE_RATE_SVC);
        short[] pcm48k = Arrays.copyOf(acc.buffer, acc.size);
        byte[] wav16k = PcmWavCodec.mono48kToWav16k(pcm48k);
        double rms = Math.sqrt(acc.sumSquares / acc.size);
        String id = UUID.randomUUID().toString();
        return Optional.of(new CompletedUtterance(
                id,
                acc.speakerUuid,
                acc.speakerName,
                wav16k,
                durationMs,
                rms,
                new ArrayList<>(acc.companionIds),
                acc.whispering,
                nowMs
        ));
    }

    private static final class SpeakerVadState {
        final Deque<short[]> preRoll = new ArrayDeque<>(DEFAULT_PRE_ROLL_FRAMES);
        double noiseFloor;
        boolean noiseInitialized;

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

        void pushPreRoll(short[] frame, int capacity) {
            if (capacity <= 0 || frame == null || frame.length == 0) {
                return;
            }
            while (preRoll.size() >= capacity) {
                preRoll.pollFirst();
            }
            preRoll.addLast(frame.clone());
        }
    }

    private static final class SpeakerAccumulator {
        final UUID speakerUuid;
        String speakerName;
        final long startedAtMs;
        long lastSpeechMs;
        boolean whispering;
        final Set<UUID> companionIds = new LinkedHashSet<>();
        short[] buffer = new short[960 * 16];
        int size;
        int speechSamples;
        double sumSquares;
        int consecutiveBargeInFrames;
        boolean bargeInFired;

        SpeakerAccumulator(UUID speakerUuid, String speakerName, long startedAtMs) {
            this.speakerUuid = speakerUuid;
            this.speakerName = speakerName == null ? "" : speakerName;
            this.startedAtMs = startedAtMs;
            this.lastSpeechMs = startedAtMs;
        }

        void updateMeta(String name, boolean frameWhispering, List<UUID> ids) {
            if (name != null && !name.isBlank()) {
                this.speakerName = name;
            }
            if (frameWhispering) {
                this.whispering = true;
            }
            if (ids != null) {
                for (UUID id : ids) {
                    if (id != null) {
                        this.companionIds.add(id);
                    }
                }
            }
        }

        void append(short[] frame, int maxSamples, boolean isSpeech) {
            int remaining = maxSamples - size;
            if (remaining <= 0) {
                return;
            }
            int copyLen = Math.min(frame.length, remaining);
            int required = size + copyLen;
            if (required > buffer.length) {
                int newCap = Math.min(maxSamples, Math.max(required, buffer.length * 2));
                buffer = Arrays.copyOf(buffer, newCap);
            }
            for (int i = 0; i < copyLen; i++) {
                short sample = frame[i];
                buffer[size + i] = sample;
                double d = sample;
                sumSquares += d * d;
            }
            size += copyLen;
            if (isSpeech) {
                speechSamples += copyLen;
            }
        }
    }
}
