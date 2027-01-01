package com.oalgocraft.mind;

import com.oalgocraft.mind.companion.voice.PcmWavCodec;
import com.oalgocraft.mind.companion.voice.VoiceAudioDsp;
import java.util.Arrays;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java JUnit 5 tests for {@link VoiceAudioDsp} and Catmull-Rom cubic upsampling
 * wired through {@link PcmWavCodec#decodeToMono48k}.
 */
class VoiceAudioDspTest {

    private static short[] sineWave(int sampleRate, int durationMs, double freqHz, double amplitude) {
        int count = (sampleRate * durationMs) / 1000;
        short[] samples = new short[count];
        for (int i = 0; i < count; i++) {
            double angle = 2.0 * Math.PI * freqHz * i / sampleRate;
            samples[i] = (short) Math.round(Math.sin(angle) * amplitude);
        }
        return samples;
    }

    private static double mean(short[] samples, int start, int end) {
        double sum = 0.0;
        for (int i = start; i < end; i++) {
            sum += samples[i];
        }
        return sum / Math.max(1, end - start);
    }

    private static double rmseAgainstSine(short[] samples, int sampleRate, double freqHz, double amplitude, int margin) {
        double sumSq = 0.0;
        int count = 0;
        for (int i = margin; i < samples.length - margin; i++) {
            double expected = Math.sin(2.0 * Math.PI * freqHz * i / sampleRate) * amplitude;
            double err = samples[i] - expected;
            sumSq += err * err;
            count++;
        }
        return Math.sqrt(sumSq / Math.max(1, count));
    }

    @Test
    void resampleCubicBeatsLinearOn16kAnd24kTo48kUpsampling() {
        // High-frequency speech formant (3.5 kHz) sampled at 16 kHz and 24 kHz -> 48 kHz.
        double freq = 3_500.0;
        double amp = 12_000.0;

        short[] src16k = sineWave(16_000, 100, freq, amp);
        short[] cubicFrom16k = VoiceAudioDsp.resampleCubic(src16k, 16_000, 48_000);
        short[] linearFrom16k = PcmWavCodec.resampleLinear(src16k, 16_000, 48_000);
        Assertions.assertEquals(4_800, cubicFrom16k.length);

        double rmseCubic16 = rmseAgainstSine(cubicFrom16k, 48_000, freq, amp, 24);
        double rmseLinear16 = rmseAgainstSine(linearFrom16k, 48_000, freq, amp, 24);
        Assertions.assertTrue(rmseCubic16 < rmseLinear16 * 0.45,
                "Expected Catmull-Rom 16k->48k RMSE (" + rmseCubic16 + ") << linear (" + rmseLinear16 + ")");

        short[] src24k = sineWave(24_000, 100, 5_000.0, amp);
        short[] cubicFrom24k = VoiceAudioDsp.resampleCubic(src24k, 24_000, 48_000);
        short[] linearFrom24k = PcmWavCodec.resampleLinear(src24k, 24_000, 48_000);
        Assertions.assertEquals(4_800, cubicFrom24k.length);

        double rmseCubic24 = rmseAgainstSine(cubicFrom24k, 48_000, 5_000.0, amp, 24);
        double rmseLinear24 = rmseAgainstSine(linearFrom24k, 48_000, 5_000.0, amp, 24);
        Assertions.assertTrue(rmseCubic24 < rmseLinear24 * 0.40,
                "Expected Catmull-Rom 24k->48k RMSE (" + rmseCubic24 + ") << linear (" + rmseLinear24 + ")");

        // PcmWavCodec.decodeToMono48k uses cubic upsampling for WAV and raw 16k/24k formats.
        byte[] wav16k = PcmWavCodec.encodeWavMono16(src16k, 16_000);
        Assertions.assertArrayEquals(cubicFrom16k, PcmWavCodec.decodeToMono48k(wav16k, "wav"));
        Assertions.assertArrayEquals(cubicFrom16k,
                PcmWavCodec.decodeToMono48k(PcmWavCodec.pcm16ToLittleEndianBytes(src16k), "pcm16_16k"));
        Assertions.assertArrayEquals(cubicFrom24k,
                PcmWavCodec.decodeToMono48k(PcmWavCodec.pcm16ToLittleEndianBytes(src24k), "pcm16_24k"));

        // Edge cases: empty, single-sample, identity rate, integer & non-integer downsampling.
        Assertions.assertEquals(0, VoiceAudioDsp.resampleCubic(new short[0], 16_000, 48_000).length);
        short[] single = VoiceAudioDsp.resampleCubic(new short[]{1234}, 16_000, 48_000);
        Assertions.assertEquals(3, single.length);
        Assertions.assertArrayEquals(new short[]{1234, 1234, 1234}, single);
        Assertions.assertArrayEquals(src16k, VoiceAudioDsp.resampleCubic(src16k, 16_000, 16_000));

        short[] down16 = VoiceAudioDsp.resampleCubic(cubicFrom16k, 48_000, 16_000);
        Assertions.assertEquals(src16k.length, down16.length);
        short[] down22 = VoiceAudioDsp.resampleCubic(cubicFrom16k, 48_000, 22_050);
        Assertions.assertEquals(2_205, down22.length);
    }

    @Test
    void removeDcAndRumbleEliminatesDcAndSubBassWhilePreservingSpeech() {
        int sr = 48_000;
        // 1. Pure DC + 440 Hz speech tone.
        short[] speechWithDc = sineWave(sr, 200, 440.0, 8_000.0);
        for (int i = 0; i < speechWithDc.length; i++) {
            speechWithDc[i] = (short) (speechWithDc[i] + 6_000);
        }
        short[] filtered = VoiceAudioDsp.removeDcAndRumble(speechWithDc, sr);
        Assertions.assertEquals(speechWithDc.length, filtered.length);
        // Settled DC mean should be near 0 (well below 100 from original +6000).
        double residualMean = Math.abs(mean(filtered, 2_400, filtered.length));
        Assertions.assertTrue(residualMean < 80.0, "Expected DC removed, got mean=" + residualMean);
        // 440 Hz speech RMS should remain > 92% of original pure 440 Hz RMS (~5657).
        double speechRms = PcmWavCodec.computeRms(filtered, 2_400, filtered.length - 2_400);
        Assertions.assertTrue(speechRms > 5_200.0, "Expected 440 Hz speech preserved, got rms=" + speechRms);

        // 2. 20 Hz sub-bass rumble attenuated by > 11 dB (amplitude ratio < 0.28).
        short[] rumble = sineWave(sr, 300, 20.0, 10_000.0);
        short[] rumbleOut = VoiceAudioDsp.removeDcAndRumble(rumble, sr);
        double rumbleInRms = PcmWavCodec.computeRms(rumble, 4_800, rumble.length - 4_800);
        double rumbleOutRms = PcmWavCodec.computeRms(rumbleOut, 4_800, rumbleOut.length - 4_800);
        Assertions.assertTrue(rumbleOutRms < rumbleInRms * 0.28,
                "Expected 20 Hz rumble strongly attenuated: in=" + rumbleInRms + " out=" + rumbleOutRms);

        // 3. Pure DC constant has zero startup transient spike.
        short[] pureDc = new short[1_000];
        Arrays.fill(pureDc, (short) 5_000);
        short[] dcOut = VoiceAudioDsp.removeDcAndRumble(pureDc, sr);
        for (short s : dcOut) {
            Assertions.assertEquals(0, s);
        }
    }

    @Test
    void trimSilencePreserves40msBreathPaddingAndHandlesAllSilence() {
        int sr = 48_000;
        int leadSilence = sr / 2;       // 500 ms
        short[] speech = sineWave(sr, 200, 500.0, 6_000.0); // 200 ms = 9,600 samples
        int trailSilence = sr / 2;      // 500 ms

        short[] clip = new short[leadSilence + speech.length + trailSilence];
        System.arraycopy(speech, 0, clip, leadSilence, speech.length);

        short[] trimmed = VoiceAudioDsp.trimSilence(clip, sr, 180.0, 40);
        int expectedPadSamples = (sr * 40) / 1000; // 1,920 samples per side
        int expectedLen = speech.length + 2 * expectedPadSamples; // 13,440 samples
        Assertions.assertEquals(expectedLen, trimmed.length);

        // Leading 40 ms breath pad is preserved, and speech starts cleanly right after.
        Assertions.assertEquals(0.0, PcmWavCodec.computeRms(trimmed, 0, expectedPadSamples), 1e-6);
        Assertions.assertTrue(PcmWavCodec.computeRms(trimmed, expectedPadSamples, speech.length) > 4_000.0);
        Assertions.assertEquals(0.0, PcmWavCodec.computeRms(trimmed, expectedPadSamples + speech.length, expectedPadSamples), 1e-6);

        // All-silence buffer trims to empty.
        Assertions.assertEquals(0, VoiceAudioDsp.trimSilence(new short[4_800], sr, 180.0, 40).length);
    }

    @Test
    void normalizeAndLimitTargetsMinus18DbfsCapsGainAndNeverHardClips() {
        // 1. Quiet speech (RMS ~707) boosted toward 4000, capped at 6.0x (actually 4000/707 = 5.65x).
        short[] quiet = sineWave(48_000, 100, 440.0, 1_000.0);
        short[] normQuiet = VoiceAudioDsp.normalizeAndLimit(quiet, 4_000.0, 6.0);
        double normRms = PcmWavCodec.computeRms(normQuiet);
        Assertions.assertEquals(4_000.0, normRms, 120.0);

        // 2. Very quiet audio (RMS ~141) must respect maxGain <= 6.0x -> output RMS ~848, NOT 4000.
        short[] veryQuiet = sineWave(48_000, 100, 440.0, 200.0);
        short[] capped = VoiceAudioDsp.normalizeAndLimit(veryQuiet, 4_000.0, 6.0);
        double cappedRms = PcmWavCodec.computeRms(capped);
        Assertions.assertTrue(cappedRms < 900.0 && cappedRms > 800.0,
                "Expected gain capped at 6.0x (~848 RMS), got " + cappedRms);

        // 3. High-crest-factor signal with massive transient spikes -> zero hard clipping!
        short[] spiky = new short[4_800];
        for (int i = 0; i < spiky.length; i++) {
            spiky[i] = (short) Math.round(Math.sin(2.0 * Math.PI * 440.0 * i / 48_000.0) * 1_500.0);
        }
        spiky[500] = 30_000;
        spiky[1500] = -30_000;
        spiky[2500] = 32_767;
        spiky[3500] = -32_768;

        short[] limited = VoiceAudioDsp.normalizeAndLimit(spiky, 4_000.0, 6.0);
        int maxAbs = 0;
        for (short s : limited) {
            int abs = Math.abs((int) s);
            if (abs > maxAbs) {
                maxAbs = abs;
            }
            Assertions.assertTrue(s < Short.MAX_VALUE && s > Short.MIN_VALUE,
                    "Soft-knee tanh limiter must never hard-clip, got sample=" + s);
        }
        Assertions.assertTrue(maxAbs <= (int) Math.ceil(VoiceAudioDsp.LIMITER_CEILING),
                "Peak exceeded soft-limiter ceiling: " + maxAbs);
    }

    @Test
    void applyFadeDeclickZeroesBoundariesSmoothly() {
        short[] fullScale = new short[4_800]; // 100 ms @ 48 kHz
        Arrays.fill(fullScale, (short) 10_000);

        short[] faded = VoiceAudioDsp.applyFadeDeclick(fullScale, 48_000, 8);
        int fadeSamples = 384; // 8 ms @ 48 kHz
        Assertions.assertEquals(0, faded[0], "First sample must be 0 to prevent click");
        Assertions.assertEquals(0, faded[faded.length - 1], "Last sample must be 0 to prevent click");
        // Midpoint of raised-cosine ramp should be ~5000.
        Assertions.assertEquals(5_000, faded[fadeSamples / 2], 40);
        Assertions.assertEquals(5_000, faded[faded.length - 1 - (fadeSamples / 2)], 40);
        // Interior untouched.
        Assertions.assertEquals(10_000, faded[2_400]);

        // Ultra-short clip (10 samples) must not throw or overlap awkwardly.
        short[] tiny = new short[10];
        Arrays.fill(tiny, (short) 8_000);
        short[] tinyFaded = VoiceAudioDsp.applyFadeDeclick(tiny, 48_000, 8);
        Assertions.assertEquals(0, tinyFaded[0]);
        Assertions.assertEquals(0, tinyFaded[9]);
    }

    @Test
    void masterForPlaybackAndAmplitudeEnvelopeEndToEnd() {
        int sr = 48_000;
        // Build realistic multi-word clip: 300ms silence -> 250ms speech -> 350ms pause -> 250ms speech -> 300ms silence
        // plus +2500 DC offset and quiet amplitude (~1200 peak).
        short[] word1 = sineWave(sr, 250, 380.0, 1_400.0);
        short[] word2 = sineWave(sr, 250, 520.0, 1_600.0);
        int lead = (sr * 300) / 1000;
        int pause = (sr * 350) / 1000;
        int trail = (sr * 300) / 1000;

        short[] raw = new short[lead + word1.length + pause + word2.length + trail];
        System.arraycopy(word1, 0, raw, lead, word1.length);
        System.arraycopy(word2, 0, raw, lead + word1.length + pause, word2.length);
        for (int i = 0; i < raw.length; i++) {
            raw[i] = (short) (raw[i] + 2_500);
        }

        short[] mastered = VoiceAudioDsp.masterForPlayback(raw, 1.0f);
        // Leading/trailing 300 ms silence trimmed down to 40 ms padding per side.
        int expectedApprox = word1.length + pause + word2.length + 2 * ((sr * 40) / 1000);
        Assertions.assertTrue(Math.abs(mastered.length - expectedApprox) <= 960,
                "Expected trimmed length ~" + expectedApprox + ", got " + mastered.length);

        // Zero hard clipping & click-free boundaries.
        Assertions.assertEquals(0, mastered[0]);
        Assertions.assertEquals(0, mastered[mastered.length - 1]);
        for (short s : mastered) {
            Assertions.assertTrue(s < Short.MAX_VALUE && s > Short.MIN_VALUE);
        }

        // Overall RMS near -18 dBFS (~4000, slightly lower/higher due to internal pause).
        double overallRms = PcmWavCodec.computeRms(mastered);
        Assertions.assertTrue(overallRms > 3_500.0 && overallRms < 4_500.0,
                "Expected mastered RMS near 4000, got " + overallRms);

        // Amplitude envelope at 50 ms cadence: speech bursts hit [0.65..1.0], pause drops to 0.0!
        float[] env = VoiceAudioDsp.extractAmplitudeEnvelope(mastered, 50);
        Assertions.assertTrue(env.length >= 16);

        float maxPeak = 0.0f;
        int pauseZeroFrames = 0;
        for (int i = 0; i < env.length; i++) {
            float v = env[i];
            Assertions.assertTrue(v >= 0.0f && v <= 1.0f, "Envelope out of [0,1]: " + v);
            if (v > maxPeak) {
                maxPeak = v;
            }
            // Middle frames correspond to the 350 ms pause (~frames 7..11).
            if (i >= 7 && i <= 11 && v == 0.0f) {
                pauseZeroFrames++;
            }
        }
        Assertions.assertTrue(maxPeak >= 0.65f && maxPeak <= 1.0f,
                "Expected speech envelope peak in [0.65..1.0], got " + maxPeak);
        Assertions.assertTrue(pauseZeroFrames >= 4,
                "Expected mid-sentence pause frames to drop to 0.0, got only " + pauseZeroFrames);

        // Volume scaling works and NaN/over-scale stays safe without clipping.
        short[] quietScaled = VoiceAudioDsp.masterForPlayback(raw, 0.5f);
        Assertions.assertTrue(PcmWavCodec.computeRms(quietScaled) < overallRms * 0.6);
        short[] mutedScaled = VoiceAudioDsp.masterForPlayback(raw, 0.0f);
        Assertions.assertEquals(0.0, PcmWavCodec.computeRms(mutedScaled), 1e-6);
        short[] loudScaled = VoiceAudioDsp.masterForPlayback(raw, 2.0f);
        for (short s : loudScaled) {
            Assertions.assertTrue(s < Short.MAX_VALUE && s > Short.MIN_VALUE);
        }
    }
}
