package com.oalgocraft.mind.companion.voice;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/**
 * Pure-Java emotion-to-prosody mapper and clean mastered test-waveform generator for
 * per-companion voice identity.
 *
 * <p>Maps companion mood/emotion labels ({@code happy}, {@code excited}, {@code angry},
 * {@code sad}, {@code surprised}, {@code whisper}, {@code neutral}) to speed/pitch/volume/style
 * hints for TTS pipelines and {@link CompanionVoiceManager}, and synthesizes a clean two-syllable
 * speech-envelope test WAV (speech peak -&gt; 400 ms silence pause -&gt; speech peak) to verify
 * spatial playback and real-time FBX lip-sync without external TTS dependencies.
 *
 * <p>Zero Minecraft, voicechat, or FBXCraft imports.
 */
public final class CompanionVoiceProsody {
    public static final String EMOTION_NEUTRAL = "neutral";
    public static final String EMOTION_HAPPY = "happy";
    public static final String EMOTION_EXCITED = "excited";
    public static final String EMOTION_ANGRY = "angry";
    public static final String EMOTION_SAD = "sad";
    public static final String EMOTION_SURPRISED = "surprised";
    public static final String EMOTION_WHISPER = "whisper";

    public static final int TEST_CLIP_SAMPLE_RATE = 24_000;
    public static final int TEST_CLIP_PAUSE_MS = 400;

    private static final double TWO_PI = 2.0 * Math.PI;
    private static final int TEST_CLIP_FADE_MS = 15;

    /**
     * Relative prosody modulation hints for a single companion emotion.
     */
    public record ProsodyHints(
            String emotion,
            float speedMultiplier,
            float pitchDeltaSemitones,
            float volumeMultiplier,
            String styleHint
    ) {
        public JsonObject toJson() {
            JsonObject obj = new JsonObject();
            obj.addProperty("emotion", emotion);
            obj.addProperty("speedMultiplier", speedMultiplier);
            obj.addProperty("pitchDeltaSemitones", pitchDeltaSemitones);
            obj.addProperty("volumeMultiplier", volumeMultiplier);
            obj.addProperty("styleHint", styleHint);
            return obj;
        }
    }

    /**
     * Effective clamped prosody settings after combining a companion's persisted
     * {@link CompanionProfile.VoiceProfile} with emotion-driven {@link ProsodyHints}.
     */
    public record ResolvedProsody(
            String emotion,
            String voiceId,
            String voiceLang,
            float effectiveSpeed,
            float effectivePitch,
            float effectiveVolume,
            String effectiveStyle,
            boolean bargeInEnabled,
            ProsodyHints hints
    ) {
        public JsonObject toJson() {
            JsonObject obj = new JsonObject();
            obj.addProperty("emotion", emotion);
            obj.addProperty("voiceId", voiceId);
            obj.addProperty("voiceLang", voiceLang);
            obj.addProperty("effectiveSpeed", effectiveSpeed);
            obj.addProperty("effectivePitch", effectivePitch);
            obj.addProperty("effectiveVolume", effectiveVolume);
            obj.addProperty("effectiveStyle", effectiveStyle);
            obj.addProperty("bargeInEnabled", bargeInEnabled);
            obj.add("hints", hints.toJson());
            return obj;
        }
    }

    private static final ProsodyHints HINTS_NEUTRAL = new ProsodyHints(EMOTION_NEUTRAL, 1.00f, 0.0f, 1.00f, "natural");
    private static final ProsodyHints HINTS_HAPPY = new ProsodyHints(EMOTION_HAPPY, 1.06f, 1.5f, 1.05f, "cheerful");
    private static final ProsodyHints HINTS_EXCITED = new ProsodyHints(EMOTION_EXCITED, 1.15f, 2.5f, 1.15f, "excited");
    private static final ProsodyHints HINTS_ANGRY = new ProsodyHints(EMOTION_ANGRY, 1.08f, -1.5f, 1.20f, "assertive");
    private static final ProsodyHints HINTS_SAD = new ProsodyHints(EMOTION_SAD, 0.88f, -2.0f, 0.85f, "gentle");
    private static final ProsodyHints HINTS_SURPRISED = new ProsodyHints(EMOTION_SURPRISED, 1.12f, 3.0f, 1.10f, "surprised");
    private static final ProsodyHints HINTS_WHISPER = new ProsodyHints(EMOTION_WHISPER, 0.92f, -0.5f, 0.55f, "whisper");

    private static final Map<String, ProsodyHints> EMOTION_HINTS;

    static {
        Map<String, ProsodyHints> map = new LinkedHashMap<>(8);
        map.put(EMOTION_NEUTRAL, HINTS_NEUTRAL);
        map.put(EMOTION_HAPPY, HINTS_HAPPY);
        map.put(EMOTION_EXCITED, HINTS_EXCITED);
        map.put(EMOTION_ANGRY, HINTS_ANGRY);
        map.put(EMOTION_SAD, HINTS_SAD);
        map.put(EMOTION_SURPRISED, HINTS_SURPRISED);
        map.put(EMOTION_WHISPER, HINTS_WHISPER);
        EMOTION_HINTS = Collections.unmodifiableMap(map);
    }

    private CompanionVoiceProsody() {
    }

    public static Set<String> supportedEmotions() {
        return EMOTION_HINTS.keySet();
    }

    /**
     * Normalizes an emotion or expression label into one of the 7 canonical emotions.
     * Zero-allocation fast path for canonical lowercase emotion strings.
     */
    public static String normalizeEmotion(String raw) {
        if (raw == null || raw.isEmpty()) {
            return EMOTION_NEUTRAL;
        }
        // Zero-allocation canonical fast path.
        switch (raw) {
            case EMOTION_NEUTRAL:
            case EMOTION_HAPPY:
            case EMOTION_EXCITED:
            case EMOTION_ANGRY:
            case EMOTION_SAD:
            case EMOTION_SURPRISED:
            case EMOTION_WHISPER:
                return raw;
            default:
                break;
        }
        if (raw.isBlank()) {
            return EMOTION_NEUTRAL;
        }
        String lower = raw.trim().toLowerCase(Locale.ROOT);
        return switch (lower) {
            case EMOTION_NEUTRAL -> EMOTION_NEUTRAL;
            case EMOTION_HAPPY, "joy", "joyful", "smile", "smiling", "cheerful", "glad", "pleased", "blush" -> EMOTION_HAPPY;
            case EMOTION_EXCITED, "hype", "hyped", "ecstatic", "energetic", "thrilled", "celebrate" -> EMOTION_EXCITED;
            case EMOTION_ANGRY, "mad", "furious", "annoyed", "frustrated", "rage", "assertive", "stern" -> EMOTION_ANGRY;
            case EMOTION_SAD, "cry", "crying", "melancholy", "down", "sorry", "hurt", "gentle" -> EMOTION_SAD;
            case EMOTION_SURPRISED, "shock", "shocked", "amazed", "astonished", "wow", "startled" -> EMOTION_SURPRISED;
            case EMOTION_WHISPER, "quiet", "soft", "hush", "stealth", "secret", "whispering" -> EMOTION_WHISPER;
            default -> EMOTION_NEUTRAL;
        };
    }

    /**
     * Returns the immutable {@link ProsodyHints} for a mood/emotion label (zero-allocation on canonical labels).
     */
    public static ProsodyHints hintsForEmotion(String emotion) {
        return switch (normalizeEmotion(emotion)) {
            case EMOTION_HAPPY -> HINTS_HAPPY;
            case EMOTION_EXCITED -> HINTS_EXCITED;
            case EMOTION_ANGRY -> HINTS_ANGRY;
            case EMOTION_SAD -> HINTS_SAD;
            case EMOTION_SURPRISED -> HINTS_SURPRISED;
            case EMOTION_WHISPER -> HINTS_WHISPER;
            default -> HINTS_NEUTRAL;
        };
    }

    /**
     * Combines a companion's persisted {@link CompanionProfile.VoiceProfile} with emotion-driven
     * {@link ProsodyHints}, clamping speed/pitch/volume to safe bounds.
     */
    public static ResolvedProsody applyToProfile(CompanionProfile.VoiceProfile profile, String emotion) {
        CompanionProfile.VoiceProfile safe = profile != null ? profile : CompanionProfile.VoiceProfile.DEFAULT;
        ProsodyHints hints = hintsForEmotion(emotion);
        float effSpeed = CompanionProfile.clampVoiceSpeed(safe.voiceSpeed() * hints.speedMultiplier());
        float effPitch = CompanionProfile.clampVoicePitch(safe.voicePitch() + hints.pitchDeltaSemitones());
        float effVolume = CompanionProfile.clampVoiceVolume(safe.voiceVolume() * hints.volumeMultiplier());
        String effStyle = EMOTION_NEUTRAL.equals(hints.emotion())
                ? safe.voiceStyle()
                : hints.styleHint();
        return new ResolvedProsody(
                hints.emotion(),
                safe.voiceId(),
                safe.voiceLang(),
                effSpeed,
                effPitch,
                effVolume,
                effStyle,
                safe.bargeInEnabled(),
                hints
        );
    }

    /**
     * Generates a clean, mastered 24 kHz mono PCM16 WAV test clip with two warm harmonic
     * speech-like syllables separated by a {@value #TEST_CLIP_PAUSE_MS} ms silence pause.
     *
     * <p>The two-peak + 400 ms pause envelope drives clear open-mouth -&gt; closed-pause -&gt;
     * open-mouth transitions in real-time FBX lip-sync while respecting the companion's pitch,
     * speed, and volume profile settings with smooth 15 ms raised-cosine fades and tanh
     * soft-limiting (zero clicks, zero hard clipping).
     */
    public static byte[] generateTestSpeechWav(CompanionProfile.VoiceProfile profile, String emotion) {
        ResolvedProsody resolved = applyToProfile(profile, emotion);
        int sr = TEST_CLIP_SAMPLE_RATE;

        // Syllable durations scale inversely with effectiveSpeed, while the mid-clip silence
        // pause remains a clean 400 ms so lip-sync pause closure is always crisp and verifiable.
        int syl1Samples = Math.max(sr / 6, Math.round((sr * 0.34f) / resolved.effectiveSpeed()));
        int pauseSamples = (sr * TEST_CLIP_PAUSE_MS) / 1000;
        int syl2Samples = Math.max(sr / 6, Math.round((sr * 0.36f) / resolved.effectiveSpeed()));
        int padSamples = (sr * 30) / 1000; // 30 ms clean leading/trailing silence
        int totalSamples = padSamples + syl1Samples + pauseSamples + syl2Samples + padSamples;

        double pitchRatio = Math.pow(2.0, resolved.effectivePitch() / 12.0);
        double f0Syl1 = 220.0 * pitchRatio;
        double f0Syl2 = 277.18 * pitchRatio; // Major third upward inflection
        double gain = 0.58 * Math.min(1.35, Math.max(0.25, resolved.effectiveVolume()));

        short[] pcm = new short[totalSamples];
        renderSyllable(pcm, padSamples, syl1Samples, sr, f0Syl1, f0Syl1 * 1.06, gain);
        renderSyllable(pcm, padSamples + syl1Samples + pauseSamples, syl2Samples, sr, f0Syl2, f0Syl2 * 0.96, gain);
        return PcmWavCodec.encodeWavMono16(pcm, sr);
    }

    private static void renderSyllable(
            short[] out,
            int offset,
            int length,
            int sampleRate,
            double startFreqHz,
            double endFreqHz,
            double gain
    ) {
        int fadeSamples = Math.max(1, Math.min(length / 4, (sampleRate * TEST_CLIP_FADE_MS) / 1000));
        double invLenMinus1 = length > 1 ? 1.0 / (length - 1) : 0.0;
        double freqSpan = endFreqHz - startFreqHz;
        double phaseScale = TWO_PI / sampleRate;
        double invFadeSamples = Math.PI / fadeSamples;
        double drive = gain * 1.45;
        int tailStart = length - fadeSamples;

        double phase = 0.0;
        for (int i = 0; i < length; i++) {
            double freq = startFreqHz + freqSpan * (i * invLenMinus1);
            phase += freq * phaseScale;
            if (phase >= TWO_PI) {
                phase -= TWO_PI;
            }

            // Warm vowel-like harmonic blend via exact double/triple-angle trig identities
            // (sin(2p) = 2*s*c, sin(3p) = s*(3 - 4*s^2)) avoiding 2 extra trig calls per sample.
            double s1 = Math.sin(phase);
            double c1 = Math.cos(phase);
            double s2 = 2.0 * s1 * c1;
            double s3 = s1 * (3.0 - 4.0 * s1 * s1);
            double raw = 0.62 * s1 + 0.26 * s2 + 0.12 * s3;

            // Smooth 15 ms raised-cosine fade-in / fade-out (zero DC click).
            double env = 1.0;
            if (i < fadeSamples) {
                env = 0.5 * (1.0 - Math.cos(i * invFadeSamples));
            } else if (i >= tailStart) {
                int tail = length - 1 - i;
                env = 0.5 * (1.0 - Math.cos(tail * invFadeSamples));
            }

            // Soft-limit via tanh to guarantee zero clipped samples.
            double sample = Math.tanh(raw * env * drive) * 0.88;
            int quantized = (int) Math.round(sample * 32767.0);
            if (quantized > Short.MAX_VALUE) {
                quantized = Short.MAX_VALUE;
            } else if (quantized < Short.MIN_VALUE) {
                quantized = Short.MIN_VALUE;
            }
            out[offset + i] = (short) quantized;
        }
    }
}
