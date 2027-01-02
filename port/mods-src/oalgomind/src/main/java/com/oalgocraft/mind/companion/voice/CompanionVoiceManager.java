package com.oalgocraft.mind.companion.voice;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.voice.VoiceUtteranceBuffer.CompletedUtterance;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Consumer;
import java.util.function.Function;
import java.util.function.LongSupplier;
import java.util.function.Predicate;

/**
 * Pure-Java, Simple-Voice-Chat-independent manager for companion speech playback,
 * DSP mastering &amp; real-time 50 ms lip-sync amplitude envelopes, instant barge-in
 * interruption, bounded in-memory heard utterance storage, per-player privacy mutes,
 * voice config, and bounded chunked audio upload reassembly.
 *
 * <p>Audio utterances stay strictly in memory (ring buffer capped at {@value #MAX_RECENT_UTTERANCES})
 * and are cleared on shutdown — never written to disk automatically.</p>
 */
public final class CompanionVoiceManager {
    /**
     * Simple Voice Chat caps {@code PlayerSoundPacket} category strings at 16 UTF-8 characters
     * ({@code FriendlyByteBuf.writeUtf(category, 16)}). Keep {@code VOLUME_CATEGORY_ID} <= 16 chars.
     */
    public static final String VOLUME_CATEGORY_ID = "oalgomind_ai";
    public static final int MAX_RECENT_UTTERANCES = 20;
    public static final int MAX_CONCURRENT_UPLOADS = 8;
    public static final int MAX_QUEUE_PER_COMPANION = 16;
    public static final long UPLOAD_TTL_MS = 30_000L;
    public static final int LIPSYNC_ENVELOPE_FRAME_MS = 50;
    /** Fast attack time constant (ms) for real-time smoothed speaking RMS amplitude. */
    public static final float SPEAKING_SMOOTH_ATTACK_TAU_MS = 45.0f;
    /** Smooth natural release time constant (ms) for real-time speaking RMS amplitude decay. */
    public static final float SPEAKING_SMOOTH_RELEASE_TAU_MS = 110.0f;
    /** Initial attack fraction applied on playback onset so frame-0 queries immediately animate smoothly. */
    public static final float SPEAKING_SMOOTH_INITIAL_ATTACK = 0.55f;
    /** Sub-threshold snap-to-zero floor avoiding subnormal decay tails on silence. */
    public static final float SPEAKING_SMOOTH_ZERO_EPSILON = 0.005f;
    /** Post-envelope tail grace window (ms) after which stale speaking amplitude settles to 0.0. */
    public static final long SPEAKING_ENVELOPE_TAIL_GRACE_MS = 1_500L;

    public static final boolean DEFAULT_HEARING_ENABLED = true;
    public static final double DEFAULT_HEARING_RADIUS = 28.0;
    public static final double DEFAULT_VOICE_DISTANCE = 32.0;
    public static final boolean DEFAULT_ALLOW_GROUP_CHAT = true;
    public static final boolean DEFAULT_BARGE_IN_ENABLED = true;
    /** Grace window after a clip begins playing during which passive barge-in cannot interrupt speech. */
    public static final long DEFAULT_BARGE_IN_GRACE_MS = 700L;

    private static final CompanionVoiceManager INSTANCE = new CompanionVoiceManager();

    private final Object lock = new Object();
    private final Deque<CompletedUtterance> recentUtterances = new ArrayDeque<>(MAX_RECENT_UTTERANCES);
    private final Set<UUID> mutedPlayers = new LinkedHashSet<>();
    private final Map<UUID, CompanionQueueState> queues = new HashMap<>();
    private final Map<String, UploadAssembly> uploads = new HashMap<>();
    private final ConcurrentHashMap<UUID, SpeakingAmplitudeTracker> speakingTrackers = new ConcurrentHashMap<>();

    private volatile boolean hearingEnabled = DEFAULT_HEARING_ENABLED;
    private volatile double hearingRadius = DEFAULT_HEARING_RADIUS;
    private volatile double voiceDistance = DEFAULT_VOICE_DISTANCE;
    private volatile boolean allowGroupChat = DEFAULT_ALLOW_GROUP_CHAT;
    private volatile boolean bargeInEnabled = DEFAULT_BARGE_IN_ENABLED;
    private volatile long bargeInGraceMs = DEFAULT_BARGE_IN_GRACE_MS;
    private volatile VoicePlaybackSink playbackSink;
    private volatile Consumer<CompletedUtterance> utteranceListener;
    private volatile Runnable configChangedListener;
    private volatile Predicate<UUID> bargeInPredicate = id -> true;
    private volatile Function<UUID, Float> volumeScaleProvider = id -> 1.0f;
    private volatile LongSupplier clockMs = System::currentTimeMillis;
    private VoiceUtteranceBuffer utteranceBuffer;

    /**
     * Pluggable playback backend (implemented by {@code OalgoMindVoicechatPlugin} when SVC is present).
     */
    public interface VoicePlaybackSink {
        boolean isAvailable();

        boolean playPcm48k(UUID companionId, short[] pcm48k, String label, Runnable onStart, Runnable onFinish);

        void stopCompanion(UUID companionId);

        void stopAll();

        default String backendName() {
            return "simple_voice_chat";
        }
    }

    private CompanionVoiceManager() {
        this.utteranceBuffer = createDefaultUtteranceBuffer();
    }

    private VoiceUtteranceBuffer createDefaultUtteranceBuffer() {
        VoiceUtteranceBuffer buf = new VoiceUtteranceBuffer();
        buf.setSpeechOnsetListener(this::handleSpeechOnset);
        return buf;
    }

    public static CompanionVoiceManager getInstance() {
        return INSTANCE;
    }

    // ---- Config & privacy ----

    public boolean isHearingEnabled() {
        return hearingEnabled;
    }

    public void setHearingEnabled(boolean enabled) {
        this.hearingEnabled = enabled;
        notifyConfigChanged();
    }

    public double getHearingRadius() {
        return hearingRadius;
    }

    public void setHearingRadius(double radius) {
        if (!Double.isFinite(radius)) {
            return;
        }
        this.hearingRadius = clamp(radius, 1.0, 128.0);
        notifyConfigChanged();
    }

    public double getVoiceDistance() {
        return voiceDistance;
    }

    public void setVoiceDistance(double distance) {
        if (!Double.isFinite(distance)) {
            return;
        }
        this.voiceDistance = clamp(distance, 1.0, 128.0);
        notifyConfigChanged();
    }

    public boolean isAllowGroupChat() {
        return allowGroupChat;
    }

    public void setAllowGroupChat(boolean allow) {
        this.allowGroupChat = allow;
        notifyConfigChanged();
    }

    public boolean isBargeInEnabled() {
        return bargeInEnabled;
    }

    public void setBargeInEnabled(boolean enabled) {
        this.bargeInEnabled = enabled;
        notifyConfigChanged();
    }

    public long getBargeInGraceMs() {
        return bargeInGraceMs;
    }

    /**
     * Sets the post-playback-start grace window (in ms, clamped to {@code >= 0}) during which
     * passive {@link #handleSpeechOnset(UUID, List)} barge-in cannot interrupt a newly started clip.
     */
    public void setBargeInGraceMs(long graceMs) {
        this.bargeInGraceMs = Math.max(0L, graceMs);
    }

    /**
     * Registers an optional per-companion barge-in predicate (e.g. checking
     * {@code OalgoCompanionEntity#isBargeInEnabled()}). Passing {@code null} restores the
     * default predicate ({@code id -> true}).
     */
    public void setBargeInPredicate(Predicate<UUID> predicate) {
        this.bargeInPredicate = predicate != null ? predicate : id -> true;
    }

    /**
     * Registers an optional per-companion playback volume scale provider (e.g. reading
     * {@code VoiceProfile#voiceVolume()}). Passing {@code null} restores {@code 1.0f}.
     */
    public void setVolumeScaleProvider(Function<UUID, Float> provider) {
        this.volumeScaleProvider = provider != null ? provider : id -> 1.0f;
    }

    /**
     * Overrides the millisecond clock used for live amplitude envelope indexing (unit tests only).
     */
    public void setClockForTests(LongSupplier clock) {
        this.clockMs = clock != null ? clock : System::currentTimeMillis;
    }

    public void setMuted(UUID playerUuid, boolean muted) {
        if (playerUuid == null) {
            return;
        }
        synchronized (lock) {
            if (muted) {
                mutedPlayers.add(playerUuid);
                utteranceBuffer.removePlayer(playerUuid);
            } else {
                mutedPlayers.remove(playerUuid);
            }
        }
    }

    public boolean isMuted(UUID playerUuid) {
        if (playerUuid == null) {
            return false;
        }
        synchronized (lock) {
            return mutedPlayers.contains(playerUuid);
        }
    }

    public Set<UUID> getMutedPlayers() {
        synchronized (lock) {
            return Set.copyOf(mutedPlayers);
        }
    }

    public JsonObject setConfig(JsonObject config) {
        if (config != null) {
            if (hasAny(config, "hearing_enabled", "hearingEnabled")) {
                hearingEnabled = getBoolAny(config, hearingEnabled, "hearing_enabled", "hearingEnabled");
            }
            if (hasAny(config, "hearing_radius", "hearingRadius")) {
                double r = getDoubleAny(config, hearingRadius, "hearing_radius", "hearingRadius");
                if (Double.isFinite(r)) {
                    hearingRadius = clamp(r, 1.0, 128.0);
                }
            }
            if (hasAny(config, "voice_distance", "voiceDistance")) {
                double d = getDoubleAny(config, voiceDistance, "voice_distance", "voiceDistance");
                if (Double.isFinite(d)) {
                    voiceDistance = clamp(d, 1.0, 128.0);
                }
            }
            if (hasAny(config, "allow_group_chat", "allowGroupChat")) {
                allowGroupChat = getBoolAny(config, allowGroupChat, "allow_group_chat", "allowGroupChat");
            }
            if (hasAny(config, "barge_in_enabled", "bargeInEnabled")) {
                bargeInEnabled = getBoolAny(config, bargeInEnabled, "barge_in_enabled", "bargeInEnabled");
            }
            if (hasAny(config, "player_uuid", "playerUuid") && config.has("muted")) {
                String uuidStr = getStringAny(config, "", "player_uuid", "playerUuid");
                try {
                    setMuted(UUID.fromString(uuidStr), JsonUtil.getBool(config, "muted", false));
                } catch (IllegalArgumentException ignored) {
                    // Ignore malformed UUID in optional mute field
                }
            }
            notifyConfigChanged();
        }
        return statusJson();
    }

    // ---- Hooks & lifecycle ----

    public void setPlaybackSink(VoicePlaybackSink sink) {
        this.playbackSink = sink;
    }

    public void clearPlaybackSink() {
        VoicePlaybackSink previous = this.playbackSink;
        this.playbackSink = null;
        if (previous != null) {
            try {
                previous.stopAll();
            } catch (Exception ignored) {
            }
        }
        synchronized (lock) {
            queues.clear();
            clearAllSpeakingTrackers();
        }
    }

    public boolean isPlaybackAvailable() {
        VoicePlaybackSink sink = this.playbackSink;
        return sink != null && sink.isAvailable();
    }

    public void setUtteranceListener(Consumer<CompletedUtterance> listener) {
        this.utteranceListener = listener;
    }

    public void setConfigChangedListener(Runnable listener) {
        this.configChangedListener = listener;
    }

    public VoiceUtteranceBuffer getUtteranceBuffer() {
        return utteranceBuffer;
    }

    /**
     * Barge-in speech-onset callback wired into {@link VoiceUtteranceBuffer}.
     * Interrupts targeted speaking companions whose barge-in flag is enabled once the
     * opening {@link #bargeInGraceMs} protection window has elapsed.
     */
    public void handleSpeechOnset(UUID speakerUuid, List<UUID> companionIds) {
        if (!bargeInEnabled || companionIds == null || companionIds.isEmpty()) {
            return;
        }
        if (speakerUuid != null && isMuted(speakerUuid)) {
            return;
        }
        Predicate<UUID> predicate = this.bargeInPredicate;
        long graceMs = this.bargeInGraceMs;
        long nowMs = clockMs.getAsLong();
        for (UUID companionId : companionIds) {
            if (companionId == null) {
                continue;
            }
            if (isSpeaking(companionId)
                    && !isWithinBargeInGraceWindow(companionId, nowMs, graceMs)
                    && (predicate == null || predicate.test(companionId))) {
                stopCompanion(companionId);
            }
        }
    }

    private boolean isWithinBargeInGraceWindow(UUID companionId, long nowMs, long graceMs) {
        if (graceMs <= 0L || companionId == null) {
            return false;
        }
        synchronized (lock) {
            CompanionQueueState state = queues.get(companionId);
            if (state == null || !state.speaking || state.playbackStartedAtMs <= 0L) {
                return false;
            }
            return (nowMs - state.playbackStartedAtMs) < graceMs;
        }
    }

    /**
     * Records a completed utterance in the bounded 20-entry in-memory ring buffer
     * and notifies any registered listener (e.g. SSE / S2C bridge).
     */
    public void recordUtterance(CompletedUtterance utterance) {
        if (utterance == null) {
            return;
        }
        synchronized (lock) {
            if (mutedPlayers.contains(utterance.speakerUuid())) {
                return;
            }
            while (recentUtterances.size() >= MAX_RECENT_UTTERANCES) {
                recentUtterances.removeFirst();
            }
            recentUtterances.addLast(utterance);
        }
        Consumer<CompletedUtterance> listener = this.utteranceListener;
        if (listener != null) {
            try {
                listener.accept(utterance);
            } catch (Exception ignored) {
                // Keep voice pipeline resilient against listener exceptions
            }
        }
    }

    public List<CompletedUtterance> getRecentUtterances(int limit) {
        int clampedLimit = limit <= 0 ? MAX_RECENT_UTTERANCES : Math.min(limit, MAX_RECENT_UTTERANCES);
        synchronized (lock) {
            List<CompletedUtterance> result = new ArrayList<>(Math.min(clampedLimit, recentUtterances.size()));
            Iterator<CompletedUtterance> it = recentUtterances.descendingIterator();
            while (it.hasNext() && result.size() < clampedLimit) {
                result.add(it.next());
            }
            return result;
        }
    }

    public Optional<CompletedUtterance> getUtterance(String utteranceId) {
        if (utteranceId == null || utteranceId.isBlank()) {
            return Optional.empty();
        }
        synchronized (lock) {
            for (CompletedUtterance u : recentUtterances) {
                if (utteranceId.equals(u.utteranceId())) {
                    return Optional.of(u);
                }
            }
        }
        return Optional.empty();
    }

    public Optional<byte[]> getUtteranceAudio(String utteranceId) {
        return getUtterance(utteranceId).map(CompletedUtterance::wav16k);
    }

    /**
     * Flushes any in-progress utterances whose silence or max-duration window has elapsed,
     * records them in the ring buffer, and notifies the utterance listener.
     */
    public List<CompletedUtterance> flushExpiredUtterances(long nowMs) {
        List<CompletedUtterance> completed = utteranceBuffer.flushExpired(nowMs);
        for (CompletedUtterance u : completed) {
            recordUtterance(u);
        }
        return completed;
    }

    // ---- Speech queue, DSP mastering, envelope lip-sync & barge-in ----

    /**
     * Decodes WAV or raw PCM16 audio (max 2 MiB) into 48 kHz mono PCM, masters it via
     * {@link VoiceAudioDsp#masterForPlayback(short[], float)}, extracts the 50 ms amplitude
     * envelope for real-time lip-sync, and queues or interrupts sequential playback.
     */
    public JsonObject speakWavOrPcm(UUID companionId, byte[] audioBytes, String format, String textLabel, boolean interrupt) {
        return speakWavOrPcm(companionId, audioBytes, format, textLabel, interrupt, resolveVolumeScale(companionId));
    }

    /**
     * Decodes WAV or raw PCM16 audio (max 2 MiB) into 48 kHz mono PCM, applies DSP mastering
     * with the given {@code volumeScale}, extracts the 50 ms amplitude envelope, and queues or
     * interrupts sequential playback for the given companion.
     */
    public JsonObject speakWavOrPcm(
            UUID companionId,
            byte[] audioBytes,
            String format,
            String textLabel,
            boolean interrupt,
            float volumeScale
    ) {
        if (companionId == null) {
            return JsonUtil.err("INVALID_COMPANION", "companionId must not be null");
        }
        if (audioBytes == null || audioBytes.length == 0) {
            return JsonUtil.err("EMPTY_AUDIO", "Audio payload is empty");
        }
        if (audioBytes.length > PcmWavCodec.MAX_AUDIO_BYTES) {
            return JsonUtil.err("AUDIO_TOO_LARGE",
                    "Audio payload exceeds max size of " + PcmWavCodec.MAX_AUDIO_BYTES + " bytes");
        }
        VoicePlaybackSink sink = this.playbackSink;
        if (sink == null || !sink.isAvailable()) {
            return JsonUtil.err("VOICE_UNAVAILABLE", "Simple Voice Chat playback sink is not available");
        }

        short[] decodedPcm48k;
        try {
            decodedPcm48k = PcmWavCodec.decodeToMono48k(audioBytes, format);
        } catch (IllegalArgumentException e) {
            return JsonUtil.err("INVALID_AUDIO", e.getMessage());
        }
        if (decodedPcm48k.length == 0) {
            return JsonUtil.err("EMPTY_AUDIO", "Decoded audio contains zero samples");
        }

        float safeVolume = Float.isFinite(volumeScale)
                ? Math.max(0.1f, Math.min(2.0f, volumeScale))
                : 1.0f;
        short[] masteredPcm = VoiceAudioDsp.masterForPlayback(decodedPcm48k, safeVolume);
        if (masteredPcm == null || masteredPcm.length == 0) {
            masteredPcm = decodedPcm48k;
        }
        float[] amplitudeEnvelope = VoiceAudioDsp.extractAmplitudeEnvelope(masteredPcm, LIPSYNC_ENVELOPE_FRAME_MS);

        long durationMs = Math.round((masteredPcm.length * 1000.0) / PcmWavCodec.SAMPLE_RATE_SVC);
        String safeLabel = textLabel == null ? "" : textLabel;
        QueuedClip clip = new QueuedClip(masteredPcm, amplitudeEnvelope, safeLabel, durationMs);

        boolean needStopSink = false;
        int queueDepth;
        synchronized (lock) {
            CompanionQueueState state = queues.computeIfAbsent(companionId, k -> new CompanionQueueState());
            if (interrupt) {
                needStopSink = state.active;
                state.interruptAndClear();
                stopSpeakingTracker(companionId);
            } else if (state.pending.size() >= MAX_QUEUE_PER_COMPANION) {
                return JsonUtil.err("QUEUE_FULL",
                        "Speech queue for companion is full (max " + MAX_QUEUE_PER_COMPANION + ")");
            }
            state.pending.addLast(clip);
            queueDepth = state.pending.size() + (state.active ? 1 : 0);
        }

        if (needStopSink) {
            try {
                sink.stopCompanion(companionId);
            } catch (Exception ignored) {
            }
        }

        startIfIdle(companionId, sink);

        JsonObject res = JsonUtil.ok();
        res.addProperty("companion_id", companionId.toString());
        res.addProperty("queued", true);
        res.addProperty("interrupted", interrupt);
        res.addProperty("duration_ms", durationMs);
        res.addProperty("samples_48k", masteredPcm.length);
        res.addProperty("envelope_frames", amplitudeEnvelope == null ? 0 : amplitudeEnvelope.length);
        res.addProperty("queue_depth", queueDepth);
        res.addProperty("sink_available", true);
        return res;
    }

    /**
     * Stops current speech and clears pending queued clips for one companion.
     */
    public void stopSpeaking(UUID companionId) {
        if (companionId == null) {
            return;
        }
        boolean hadActive;
        synchronized (lock) {
            CompanionQueueState state = queues.get(companionId);
            if (state == null) {
                hadActive = false;
            } else {
                hadActive = state.active;
                state.interruptAndClear();
                queues.remove(companionId);
            }
            stopSpeakingTracker(companionId);
        }
        VoicePlaybackSink sink = this.playbackSink;
        if (sink != null && hadActive) {
            try {
                sink.stopCompanion(companionId);
            } catch (Exception ignored) {
            }
        }
    }

    /**
     * Alias for {@link #stopSpeaking(UUID)} used by barge-in onset hooks and voice commands.
     */
    public void stopCompanion(UUID companionId) {
        stopSpeaking(companionId);
    }

    /**
     * Stops all companion speech and clears every queued clip.
     */
    public void stopAll() {
        synchronized (lock) {
            for (CompanionQueueState state : queues.values()) {
                state.interruptAndClear();
            }
            queues.clear();
            clearAllSpeakingTrackers();
        }
        VoicePlaybackSink sink = this.playbackSink;
        if (sink != null) {
            try {
                sink.stopAll();
            } catch (Exception ignored) {
            }
        }
    }

    public boolean isSpeaking(UUID companionId) {
        if (companionId == null) {
            return false;
        }
        synchronized (lock) {
            CompanionQueueState state = queues.get(companionId);
            return state != null && state.speaking;
        }
    }

    public String getSpeakingLabel(UUID companionId) {
        if (companionId == null) {
            return "";
        }
        synchronized (lock) {
            CompanionQueueState state = queues.get(companionId);
            return state != null && state.speaking ? state.currentLabel : "";
        }
    }

    /**
     * Returns the live normalized playback loudness in {@code [0.0..1.0]} from the active
     * 50 ms amplitude envelope for {@code companionId}, or {@code -1.0f} when the companion
     * is not currently speaking or has no envelope.
     */
    public float getCurrentPlaybackAmplitude(UUID companionId) {
        if (companionId == null) {
            return -1.0f;
        }
        float[] envelope;
        long startedAt;
        synchronized (lock) {
            CompanionQueueState state = queues.get(companionId);
            if (state == null || !state.speaking || state.currentEnvelope == null
                    || state.currentEnvelope.length == 0 || state.playbackStartedAtMs <= 0L) {
                return -1.0f;
            }
            envelope = state.currentEnvelope;
            startedAt = state.playbackStartedAtMs;
        }
        long elapsedMs = Math.max(0L, clockMs.getAsLong() - startedAt);
        int frameIdx = (int) (elapsedMs / LIPSYNC_ENVELOPE_FRAME_MS);
        if (frameIdx >= envelope.length) {
            return 0.0f;
        }
        float amp = envelope[frameIdx];
        return Float.isFinite(amp) ? Math.max(0.0f, Math.min(1.0f, amp)) : 0.0f;
    }

    /**
     * Returns the smoothed real-time speaking RMS amplitude in {@code [0.0..1.0]} for
     * {@code companionId} during active voice playback, or {@code 0.0f} when not speaking.
     *
     * <p>Thread-safe, O(1), and zero-allocation on the hot read path: uses continuous linear
     * interpolation across the pre-extracted 50 ms mastered RMS envelope combined with an
     * asymmetric fast-attack ({@value #SPEAKING_SMOOTH_ATTACK_TAU_MS} ms) / smooth-release
     * ({@value #SPEAKING_SMOOTH_RELEASE_TAU_MS} ms) envelope follower so callers
     * ({@code OalgoCompanionEntity} / {@code FbxEntityApi.setEntitySpeakingState}) receive
     * natural, flicker-free real-time speech amplitude.</p>
     */
    public float getSmoothedSpeakingAmplitude(UUID companionId) {
        if (companionId == null) {
            return 0.0f;
        }
        SpeakingAmplitudeTracker tracker = speakingTrackers.get(companionId);
        if (tracker == null) {
            return 0.0f;
        }
        return tracker.sample(clockMs.getAsLong());
    }

    /**
     * Pure-math asymmetric exponential attack/release RMS amplitude smoother in {@code [0.0..1.0]}.
     *
     * @param previous  prior smoothed amplitude in {@code [0.0..1.0]}
     * @param targetRms instantaneous target RMS amplitude in {@code [0.0..1.0]}
     * @param dtMs      elapsed milliseconds since previous update ({@code <= 0} returns prior value)
     */
    public static float smoothSpeakingAmplitude(float previous, float targetRms, long dtMs) {
        float prev = sanitizeUnitFloat(previous);
        float target = sanitizeUnitFloat(targetRms);
        if (dtMs <= 0L) {
            return prev < SPEAKING_SMOOTH_ZERO_EPSILON ? 0.0f : prev;
        }
        float tau = target >= prev ? SPEAKING_SMOOTH_ATTACK_TAU_MS : SPEAKING_SMOOTH_RELEASE_TAU_MS;
        float alpha = 1.0f - (float) Math.exp(-(double) dtMs / (double) tau);
        float next = prev + (target - prev) * alpha;
        if (target <= SPEAKING_SMOOTH_ZERO_EPSILON && next < SPEAKING_SMOOTH_ZERO_EPSILON) {
            return 0.0f;
        }
        return sanitizeUnitFloat(next);
    }

    // ---- Chunked upload assembler ----

    /**
     * Accepts a chunk of an in-flight audio upload (bounded to {@value #MAX_CONCURRENT_UPLOADS}
     * concurrent uploads and {@link PcmWavCodec#MAX_AUDIO_BYTES} total bytes).
     * Automatically decodes and dispatches playback once all chunks arrive.
     */
    public JsonObject acceptUploadChunk(
            String requestId,
            UUID companionId,
            int index,
            int total,
            byte[] bytes,
            String format,
            String textLabel,
            boolean interrupt
    ) {
        if (requestId == null || requestId.isBlank()) {
            return JsonUtil.err("INVALID_REQUEST", "requestId must not be blank");
        }
        if (companionId == null) {
            return JsonUtil.err("INVALID_COMPANION", "companionId must not be null");
        }
        if (total <= 0 || index < 0 || index >= total) {
            return JsonUtil.err("INVALID_CHUNK", "Invalid chunk index/total: " + index + "/" + total);
        }
        if (bytes == null || bytes.length == 0) {
            return JsonUtil.err("EMPTY_CHUNK", "Chunk bytes must not be empty");
        }
        if (bytes.length > PcmWavCodec.MAX_AUDIO_BYTES) {
            return JsonUtil.err("AUDIO_TOO_LARGE",
                    "Chunk exceeds max size of " + PcmWavCodec.MAX_AUDIO_BYTES + " bytes");
        }

        long nowMs = clockMs.getAsLong();
        byte[] assembled = null;
        String finalFormat;
        String finalLabel;
        boolean finalInterrupt;
        int received;
        long totalBytes;

        synchronized (lock) {
            evictExpiredUploads(nowMs);
            UploadAssembly assembly = uploads.get(requestId);
            if (assembly == null) {
                if (uploads.size() >= MAX_CONCURRENT_UPLOADS) {
                    return JsonUtil.err("TOO_MANY_UPLOADS",
                            "Max concurrent uploads reached (" + MAX_CONCURRENT_UPLOADS + ")");
                }
                assembly = new UploadAssembly(companionId, total, format, textLabel, interrupt, nowMs);
                uploads.put(requestId, assembly);
            } else {
                if (!assembly.companionId.equals(companionId) || assembly.total != total) {
                    uploads.remove(requestId);
                    return JsonUtil.err("CHUNK_MISMATCH", "Upload chunk metadata does not match existing upload");
                }
            }

            byte[] existing = assembly.chunks[index];
            long nextTotal = assembly.totalBytes - (existing == null ? 0L : existing.length) + bytes.length;
            if (nextTotal > PcmWavCodec.MAX_AUDIO_BYTES) {
                uploads.remove(requestId);
                return JsonUtil.err("AUDIO_TOO_LARGE",
                        "Assembled upload exceeds max size of " + PcmWavCodec.MAX_AUDIO_BYTES + " bytes");
            }
            if (existing == null) {
                assembly.received++;
            }
            assembly.chunks[index] = bytes.clone();
            assembly.totalBytes = nextTotal;
            received = assembly.received;
            totalBytes = assembly.totalBytes;
            finalFormat = assembly.format;
            finalLabel = assembly.textLabel;
            finalInterrupt = assembly.interrupt;

            if (assembly.received == assembly.total) {
                uploads.remove(requestId);
                assembled = new byte[(int) assembly.totalBytes];
                int pos = 0;
                for (byte[] chunk : assembly.chunks) {
                    System.arraycopy(chunk, 0, assembled, pos, chunk.length);
                    pos += chunk.length;
                }
            }
        }

        if (assembled == null) {
            JsonObject partial = JsonUtil.ok();
            partial.addProperty("complete", false);
            partial.addProperty("request_id", requestId);
            partial.addProperty("received", received);
            partial.addProperty("total", total);
            partial.addProperty("total_bytes", totalBytes);
            return partial;
        }

        JsonObject speakRes = speakWavOrPcm(companionId, assembled, finalFormat, finalLabel, finalInterrupt);
        speakRes.addProperty("complete", true);
        speakRes.addProperty("request_id", requestId);
        speakRes.addProperty("total_bytes", totalBytes);
        return speakRes;
    }

    // ---- JSON status & listings ----

    public JsonObject statusJson() {
        VoicePlaybackSink sink = this.playbackSink;
        boolean available = sink != null && sink.isAvailable();
        String backend = sink != null ? sink.backendName() : "none";

        JsonObject out = JsonUtil.ok();
        out.addProperty("available", available);
        out.addProperty("playback_backend", backend);
        out.addProperty("volume_category", VOLUME_CATEGORY_ID);
        out.addProperty("hearing_enabled", hearingEnabled);
        out.addProperty("hearing_radius", hearingRadius);
        out.addProperty("voice_distance", voiceDistance);
        out.addProperty("allow_group_chat", allowGroupChat);
        out.addProperty("barge_in_enabled", bargeInEnabled);
        out.addProperty("barge_in_grace_ms", bargeInGraceMs);
        out.addProperty("max_audio_bytes", PcmWavCodec.MAX_AUDIO_BYTES);

        synchronized (lock) {
            evictExpiredUploads(clockMs.getAsLong());
            JsonArray muted = new JsonArray();
            for (UUID id : mutedPlayers) {
                muted.add(id.toString());
            }
            out.addProperty("muted_count", mutedPlayers.size());
            out.add("muted_players", muted);

            int speakingCount = 0;
            int queuedClips = 0;
            JsonArray speakingIds = new JsonArray();
            for (Map.Entry<UUID, CompanionQueueState> e : queues.entrySet()) {
                CompanionQueueState s = e.getValue();
                queuedClips += s.pending.size();
                if (s.speaking) {
                    speakingCount++;
                    speakingIds.add(e.getKey().toString());
                }
            }
            out.addProperty("speaking_count", speakingCount);
            out.add("speaking_companions", speakingIds);
            out.addProperty("queued_clips", queuedClips);
            out.addProperty("in_flight_uploads", uploads.size());
            out.addProperty("recent_utterance_count", recentUtterances.size());
        }
        out.addProperty("active_speakers", utteranceBuffer.activeSpeakerCount());
        return out;
    }

    public JsonObject recentJson(int limit) {
        List<CompletedUtterance> items = getRecentUtterances(limit);
        JsonArray arr = new JsonArray();
        for (CompletedUtterance u : items) {
            arr.add(utteranceToMetaJson(u));
        }
        JsonObject out = JsonUtil.ok();
        out.addProperty("count", arr.size());
        out.add("utterances", arr);
        return out;
    }

    public static JsonObject utteranceToMetaJson(CompletedUtterance u) {
        JsonObject o = new JsonObject();
        o.addProperty("utterance_id", u.utteranceId());
        o.addProperty("speaker_uuid", u.speakerUuid().toString());
        o.addProperty("speaker_name", u.speakerName());
        o.addProperty("duration_ms", u.durationMs());
        o.addProperty("rms", Math.round(u.rms() * 100.0) / 100.0);
        o.addProperty("whispering", u.whispering());
        o.addProperty("timestamp_ms", u.timestampMs());
        o.addProperty("audio_bytes", u.wav16k().length);
        JsonArray compArr = new JsonArray();
        for (UUID id : u.companionIds()) {
            compArr.add(id.toString());
        }
        o.add("companion_ids", compArr);
        return o;
    }

    /**
     * Clears transient runtime state (speech queues, utterances, uploads) without resetting hooks/config.
     * Intended for server shutdown so heard audio is never retained in memory across sessions.
     */
    public void clearSessionState() {
        utteranceBuffer.clear();
        stopAll();
        synchronized (lock) {
            recentUtterances.clear();
            uploads.clear();
        }
    }

    /**
     * Full reset intended exclusively for unit tests.
     */
    public void resetForTests() {
        this.playbackSink = null;
        this.utteranceListener = null;
        this.configChangedListener = null;
        this.bargeInPredicate = id -> true;
        this.volumeScaleProvider = id -> 1.0f;
        this.clockMs = System::currentTimeMillis;
        this.hearingEnabled = DEFAULT_HEARING_ENABLED;
        this.hearingRadius = DEFAULT_HEARING_RADIUS;
        this.voiceDistance = DEFAULT_VOICE_DISTANCE;
        this.allowGroupChat = DEFAULT_ALLOW_GROUP_CHAT;
        this.bargeInEnabled = DEFAULT_BARGE_IN_ENABLED;
        this.bargeInGraceMs = DEFAULT_BARGE_IN_GRACE_MS;
        this.utteranceBuffer = createDefaultUtteranceBuffer();
        synchronized (lock) {
            recentUtterances.clear();
            mutedPlayers.clear();
            queues.clear();
            uploads.clear();
            clearAllSpeakingTrackers();
        }
    }

    // ---- Internal queue dispatch ----

    private float resolveVolumeScale(UUID companionId) {
        Function<UUID, Float> provider = this.volumeScaleProvider;
        if (provider == null || companionId == null) {
            return 1.0f;
        }
        try {
            Float v = provider.apply(companionId);
            if (v != null && Float.isFinite(v)) {
                return Math.max(0.1f, Math.min(2.0f, v));
            }
        } catch (Exception ignored) {
        }
        return 1.0f;
    }

    private void startIfIdle(UUID companionId, VoicePlaybackSink sink) {
        while (true) {
            DispatchItem next;
            synchronized (lock) {
                CompanionQueueState state = queues.get(companionId);
                if (state == null || state.active || state.pending.isEmpty()) {
                    return;
                }
                next = state.startNext();
            }

            AtomicBoolean completed = new AtomicBoolean(false);
            AtomicBoolean syncReturned = new AtomicBoolean(false);
            AtomicBoolean finishedSync = new AtomicBoolean(false);
            long gen = next.generation;

            Runnable onStart = () -> handleStarted(companionId, gen);
            Runnable onFinish = () -> {
                if (!completed.compareAndSet(false, true)) {
                    return;
                }
                handleFinished(companionId, gen);
                if (syncReturned.get()) {
                    VoicePlaybackSink activeSink = this.playbackSink;
                    if (activeSink != null && activeSink.isAvailable()) {
                        startIfIdle(companionId, activeSink);
                    }
                } else {
                    finishedSync.set(true);
                }
            };

            boolean accepted;
            try {
                accepted = sink.playPcm48k(companionId, next.clip.pcm48k(), next.clip.label(), onStart, onFinish);
            } catch (Exception e) {
                accepted = false;
            }
            syncReturned.set(true);

            if (!accepted) {
                if (completed.compareAndSet(false, true)) {
                    handleFinished(companionId, gen);
                }
                continue;
            }
            if (!finishedSync.get()) {
                return;
            }
        }
    }

    private void handleStarted(UUID companionId, long generation) {
        long nowMs = clockMs.getAsLong();
        synchronized (lock) {
            CompanionQueueState state = queues.get(companionId);
            if (state == null || state.generation != generation || !state.active) {
                return;
            }
            state.speaking = true;
            state.playbackStartedAtMs = nowMs;
            startSpeakingTracker(companionId, state.currentEnvelope, nowMs);
        }
    }

    private void handleFinished(UUID companionId, long generation) {
        synchronized (lock) {
            CompanionQueueState state = queues.get(companionId);
            if (state == null || state.generation != generation) {
                return;
            }
            state.active = false;
            state.speaking = false;
            state.currentLabel = "";
            state.currentEnvelope = null;
            state.playbackStartedAtMs = 0L;
            if (state.pending.isEmpty()) {
                queues.remove(companionId);
            }
            stopSpeakingTracker(companionId);
        }
    }

    private void startSpeakingTracker(UUID companionId, float[] envelope, long nowMs) {
        if (companionId == null) {
            return;
        }
        if (envelope == null || envelope.length == 0) {
            stopSpeakingTracker(companionId);
            return;
        }
        SpeakingAmplitudeTracker tracker =
                speakingTrackers.computeIfAbsent(companionId, ignored -> new SpeakingAmplitudeTracker());
        tracker.start(envelope, nowMs);
    }

    private void stopSpeakingTracker(UUID companionId) {
        if (companionId == null) {
            return;
        }
        SpeakingAmplitudeTracker removed = speakingTrackers.remove(companionId);
        if (removed != null) {
            removed.stop();
        }
    }

    private void clearAllSpeakingTrackers() {
        for (SpeakingAmplitudeTracker tracker : speakingTrackers.values()) {
            tracker.stop();
        }
        speakingTrackers.clear();
    }

    private static float sanitizeUnitFloat(float value) {
        if (!Float.isFinite(value) || value <= 0.0f) {
            return 0.0f;
        }
        return value >= 1.0f ? 1.0f : value;
    }

    private static float sampleEnvelopeInterpolated(float[] envelope, long elapsedMs) {
        if (envelope == null || envelope.length == 0) {
            return 0.0f;
        }
        long clampedElapsed = Math.max(0L, elapsedMs);
        int frameIdx = (int) (clampedElapsed / LIPSYNC_ENVELOPE_FRAME_MS);
        if (frameIdx >= envelope.length) {
            return 0.0f;
        }
        float a = sanitizeUnitFloat(envelope[frameIdx]);
        if (frameIdx + 1 >= envelope.length) {
            return a;
        }
        float b = sanitizeUnitFloat(envelope[frameIdx + 1]);
        float frac = (clampedElapsed % LIPSYNC_ENVELOPE_FRAME_MS) / (float) LIPSYNC_ENVELOPE_FRAME_MS;
        return sanitizeUnitFloat(a + (b - a) * frac);
    }

    private void evictExpiredUploads(long nowMs) {
        Iterator<Map.Entry<String, UploadAssembly>> it = uploads.entrySet().iterator();
        while (it.hasNext()) {
            UploadAssembly assembly = it.next().getValue();
            if (nowMs - assembly.createdAtMs > UPLOAD_TTL_MS) {
                it.remove();
            }
        }
    }

    private void notifyConfigChanged() {
        Runnable listener = this.configChangedListener;
        if (listener != null) {
            try {
                listener.run();
            } catch (Exception ignored) {
            }
        }
    }

    private static double clamp(double value, double min, double max) {
        return Math.max(min, Math.min(max, value));
    }

    private static boolean hasAny(JsonObject obj, String... keys) {
        for (String key : keys) {
            if (obj.has(key) && !obj.get(key).isJsonNull()) {
                return true;
            }
        }
        return false;
    }

    private static boolean getBoolAny(JsonObject obj, boolean fallback, String... keys) {
        for (String key : keys) {
            if (obj.has(key) && !obj.get(key).isJsonNull()) {
                return JsonUtil.getBool(obj, key, fallback);
            }
        }
        return fallback;
    }

    private static double getDoubleAny(JsonObject obj, double fallback, String... keys) {
        for (String key : keys) {
            if (obj.has(key) && !obj.get(key).isJsonNull()) {
                return JsonUtil.getDouble(obj, key, fallback);
            }
        }
        return fallback;
    }

    private static String getStringAny(JsonObject obj, String fallback, String... keys) {
        for (String key : keys) {
            if (obj.has(key) && !obj.get(key).isJsonNull()) {
                return JsonUtil.getString(obj, key, fallback);
            }
        }
        return fallback;
    }

    private record QueuedClip(short[] pcm48k, float[] amplitudeEnvelope, String label, long durationMs) {
    }

    private record DispatchItem(long generation, QueuedClip clip) {
    }

    private static final class CompanionQueueState {
        final Deque<QueuedClip> pending = new ArrayDeque<>();
        long generation;
        boolean active;
        boolean speaking;
        String currentLabel = "";
        float[] currentEnvelope;
        long playbackStartedAtMs;

        DispatchItem startNext() {
            QueuedClip clip = pending.removeFirst();
            generation++;
            active = true;
            speaking = false;
            currentLabel = clip.label();
            currentEnvelope = clip.amplitudeEnvelope();
            playbackStartedAtMs = 0L;
            return new DispatchItem(generation, clip);
        }

        void interruptAndClear() {
            generation++;
            pending.clear();
            active = false;
            speaking = false;
            currentLabel = "";
            currentEnvelope = null;
            playbackStartedAtMs = 0L;
        }
    }

    private static final class SpeakingAmplitudeTracker {
        private volatile boolean active;
        private float[] envelope;
        private long startedAtMs;
        private long lastSampledMs;
        private float smoothed;

        synchronized void start(float[] envelope, long nowMs) {
            if (envelope == null || envelope.length == 0) {
                stop();
                return;
            }
            this.envelope = envelope;
            this.startedAtMs = nowMs;
            this.lastSampledMs = nowMs;
            float initialTarget = sampleEnvelopeInterpolated(envelope, 0L);
            float seeded = sanitizeUnitFloat(initialTarget * SPEAKING_SMOOTH_INITIAL_ATTACK);
            this.smoothed = seeded < SPEAKING_SMOOTH_ZERO_EPSILON ? 0.0f : seeded;
            this.active = true;
        }

        synchronized void stop() {
            this.active = false;
            this.envelope = null;
            this.startedAtMs = 0L;
            this.lastSampledMs = 0L;
            this.smoothed = 0.0f;
        }

        float sample(long nowMs) {
            if (!active) {
                return 0.0f;
            }
            synchronized (this) {
                float[] env = this.envelope;
                if (!active || env == null || env.length == 0 || startedAtMs <= 0L) {
                    return 0.0f;
                }
                long elapsedMs = Math.max(0L, nowMs - startedAtMs);
                long clipDurationMs = (long) env.length * LIPSYNC_ENVELOPE_FRAME_MS;
                if (elapsedMs > clipDurationMs + SPEAKING_ENVELOPE_TAIL_GRACE_MS) {
                    this.smoothed = 0.0f;
                    this.lastSampledMs = nowMs;
                    return 0.0f;
                }
                float target = sampleEnvelopeInterpolated(env, elapsedMs);
                long dtMs = Math.max(0L, nowMs - lastSampledMs);
                if (dtMs > 0L) {
                    this.smoothed = smoothSpeakingAmplitude(this.smoothed, target, dtMs);
                    this.lastSampledMs = nowMs;
                }
                return this.smoothed;
            }
        }
    }

    private static final class UploadAssembly {
        final UUID companionId;
        final int total;
        final String format;
        final String textLabel;
        final boolean interrupt;
        final long createdAtMs;
        final byte[][] chunks;
        int received;
        long totalBytes;

        UploadAssembly(UUID companionId, int total, String format, String textLabel, boolean interrupt, long createdAtMs) {
            this.companionId = companionId;
            this.total = total;
            this.format = format;
            this.textLabel = textLabel;
            this.interrupt = interrupt;
            this.createdAtMs = createdAtMs;
            this.chunks = new byte[total][];
        }
    }
}
