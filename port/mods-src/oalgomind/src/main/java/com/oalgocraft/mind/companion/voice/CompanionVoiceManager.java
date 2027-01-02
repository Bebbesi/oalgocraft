package com.oalgocraft.mind.companion.voice;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.voice.VoiceUtteranceBuffer.CompletedUtterance;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;
import java.util.function.Function;
import java.util.function.LongSupplier;
import java.util.function.Predicate;

/**
 * Pure-Java, Simple-Voice-Chat-independent manager for companion speech playback,
 * DSP mastering &amp; real-time 20 ms lip-sync amplitude envelopes, lock-free SPSC
 * ring-buffer audio streaming, clickless 15 ms barge-in/stop fade-out, bounded in-memory
 * heard utterance ring storage, per-player privacy mutes, voice config, and bounded
 * chunked audio upload reassembly.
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
    /** Tighter 20 ms (50 Hz) lip-sync amplitude envelope cadence aligned with 20 ms voice frames. */
    public static final int LIPSYNC_ENVELOPE_FRAME_MS = 20;
    /** Clickless fade-out duration (ms) applied on barge-in or stop interruption (zero audio pops). */
    public static final int BARGE_IN_FADE_OUT_MS = VoicePlaybackGuard.DEFAULT_FADE_OUT_MS;
    /** Clickless fade-out sample count at 48 kHz (720 samples = 15 ms). */
    public static final int BARGE_IN_FADE_OUT_SAMPLES = VoicePlaybackGuard.DEFAULT_FADE_OUT_SAMPLES;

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

    /** Precomputed exact 20 ms exponential attack alpha avoiding Math.exp on steady-state 20 ms ticks. */
    private static final float ALPHA_ATTACK_FRAME =
            1.0f - (float) Math.exp(-(double) LIPSYNC_ENVELOPE_FRAME_MS / (double) SPEAKING_SMOOTH_ATTACK_TAU_MS);
    /** Precomputed exact 20 ms exponential release alpha avoiding Math.exp on steady-state 20 ms ticks. */
    private static final float ALPHA_RELEASE_FRAME =
            1.0f - (float) Math.exp(-(double) LIPSYNC_ENVELOPE_FRAME_MS / (double) SPEAKING_SMOOTH_RELEASE_TAU_MS);
    /** Maximum historical integration lookback (ms) for bounded O(1) envelope stepping on large clock jumps. */
    private static final long MAX_SMOOTH_INTEGRATION_SPAN_MS = 700L;
    private static final double ENVELOPE_RMS_SPAN =
            VoiceAudioDsp.ENVELOPE_REFERENCE_RMS - VoiceAudioDsp.ENVELOPE_NOISE_FLOOR_RMS;
    private static final double ENVELOPE_GAMMA = 0.68;

    public static final boolean DEFAULT_HEARING_ENABLED = true;
    public static final double DEFAULT_HEARING_RADIUS = 28.0;
    public static final double DEFAULT_VOICE_DISTANCE = 32.0;
    public static final boolean DEFAULT_ALLOW_GROUP_CHAT = true;
    public static final boolean DEFAULT_BARGE_IN_ENABLED = true;
    /** Grace window after a clip begins playing during which passive barge-in cannot interrupt speech. */
    public static final long DEFAULT_BARGE_IN_GRACE_MS = 700L;

    private static final CompanionVoiceManager INSTANCE = new CompanionVoiceManager();

    private final UtteranceRingBuffer recentUtterances = new UtteranceRingBuffer(MAX_RECENT_UTTERANCES);
    private final Set<UUID> mutedPlayers = ConcurrentHashMap.newKeySet();
    private final ConcurrentHashMap<UUID, CompanionQueueState> queues = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<UUID, SpeakingAmplitudeTracker> speakingTrackers = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<UUID, CompanionAudioStream> activeStreams = new ConcurrentHashMap<>();
    private final Object uploadLock = new Object();
    private final Map<String, UploadAssembly> uploads = new HashMap<>();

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
    private volatile VoiceUtteranceBuffer utteranceBuffer;

    /**
     * Pluggable playback backend (implemented by {@code OalgoMindVoicechatPlugin} when SVC is present).
     */
    public interface VoicePlaybackSink {
        boolean isAvailable();

        boolean playPcm48k(UUID companionId, short[] pcm48k, String label, Runnable onStart, Runnable onFinish);

        void stopCompanion(UUID companionId);

        /**
         * Requests a clickless fade-out stop of {@code fadeOutMs} ms (default 15 ms) when
         * interrupting speech on barge-in or stop. Implementations without soft fade support
         * fall back to {@link #stopCompanion(UUID)}.
         */
        default void stopCompanionGracefully(UUID companionId, int fadeOutMs) {
            stopCompanion(companionId);
        }

        void stopAll();

        default String backendName() {
            return "simple_voice_chat";
        }
    }

    /**
     * Lock-free SPSC ring-buffer audio stream session for a single companion.
     * Supports zero-allocation 20 ms frame streaming, live 20 ms lip-sync RMS updates,
     * and clickless 15 ms barge-in/stop fade-out.
     */
    public static final class CompanionAudioStream {
        private final UUID companionId;
        private final VoicePlaybackGuard.PcmRingBuffer ringBuffer;
        private final AtomicBoolean fadeOutSignal = new AtomicBoolean(false);
        private final AtomicBoolean abortSignal = new AtomicBoolean(false);
        private final long startedAtMs;

        CompanionAudioStream(UUID companionId, int capacitySamples, long startedAtMs) {
            this.companionId = companionId;
            this.ringBuffer = new VoicePlaybackGuard.PcmRingBuffer(capacitySamples);
            this.startedAtMs = startedAtMs;
        }

        public UUID companionId() {
            return companionId;
        }

        public VoicePlaybackGuard.PcmRingBuffer ringBuffer() {
            return ringBuffer;
        }

        public AtomicBoolean fadeOutSignal() {
            return fadeOutSignal;
        }

        public AtomicBoolean abortSignal() {
            return abortSignal;
        }

        public long startedAtMs() {
            return startedAtMs;
        }

        /**
         * Triggers a clickless 15 ms fade-out on the active streaming frame supplier.
         */
        public void requestFadeOut() {
            fadeOutSignal.set(true);
            ringBuffer.requestFadeOut();
        }

        /**
         * Triggers an immediate hard abort (e.g. disconnected channel / shutdown).
         */
        public void abortImmediately() {
            abortSignal.set(true);
            ringBuffer.markEndOfStream();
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
        if (muted) {
            mutedPlayers.add(playerUuid);
            utteranceBuffer.removePlayer(playerUuid);
        } else {
            mutedPlayers.remove(playerUuid);
        }
    }

    /**
     * Returns whether {@code playerUuid} is muted (lock-free, O(1), zero-allocation).
     */
    public boolean isMuted(UUID playerUuid) {
        return playerUuid != null && mutedPlayers.contains(playerUuid);
    }

    public Set<UUID> getMutedPlayers() {
        return Set.copyOf(mutedPlayers);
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
        clearAllQueuesAndStreams(false);
        clearAllSpeakingTrackers();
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
     * opening {@link #bargeInGraceMs} protection window has elapsed, signaling a clickless
     * 15 ms fade-out so audio stops smoothly without pops.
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
        for (int i = 0, n = companionIds.size(); i < n; i++) {
            UUID companionId = companionIds.get(i);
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
        CompanionQueueState state = queues.get(companionId);
        if (state != null && state.speaking) {
            long startedAt = state.playbackStartedAtMs;
            if (startedAt > 0L && (nowMs - startedAt) < graceMs) {
                return true;
            }
        }
        CompanionAudioStream stream = activeStreams.get(companionId);
        if (stream != null && !stream.abortSignal().get()) {
            long startedAt = stream.startedAtMs();
            return startedAt > 0L && (nowMs - startedAt) < graceMs;
        }
        return false;
    }

    /**
     * Records a completed utterance in the bounded 20-entry in-memory ring buffer
     * and notifies any registered listener (e.g. SSE / S2C bridge).
     */
    public void recordUtterance(CompletedUtterance utterance) {
        if (utterance == null) {
            return;
        }
        if (mutedPlayers.contains(utterance.speakerUuid())) {
            return;
        }
        recentUtterances.add(utterance);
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
        return recentUtterances.recent(clampedLimit);
    }

    public Optional<CompletedUtterance> getUtterance(String utteranceId) {
        return recentUtterances.findById(utteranceId);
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
        for (int i = 0, n = completed.size(); i < n; i++) {
            recordUtterance(completed.get(i));
        }
        return completed;
    }

    // ---- Lock-free SPSC ring-buffer audio streaming ----

    /**
     * Opens (or replaces with clickless 15 ms fade-out) a lock-free SPSC ring-buffer audio stream
     * for {@code companionId}. Callers write 48 kHz PCM frames via {@link #writeStreamPcm48k}
     * and consume zero-allocation 20 ms frames via {@link #createStreamFrameSupplier}.
     */
    public CompanionAudioStream openAudioStream(UUID companionId, int capacitySamples) {
        if (companionId == null) {
            throw new IllegalArgumentException("companionId must not be null");
        }
        long nowMs = clockMs.getAsLong();
        CompanionAudioStream stream = new CompanionAudioStream(companionId, capacitySamples, nowMs);
        CompanionAudioStream previous = activeStreams.put(companionId, stream);
        if (previous != null) {
            previous.requestFadeOut();
        }
        SpeakingAmplitudeTracker tracker =
                speakingTrackers.computeIfAbsent(companionId, ignored -> new SpeakingAmplitudeTracker());
        tracker.startLiveStream(nowMs);
        return stream;
    }

    /**
     * Writes 48 kHz PCM samples into a companion's lock-free streaming ring buffer and updates
     * its live 20 ms lip-sync amplitude tracker with zero heap allocations.
     */
    public int writeStreamPcm48k(UUID companionId, short[] pcm48k, int offset, int length) {
        if (companionId == null || pcm48k == null || length <= 0) {
            return 0;
        }
        CompanionAudioStream stream = activeStreams.get(companionId);
        if (stream == null || stream.fadeOutSignal().get() || stream.abortSignal().get()) {
            return 0;
        }
        int written = stream.ringBuffer().write(pcm48k, offset, length);
        if (written > 0) {
            SpeakingAmplitudeTracker tracker = speakingTrackers.get(companionId);
            if (tracker != null) {
                float targetAmp = computeCalibratedAmplitude(pcm48k, offset, written);
                tracker.updateLiveStream(targetAmp, clockMs.getAsLong());
            }
        }
        return written;
    }

    /**
     * Marks end-of-stream on {@code companionId}'s active streaming ring buffer.
     */
    public void finishAudioStream(UUID companionId) {
        if (companionId == null) {
            return;
        }
        CompanionAudioStream stream = activeStreams.get(companionId);
        if (stream != null) {
            stream.ringBuffer().markEndOfStream();
        }
    }

    /**
     * Closes and removes {@code companionId}'s streaming ring buffer once playback drains.
     */
    public void closeAudioStream(UUID companionId) {
        if (companionId == null) {
            return;
        }
        CompanionAudioStream stream = activeStreams.remove(companionId);
        if (stream != null) {
            stream.ringBuffer().markEndOfStream();
        }
        CompanionQueueState state = queues.get(companionId);
        if (state == null || !state.speaking) {
            stopSpeakingTracker(companionId);
        }
    }

    /**
     * Creates a zero-allocation 20 ms streaming frame supplier bound to {@code stream}'s lock-free
     * ring buffer with clickless 15 ms cosine fade-out on barge-in/stop.
     */
    public VoicePlaybackGuard.StreamingPcmFrameSupplier createStreamFrameSupplier(
            CompanionAudioStream stream,
            BooleanSupplier hasConnectedListeners,
            int checkIntervalFrames
    ) {
        if (stream == null) {
            throw new IllegalArgumentException("stream must not be null");
        }
        return VoicePlaybackGuard.createStreamingFrameSupplier(
                stream.ringBuffer(),
                hasConnectedListeners,
                stream.abortSignal(),
                stream.fadeOutSignal(),
                checkIntervalFrames,
                BARGE_IN_FADE_OUT_MS,
                VoicePlaybackGuard.FadeCurve.COSINE
        );
    }

    /**
     * Creates a zero-allocation 20 ms clip frame supplier wired into {@code companionId}'s active
     * barge-in/stop fade-out signal so interruption smoothly fades out over 15 ms without pops.
     */
    public VoicePlaybackGuard.GatedPcmFrameSupplier createManagedFrameSupplier(
            UUID companionId,
            short[] pcm48k,
            BooleanSupplier hasConnectedListeners,
            AtomicBoolean abortSignal,
            int checkIntervalFrames
    ) {
        AtomicBoolean fadeSignal = new AtomicBoolean(false);
        if (companionId != null) {
            CompanionQueueState state = queues.get(companionId);
            if (state != null) {
                synchronized (state) {
                    if (!state.retired && state.active) {
                        state.activeFadeOutSignal = fadeSignal;
                    }
                }
            }
        }
        return VoicePlaybackGuard.createFadeCapableFrameSupplier(
                pcm48k,
                hasConnectedListeners,
                abortSignal,
                fadeSignal,
                checkIntervalFrames
        );
    }

    // ---- Speech queue, DSP mastering, 20 ms envelope lip-sync & barge-in ----

    /**
     * Decodes WAV or raw PCM16 audio (max 2 MiB) into 48 kHz mono PCM, masters it via
     * {@link VoiceAudioDsp#masterForPlayback(short[], float)}, extracts the tighter 20 ms
     * amplitude envelope for real-time lip-sync, and queues or interrupts sequential playback.
     */
    public JsonObject speakWavOrPcm(UUID companionId, byte[] audioBytes, String format, String textLabel, boolean interrupt) {
        return speakWavOrPcm(companionId, audioBytes, format, textLabel, interrupt, resolveVolumeScale(companionId));
    }

    /**
     * Decodes WAV or raw PCM16 audio (max 2 MiB) into 48 kHz mono PCM, applies DSP mastering
     * with the given {@code volumeScale}, extracts the 20 ms amplitude envelope, and queues or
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
        while (true) {
            CompanionQueueState state = queues.computeIfAbsent(companionId, k -> new CompanionQueueState());
            synchronized (state) {
                if (state.retired) {
                    continue;
                }
                if (interrupt) {
                    needStopSink = state.active;
                    state.interruptAndClear();
                    stopSpeakingTracker(companionId);
                    fadeOutStream(companionId);
                } else if (state.pendingCount >= MAX_QUEUE_PER_COMPANION) {
                    return JsonUtil.err("QUEUE_FULL",
                            "Speech queue for companion is full (max " + MAX_QUEUE_PER_COMPANION + ")");
                }
                state.enqueue(clip);
                queueDepth = state.pendingCount + (state.active ? 1 : 0);
                break;
            }
        }

        if (needStopSink) {
            try {
                sink.stopCompanionGracefully(companionId, BARGE_IN_FADE_OUT_MS);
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
     * Stops current speech (triggering clickless 15 ms fade-out on active frame suppliers/streams)
     * and clears pending queued clips for one companion.
     */
    public void stopSpeaking(UUID companionId) {
        if (companionId == null) {
            return;
        }
        boolean hadActive = false;
        CompanionQueueState state = queues.get(companionId);
        if (state != null) {
            synchronized (state) {
                if (!state.retired) {
                    hadActive = state.active;
                    state.interruptAndClear();
                    state.retired = true;
                    queues.remove(companionId, state);
                }
            }
        }
        fadeOutStream(companionId);
        stopSpeakingTracker(companionId);

        VoicePlaybackSink sink = this.playbackSink;
        if (sink != null && hadActive) {
            try {
                sink.stopCompanionGracefully(companionId, BARGE_IN_FADE_OUT_MS);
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
     * Stops all companion speech (with clickless fade-out on active streams/suppliers)
     * and clears every queued clip.
     */
    public void stopAll() {
        clearAllQueuesAndStreams(true);
        clearAllSpeakingTrackers();
        VoicePlaybackSink sink = this.playbackSink;
        if (sink != null) {
            try {
                sink.stopAll();
            } catch (Exception ignored) {
            }
        }
    }

    /**
     * Returns whether {@code companionId} is currently speaking (lock-free, O(1), zero-allocation).
     */
    public boolean isSpeaking(UUID companionId) {
        if (companionId == null) {
            return false;
        }
        CompanionQueueState state = queues.get(companionId);
        if (state != null && state.speaking) {
            return true;
        }
        CompanionAudioStream stream = activeStreams.get(companionId);
        return stream != null && !stream.abortSignal().get() && !stream.fadeOutSignal().get()
                && (!stream.ringBuffer().isEndOfStream() || stream.ringBuffer().availableToRead() > 0);
    }

    /**
     * Returns the current speech text label for {@code companionId} (lock-free, O(1)).
     */
    public String getSpeakingLabel(UUID companionId) {
        if (companionId == null) {
            return "";
        }
        CompanionQueueState state = queues.get(companionId);
        if (state == null || !state.speaking) {
            return "";
        }
        String label = state.currentLabel;
        return label != null ? label : "";
    }

    /**
     * Returns the live normalized playback loudness in {@code [0.0..1.0]} from the active
     * 20 ms amplitude envelope for {@code companionId}, or {@code -1.0f} when the companion
     * is not currently speaking or has no envelope (lock-free, O(1), zero-allocation).
     */
    public float getCurrentPlaybackAmplitude(UUID companionId) {
        if (companionId == null) {
            return -1.0f;
        }
        SpeakingAmplitudeTracker tracker = speakingTrackers.get(companionId);
        if (tracker == null) {
            return -1.0f;
        }
        return tracker.sampleInstantaneous(clockMs.getAsLong());
    }

    /**
     * Returns the smoothed real-time speaking RMS amplitude in {@code [0.0..1.0]} for
     * {@code companionId} during active voice playback, or {@code 0.0f} when not speaking.
     *
     * <p>Lock-free, O(1), and zero-allocation on the hot read path: uses continuous linear
     * interpolation across the pre-extracted 20 ms mastered RMS envelope combined with an
     * asymmetric fast-attack ({@value #SPEAKING_SMOOTH_ATTACK_TAU_MS} ms) / smooth-release
     * ({@value #SPEAKING_SMOOTH_RELEASE_TAU_MS} ms) envelope follower backed by a bit-packed
     * {@link AtomicLong} CAS state so callers ({@code OalgoCompanionEntity} /
     * {@code FbxEntityApi.setEntitySpeakingState}) receive natural, flicker-free real-time
     * speech amplitude with zero lock contention.</p>
     */
    public float getSmoothedSpeakingAmplitude(UUID companionId) {
        if (companionId == null) {
            return 0.0f;
        }
        SpeakingAmplitudeTracker tracker = speakingTrackers.get(companionId);
        if (tracker == null) {
            return 0.0f;
        }
        return tracker.sampleSmoothed(clockMs.getAsLong());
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
        float alpha;
        if (dtMs == LIPSYNC_ENVELOPE_FRAME_MS) {
            alpha = target >= prev ? ALPHA_ATTACK_FRAME : ALPHA_RELEASE_FRAME;
        } else {
            float tau = target >= prev ? SPEAKING_SMOOTH_ATTACK_TAU_MS : SPEAKING_SMOOTH_RELEASE_TAU_MS;
            alpha = 1.0f - (float) Math.exp(-(double) dtMs / (double) tau);
        }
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

        synchronized (uploadLock) {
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
        out.addProperty("lipsync_envelope_frame_ms", LIPSYNC_ENVELOPE_FRAME_MS);
        out.addProperty("barge_in_fade_out_ms", BARGE_IN_FADE_OUT_MS);
        out.addProperty("max_audio_bytes", PcmWavCodec.MAX_AUDIO_BYTES);

        JsonArray muted = new JsonArray();
        for (UUID id : mutedPlayers) {
            muted.add(id.toString());
        }
        out.addProperty("muted_count", muted.size());
        out.add("muted_players", muted);

        int speakingCount = 0;
        int queuedClips = 0;
        JsonArray speakingIds = new JsonArray();
        for (Map.Entry<UUID, CompanionQueueState> e : queues.entrySet()) {
            CompanionQueueState s = e.getValue();
            queuedClips += s.pendingCount;
            if (s.speaking) {
                speakingCount++;
                speakingIds.add(e.getKey().toString());
            }
        }
        for (Map.Entry<UUID, CompanionAudioStream> e : activeStreams.entrySet()) {
            UUID cid = e.getKey();
            CompanionQueueState q = queues.get(cid);
            if (q != null && q.speaking) {
                continue;
            }
            CompanionAudioStream stream = e.getValue();
            if (!stream.abortSignal().get() && !stream.fadeOutSignal().get()
                    && (!stream.ringBuffer().isEndOfStream() || stream.ringBuffer().availableToRead() > 0)) {
                speakingCount++;
                speakingIds.add(cid.toString());
            }
        }
        out.addProperty("speaking_count", speakingCount);
        out.add("speaking_companions", speakingIds);
        out.addProperty("queued_clips", queuedClips);

        int inFlightUploads;
        synchronized (uploadLock) {
            evictExpiredUploads(clockMs.getAsLong());
            inFlightUploads = uploads.size();
        }
        out.addProperty("in_flight_uploads", inFlightUploads);
        out.addProperty("recent_utterance_count", recentUtterances.size());
        out.addProperty("active_speakers", utteranceBuffer.activeSpeakerCount());
        return out;
    }

    public JsonObject recentJson(int limit) {
        List<CompletedUtterance> items = getRecentUtterances(limit);
        JsonArray arr = new JsonArray();
        for (int i = 0, n = items.size(); i < n; i++) {
            arr.add(utteranceToMetaJson(items.get(i)));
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
     * Clears transient runtime state (speech queues, streams, utterances, uploads) without
     * resetting hooks/config. Intended for server shutdown so heard audio is never retained.
     */
    public void clearSessionState() {
        utteranceBuffer.clear();
        stopAll();
        recentUtterances.clear();
        synchronized (uploadLock) {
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
        recentUtterances.clear();
        mutedPlayers.clear();
        clearAllQueuesAndStreams(false);
        clearAllSpeakingTrackers();
        synchronized (uploadLock) {
            uploads.clear();
        }
    }

    // ---- Internal queue dispatch ----

    private void fadeOutStream(UUID companionId) {
        if (companionId == null) {
            return;
        }
        CompanionAudioStream stream = activeStreams.remove(companionId);
        if (stream != null) {
            stream.requestFadeOut();
        }
    }

    private void clearAllQueuesAndStreams(boolean gracefulFade) {
        for (Map.Entry<UUID, CompanionQueueState> e : queues.entrySet()) {
            CompanionQueueState state = e.getValue();
            synchronized (state) {
                state.interruptAndClear();
                state.retired = true;
                queues.remove(e.getKey(), state);
            }
        }
        for (Map.Entry<UUID, CompanionAudioStream> e : activeStreams.entrySet()) {
            CompanionAudioStream stream = activeStreams.remove(e.getKey());
            if (stream != null) {
                if (gracefulFade) {
                    stream.requestFadeOut();
                } else {
                    stream.abortImmediately();
                }
            }
        }
    }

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
            CompanionQueueState state = queues.get(companionId);
            if (state == null) {
                return;
            }
            synchronized (state) {
                if (state.retired || state.active || state.pendingCount == 0) {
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
        CompanionQueueState state = queues.get(companionId);
        if (state == null) {
            return;
        }
        synchronized (state) {
            if (state.retired || state.generation != generation || !state.active) {
                return;
            }
            // Write playbackStartedAtMs & tracker BEFORE publishing speaking=true for lock-free visibility.
            state.playbackStartedAtMs = nowMs;
            startSpeakingTracker(companionId, state.currentEnvelope, nowMs);
            state.speaking = true;
        }
    }

    private void handleFinished(UUID companionId, long generation) {
        CompanionQueueState state = queues.get(companionId);
        if (state == null) {
            return;
        }
        synchronized (state) {
            if (state.generation != generation) {
                return;
            }
            state.active = false;
            state.speaking = false;
            state.currentLabel = "";
            state.currentEnvelope = null;
            state.activeFadeOutSignal = null;
            state.playbackStartedAtMs = 0L;
            if (state.pendingCount == 0) {
                state.retired = true;
                queues.remove(companionId, state);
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
        tracker.startEnvelope(envelope, nowMs);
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

    private static float computeCalibratedAmplitude(short[] pcm, int offset, int length) {
        double rms = PcmWavCodec.computeRms(pcm, offset, length);
        if (rms <= VoiceAudioDsp.ENVELOPE_NOISE_FLOOR_RMS) {
            return 0.0f;
        }
        double linear = Math.min(1.0, (rms - VoiceAudioDsp.ENVELOPE_NOISE_FLOOR_RMS) / ENVELOPE_RMS_SPAN);
        return (float) Math.min(1.0, Math.pow(linear, ENVELOPE_GAMMA));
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

    /**
     * Fixed-capacity circular utterance ring buffer with lock-free immutable read snapshots.
     */
    private static final class UtteranceRingBuffer {
        private final CompletedUtterance[] ring;
        private final int capacity;
        private final Object writeLock = new Object();
        private final AtomicReference<List<CompletedUtterance>> newestFirstSnapshot =
                new AtomicReference<>(List.of());
        private int head;
        private int count;

        UtteranceRingBuffer(int capacity) {
            this.capacity = capacity;
            this.ring = new CompletedUtterance[capacity];
        }

        void add(CompletedUtterance utterance) {
            synchronized (writeLock) {
                int writeIdx;
                if (count < capacity) {
                    writeIdx = (head + count) % capacity;
                    count++;
                } else {
                    writeIdx = head;
                    head = (head + 1) % capacity;
                }
                ring[writeIdx] = utterance;
                CompletedUtterance[] ordered = new CompletedUtterance[count];
                for (int i = 0; i < count; i++) {
                    int ringIdx = head + count - 1 - i;
                    if (ringIdx >= capacity) {
                        ringIdx -= capacity;
                    }
                    ordered[i] = ring[ringIdx];
                }
                newestFirstSnapshot.set(List.of(ordered));
            }
        }

        List<CompletedUtterance> recent(int limit) {
            List<CompletedUtterance> snap = newestFirstSnapshot.get();
            if (snap.isEmpty()) {
                return List.of();
            }
            if (limit >= snap.size()) {
                return snap;
            }
            return new ArrayList<>(snap.subList(0, limit));
        }

        Optional<CompletedUtterance> findById(String utteranceId) {
            if (utteranceId == null || utteranceId.isBlank()) {
                return Optional.empty();
            }
            List<CompletedUtterance> snap = newestFirstSnapshot.get();
            for (int i = 0, n = snap.size(); i < n; i++) {
                CompletedUtterance u = snap.get(i);
                if (utteranceId.equals(u.utteranceId())) {
                    return Optional.of(u);
                }
            }
            return Optional.empty();
        }

        int size() {
            return newestFirstSnapshot.get().size();
        }

        void clear() {
            synchronized (writeLock) {
                for (int i = 0; i < capacity; i++) {
                    ring[i] = null;
                }
                head = 0;
                count = 0;
                newestFirstSnapshot.set(List.of());
            }
        }
    }

    /**
     * Per-companion fixed-ring speech queue (zero dynamic deque resizing) with lock-free status fields.
     */
    private static final class CompanionQueueState {
        private final QueuedClip[] ring = new QueuedClip[MAX_QUEUE_PER_COMPANION];
        private int ringHead;
        volatile int pendingCount;
        long generation;
        boolean active;
        boolean retired;
        volatile boolean speaking;
        volatile String currentLabel = "";
        float[] currentEnvelope;
        volatile long playbackStartedAtMs;
        AtomicBoolean activeFadeOutSignal;

        void enqueue(QueuedClip clip) {
            int tail = ringHead + pendingCount;
            if (tail >= MAX_QUEUE_PER_COMPANION) {
                tail -= MAX_QUEUE_PER_COMPANION;
            }
            ring[tail] = clip;
            pendingCount++;
        }

        DispatchItem startNext() {
            QueuedClip clip = ring[ringHead];
            ring[ringHead] = null;
            ringHead++;
            if (ringHead >= MAX_QUEUE_PER_COMPANION) {
                ringHead = 0;
            }
            pendingCount--;
            generation++;
            active = true;
            speaking = false;
            currentLabel = clip.label();
            currentEnvelope = clip.amplitudeEnvelope();
            activeFadeOutSignal = null;
            playbackStartedAtMs = 0L;
            return new DispatchItem(generation, clip);
        }

        void interruptAndClear() {
            generation++;
            AtomicBoolean fadeSig = activeFadeOutSignal;
            if (fadeSig != null) {
                fadeSig.set(true);
            }
            activeFadeOutSignal = null;
            for (int i = 0; i < MAX_QUEUE_PER_COMPANION; i++) {
                ring[i] = null;
            }
            ringHead = 0;
            pendingCount = 0;
            active = false;
            speaking = false;
            currentLabel = "";
            currentEnvelope = null;
            playbackStartedAtMs = 0L;
        }
    }

    /**
     * Lock-free, zero-allocation speaking amplitude tracker backed by an immutable session
     * snapshot and a bit-packed {@link AtomicLong} CAS state {@code (elapsedMs << 32 | floatBits)}.
     */
    private static final class SpeakingAmplitudeTracker {
        private volatile AmplitudeSession session;

        void startEnvelope(float[] envelope, long nowMs) {
            if (envelope == null || envelope.length == 0 || nowMs <= 0L) {
                stop();
                return;
            }
            float initialTarget = sampleEnvelopeInterpolated(envelope, 0L);
            float seeded = sanitizeUnitFloat(initialTarget * SPEAKING_SMOOTH_INITIAL_ATTACK);
            if (seeded < SPEAKING_SMOOTH_ZERO_EPSILON) {
                seeded = 0.0f;
            }
            this.session = new AmplitudeSession(envelope, nowMs, seeded, false);
        }

        void startLiveStream(long nowMs) {
            if (nowMs <= 0L) {
                stop();
                return;
            }
            this.session = new AmplitudeSession(null, nowMs, 0.0f, true);
        }

        void updateLiveStream(float targetAmp, long nowMs) {
            AmplitudeSession s = this.session;
            if (s == null || !s.liveStream) {
                return;
            }
            s.pushLiveTarget(sanitizeUnitFloat(targetAmp), nowMs);
        }

        void stop() {
            this.session = null;
        }

        float sampleInstantaneous(long nowMs) {
            AmplitudeSession s = this.session;
            if (s == null) {
                return -1.0f;
            }
            return s.sampleInstantaneous(nowMs);
        }

        float sampleSmoothed(long nowMs) {
            AmplitudeSession s = this.session;
            if (s == null) {
                return 0.0f;
            }
            return s.sampleSmoothed(nowMs);
        }
    }

    private static final class AmplitudeSession {
        final float[] envelope;
        final long startedAtMs;
        final long clipDurationMs;
        final boolean liveStream;
        /** High 32 bits: elapsed ms [0..Integer.MAX_VALUE]; low 32 bits: IEEE-754 float bits of smoothed amp. */
        final AtomicLong packedState;
        /** Latest live-stream instantaneous target amplitude (used only when liveStream == true). */
        volatile float liveTarget;
        /** Timestamp of most recent live-stream write for tail-grace silence decay. */
        volatile long lastLiveWriteMs;

        AmplitudeSession(float[] envelope, long startedAtMs, float initialSmoothed, boolean liveStream) {
            this.envelope = envelope;
            this.startedAtMs = startedAtMs;
            this.clipDurationMs = envelope == null ? 0L : (long) envelope.length * LIPSYNC_ENVELOPE_FRAME_MS;
            this.liveStream = liveStream;
            this.lastLiveWriteMs = startedAtMs;
            this.packedState = new AtomicLong(pack(0, initialSmoothed));
        }

        float sampleInstantaneous(long nowMs) {
            if (liveStream) {
                return (nowMs - lastLiveWriteMs) > SPEAKING_ENVELOPE_TAIL_GRACE_MS ? 0.0f : liveTarget;
            }
            if (envelope == null || envelope.length == 0 || startedAtMs <= 0L) {
                return -1.0f;
            }
            long elapsedMs = Math.max(0L, nowMs - startedAtMs);
            int frameIdx = (int) (elapsedMs / LIPSYNC_ENVELOPE_FRAME_MS);
            if (frameIdx >= envelope.length) {
                return 0.0f;
            }
            return sanitizeUnitFloat(envelope[frameIdx]);
        }

        void pushLiveTarget(float target, long nowMs) {
            this.liveTarget = target;
            this.lastLiveWriteMs = nowMs;
            long rawElapsed = Math.max(0L, nowMs - startedAtMs);
            int curElapsed = (int) Math.min(Integer.MAX_VALUE, rawElapsed);
            while (true) {
                long cur = packedState.get();
                int prevElapsed = unpackElapsed(cur);
                float prevSmoothed = unpackFloat(cur);
                long dt = Math.max(0L, (long) curElapsed - (long) prevElapsed);
                float nextSmoothed = dt > 0L
                        ? smoothSpeakingAmplitude(prevSmoothed, target, dt)
                        : (prevSmoothed == 0.0f && target > SPEAKING_SMOOTH_ZERO_EPSILON
                        ? sanitizeUnitFloat(target * SPEAKING_SMOOTH_INITIAL_ATTACK)
                        : prevSmoothed);
                int nextElapsed = Math.max(prevElapsed, curElapsed);
                if (packedState.compareAndSet(cur, pack(nextElapsed, nextSmoothed))) {
                    return;
                }
            }
        }

        float sampleSmoothed(long nowMs) {
            if (startedAtMs <= 0L) {
                return 0.0f;
            }
            long rawElapsed = Math.max(0L, nowMs - startedAtMs);
            if (liveStream) {
                long sinceLastWrite = Math.max(0L, nowMs - lastLiveWriteMs);
                if (sinceLastWrite > SPEAKING_ENVELOPE_TAIL_GRACE_MS * 2L) {
                    return 0.0f;
                }
                int curElapsed = (int) Math.min(Integer.MAX_VALUE, rawElapsed);
                while (true) {
                    long cur = packedState.get();
                    int prevElapsed = unpackElapsed(cur);
                    float prevSmoothed = unpackFloat(cur);
                    if (curElapsed <= prevElapsed) {
                        return prevSmoothed;
                    }
                    long dt = (long) curElapsed - (long) prevElapsed;
                    float target = sinceLastWrite > SPEAKING_ENVELOPE_TAIL_GRACE_MS ? 0.0f : liveTarget;
                    float nextSmoothed = smoothSpeakingAmplitude(prevSmoothed, target, dt);
                    if (packedState.compareAndSet(cur, pack(curElapsed, nextSmoothed))) {
                        return nextSmoothed;
                    }
                }
            }

            if (envelope == null || envelope.length == 0) {
                return 0.0f;
            }
            if (rawElapsed > clipDurationMs + SPEAKING_ENVELOPE_TAIL_GRACE_MS) {
                return 0.0f;
            }
            int curElapsed = (int) Math.min(Integer.MAX_VALUE, rawElapsed);
            while (true) {
                long cur = packedState.get();
                int prevElapsed = unpackElapsed(cur);
                float prevSmoothed = unpackFloat(cur);
                if (curElapsed <= prevElapsed) {
                    return prevSmoothed;
                }
                float nextSmoothed = integrateEnvelope(envelope, prevElapsed, prevSmoothed, curElapsed);
                if (packedState.compareAndSet(cur, pack(curElapsed, nextSmoothed))) {
                    return nextSmoothed;
                }
            }
        }

        /**
         * Integrates the 20 ms envelope smoothly from {@code prevElapsed} to {@code curElapsed}
         * in bounded O(1) time (max 35 multiply-adds) with zero heap allocations.
         */
        private static float integrateEnvelope(float[] env, int prevElapsed, float prevSmoothed, int curElapsed) {
            long cursor = prevElapsed;
            float smoothed = prevSmoothed;
            long span = (long) curElapsed - cursor;
            if (span > MAX_SMOOTH_INTEGRATION_SPAN_MS) {
                cursor = (long) curElapsed - MAX_SMOOTH_INTEGRATION_SPAN_MS;
                smoothed = sampleEnvelopeInterpolated(env, cursor);
            }
            while (cursor < curElapsed) {
                long nextBoundary = ((cursor / LIPSYNC_ENVELOPE_FRAME_MS) + 1L) * LIPSYNC_ENVELOPE_FRAME_MS;
                long stepEnd = Math.min((long) curElapsed, nextBoundary);
                long dt = stepEnd - cursor;
                float target = sampleEnvelopeInterpolated(env, stepEnd);
                smoothed = smoothSpeakingAmplitude(smoothed, target, dt);
                cursor = stepEnd;
            }
            return smoothed;
        }

        private static long pack(int elapsedMs, float smoothed) {
            return (((long) elapsedMs) << 32) | (Float.floatToRawIntBits(smoothed) & 0xFFFFFFFFL);
        }

        private static int unpackElapsed(long packed) {
            return (int) (packed >>> 32);
        }

        private static float unpackFloat(long packed) {
            return Float.intBitsToFloat((int) packed);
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
