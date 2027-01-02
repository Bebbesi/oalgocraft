package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter.Intent;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter.ParsedIntent;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.companion.voice.CompanionVoiceManager;
import com.oalgocraft.mind.companion.voice.PcmWavCodec;
import com.oalgocraft.mind.companion.voice.VoiceAudioDsp;
import com.oalgocraft.mind.companion.voice.VoiceUtteranceBuffer;
import com.oalgocraft.mind.core.OalgoMindConfig;
import java.io.InputStream;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.SplittableRandom;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.permissions.PermissionSet;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Quality, fidelity, latency, concurrency, and security test suite for OalgoMind voice DSP,
 * {@link PcmWavCodec}, {@link CompanionVoiceManager}, and {@link CompanionChatRouter}.
 *
 * <p>Covers:
 * <ul>
 *   <li>{@link VoiceAudioDsp#resampleCubic} 24 kHz -&gt; 48 kHz and 16 kHz -&gt; 48 kHz SNR,
 *       waveform correlation, and knot preservation vs. linear resampling</li>
 *   <li>Soft-knee limiter zero-clipping guarantee, monotonicity, and below-knee linearity</li>
 *   <li>Fade-in / fade-out zero-click boundary continuity across rates, shapes, and lengths</li>
 *   <li>{@link PcmWavCodec} bit-exact WAV/raw PCM round-trip parity, RIFF headers,
 *       odd-padded extra chunks, and {@code WAVE_FORMAT_EXTENSIBLE}</li>
 *   <li>{@link CompanionVoiceManager} barge-in wall-clock latency (&lt; 25 ms) and guard semantics</li>
 *   <li>{@link CompanionVoiceManager#getSmoothedSpeakingAmplitude} unit bounds and
 *       multi-thread concurrency safety</li>
 *   <li>{@link CompanionChatRouter} strict OP-only enforcement and bilingual routing parity</li>
 * </ul>
 */
class VoiceDspQualityTest {

    private static final double MAX_BARGE_IN_LATENCY_MS = 25.0;

    private boolean savedOpOnly;
    private long savedExternalGraceMs;

    @BeforeEach
    void setUp() {
        savedOpOnly = CompanionManager.isOpOnly();
        savedExternalGraceMs = CompanionChatRouter.getExternalReplyGraceMs();
        CompanionVoiceManager.getInstance().resetForTests();
        CompanionChatRouter.clearPending();
        CompanionChatRouter.setEventSink(null);
    }

    @AfterEach
    void tearDown() {
        CompanionVoiceManager.getInstance().resetForTests();
        CompanionChatRouter.clearPending();
        CompanionChatRouter.setEventSink(null);
        CompanionChatRouter.setExternalReplyGraceMs(savedExternalGraceMs);
        CompanionManager.setOpOnly(savedOpOnly);
    }

    // -------------------------------------------------------------------------
    // Signal synthesis & DSP quality measurement helpers
    // -------------------------------------------------------------------------

    private static short[] sineWave(int sampleRate, int durationMs, double freqHz, double amplitude) {
        int count = (sampleRate * durationMs) / 1000;
        short[] samples = new short[count];
        for (int i = 0; i < count; i++) {
            double angle = 2.0 * Math.PI * freqHz * i / sampleRate;
            samples[i] = (short) Math.round(Math.sin(angle) * amplitude);
        }
        return samples;
    }

    private static short[] cosineWave(int sampleRate, int durationMs, double freqHz, double amplitude) {
        int count = (sampleRate * durationMs) / 1000;
        short[] samples = new short[count];
        for (int i = 0; i < count; i++) {
            double angle = 2.0 * Math.PI * freqHz * i / sampleRate;
            samples[i] = (short) Math.round(Math.cos(angle) * amplitude);
        }
        return samples;
    }

    private static short[] multiFormantWave(
            int sampleRate,
            int durationMs,
            double[] freqsHz,
            double[] amplitudes
    ) {
        int count = (sampleRate * durationMs) / 1000;
        short[] samples = new short[count];
        for (int i = 0; i < count; i++) {
            double val = 0.0;
            for (int k = 0; k < freqsHz.length; k++) {
                val += Math.sin(2.0 * Math.PI * freqsHz[k] * i / sampleRate) * amplitudes[k];
            }
            samples[i] = (short) Math.max(Short.MIN_VALUE, Math.min(Short.MAX_VALUE, Math.round(val)));
        }
        return samples;
    }

    private static double[] analyticalMultiFormant(
            int sampleRate,
            int sampleCount,
            double[] freqsHz,
            double[] amplitudes
    ) {
        double[] expected = new double[sampleCount];
        for (int i = 0; i < sampleCount; i++) {
            double val = 0.0;
            for (int k = 0; k < freqsHz.length; k++) {
                val += Math.sin(2.0 * Math.PI * freqsHz[k] * i / sampleRate) * amplitudes[k];
            }
            expected[i] = val;
        }
        return expected;
    }

    private static double computeSnrDb(short[] actual, double[] expected, int margin) {
        double signalPower = 0.0;
        double noisePower = 0.0;
        int end = Math.min(actual.length, expected.length) - margin;
        for (int i = margin; i < end; i++) {
            double exp = expected[i];
            double err = actual[i] - exp;
            signalPower += exp * exp;
            noisePower += err * err;
        }
        if (noisePower <= 1e-12) {
            return 120.0;
        }
        return 10.0 * Math.log10(signalPower / noisePower);
    }

    private static double computePearsonCorrelation(short[] actual, double[] expected, int margin) {
        int end = Math.min(actual.length, expected.length) - margin;
        int n = Math.max(1, end - margin);
        double meanA = 0.0;
        double meanE = 0.0;
        for (int i = margin; i < end; i++) {
            meanA += actual[i];
            meanE += expected[i];
        }
        meanA /= n;
        meanE /= n;
        double cov = 0.0;
        double varA = 0.0;
        double varE = 0.0;
        for (int i = margin; i < end; i++) {
            double da = actual[i] - meanA;
            double de = expected[i] - meanE;
            cov += da * de;
            varA += da * da;
            varE += de * de;
        }
        double denom = Math.sqrt(varA * varE);
        return denom <= 1e-12 ? 0.0 : (cov / denom);
    }

    private static double mean(short[] samples, int start, int end) {
        double sum = 0.0;
        for (int i = start; i < end; i++) {
            sum += samples[i];
        }
        return sum / Math.max(1, end - start);
    }

    private static double mean(double[] samples, int start, int end) {
        double sum = 0.0;
        for (int i = start; i < end; i++) {
            sum += samples[i];
        }
        return sum / Math.max(1, end - start);
    }

    private static int maxAbsDiff(short[] a, short[] b) {
        Assertions.assertEquals(a.length, b.length, "Array lengths must match");
        int max = 0;
        for (int i = 0; i < a.length; i++) {
            int diff = Math.abs((int) a[i] - (int) b[i]);
            if (diff > max) {
                max = diff;
            }
        }
        return max;
    }

    private static byte[] buildTwoSyllableSpeechWav16k() {
        short[] word1 = sineWave(16_000, 350, 420.0, 7_000.0);
        short[] pause = new short[(16_000 * 420) / 1000];
        short[] word2 = sineWave(16_000, 350, 560.0, 8_000.0);
        short[] combined = new short[word1.length + pause.length + word2.length];
        System.arraycopy(word1, 0, combined, 0, word1.length);
        System.arraycopy(word2, 0, combined, word1.length + pause.length, word2.length);
        return PcmWavCodec.encodeWavMono16(combined, 16_000);
    }

    // -------------------------------------------------------------------------
    // Test doubles
    // -------------------------------------------------------------------------

    private static final class LatencyRecordingSink implements CompanionVoiceManager.VoicePlaybackSink {
        final Map<UUID, Runnable> finishCallbacks = new ConcurrentHashMap<>();
        final Map<UUID, Long> lastStopNanoTime = new ConcurrentHashMap<>();
        final AtomicInteger stopCompanionCalls = new AtomicInteger();
        final AtomicInteger stopAllCalls = new AtomicInteger();

        @Override
        public boolean isAvailable() {
            return true;
        }

        @Override
        public boolean playPcm48k(UUID companionId, short[] pcm48k, String label, Runnable onStart, Runnable onFinish) {
            finishCallbacks.put(companionId, onFinish);
            if (onStart != null) {
                onStart.run();
            }
            return true;
        }

        @Override
        public void stopCompanion(UUID companionId) {
            lastStopNanoTime.put(companionId, System.nanoTime());
            stopCompanionCalls.incrementAndGet();
            finishCallbacks.remove(companionId);
        }

        @Override
        public void stopAll() {
            stopAllCalls.incrementAndGet();
            finishCallbacks.clear();
        }

        void finish(UUID companionId) {
            Runnable cb = finishCallbacks.remove(companionId);
            if (cb != null) {
                cb.run();
            }
        }
    }

    /**
     * Minimal non-final {@link ServerPlayer} test double overriding only {@link #level()} and
     * {@link #permissions()} to exercise live {@link CompanionManager#isAuthorizedForAi(ServerPlayer)}
     * and {@link CompanionChatRouter#handleOrder(OalgoCompanionEntity, ServerPlayer, String)}
     * without requiring a booted Minecraft server.
     */
    private static final class StubServerPlayer extends ServerPlayer {
        private boolean op;

        @SuppressWarnings("DataFlowIssue")
        private StubServerPlayer() {
            super(null, null, null, null);
        }

        @Override
        public ServerLevel level() {
            return null;
        }

        @Override
        public PermissionSet permissions() {
            return op ? PermissionSet.ALL_PERMISSIONS : PermissionSet.NO_PERMISSIONS;
        }
    }

    private static final class StubCompanion extends OalgoCompanionEntity {
        @SuppressWarnings("DataFlowIssue")
        private StubCompanion() {
            super(null, null);
        }
    }

    @SuppressWarnings("unchecked")
    private static <T> T allocateStub(Class<T> type) throws Exception {
        Class<?> unsafeClass = Class.forName("sun.misc.Unsafe");
        Field theUnsafe = unsafeClass.getDeclaredField("theUnsafe");
        theUnsafe.setAccessible(true);
        Object unsafe = theUnsafe.get(null);
        Method allocateInstance = unsafeClass.getMethod("allocateInstance", Class.class);
        return (T) allocateInstance.invoke(unsafe, type);
    }

    private static StubServerPlayer newStubPlayer(boolean op) throws Exception {
        StubServerPlayer player = allocateStub(StubServerPlayer.class);
        player.op = op;
        return player;
    }

    // -------------------------------------------------------------------------
    // 1. VoiceAudioDsp Resampling SNR & Waveform Fidelity (24k->48k & 16k->48k)
    // -------------------------------------------------------------------------

    @Test
    void resampleCubic24kTo48kPreservesWaveformFidelityKnotsAndHighSnr() {
        double amp = 14_000.0;
        double[][] toneCases = {
                // { freqHz, minSnrDb, minCorrelation }
                {440.0, 55.0, 0.9999},
                {1_000.0, 48.0, 0.9998},
                {2_500.0, 38.0, 0.9990},
                {5_000.0, 25.0, 0.9950}
        };

        for (double[] tc : toneCases) {
            double freq = tc[0];
            double minSnrDb = tc[1];
            double minCorr = tc[2];

            short[] src24k = sineWave(24_000, 120, freq, amp);
            short[] up48k = VoiceAudioDsp.resampleCubic(src24k, 24_000, 48_000);
            Assertions.assertEquals(src24k.length * 2, up48k.length,
                    "24k->48k length must be exact 2x for " + freq + " Hz");

            // Knot preservation at integer source indices (t = 0).
            for (int k = 2; k < src24k.length - 2; k++) {
                int diff = Math.abs((int) up48k[k * 2] - (int) src24k[k]);
                Assertions.assertTrue(diff <= 1,
                        "24k->48k knot mismatch at k=" + k + " freq=" + freq + ": diff=" + diff);
            }

            double[] expected = analyticalMultiFormant(48_000, up48k.length, new double[]{freq}, new double[]{amp});
            double snrCubic = computeSnrDb(up48k, expected, 24);
            double corr = computePearsonCorrelation(up48k, expected, 24);
            Assertions.assertTrue(snrCubic >= minSnrDb,
                    "24k->48k " + freq + " Hz SNR too low: " + snrCubic + " dB < " + minSnrDb + " dB");
            Assertions.assertTrue(corr >= minCorr,
                    "24k->48k " + freq + " Hz correlation too low: " + corr + " < " + minCorr);

            if (freq >= 2_500.0) {
                short[] lin48k = PcmWavCodec.resampleLinear(src24k, 24_000, 48_000);
                double snrLinear = computeSnrDb(lin48k, expected, 24);
                Assertions.assertTrue(snrCubic >= snrLinear + 6.0,
                        "Expected 24k->48k cubic SNR (" + snrCubic + " dB) >= linear ("
                                + snrLinear + " dB) + 6 dB at " + freq + " Hz");
            }
        }

        // Realistic multi-formant speech-like composite waveform (F0 + F1 + F2).
        double[] formants = {280.0, 850.0, 2_200.0};
        double[] formantAmps = {8_000.0, 4_500.0, 2_200.0};
        short[] speech24k = multiFormantWave(24_000, 150, formants, formantAmps);
        short[] speech48k = VoiceAudioDsp.resampleCubic(speech24k, 24_000, 48_000);
        short[] speechLin48k = PcmWavCodec.resampleLinear(speech24k, 24_000, 48_000);
        double[] expectedSpeech = analyticalMultiFormant(48_000, speech48k.length, formants, formantAmps);

        double snrSpeech = computeSnrDb(speech48k, expectedSpeech, 24);
        double snrSpeechLin = computeSnrDb(speechLin48k, expectedSpeech, 24);
        double corrSpeech = computePearsonCorrelation(speech48k, expectedSpeech, 24);
        double dcDrift = Math.abs(
                mean(speech48k, 24, speech48k.length - 24) - mean(expectedSpeech, 24, expectedSpeech.length - 24));

        Assertions.assertTrue(snrSpeech >= 38.0, "24k->48k multi-formant SNR=" + snrSpeech + " dB");
        Assertions.assertTrue(snrSpeech > snrSpeechLin + 6.0,
                "Expected cubic multi-formant SNR (" + snrSpeech + ") >> linear (" + snrSpeechLin + ")");
        Assertions.assertTrue(corrSpeech >= 0.9995, "24k->48k multi-formant corr=" + corrSpeech);
        Assertions.assertTrue(dcDrift < 2.0, "Expected near-zero DC drift after 24k->48k upsampling, got " + dcDrift);

        // Consistency through PcmWavCodec.decodeToMono48k for 24 kHz WAV and raw PCM16.
        byte[] wav24k = PcmWavCodec.encodeWavMono16(speech24k, 24_000);
        short[] fromWav = PcmWavCodec.decodeToMono48k(wav24k, "wav");
        short[] fromRaw = PcmWavCodec.decodeToMono48k(PcmWavCodec.pcm16ToLittleEndianBytes(speech24k), "pcm16_24k");
        Assertions.assertTrue(maxAbsDiff(speech48k, fromWav) <= 1, "decodeToMono48k(24k wav) must match resampleCubic");
        Assertions.assertTrue(maxAbsDiff(speech48k, fromRaw) <= 1, "decodeToMono48k(pcm16_24k) must match resampleCubic");
    }

    @Test
    void resampleCubic16kTo48kPreservesWaveformFidelityKnotsHighSnrAndNoWrapOverflow() {
        double amp = 14_000.0;
        double[][] toneCases = {
                // { freqHz, minSnrDb, minCorrelation }
                {440.0, 50.0, 0.9999},
                {1_000.0, 42.0, 0.9997},
                {2_000.0, 32.0, 0.9990},
                {3_500.0, 22.0, 0.9920}
        };

        for (double[] tc : toneCases) {
            double freq = tc[0];
            double minSnrDb = tc[1];
            double minCorr = tc[2];

            short[] src16k = sineWave(16_000, 120, freq, amp);
            short[] up48k = VoiceAudioDsp.resampleCubic(src16k, 16_000, 48_000);
            Assertions.assertEquals(src16k.length * 3, up48k.length,
                    "16k->48k length must be exact 3x for " + freq + " Hz");

            // Knot preservation at stride-3 indices (t = 0).
            for (int k = 2; k < src16k.length - 2; k++) {
                int diff = Math.abs((int) up48k[k * 3] - (int) src16k[k]);
                Assertions.assertTrue(diff <= 1,
                        "16k->48k knot mismatch at k=" + k + " freq=" + freq + ": diff=" + diff);
            }

            double[] expected = analyticalMultiFormant(48_000, up48k.length, new double[]{freq}, new double[]{amp});
            double snrCubic = computeSnrDb(up48k, expected, 36);
            double corr = computePearsonCorrelation(up48k, expected, 36);
            Assertions.assertTrue(snrCubic >= minSnrDb,
                    "16k->48k " + freq + " Hz SNR too low: " + snrCubic + " dB < " + minSnrDb + " dB");
            Assertions.assertTrue(corr >= minCorr,
                    "16k->48k " + freq + " Hz correlation too low: " + corr + " < " + minCorr);

            if (freq >= 2_000.0) {
                short[] lin48k = PcmWavCodec.resampleLinear(src16k, 16_000, 48_000);
                double snrLinear = computeSnrDb(lin48k, expected, 36);
                Assertions.assertTrue(snrCubic >= snrLinear + 6.0,
                        "Expected 16k->48k cubic SNR (" + snrCubic + " dB) >= linear ("
                                + snrLinear + " dB) + 6 dB at " + freq + " Hz");
            }
        }

        // Realistic multi-formant speech composite at 16 kHz -> 48 kHz.
        double[] formants = {250.0, 780.0, 1_850.0};
        double[] formantAmps = {8_000.0, 4_200.0, 2_000.0};
        short[] speech16k = multiFormantWave(16_000, 150, formants, formantAmps);
        short[] speech48k = VoiceAudioDsp.resampleCubic(speech16k, 16_000, 48_000);
        short[] speechLin48k = PcmWavCodec.resampleLinear(speech16k, 16_000, 48_000);
        double[] expectedSpeech = analyticalMultiFormant(48_000, speech48k.length, formants, formantAmps);

        double snrSpeech = computeSnrDb(speech48k, expectedSpeech, 36);
        double snrSpeechLin = computeSnrDb(speechLin48k, expectedSpeech, 36);
        double corrSpeech = computePearsonCorrelation(speech48k, expectedSpeech, 36);
        double dcDrift = Math.abs(
                mean(speech48k, 36, speech48k.length - 36) - mean(expectedSpeech, 36, expectedSpeech.length - 36));
        Assertions.assertTrue(snrSpeech >= 34.0, "16k->48k multi-formant SNR=" + snrSpeech + " dB");
        Assertions.assertTrue(snrSpeech > snrSpeechLin + 6.0,
                "Expected cubic multi-formant SNR (" + snrSpeech + ") >> linear (" + snrSpeechLin + ")");
        Assertions.assertTrue(corrSpeech >= 0.9990, "16k->48k multi-formant corr=" + corrSpeech);
        Assertions.assertTrue(dcDrift < 2.0, "Expected near-zero DC drift after 16k->48k upsampling, got " + dcDrift);

        // Consistency through PcmWavCodec.decodeToMono48k for 16 kHz WAV and raw PCM16.
        byte[] wav16k = PcmWavCodec.encodeWavMono16(speech16k, 16_000);
        short[] fromWav = PcmWavCodec.decodeToMono48k(wav16k, "wav");
        short[] fromRaw = PcmWavCodec.decodeToMono48k(PcmWavCodec.pcm16ToLittleEndianBytes(speech16k), "pcm16_16k");
        Assertions.assertTrue(maxAbsDiff(speech48k, fromWav) <= 1, "decodeToMono48k(16k wav) must match resampleCubic");
        Assertions.assertTrue(maxAbsDiff(speech48k, fromRaw) <= 1, "decodeToMono48k(pcm16_16k) must match resampleCubic");

        // Adversarial full-scale step/impulse: cubic overshoot must clamp safely without 16-bit wraparound.
        short[] fullScaleStep = new short[128];
        for (int i = 0; i < fullScaleStep.length; i++) {
            fullScaleStep[i] = (i / 16) % 2 == 0 ? Short.MAX_VALUE : Short.MIN_VALUE;
        }
        short[] stepUp = VoiceAudioDsp.resampleCubic(fullScaleStep, 16_000, 48_000);
        Assertions.assertEquals(fullScaleStep.length * 3, stepUp.length);
        // Plateau centers must preserve polarity (no sign-flip wrap overflow).
        Assertions.assertEquals(Short.MAX_VALUE, stepUp[24], "Positive plateau must not wrap negative");
        Assertions.assertEquals(Short.MIN_VALUE, stepUp[72], "Negative plateau must not wrap positive");
    }

    // -------------------------------------------------------------------------
    // 2. Soft-Knee Limiter Zero-Clipping Guarantee
    // -------------------------------------------------------------------------

    @Test
    void softKneeLimiterGuaranteesZeroClippingMonotonicityAndBelowKneeLinearity() {
        int ceilingCap = (int) Math.ceil(VoiceAudioDsp.LIMITER_CEILING) + 1;

        // A. Below-knee linearity: signal at target RMS (~4000, peaks ~5657 << LIMITER_KNEE_START) passes cleanly.
        short[] belowKnee = sineWave(48_000, 100, 440.0, 4_000.0 * Math.sqrt(2.0));
        short[] belowKneeOut = VoiceAudioDsp.normalizeAndLimit(belowKnee, 4_000.0, 6.0);
        double[] belowKneeRef = new double[belowKnee.length];
        for (int i = 0; i < belowKnee.length; i++) {
            belowKneeRef[i] = belowKnee[i];
        }
        double belowKneeSnr = computeSnrDb(belowKneeOut, belowKneeRef, 0);
        Assertions.assertTrue(belowKneeSnr >= 50.0,
                "Signal below limiter knee should remain linear (SNR >= 50 dB), got " + belowKneeSnr + " dB");

        // B. Monotonic full-scale ramp pushed to extreme overdrive (~6x gain -> +/-196,608 pre-limiter).
        int rampLen = 4_096;
        short[] ramp = new short[rampLen];
        for (int i = 0; i < rampLen; i++) {
            int val = (int) Math.round(Short.MIN_VALUE + ((double) i / (rampLen - 1)) * (Short.MAX_VALUE - Short.MIN_VALUE));
            ramp[i] = (short) Math.max(Short.MIN_VALUE, Math.min(Short.MAX_VALUE, val));
        }
        short[] limitedRamp = VoiceAudioDsp.normalizeAndLimit(ramp, 100_000.0, 6.0);
        for (int i = 0; i < limitedRamp.length; i++) {
            short s = limitedRamp[i];
            Assertions.assertTrue(s > Short.MIN_VALUE && s < Short.MAX_VALUE,
                    "Soft-knee limiter hard-clipped at ramp index " + i + ": " + s);
            Assertions.assertTrue(Math.abs((int) s) <= ceilingCap,
                    "Soft-knee limiter exceeded ceiling " + ceilingCap + " at index " + i + ": " + s);
            if (i > 0) {
                Assertions.assertTrue(s >= limitedRamp[i - 1],
                        "Soft-knee limiter must be monotonic on ramp: prev=" + limitedRamp[i - 1] + " cur=" + s);
            }
            if (ramp[i] > 0) {
                Assertions.assertTrue(s >= 0, "Positive input must remain non-negative");
            } else if (ramp[i] < 0) {
                Assertions.assertTrue(s <= 0, "Negative input must remain non-positive");
            }
        }

        // C. Extreme high-crest-factor transient spikes + full-scale square wave through normalizeAndLimit
        //    and full masterForPlayback across unity, boosted, over-range, and non-finite volume scales.
        short[] spikySpeech = sineWave(48_000, 150, 440.0, 1_200.0);
        spikySpeech[400] = Short.MAX_VALUE;
        spikySpeech[1_200] = Short.MIN_VALUE;
        spikySpeech[2_400] = 32_500;
        spikySpeech[3_600] = -32_500;
        spikySpeech[4_800] = Short.MAX_VALUE;

        short[] normSpiky = VoiceAudioDsp.normalizeAndLimit(spikySpeech, 4_000.0, 6.0);
        assertZeroHardClipping(normSpiky, ceilingCap, "normalizeAndLimit(spikySpeech)");

        float[] volumeScales = {0.5f, 1.0f, 1.5f, 2.0f, 5.0f, Float.NaN, Float.POSITIVE_INFINITY};
        for (float scale : volumeScales) {
            short[] mastered = VoiceAudioDsp.masterForPlayback(spikySpeech, scale);
            Assertions.assertTrue(mastered.length > 0, "masterForPlayback must preserve speech for scale=" + scale);
            assertZeroHardClipping(mastered, ceilingCap, "masterForPlayback(spikySpeech, " + scale + ")");
        }

        // Unity mastering removes DC offset and lands in healthy mastered speech loudness band.
        short[] speechWithDc = sineWave(48_000, 200, 440.0, 2_000.0);
        for (int i = 0; i < speechWithDc.length; i++) {
            speechWithDc[i] = (short) (speechWithDc[i] + 4_000);
        }
        short[] masteredUnity = VoiceAudioDsp.masterForPlayback(speechWithDc, 1.0f);
        assertZeroHardClipping(masteredUnity, ceilingCap, "masterForPlayback(speechWithDc, 1.0f)");
        double residualDc = Math.abs(mean(masteredUnity, 0, masteredUnity.length));
        double masteredRms = PcmWavCodec.computeRms(masteredUnity);
        Assertions.assertTrue(residualDc < 150.0, "Expected DC removed in masterForPlayback, got mean=" + residualDc);
        Assertions.assertTrue(masteredRms >= 2_400.0 && masteredRms <= 5_600.0,
                "Expected mastered speech RMS in healthy [-22..-15 dBFS] band, got " + masteredRms);

        // Full-scale square wave at maximum 2.0x playback volume never hard-clips.
        short[] square = new short[4_800];
        for (int i = 0; i < square.length; i++) {
            square[i] = (i / 48) % 2 == 0 ? Short.MAX_VALUE : Short.MIN_VALUE;
        }
        assertZeroHardClipping(VoiceAudioDsp.normalizeAndLimit(square, 8_000.0, 6.0), ceilingCap, "normalize(square)");
        assertZeroHardClipping(VoiceAudioDsp.masterForPlayback(square, 2.0f), ceilingCap, "master(square, 2.0f)");
    }

    private static void assertZeroHardClipping(short[] pcm, int ceilingCap, String label) {
        for (int i = 0; i < pcm.length; i++) {
            short s = pcm[i];
            Assertions.assertTrue(s > Short.MIN_VALUE && s < Short.MAX_VALUE,
                    label + " hard-clipped at sample " + i + ": " + s);
            Assertions.assertTrue(Math.abs((int) s) <= ceilingCap,
                    label + " exceeded soft-limiter ceiling " + ceilingCap + " at sample " + i + ": " + s);
        }
    }

    // -------------------------------------------------------------------------
    // 3. Fade-In / Fade-Out Zero-Click Boundary Continuity
    // -------------------------------------------------------------------------

    @Test
    void fadeInFadeOutGuaranteesZeroClickBoundaryContinuityAcrossRatesAndLengths() {
        int[] rates = {16_000, 24_000, 48_000};
        short dcLevel = 20_000;

        for (int sr : rates) {
            int fadeMs = VoiceAudioDsp.DEFAULT_FADE_MS;
            int fadeSamples = (int) Math.round((fadeMs * (double) sr) / 1000.0);
            short[] step = new short[(sr * 100) / 1000];
            Arrays.fill(step, dcLevel);

            short[] faded = VoiceAudioDsp.applyFadeDeclick(step, sr, fadeMs);
            Assertions.assertEquals(step.length, faded.length);
            Assertions.assertEquals(0, faded[0], "Fade-in must start at exact 0 (" + sr + " Hz)");
            Assertions.assertEquals(0, faded[faded.length - 1], "Fade-out must end at exact 0 (" + sr + " Hz)");

            // Raised-cosine peak derivative is A * pi / (2 * N); allow small rounding margin.
            int maxAllowedStep = (int) Math.ceil((dcLevel * Math.PI) / (2.0 * fadeSamples)) + 10;

            // Fade-in: monotonically non-decreasing, smooth adjacent step, smooth join into interior.
            for (int i = 1; i <= fadeSamples; i++) {
                Assertions.assertTrue(faded[i] >= faded[i - 1],
                        "Fade-in must be monotonic at i=" + i + " (" + sr + " Hz)");
                int delta = Math.abs((int) faded[i] - (int) faded[i - 1]);
                Assertions.assertTrue(delta <= maxAllowedStep,
                        "Fade-in click discontinuity at i=" + i + " (" + sr + " Hz): delta="
                                + delta + " > " + maxAllowedStep);
            }

            // Interior samples remain untouched.
            for (int i = fadeSamples; i < faded.length - fadeSamples; i++) {
                Assertions.assertEquals(dcLevel, faded[i],
                        "Interior sample altered at i=" + i + " (" + sr + " Hz)");
            }

            // Fade-out: monotonically non-increasing, smooth join out of interior down to 0.
            int tailStart = faded.length - fadeSamples;
            for (int i = tailStart; i < faded.length; i++) {
                Assertions.assertTrue(faded[i] <= faded[i - 1],
                        "Fade-out must be monotonic at i=" + i + " (" + sr + " Hz)");
                int delta = Math.abs((int) faded[i] - (int) faded[i - 1]);
                Assertions.assertTrue(delta <= maxAllowedStep,
                        "Fade-out click discontinuity at i=" + i + " (" + sr + " Hz): delta="
                                + delta + " > " + maxAllowedStep);
            }
        }

        // Cosine wave (starts & ends at harsh non-zero peak +/-20,000) faded at 48 kHz has clickless boundaries.
        short[] harshCosine = cosineWave(48_000, 120, 440.0, 20_000.0);
        short[] fadedCosine = VoiceAudioDsp.applyFadeDeclick(harshCosine, 48_000, 8);
        Assertions.assertEquals(0, fadedCosine[0]);
        Assertions.assertEquals(0, fadedCosine[fadedCosine.length - 1]);
        Assertions.assertTrue(Math.abs((int) fadedCosine[1] - (int) fadedCosine[0]) < 50,
                "Harsh cosine opening ramp must start smoothly from 0");
        Assertions.assertTrue(Math.abs((int) fadedCosine[fadedCosine.length - 1] - (int) fadedCosine[fadedCosine.length - 2]) < 50,
                "Harsh cosine closing ramp must end smoothly at 0");

        // Full mastering chain on harsh cosine clip also yields click-free endpoints.
        short[] masteredCosine = VoiceAudioDsp.masterForPlayback(harshCosine, 1.0f);
        Assertions.assertTrue(masteredCosine.length > 100);
        Assertions.assertTrue(Math.abs((int) masteredCosine[0]) <= 10,
                "masterForPlayback first sample must be ~0, got " + masteredCosine[0]);
        Assertions.assertTrue(Math.abs((int) masteredCosine[masteredCosine.length - 1]) <= 10,
                "masterForPlayback last sample must be ~0, got " + masteredCosine[masteredCosine.length - 1]);
        for (int i = 1; i <= 5; i++) {
            int headDelta = Math.abs((int) masteredCosine[i] - (int) masteredCosine[i - 1]);
            int tailIdx = masteredCosine.length - i;
            int tailDelta = Math.abs((int) masteredCosine[tailIdx] - (int) masteredCosine[tailIdx - 1]);
            Assertions.assertTrue(headDelta < 250, "masterForPlayback head click delta=" + headDelta);
            Assertions.assertTrue(tailDelta < 250, "masterForPlayback tail click delta=" + tailDelta);
        }

        // Edge lengths & zero fadeMs.
        Assertions.assertEquals(0, VoiceAudioDsp.applyFadeDeclick(new short[0], 48_000, 8).length);
        short[] single = VoiceAudioDsp.applyFadeDeclick(new short[]{12_000}, 48_000, 8);
        Assertions.assertEquals(1, single.length);
        for (int len : new int[]{2, 3, 4, 11}) {
            short[] tiny = new short[len];
            Arrays.fill(tiny, (short) 15_000);
            short[] tinyOut = VoiceAudioDsp.applyFadeDeclick(tiny, 48_000, 8);
            Assertions.assertEquals(0, tinyOut[0], "Tiny clip len=" + len + " must start at 0");
            Assertions.assertEquals(0, tinyOut[len - 1], "Tiny clip len=" + len + " must end at 0");
        }
        short[] zeroFade = VoiceAudioDsp.applyFadeDeclick(harshCosine, 48_000, 0);
        Assertions.assertArrayEquals(harshCosine, zeroFade, "fadeMs=0 must leave samples unchanged");
    }

    // -------------------------------------------------------------------------
    // 4. PcmWavCodec Round-Trip Bit Parity
    // -------------------------------------------------------------------------

    @Test
    void pcmWavCodecGuaranteesBitExactRoundTripParityAcrossRatesExtremesAndChunkLayouts() {
        short[] boundaryValues = {
                Short.MIN_VALUE, (short) -32_767, (short) -16_384, (short) -257, (short) -256,
                (short) -255, (short) -128, (short) -1, 0, 1, 127, 255, 256, 257, 16_384, 32_766, Short.MAX_VALUE
        };

        int[] rates = {8_000, 16_000, 22_050, 24_000, 44_100, 48_000};
        SplittableRandom rng = new SplittableRandom(0x5A17_2027L);

        for (int sr : rates) {
            for (int len : new int[]{1, boundaryValues.length, 960, 2_049}) {
                short[] pcm = new short[len];
                for (int i = 0; i < len; i++) {
                    pcm[i] = i < boundaryValues.length
                            ? boundaryValues[i]
                            : (short) rng.nextInt(Short.MIN_VALUE, Short.MAX_VALUE + 1);
                }

                byte[] wav = PcmWavCodec.encodeWavMono16(pcm, sr);
                Assertions.assertEquals(44 + len * 2, wav.length, "Unexpected WAV byte size");
                Assertions.assertTrue(PcmWavCodec.isWavHeader(wav));

                // Validate exact 44-byte RIFF/WAVE header fields.
                ByteBuffer hdr = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN);
                Assertions.assertEquals("RIFF", new String(wav, 0, 4, StandardCharsets.US_ASCII));
                Assertions.assertEquals(36 + len * 2, hdr.getInt(4));
                Assertions.assertEquals("WAVE", new String(wav, 8, 4, StandardCharsets.US_ASCII));
                Assertions.assertEquals("fmt ", new String(wav, 12, 4, StandardCharsets.US_ASCII));
                Assertions.assertEquals(16, hdr.getInt(16));
                Assertions.assertEquals(1, Short.toUnsignedInt(hdr.getShort(20)));
                Assertions.assertEquals(1, Short.toUnsignedInt(hdr.getShort(22)));
                Assertions.assertEquals(sr, hdr.getInt(24));
                Assertions.assertEquals(sr * 2, hdr.getInt(28));
                Assertions.assertEquals(2, Short.toUnsignedInt(hdr.getShort(32)));
                Assertions.assertEquals(16, Short.toUnsignedInt(hdr.getShort(34)));
                Assertions.assertEquals("data", new String(wav, 36, 4, StandardCharsets.US_ASCII));
                Assertions.assertEquals(len * 2, hdr.getInt(40));

                PcmWavCodec.WavData decoded = PcmWavCodec.parseWav(wav);
                Assertions.assertEquals(sr, decoded.sampleRate());
                Assertions.assertEquals(1, decoded.sourceChannels());
                Assertions.assertEquals(len, decoded.sampleCount());
                Assertions.assertArrayEquals(pcm, decoded.monoSamples(),
                        "Bit parity failed for WAV round-trip at sr=" + sr + " len=" + len);

                // Defensive copy immutability.
                short[] copy = decoded.monoSamples();
                copy[0] = (short) ~copy[0];
                Assertions.assertEquals(pcm[0], decoded.monoSamples()[0], "WavData must defend against external mutation");

                // Raw PCM16 little-endian round-trip bit parity.
                byte[] rawLe = PcmWavCodec.pcm16ToLittleEndianBytes(pcm);
                Assertions.assertEquals(len * 2, rawLe.length);
                Assertions.assertArrayEquals(pcm, PcmWavCodec.parseRawPcm16(rawLe, 1),
                        "Bit parity failed for raw PCM16 round-trip at len=" + len);
            }
        }

        // Explicit little-endian byte ordering check.
        byte[] endianProbe = PcmWavCodec.pcm16ToLittleEndianBytes(new short[]{0x1234, Short.MIN_VALUE, (short) -1});
        Assertions.assertArrayEquals(
                new byte[]{0x34, 0x12, 0x00, (byte) 0x80, (byte) 0xFF, (byte) 0xFF},
                endianProbe);

        // 48 kHz decodeToMono48k bit parity across WAV, auto, and raw PCM16 formats.
        short[] pcm48k = new short[1_920];
        for (int i = 0; i < pcm48k.length; i++) {
            pcm48k[i] = i < boundaryValues.length
                    ? boundaryValues[i]
                    : (short) rng.nextInt(Short.MIN_VALUE, Short.MAX_VALUE + 1);
        }
        byte[] wav48k = PcmWavCodec.encodeWavMono16(pcm48k, 48_000);
        byte[] raw48k = PcmWavCodec.pcm16ToLittleEndianBytes(pcm48k);
        Assertions.assertArrayEquals(pcm48k, PcmWavCodec.decodeToMono48k(wav48k, "wav"));
        Assertions.assertArrayEquals(pcm48k, PcmWavCodec.decodeToMono48k(wav48k, "auto"));
        Assertions.assertArrayEquals(pcm48k, PcmWavCodec.decodeToMono48k(wav48k, "audio/wav"));
        Assertions.assertArrayEquals(pcm48k, PcmWavCodec.decodeToMono48k(raw48k, "pcm16_48k"));
        Assertions.assertArrayEquals(pcm48k, PcmWavCodec.decodeToMono48k(raw48k, "s16le_48k"));

        // Odd-length JUNK chunk (5 payload bytes + 1 RIFF pad byte) between fmt and data -> bit-exact parity.
        byte[] junkWav = buildWavWithOddJunkChunk(boundaryValues, 24_000);
        PcmWavCodec.WavData junkParsed = PcmWavCodec.parseWav(junkWav);
        Assertions.assertEquals(24_000, junkParsed.sampleRate());
        Assertions.assertArrayEquals(boundaryValues, junkParsed.monoSamples(),
                "WAV with odd-length JUNK chunk must preserve bit parity");

        // WAVE_FORMAT_EXTENSIBLE (0xFFFE) with PCM16 sub-format GUID -> bit-exact parity.
        byte[] extWav = buildExtensiblePcmWav(boundaryValues, 48_000);
        PcmWavCodec.WavData extParsed = PcmWavCodec.parseWav(extWav);
        Assertions.assertEquals(48_000, extParsed.sampleRate());
        Assertions.assertEquals(1, extParsed.sourceChannels());
        Assertions.assertArrayEquals(boundaryValues, extParsed.monoSamples(),
                "WAVE_FORMAT_EXTENSIBLE PCM16 must preserve bit parity");

        // Stereo WAV downmix parity with PcmWavCodec.stereoToMono.
        short[] interleavedStereo = {1000, -1000, 32767, 32767, -32768, -32768, 4000, 8000, -1234, 5678};
        byte[] stereoWav = buildStereoWav16(interleavedStereo, 48_000);
        PcmWavCodec.WavData stereoParsed = PcmWavCodec.parseWav(stereoWav);
        Assertions.assertEquals(2, stereoParsed.sourceChannels());
        Assertions.assertArrayEquals(PcmWavCodec.stereoToMono(interleavedStereo), stereoParsed.monoSamples());

        // Malformed & out-of-bounds payloads rejected cleanly.
        Assertions.assertThrows(IllegalArgumentException.class, () -> PcmWavCodec.encodeWavMono16(boundaryValues, 7_999));
        Assertions.assertThrows(IllegalArgumentException.class, () -> PcmWavCodec.encodeWavMono16(boundaryValues, 48_001));
        Assertions.assertThrows(IllegalArgumentException.class, () -> PcmWavCodec.parseRawPcm16(new byte[]{1, 2, 3}, 1));
        Assertions.assertThrows(IllegalArgumentException.class, () -> PcmWavCodec.decodeToMono48k(raw48k, "mp3"));
        byte[] truncated = Arrays.copyOf(wav48k, wav48k.length - 10);
        Assertions.assertThrows(IllegalArgumentException.class, () -> PcmWavCodec.parseWav(truncated));
    }

    private static byte[] buildWavWithOddJunkChunk(short[] pcm, int sampleRate) {
        int dataBytes = pcm.length * 2;
        int junkPayloadLen = 5; // odd length -> requires 1 pad byte per RIFF spec
        int totalBytes = 12 + (8 + 16) + (8 + junkPayloadLen + 1) + (8 + dataBytes);
        byte[] out = new byte[totalBytes];
        ByteBuffer buf = ByteBuffer.wrap(out).order(ByteOrder.LITTLE_ENDIAN);
        buf.put("RIFF".getBytes(StandardCharsets.US_ASCII));
        buf.putInt(totalBytes - 8);
        buf.put("WAVE".getBytes(StandardCharsets.US_ASCII));
        buf.put("fmt ".getBytes(StandardCharsets.US_ASCII));
        buf.putInt(16);
        buf.putShort((short) 1);
        buf.putShort((short) 1);
        buf.putInt(sampleRate);
        buf.putInt(sampleRate * 2);
        buf.putShort((short) 2);
        buf.putShort((short) 16);
        buf.put("JUNK".getBytes(StandardCharsets.US_ASCII));
        buf.putInt(junkPayloadLen);
        buf.put(new byte[]{1, 2, 3, 4, 5, 0}); // 5 bytes + 1 pad byte
        buf.put("data".getBytes(StandardCharsets.US_ASCII));
        buf.putInt(dataBytes);
        for (short s : pcm) {
            buf.putShort(s);
        }
        return out;
    }

    private static byte[] buildExtensiblePcmWav(short[] pcm, int sampleRate) {
        int dataBytes = pcm.length * 2;
        int totalBytes = 12 + (8 + 40) + (8 + dataBytes);
        byte[] out = new byte[totalBytes];
        ByteBuffer buf = ByteBuffer.wrap(out).order(ByteOrder.LITTLE_ENDIAN);
        buf.put("RIFF".getBytes(StandardCharsets.US_ASCII));
        buf.putInt(totalBytes - 8);
        buf.put("WAVE".getBytes(StandardCharsets.US_ASCII));
        buf.put("fmt ".getBytes(StandardCharsets.US_ASCII));
        buf.putInt(40);
        buf.putShort((short) 0xFFFE); // WAVE_FORMAT_EXTENSIBLE
        buf.putShort((short) 1);
        buf.putInt(sampleRate);
        buf.putInt(sampleRate * 2);
        buf.putShort((short) 2);
        buf.putShort((short) 16);
        buf.putShort((short) 22); // cbSize
        buf.putShort((short) 16); // validBitsPerSample
        buf.putInt(4);            // dwChannelMask (front center)
        buf.put(new byte[]{
                0x01, 0x00, 0x00, 0x00,
                0x00, 0x00,
                0x10, 0x00,
                (byte) 0x80, 0x00,
                0x00, (byte) 0xAA, 0x00, 0x38, (byte) 0x9B, 0x71
        });
        buf.put("data".getBytes(StandardCharsets.US_ASCII));
        buf.putInt(dataBytes);
        for (short s : pcm) {
            buf.putShort(s);
        }
        return out;
    }

    private static byte[] buildStereoWav16(short[] interleavedStereo, int sampleRate) {
        int dataBytes = interleavedStereo.length * 2;
        int totalBytes = 44 + dataBytes;
        byte[] out = new byte[totalBytes];
        ByteBuffer buf = ByteBuffer.wrap(out).order(ByteOrder.LITTLE_ENDIAN);
        buf.put("RIFF".getBytes(StandardCharsets.US_ASCII));
        buf.putInt(totalBytes - 8);
        buf.put("WAVE".getBytes(StandardCharsets.US_ASCII));
        buf.put("fmt ".getBytes(StandardCharsets.US_ASCII));
        buf.putInt(16);
        buf.putShort((short) 1);
        buf.putShort((short) 2);
        buf.putInt(sampleRate);
        buf.putInt(sampleRate * 4);
        buf.putShort((short) 4);
        buf.putShort((short) 16);
        buf.put("data".getBytes(StandardCharsets.US_ASCII));
        buf.putInt(dataBytes);
        for (short s : interleavedStereo) {
            buf.putShort(s);
        }
        return out;
    }

    // -------------------------------------------------------------------------
    // 5. CompanionVoiceManager Barge-In Latency (< 25 ms)
    // -------------------------------------------------------------------------

    @Test
    void companionVoiceManagerBargeInLatencyIsStrictlyUnder25Ms() throws Exception {
        CompanionVoiceManager mgr = CompanionVoiceManager.getInstance();
        LatencyRecordingSink sink = new LatencyRecordingSink();
        mgr.setPlaybackSink(sink);

        AtomicLong fakeClock = new AtomicLong(100_000L);
        mgr.setClockForTests(fakeClock::get);

        UUID companionId = UUID.randomUUID();
        UUID speakerId = UUID.randomUUID();
        byte[] speechWav = buildTwoSyllableSpeechWav16k();
        short[] strongFrame = sineWave(48_000, 20, 360.0, 3_200.0);

        // Background lip-sync reader creating realistic concurrent read traffic during barge-in.
        AtomicBoolean keepReading = new AtomicBoolean(true);
        AtomicReference<Throwable> readerError = new AtomicReference<>();
        Thread bgReader = new Thread(() -> {
            try {
                while (keepReading.get()) {
                    float amp = mgr.getSmoothedSpeakingAmplitude(companionId);
                    if (!Float.isFinite(amp) || amp < 0.0f || amp > 1.0f) {
                        throw new AssertionError("Invalid smoothed amplitude during barge-in: " + amp);
                    }
                }
            } catch (Throwable t) {
                readerError.set(t);
            }
        }, "bargein-amp-reader");
        bgReader.start();

        try {
            int minFrames = mgr.getUtteranceBuffer().getBargeInMinFrames();
            long graceMs = mgr.getBargeInGraceMs();
            int warmupRuns = 5;
            int measuredRuns = 20;
            List<Double> vadBargeInLatenciesMs = new ArrayList<>(measuredRuns);
            List<Double> directStopLatenciesMs = new ArrayList<>(measuredRuns);

            for (int iter = 0; iter < warmupRuns + measuredRuns; iter++) {
                long startMs = fakeClock.addAndGet(5_000L);
                mgr.getUtteranceBuffer().removePlayer(speakerId);
                sink.lastStopNanoTime.remove(companionId);

                JsonObject speakRes = mgr.speakWavOrPcm(companionId, speechWav, "wav", "barge-iter-" + iter, false);
                Assertions.assertTrue(speakRes.get("ok").getAsBoolean());
                Assertions.assertTrue(mgr.isSpeaking(companionId));

                // Advance safely past opening barge-in grace window.
                long t = startMs + graceMs + 50L;
                fakeClock.set(t);

                // Feed (minFrames - 1) strong frames: barge-in must not fire prematurely.
                for (int f = 0; f < minFrames - 1; f++) {
                    fakeClock.set(t);
                    mgr.getUtteranceBuffer().pushFrame(speakerId, "Tester", strongFrame, false, List.of(companionId), t);
                    t += 20L;
                }
                Assertions.assertTrue(mgr.isSpeaking(companionId), "Barge-in fired before minFrames threshold");

                // Measure wall-clock latency of the triggering threshold frame -> sink.stopCompanion + state flip.
                fakeClock.set(t);
                long t0 = System.nanoTime();
                mgr.getUtteranceBuffer().pushFrame(speakerId, "Tester", strongFrame, false, List.of(companionId), t);
                long t1 = System.nanoTime();

                Long stopNs = sink.lastStopNanoTime.get(companionId);
                Assertions.assertNotNull(stopNs, "Sink.stopCompanion must be invoked on barge-in");
                Assertions.assertFalse(mgr.isSpeaking(companionId), "Companion must stop speaking on barge-in");
                Assertions.assertEquals(0.0f, mgr.getSmoothedSpeakingAmplitude(companionId), 1e-6f);

                double vadLatencyMs = (t1 - t0) / 1_000_000.0;
                double sinkCallbackLatencyMs = (stopNs - t0) / 1_000_000.0;
                if (iter >= warmupRuns) {
                    vadBargeInLatenciesMs.add(vadLatencyMs);
                    Assertions.assertTrue(sinkCallbackLatencyMs < MAX_BARGE_IN_LATENCY_MS,
                            "VAD barge-in sink callback latency " + sinkCallbackLatencyMs + " ms >= 25 ms");
                    Assertions.assertTrue(vadLatencyMs < MAX_BARGE_IN_LATENCY_MS,
                            "VAD barge-in total latency " + vadLatencyMs + " ms >= 25 ms");
                }

                // Also measure explicit stopSpeaking latency (even inside opening grace window).
                long startMs2 = fakeClock.addAndGet(5_000L);
                sink.lastStopNanoTime.remove(companionId);
                Assertions.assertTrue(mgr.speakWavOrPcm(companionId, speechWav, "wav", "explicit-" + iter, false)
                        .get("ok").getAsBoolean());
                fakeClock.set(startMs2 + 30L); // still inside opening grace window
                long d0 = System.nanoTime();
                mgr.stopSpeaking(companionId);
                long d1 = System.nanoTime();

                Assertions.assertFalse(mgr.isSpeaking(companionId));
                Assertions.assertNotNull(sink.lastStopNanoTime.get(companionId));
                double stopLatencyMs = (d1 - d0) / 1_000_000.0;
                if (iter >= warmupRuns) {
                    directStopLatenciesMs.add(stopLatencyMs);
                    Assertions.assertTrue(stopLatencyMs < MAX_BARGE_IN_LATENCY_MS,
                            "Explicit stopSpeaking latency " + stopLatencyMs + " ms >= 25 ms");
                }
            }

            Collections.sort(vadBargeInLatenciesMs);
            Collections.sort(directStopLatenciesMs);
            double vadP95 = vadBargeInLatenciesMs.get((int) Math.floor(0.95 * (vadBargeInLatenciesMs.size() - 1)));
            double stopP95 = directStopLatenciesMs.get((int) Math.floor(0.95 * (directStopLatenciesMs.size() - 1)));
            Assertions.assertTrue(vadP95 < MAX_BARGE_IN_LATENCY_MS, "VAD barge-in p95=" + vadP95 + " ms");
            Assertions.assertTrue(stopP95 < MAX_BARGE_IN_LATENCY_MS, "Explicit stop p95=" + stopP95 + " ms");

            // Guard verification: opening grace window protects speech from passive barge-in.
            long gStart = fakeClock.addAndGet(5_000L);
            mgr.getUtteranceBuffer().removePlayer(speakerId);
            Assertions.assertTrue(mgr.speakWavOrPcm(companionId, speechWav, "wav", "grace-check", false)
                    .get("ok").getAsBoolean());
            fakeClock.set(gStart + Math.max(1L, graceMs / 2));
            mgr.handleSpeechOnset(speakerId, List.of(companionId));
            Assertions.assertTrue(mgr.isSpeaking(companionId),
                    "Passive barge-in within opening grace window must not interrupt");
        } finally {
            keepReading.set(false);
            bgReader.join(3_000L);
        }
        Assertions.assertNull(readerError.get(), "Background reader failed: " + readerError.get());
    }

    // -------------------------------------------------------------------------
    // 6. CompanionVoiceManager.getSmoothedSpeakingAmplitude Bounds & Concurrency
    // -------------------------------------------------------------------------

    @Test
    void smoothedSpeakingAmplitudeBoundsLifecycleAndMultiThreadConcurrencySafety() throws Exception {
        CompanionVoiceManager mgr = CompanionVoiceManager.getInstance();
        LatencyRecordingSink sink = new LatencyRecordingSink();
        mgr.setPlaybackSink(sink);

        AtomicLong fakeClock = new AtomicLong(50_000L);
        mgr.setClockForTests(fakeClock::get);

        // Null & idle companions always return exact 0.0f.
        Assertions.assertEquals(0.0f, mgr.getSmoothedSpeakingAmplitude(null), 1e-6f);
        UUID idleId = UUID.randomUUID();
        Assertions.assertEquals(0.0f, mgr.getSmoothedSpeakingAmplitude(idleId), 1e-6f);

        // Exhaustive pure-math smoother bounds matrix over adversarial & non-finite inputs.
        float[] testVals = {
                Float.NaN, Float.NEGATIVE_INFINITY, Float.POSITIVE_INFINITY,
                -10.0f, -0.001f, 0.0f, 0.004f, 0.25f, 0.5f, 0.999f, 1.0f, 2.5f
        };
        long[] testDts = {-50L, 0L, 1L, 10L, 20L, 50L, 200L, 10_000L};
        for (float prev : testVals) {
            for (float target : testVals) {
                for (long dt : testDts) {
                    float out = CompanionVoiceManager.smoothSpeakingAmplitude(prev, target, dt);
                    Assertions.assertTrue(Float.isFinite(out) && out >= 0.0f && out <= 1.0f,
                            "smoothSpeakingAmplitude out of [0,1]: prev=" + prev
                                    + " target=" + target + " dt=" + dt + " -> " + out);
                }
            }
        }
        // Asymmetric attack faster than release.
        float attack20 = CompanionVoiceManager.smoothSpeakingAmplitude(0.0f, 1.0f, 20L);
        float releaseDrop20 = 1.0f - CompanionVoiceManager.smoothSpeakingAmplitude(1.0f, 0.0f, 20L);
        Assertions.assertTrue(attack20 > releaseDrop20,
                "Expected faster attack (" + attack20 + ") than release (" + releaseDrop20 + ") over 20 ms");

        // Single-companion waveform envelope sweep: onset -> peak -> pause -> re-attack -> tail expiry.
        UUID singleComp = UUID.randomUUID();
        byte[] speechWav = buildTwoSyllableSpeechWav16k();
        Assertions.assertTrue(mgr.speakWavOrPcm(singleComp, speechWav, "wav", "envelope-sweep", false)
                .get("ok").getAsBoolean());

        float atZero1 = mgr.getSmoothedSpeakingAmplitude(singleComp);
        float atZero2 = mgr.getSmoothedSpeakingAmplitude(singleComp);
        Assertions.assertEquals(atZero1, atZero2, 1e-5f, "Same-timestamp reads must be idempotent");

        float maxSpeechAmp = 0.0f;
        float minPauseAmp = 1.0f;
        for (int ms = 0; ms <= 1_200; ms += 20) {
            fakeClock.set(50_000L + ms);
            float v = mgr.getSmoothedSpeakingAmplitude(singleComp);
            Assertions.assertTrue(Float.isFinite(v) && v >= 0.0f && v <= 1.0f,
                    "Out-of-bounds smoothed amplitude at +" + ms + " ms: " + v);
            if (ms >= 100 && ms <= 300) {
                maxSpeechAmp = Math.max(maxSpeechAmp, v);
            }
            if (ms >= 550 && ms <= 720) {
                minPauseAmp = Math.min(minPauseAmp, v);
            }
        }
        Assertions.assertTrue(maxSpeechAmp >= 0.45f, "Expected strong speech envelope peak, got " + maxSpeechAmp);
        Assertions.assertTrue(minPauseAmp < 0.15f, "Expected pause decay below 0.15, got " + minPauseAmp);

        // Post-envelope tail expiry settles to exact 0.0f.
        fakeClock.set(60_000L);
        Assertions.assertEquals(0.0f, mgr.getSmoothedSpeakingAmplitude(singleComp), 1e-6f);
        mgr.stopAll();

        // Multi-thread high-contention concurrency stress test across 4 companions, 6 readers + 2 writers.
        UUID[] companions = {UUID.randomUUID(), UUID.randomUUID(), UUID.randomUUID(), UUID.randomUUID()};
        UUID speaker = UUID.randomUUID();
        int readerThreads = 6;
        int writerThreads = 2;
        int readsPerThread = 5_000;
        int writesPerThread = 80;

        CountDownLatch startGate = new CountDownLatch(1);
        CountDownLatch writersDone = new CountDownLatch(writerThreads);
        List<Throwable> errors = new CopyOnWriteArrayList<>();
        AtomicLong totalReads = new AtomicLong();
        List<Thread> threads = new ArrayList<>(readerThreads + writerThreads);

        for (int r = 0; r < readerThreads; r++) {
            final int readerIdx = r;
            Thread t = new Thread(() -> {
                try {
                    startGate.await(5, TimeUnit.SECONDS);
                    SplittableRandom localRng = new SplittableRandom(1_000L + readerIdx);
                    for (int i = 0; i < readsPerThread || writersDone.getCount() > 0; i++) {
                        UUID cid = companions[localRng.nextInt(companions.length)];
                        float smoothed = mgr.getSmoothedSpeakingAmplitude(cid);
                        if (!Float.isFinite(smoothed) || smoothed < 0.0f || smoothed > 1.0f) {
                            throw new AssertionError("Invalid smoothed amplitude: " + smoothed);
                        }
                        float raw = mgr.getCurrentPlaybackAmplitude(cid);
                        if (!Float.isFinite(raw) || (raw != -1.0f && (raw < 0.0f || raw > 1.0f))) {
                            throw new AssertionError("Invalid playback amplitude: " + raw);
                        }
                        totalReads.incrementAndGet();
                        if (i > readsPerThread * 4) {
                            break;
                        }
                    }
                } catch (Throwable ex) {
                    errors.add(ex);
                }
            }, "amp-stress-reader-" + r);
            threads.add(t);
        }

        for (int w = 0; w < writerThreads; w++) {
            final int writerIdx = w;
            Thread t = new Thread(() -> {
                try {
                    startGate.await(5, TimeUnit.SECONDS);
                    SplittableRandom localRng = new SplittableRandom(2_000L + writerIdx);
                    for (int i = 0; i < writesPerThread; i++) {
                        UUID cid = companions[(writerIdx * 2 + (i % 2)) % companions.length];
                        fakeClock.addAndGet(15L);
                        int op = localRng.nextInt(5);
                        switch (op) {
                            case 0 -> mgr.speakWavOrPcm(cid, speechWav, "wav", "stress-" + i, false);
                            case 1 -> mgr.speakWavOrPcm(cid, speechWav, "wav", "interrupt-" + i, true);
                            case 2 -> mgr.stopSpeaking(cid);
                            case 3 -> {
                                fakeClock.addAndGet(800L);
                                mgr.handleSpeechOnset(speaker, List.of(cid));
                            }
                            default -> sink.finish(cid);
                        }
                    }
                } catch (Throwable ex) {
                    errors.add(ex);
                } finally {
                    writersDone.countDown();
                }
            }, "amp-stress-writer-" + w);
            threads.add(t);
        }

        for (Thread t : threads) {
            t.start();
        }
        startGate.countDown();
        for (Thread t : threads) {
            t.join(10_000L);
            Assertions.assertFalse(t.isAlive(), "Thread deadlocked/stalled: " + t.getName());
        }

        Assertions.assertTrue(errors.isEmpty(), "Concurrency stress errors: " + errors);
        Assertions.assertTrue(totalReads.get() >= (long) readerThreads * readsPerThread,
                "Expected full concurrent read count, got " + totalReads.get());

        // Clean shutdown resets every companion to exact 0.0f.
        mgr.stopAll();
        for (UUID cid : companions) {
            Assertions.assertFalse(mgr.isSpeaking(cid));
            Assertions.assertEquals(0.0f, mgr.getSmoothedSpeakingAmplitude(cid), 1e-6f);
        }
    }

    // -------------------------------------------------------------------------
    // 7. CompanionChatRouter OP-Only Enforcement & Routing Compatibility
    // -------------------------------------------------------------------------

    @Test
    void companionChatRouterEnforcesOpOnlyPolicyAndPreservesRoutingContracts() throws Exception {
        // 1. Default strict OP-only policy invariant and full 8-entry truth table.
        Assertions.assertTrue(OalgoMindConfig.DEFAULT_COMPANION_OP_ONLY);
        Assertions.assertTrue(CompanionManager.isOpOnly());
        // Multiplayer (isSingleplayer=false) + opOnly=true: ONLY OPs allowed.
        Assertions.assertFalse(CompanionManager.canListenTo(false, false, true));
        Assertions.assertTrue(CompanionManager.canListenTo(false, true, true));
        // Multiplayer + opOnly=false: both allowed.
        Assertions.assertTrue(CompanionManager.canListenTo(false, false, false));
        Assertions.assertTrue(CompanionManager.canListenTo(false, true, false));
        // Singleplayer: always allowed.
        Assertions.assertTrue(CompanionManager.canListenTo(true, false, true));
        Assertions.assertTrue(CompanionManager.canListenTo(true, true, true));
        Assertions.assertTrue(CompanionManager.canListenTo(true, false, false));
        Assertions.assertTrue(CompanionManager.canListenTo(true, true, false));
        Assertions.assertTrue(CompanionManager.isAuthorizedForAi(null));

        // 2. Live runtime OP-only gate on CompanionChatRouter.handleOrder with ServerPlayer stubs.
        StubServerPlayer nonOpPlayer = newStubPlayer(false);
        StubServerPlayer opPlayer = newStubPlayer(true);
        StubCompanion companion = allocateStub(StubCompanion.class);

        CompanionManager.setOpOnly(true);
        Assertions.assertFalse(CompanionManager.isOp(nonOpPlayer));
        Assertions.assertTrue(CompanionManager.isOp(opPlayer));
        Assertions.assertFalse(CompanionManager.isAuthorizedForAi(nonOpPlayer));
        Assertions.assertTrue(CompanionManager.isAuthorizedForAi(opPlayer));
        Assertions.assertFalse(CompanionManager.canControl(nonOpPlayer, companion));
        Assertions.assertTrue(CompanionManager.canControl(opPlayer, companion));

        List<String> publishedTopics = new CopyOnWriteArrayList<>();
        CompanionChatRouter.setEventSink((topic, payload) -> publishedTopics.add(topic));

        String[] attemptedOrders = {
                "follow me",
                "@kaira seguimi",
                "@ai scava 16 ferro",
                "stop",
                "mute"
        };
        for (String order : attemptedOrders) {
            JsonObject denied = CompanionChatRouter.handleOrder(companion, nonOpPlayer, order);
            Assertions.assertFalse(denied.get("ok").getAsBoolean(),
                    "Non-OP player must be denied for order: " + order);
            Assertions.assertEquals("OP_REQUIRED", denied.get("code").getAsString(),
                    "Expected OP_REQUIRED error code for non-OP order: " + order);
        }
        Assertions.assertTrue(publishedTopics.isEmpty(),
                "Denied non-OP orders must never publish companion.chat events");
        Assertions.assertEquals(0, CompanionChatRouter.pendingFallbackCount(),
                "Denied non-OP orders must never enqueue pending hybrid fallbacks");

        // Null / blank order safety guards.
        Assertions.assertFalse(CompanionChatRouter.handleOrder(null, opPlayer, "follow").get("ok").getAsBoolean());
        Assertions.assertFalse(CompanionChatRouter.handleOrder(companion, nonOpPlayer, "   ").get("ok").getAsBoolean());
        Assertions.assertFalse(CompanionChatRouter.handleOrder(companion, null, null).get("ok").getAsBoolean());

        // Dynamic toggle: opOnly=false authorizes non-OP, re-enabling opOnly=true immediately re-blocks.
        CompanionManager.setOpOnly(false);
        Assertions.assertTrue(CompanionManager.isAuthorizedForAi(nonOpPlayer));
        CompanionManager.setOpOnly(true);
        Assertions.assertFalse(CompanionManager.isAuthorizedForAi(nonOpPlayer));
        JsonObject reBlocked = CompanionChatRouter.handleOrder(companion, nonOpPlayer, "status");
        Assertions.assertFalse(reBlocked.get("ok").getAsBoolean());
        Assertions.assertEquals("OP_REQUIRED", reBlocked.get("code").getAsString());

        // 3. Bilingual hot chat routing, mention extraction, and grace-window contracts
        //    (verifies compatibility with Wave 17 Track 3 zero-alloc chat routing optimizations).
        Assertions.assertEquals("kaira", CompanionChatRouter.extractMention("@kaira seguimi"));
        Assertions.assertEquals("ai", CompanionChatRouter.extractMention("hey @ai mine 8 iron"));
        Assertions.assertEquals("", CompanionChatRouter.extractMention("plain proximity chat"));
        Assertions.assertEquals("seguimi subito", CompanionChatRouter.stripMentions("  @kaira   seguimi   subito "));

        ParsedIntent itMine = CompanionChatRouter.parseIntent("@kaira scava 12 ferro");
        Assertions.assertEquals(Intent.MINE, itMine.intent());
        Assertions.assertEquals("kaira", itMine.mention());
        Assertions.assertEquals("it", itMine.language());
        Assertions.assertEquals(12, itMine.count());

        ParsedIntent enFollow = CompanionChatRouter.parseIntent("@ai follow me");
        Assertions.assertEquals(Intent.FOLLOW, enFollow.intent());
        Assertions.assertEquals("ai", enFollow.mention());
        Assertions.assertEquals("en", enFollow.language());

        Assertions.assertEquals(Intent.STOP, CompanionChatRouter.parseIntent("basta!").intent());
        Assertions.assertEquals(Intent.MUTE, CompanionChatRouter.parseIntent("zitto").intent());
        Assertions.assertEquals(Intent.UNMUTE, CompanionChatRouter.parseIntent("unmute").intent());
        Assertions.assertEquals(Intent.UNKNOWN, CompanionChatRouter.parseIntent("").intent());
        Assertions.assertEquals(Intent.UNKNOWN, CompanionChatRouter.parseIntent(null).intent());

        CompanionChatRouter.setExternalReplyGraceMs(-100L);
        Assertions.assertEquals(0L, CompanionChatRouter.getExternalReplyGraceMs());
        CompanionChatRouter.setExternalReplyGraceMs(999_999L);
        Assertions.assertEquals(30_000L, CompanionChatRouter.getExternalReplyGraceMs());
        CompanionChatRouter.setExternalReplyGraceMs(CompanionChatRouter.DEFAULT_EXTERNAL_REPLY_GRACE_MS);
        Assertions.assertEquals(CompanionChatRouter.DEFAULT_EXTERNAL_REPLY_GRACE_MS,
                CompanionChatRouter.getExternalReplyGraceMs());
        CompanionChatRouter.notifyExternalReply(null);
        CompanionChatRouter.notifyExternalReply(UUID.randomUUID());
        Assertions.assertEquals(0, CompanionChatRouter.tickPendingFallbacks(System.currentTimeMillis()));

        // 4. Compiled bytecode invariants: OP-only gate retained in both CompanionChatRouter and
        //    OalgoMindVoicechatPlugin (read as raw class bytes so optional SVC API is never linked),
        //    and pure voice classes stay free of SVC/client bytecode leaks.
        assertClassResourceBytecodeContains(
                "com/oalgocraft/mind/companion/ai/CompanionChatRouter.class", "isAuthorizedForAi");
        assertClassResourceBytecodeContains(
                "com/oalgocraft/mind/companion/voice/OalgoMindVoicechatPlugin.class", "isAuthorizedForAi");

        Class<?>[] pureVoiceClasses = {
                VoiceAudioDsp.class,
                PcmWavCodec.class,
                CompanionVoiceManager.class,
                VoiceUtteranceBuffer.class
        };
        for (Class<?> cls : pureVoiceClasses) {
            String bytecode = readClassResourceBytecodeLatin1(cls.getName().replace('.', '/') + ".class");
            Assertions.assertFalse(bytecode.contains("de/maxhenkel/voicechat"),
                    "VoiceChat bytecode leak in " + cls.getName());
            Assertions.assertFalse(bytecode.contains("net/minecraft/client"),
                    "Client-only Minecraft bytecode leak in " + cls.getName());
        }
    }

    private static void assertClassResourceBytecodeContains(String resource, String expectedSymbol) throws Exception {
        String raw = readClassResourceBytecodeLatin1(resource);
        Assertions.assertTrue(raw.contains(expectedSymbol),
                "Expected bytecode reference '" + expectedSymbol + "' in " + resource);
    }

    private static String readClassResourceBytecodeLatin1(String resource) throws Exception {
        try (InputStream in = CompanionVoiceManager.class.getClassLoader().getResourceAsStream(resource)) {
            Assertions.assertNotNull(in, "Missing compiled class: " + resource);
            return new String(in.readAllBytes(), StandardCharsets.ISO_8859_1);
        }
    }
}
