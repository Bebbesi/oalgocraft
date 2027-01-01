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

    private static final Map<String, ProsodyHints> EMOTION_HINTS;

    static {
        Map<String, ProsodyHints> map = new LinkedHashMap<>();
        map.put(EMOTION_NEUTRAL, new ProsodyHints(EMOTION_NEUTRAL, 1.00f, 0.0f, 1.00f, "natural"));
        map.put(EMOTION_HAPPY, new ProsodyHints(EMOTION_HAPPY, 1.06f, 1.5f, 1.05f, "cheerful"));
        map.put(EMOTION_EXCITED, new ProsodyHints(EMOTION_EXCITED, 1.15f, 2.5f, 1.15f, "excited"));
        map.put(EMOTION_ANGRY, new ProsodyHints(EMOTION_ANGRY, 1.08f, -1.5f, 1.20f, "assertive"));
        map.put(EMOTION_SAD, new ProsodyHints(EMOTION_SAD, 0.88f, -2.0f, 0.85f, "gentle"));
        map.put(EMOTION_SURPRISED, new ProsodyHints(EMOTION_SURPRISED, 1.12f, 3.0f, 1.10f, "surprised"));
        map.put(EMOTION_WHISPER, new ProsodyHints(EMOTION_WHISPER, 0.92f, -0.5f, 0.55f, "whisper"));
        EMOTION_HINTS = Collections.unmodifiableMap(map);
    }

    private CompanionVoiceProsody() {
    }

    public static Set<String> supportedEmotions() {
        return EMOTION_HINTS.keySet();
    }

    /**
     * Normalizes an emotion or expression label into one of the 7 canonical emotions.
     */
    public static String normalizeEmotion(String raw) {
        if (raw == null || raw.isBlank()) {
            return EMOTION_NEUTRAL;
        }
        String lower = raw.trim().toLowerCase(Locale.ROOT);
        if (EMOTION_HINTS.containsKey(lower)) {
            return lower;
        }
        return switch (lower) {
            case "joy", "joyful", "smile", "smiling", "cheerful", "glad", "pleased", "blush" -> EMOTION_HAPPY;
            case "hype", "hyped", "ecstatic", "energetic", "thrilled", "celebrate" -> EMOTION_EXCITED;
            case "mad", "furious", "annoyed", "frustrated", "rage", "assertive", "stern" -> EMOTION_ANGRY;
            case "cry", "crying", "melancholy", "down", "sorry", "hurt", "gentle" -> EMOTION_SAD;
            case "shock", "shocked", "amazed", "astonished", "wow", "startled" -> EMOTION_SURPRISED;
            case "quiet", "soft", "hush", "stealth", "secret", "whispering" -> EMOTION_WHISPER;
            default -> EMOTION_NEUTRAL;
        };
    }

    /**
     * Returns the immutable {@link ProsodyHints} for a mood/emotion label.
     */
    public static ProsodyHints hintsForEmotion(String emotion) {
        return EMOTION_HINTS.getOrDefault(normalizeEmotion(emotion), EMOTION_HINTS.get(EMOTION_NEUTRAL));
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
     * speed, and volume profile settings with smooth 10 ms raised-cosine fades and tanh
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
        int fadeSamples = Math.max(1, Math.min(length / 4, (sampleRate * 12) / 1000));
        double phase1 = 0.0;
        double phase2 = 0.0;
        double phase3 = 0.0;
        for (int i = 0; i < length; i++) {
            double tNorm = length > 1 ? (double) i / (length - 1) : 0.0;
            double freq = startFreqHz + (endFreqHz - startFreqHz) * tNorm;
            phase1 += (2.0 * Math.PI * freq) / sampleRate;
            phase2 += (2.0 * Math.PI * freq * 2.0) / sampleRate;
            phase3 += (2.0 * Math.PI * freq * 3.0) / sampleRate;

            // Warm vowel-like harmonic blend (fundamental + 2nd + 3rd harmonic)
            double raw = 0.62 * Math.sin(phase1)
                    + 0.26 * Math.sin(phase2)
                    + 0.12 * Math.sin(phase3);

            // Smooth raised-cosine fade-in / fade-out (zero DC click)
            double env = 1.0;
            if (i < fadeSamples) {
                env = 0.5 * (1.0 - Math.cos(Math.PI * i / fadeSamples));
            } else if (i >= length - fadeSamples) {
                int tail = length - 1 - i;
                env = 0.5 * (1.0 - Math.cos(Math.PI * tail / fadeSamples));
            }

            // Soft-limit via tanh to guarantee zero clipped samples
            double sample = Math.tanh(raw * env * gain * 1.45) * 0.88;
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
