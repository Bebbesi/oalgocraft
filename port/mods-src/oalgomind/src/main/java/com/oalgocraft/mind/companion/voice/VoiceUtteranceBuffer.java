package com.oalgocraft.mind.companion.voice;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;

/**
 * Pure-Java per-player VAD and silence endpointing buffer for 48 kHz mono PCM16 frames.
 * Emits immutable {@link CompletedUtterance} snapshots encoded as 16 kHz mono WAV bytes.
 */
public final class VoiceUtteranceBuffer {
    public static final long DEFAULT_SILENCE_END_MS = 650L;
    public static final long DEFAULT_MIN_SPEECH_MS = 250L;
    public static final long DEFAULT_MAX_UTTERANCE_MS = 15_000L;
    public static final double DEFAULT_RMS_THRESHOLD = 320.0;

    private final long silenceEndMs;
    private final long minSpeechMs;
    private final long maxUtteranceMs;
    private final double rmsThreshold;
    private final int maxSamples;
    private final Map<UUID, SpeakerAccumulator> active = new HashMap<>();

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
        this.silenceEndMs = silenceEndMs;
        this.minSpeechMs = minSpeechMs;
        this.maxUtteranceMs = maxUtteranceMs;
        this.rmsThreshold = rmsThreshold;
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

    /**
     * Pushes a decoded 48 kHz mono PCM16 frame for the given speaker.
     * Passing {@code null} or an empty array flushes the speaker immediately (SVC end-of-transmission marker).
     */
    public synchronized Optional<CompletedUtterance> pushFrame(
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
        boolean isSpeech = frameRms >= rmsThreshold;
        SpeakerAccumulator acc = active.get(speakerUuid);

        if (isSpeech) {
            if (acc == null) {
                acc = new SpeakerAccumulator(speakerUuid, speakerName, nowMs);
                active.put(speakerUuid, acc);
            }
            acc.updateMeta(speakerName, whispering, companionIds);
            acc.lastSpeechMs = nowMs;
            acc.append(pcm48k, maxSamples, true);

            long elapsedMs = nowMs - acc.startedAtMs;
            if (acc.size >= maxSamples || elapsedMs >= maxUtteranceMs) {
                active.remove(speakerUuid);
                return finalizeAccumulator(acc, nowMs);
            }
            return Optional.empty();
        }

        if (acc == null) {
            return Optional.empty();
        }

        acc.updateMeta(speakerName, whispering, companionIds);
        if (nowMs - acc.lastSpeechMs >= silenceEndMs) {
            active.remove(speakerUuid);
            return finalizeAccumulator(acc, nowMs);
        }

        acc.append(pcm48k, maxSamples, false);
        long elapsedMs = nowMs - acc.startedAtMs;
        if (acc.size >= maxSamples || elapsedMs >= maxUtteranceMs) {
            active.remove(speakerUuid);
            return finalizeAccumulator(acc, nowMs);
        }
        return Optional.empty();
    }

    /**
     * Immediately flushes any in-progress utterance for a specific speaker.
     */
    public synchronized Optional<CompletedUtterance> flushPlayer(UUID speakerUuid, long nowMs) {
        if (speakerUuid == null) {
            return Optional.empty();
        }
        SpeakerAccumulator acc = active.remove(speakerUuid);
        if (acc == null) {
            return Optional.empty();
        }
        return finalizeAccumulator(acc, nowMs);
    }

    /**
     * Flushes speakers whose silence or max-duration window has elapsed at {@code nowMs}.
     */
    public synchronized List<CompletedUtterance> flushExpired(long nowMs) {
        if (active.isEmpty()) {
            return List.of();
        }
        List<CompletedUtterance> completed = new ArrayList<>();
        Iterator<Map.Entry<UUID, SpeakerAccumulator>> it = active.entrySet().iterator();
        while (it.hasNext()) {
            SpeakerAccumulator acc = it.next().getValue();
            if (nowMs - acc.lastSpeechMs >= silenceEndMs || nowMs - acc.startedAtMs >= maxUtteranceMs) {
                it.remove();
                finalizeAccumulator(acc, nowMs).ifPresent(completed::add);
            }
        }
        return completed;
    }

    /**
     * Flushes all in-progress utterances regardless of silence duration.
     */
    public synchronized List<CompletedUtterance> flushAll(long nowMs) {
        if (active.isEmpty()) {
            return List.of();
        }
        List<CompletedUtterance> completed = new ArrayList<>();
        for (SpeakerAccumulator acc : active.values()) {
            finalizeAccumulator(acc, nowMs).ifPresent(completed::add);
        }
        active.clear();
        return completed;
    }

    /**
     * Drops any buffered state for a speaker without emitting an utterance.
     */
    public synchronized void removePlayer(UUID speakerUuid) {
        if (speakerUuid != null) {
            active.remove(speakerUuid);
        }
    }

    /**
     * Clears all buffered speaker state.
     */
    public synchronized void clear() {
        active.clear();
    }

    public synchronized int activeSpeakerCount() {
        return active.size();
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
