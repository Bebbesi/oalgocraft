package com.oalgocraft.mind;

import com.oalgocraft.mind.companion.voice.PcmWavCodec;
import com.oalgocraft.mind.companion.voice.VoiceAudioDsp;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.lang.management.ManagementFactory;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.SplittableRandom;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Unit tests for Wave 17 voice DSP &amp; WAV codec optimizations:
 * zero-alloc reusable-buffer APIs, fused single-pass mastering allocation cut (&gt;75%),
 * gentle presence-warmth EQ clarity, exact Catmull-Rom 2x/3x parity, streaming WAV I/O,
 * ultra-short clip boundary safety, and multi-thread ThreadLocal scratch isolation.
 */
class VoiceAudioDspOptTest {

    private static short[] sineWave(int sampleRate, int durationMs, double freqHz, double amplitude) {
        int count = (sampleRate * durationMs) / 1000;
        short[] samples = new short[count];
        for (int i = 0; i < count; i++) {
            samples[i] = (short) Math.round(Math.sin(2.0 * Math.PI * freqHz * i / sampleRate) * amplitude);
        }
        return samples;
    }

    private static short[] buildBenchmarkSpeech(int sampleRate, int durationMs) {
        int total = (sampleRate * durationMs) / 1000;
        short[] pcm = new short[total];
        int lead = (sampleRate * 200) / 1000;
        int trail = (sampleRate * 200) / 1000;
        for (int i = 0; i < total; i++) {
            double val = 2200.0;
            if (i >= lead && i < total - trail) {
                double t = i / (double) sampleRate;
                double env = 0.55 + 0.45 * Math.sin(2.0 * Math.PI * 3.5 * t);
                double speech = (Math.sin(2.0 * Math.PI * 220.0 * t) * 0.50
                        + Math.sin(2.0 * Math.PI * 660.0 * t) * 0.30
                        + Math.sin(2.0 * Math.PI * 1540.0 * t) * 0.20) * 1800.0 * env;
                double rumble = Math.sin(2.0 * Math.PI * 25.0 * t) * 900.0;
                val += speech + rumble;
                if (i % 7000 == 0) {
                    val += 14000.0;
                }
            }
            pcm[i] = (short) Math.max(Short.MIN_VALUE, Math.min(Short.MAX_VALUE, Math.round(val)));
        }
        return pcm;
    }

    private static short[] referenceCatmullRomUpsample(short[] samples, int srcRate, int dstRate) {
        int outLen = (int) Math.max(1L, Math.round(((double) samples.length * dstRate) / srcRate));
        short[] out = new short[outLen];
        if (samples.length == 1) {
            Arrays.fill(out, samples[0]);
            return out;
        }
        double ratio = (double) srcRate / dstRate;
        int lastIdx = samples.length - 1;
        for (int i = 0; i < outLen; i++) {
            double srcPos = i * ratio;
            int idx = (int) Math.floor(srcPos);
            if (idx >= lastIdx) {
                out[i] = samples[lastIdx];
                continue;
            }
            double t = srcPos - idx;
            double y0 = samples[idx > 0 ? idx - 1 : 0];
            double y1 = samples[idx];
            double y2 = samples[idx + 1];
            double y3 = samples[idx + 2 <= lastIdx ? idx + 2 : lastIdx];
            double t2 = t * t;
            double t3 = t2 * t;
            double v = 0.5 * ((2.0 * y1)
                    + (-y0 + y2) * t
                    + (2.0 * y0 - 5.0 * y1 + 4.0 * y2 - y3) * t2
                    + (-y0 + 3.0 * y1 - 3.0 * y2 + y3) * t3);
            out[i] = (short) Math.max(Short.MIN_VALUE, Math.min(Short.MAX_VALUE, Math.round(v)));
        }
        return out;
    }

    private static final com.sun.management.ThreadMXBean THREAD_MX = resolveThreadMx();

    private static com.sun.management.ThreadMXBean resolveThreadMx() {
        java.lang.management.ThreadMXBean base = ManagementFactory.getThreadMXBean();
        if (base instanceof com.sun.management.ThreadMXBean sun && sun.isThreadAllocatedMemorySupported()) {
            if (!sun.isThreadAllocatedMemoryEnabled()) {
                sun.setThreadAllocatedMemoryEnabled(true);
            }
            return sun;
        }
        return null;
    }

    private static long currentThreadAllocatedBytes() {
        return (THREAD_MX != null) ? THREAD_MX.getCurrentThreadAllocatedBytes() : -1L;
    }

    @Test
    void catmullRomFastPathsMatchReferenceAcrossEdgeLengthsAndOffsets() {
        SplittableRandom rng = new SplittableRandom(0xC0FFEE_17L);
        int[] lengths = {1, 2, 3, 4, 5, 17, 257};
        int[][] pairs = {
                {24_000, 48_000}, // exact 2x integer kernel
                {16_000, 48_000}, // exact 3x Q32 kernel
                {8_000, 48_000},  // exact 6x polyphase kernel
                {22_050, 48_000}, // fractional general kernel
                {44_100, 48_000}  // fractional general kernel
        };

        for (int[] pair : pairs) {
            int srcRate = pair[0];
            int dstRate = pair[1];
            for (int len : lengths) {
                short[] src = new short[len];
                for (int i = 0; i < len; i++) {
                    src[i] = (short) rng.nextInt(Short.MIN_VALUE, Short.MAX_VALUE + 1);
                }
                short[] expected = referenceCatmullRomUpsample(src, srcRate, dstRate);
                short[] actual = VoiceAudioDsp.resampleCubic(src, srcRate, dstRate);
                Assertions.assertEquals(expected.length, actual.length);

                int tol = (dstRate % srcRate == 0 && dstRate / srcRate <= 3) ? 0 : 1;
                for (int i = 0; i < actual.length; i++) {
                    int diff = Math.abs((int) actual[i] - (int) expected[i]);
                    Assertions.assertTrue(diff <= tol,
                            "Mismatch at " + srcRate + "->" + dstRate + " len=" + len + " idx=" + i
                                    + ": actual=" + actual[i] + " expected=" + expected[i]);
                }

                // Non-zero srcOffset / dstOffset into reusable buffer must be bit-identical.
                short[] paddedSrc = new short[len + 13];
                System.arraycopy(src, 0, paddedSrc, 7, len);
                short[] dstBuf = new short[actual.length + 19];
                Arrays.fill(dstBuf, (short) 12345);
                int written = VoiceAudioDsp.resampleCubicInto(paddedSrc, 7, len, srcRate, dstRate, dstBuf, 9);
                Assertions.assertEquals(actual.length, written);
                Assertions.assertEquals((short) 12345, dstBuf[8]);
                Assertions.assertEquals((short) 12345, dstBuf[9 + written]);
                Assertions.assertArrayEquals(actual, Arrays.copyOfRange(dstBuf, 9, 9 + written));
            }
        }

        // Ultra-short integer downsampling (< factor samples) must not throw.
        short[] one48 = {9_000};
        short[] two48 = {9_000, -3_000};
        Assertions.assertArrayEquals(new short[]{9_000}, VoiceAudioDsp.resampleCubic(one48, 48_000, 16_000));
        Assertions.assertArrayEquals(new short[]{3_000}, VoiceAudioDsp.resampleCubic(two48, 48_000, 16_000));
        Assertions.assertArrayEquals(new short[]{9_000}, VoiceAudioDsp.resampleCubic(one48, 48_000, 24_000));
    }

    @Test
    void fusedMasteringCutsAllocationsOver75PercentAndReusableApisAllocateZeroBytes() {
        short[] pcm24k = buildBenchmarkSpeech(24_000, 2_000);
        short[] pcm16k = buildBenchmarkSpeech(16_000, 2_000);
        short[] pcm48k = buildBenchmarkSpeech(48_000, 2_000);
        byte[] wav24k = PcmWavCodec.encodeWavMono16(pcm24k, 24_000);
        byte[] wav16k = PcmWavCodec.encodeWavMono16(pcm16k, 16_000);
        byte[] raw24k = PcmWavCodec.pcm16ToLittleEndianBytes(pcm24k);

        short[] reusableOut = new short[96_000];
        float[] reusableEnv = new float[64];
        byte[] reusableWav = new byte[PcmWavCodec.WAV_HEADER_BYTES + pcm48k.length * 2];

        // Warm up JIT & thread-local scratch before measuring allocations.
        short[] refMaster = VoiceAudioDsp.masterForPlayback(pcm48k, 1.0f);
        for (int i = 0; i < 40; i++) {
            VoiceAudioDsp.masterForPlayback(pcm48k, 1.0f);
            VoiceAudioDsp.masterForPlaybackInto(pcm48k, 1.0f, reusableOut);
            VoiceAudioDsp.resampleCubicInto(pcm24k, 0, pcm24k.length, 24_000, 48_000, reusableOut, 0);
            VoiceAudioDsp.resampleCubicInto(pcm16k, 0, pcm16k.length, 16_000, 48_000, reusableOut, 0);
            VoiceAudioDsp.extractAmplitudeEnvelopeInto(refMaster, 0, refMaster.length, 50, reusableEnv, 0);
            PcmWavCodec.encodeWavMono16Into(pcm24k, 0, pcm24k.length, 24_000, reusableWav, 0);
            PcmWavCodec.decodeWavInto(wav24k, reusableOut, 0);
            PcmWavCodec.decodeToMono48kInto(wav24k, "wav", reusableOut, 0);
            PcmWavCodec.decodeToMono48kInto(raw24k, "pcm16_24k", reusableOut, 0);
            PcmWavCodec.mono48kToWav16kInto(pcm48k, 0, pcm48k.length, reusableWav, 0);
        }

        // Bit-parity between allocating and reusable-buffer mastering (including in-place!).
        int masteredLen = VoiceAudioDsp.masterForPlaybackInto(pcm48k, 1.0f, reusableOut);
        Assertions.assertEquals(refMaster.length, masteredLen);
        Assertions.assertArrayEquals(refMaster, Arrays.copyOf(reusableOut, masteredLen));

        short[] inPlace = Arrays.copyOf(pcm48k, pcm48k.length);
        int inPlaceLen = VoiceAudioDsp.masterForPlaybackInto(inPlace, 1.0f, inPlace);
        Assertions.assertEquals(refMaster.length, inPlaceLen);
        Assertions.assertArrayEquals(refMaster, Arrays.copyOf(inPlace, inPlaceLen));

        // Bit-parity for decodeToMono48kInto on WAV and raw 16k/24k.
        int n24 = PcmWavCodec.decodeToMono48kInto(wav24k, "wav", reusableOut, 0);
        Assertions.assertArrayEquals(VoiceAudioDsp.resampleCubic(pcm24k, 24_000, 48_000),
                Arrays.copyOf(reusableOut, n24));
        int n16 = PcmWavCodec.decodeToMono48kInto(wav16k, "wav", reusableOut, 0);
        Assertions.assertArrayEquals(VoiceAudioDsp.resampleCubic(pcm16k, 16_000, 48_000),
                Arrays.copyOf(reusableOut, n16));

        long probe = currentThreadAllocatedBytes();
        if (probe >= 0L) {
            // Warm up ThreadMXBean measurement call itself.
            for (int i = 0; i < 10; i++) {
                probe += currentThreadAllocatedBytes();
            }

            final int iters = 30;
            final int[] sink = new int[1];

            // 1. masterForPlayback(pcm48k) must allocate <= 25% of Wave 6 baseline (678,784 B -> >75% cut!).
            long masterAllocPerOp = minAllocPerOp(3, iters, () -> {
                short[] m = VoiceAudioDsp.masterForPlayback(pcm48k, 1.0f);
                sink[0] += m[m.length / 2];
            });
            long wave6BaselineBytes = 678_784L;
            Assertions.assertTrue(masterAllocPerOp <= wave6BaselineBytes / 4,
                    "Expected >75% alloc cut vs Wave 6 baseline (" + wave6BaselineBytes
                            + " B), got " + masterAllocPerOp + " B/op (sink=" + sink[0] + ")");

            // 2. Zero-alloc reusable-buffer resampleCubicInto (24k->48k & 16k->48k).
            long resampleIntoAlloc = minAllocPerOp(3, iters, () -> {
                sink[0] += VoiceAudioDsp.resampleCubicInto(pcm24k, 0, pcm24k.length, 24_000, 48_000, reusableOut, 0);
                sink[0] += VoiceAudioDsp.resampleCubicInto(pcm16k, 0, pcm16k.length, 16_000, 48_000, reusableOut, 0);
            });
            Assertions.assertEquals(0L, resampleIntoAlloc,
                    "resampleCubicInto must allocate 0 B/op, got " + resampleIntoAlloc + " (sink=" + sink[0] + ")");

            // 3. Zero-alloc reusable-buffer masterForPlaybackInto.
            long masterIntoAlloc = minAllocPerOp(3, iters, () -> {
                sink[0] += VoiceAudioDsp.masterForPlaybackInto(pcm48k, 1.0f, reusableOut);
            });
            Assertions.assertEquals(0L, masterIntoAlloc,
                    "masterForPlaybackInto must allocate 0 B/op, got " + masterIntoAlloc + " (sink=" + sink[0] + ")");

            // 4. Zero-alloc reusable-buffer extractAmplitudeEnvelopeInto.
            long envIntoAlloc = minAllocPerOp(3, iters, () -> {
                sink[0] += VoiceAudioDsp.extractAmplitudeEnvelopeInto(refMaster, 0, refMaster.length, 50, reusableEnv, 0);
            });
            Assertions.assertEquals(0L, envIntoAlloc,
                    "extractAmplitudeEnvelopeInto must allocate 0 B/op, got " + envIntoAlloc + " (sink=" + sink[0] + ")");

            // 5. Zero-alloc reusable-buffer PcmWavCodec streaming/into methods.
            long codecIntoAlloc = minAllocPerOp(3, iters, () -> {
                sink[0] += PcmWavCodec.mono48kToWav16kInto(pcm48k, 0, pcm48k.length, reusableWav, 0);
                sink[0] += PcmWavCodec.decodeToMono48kInto(raw24k, "pcm16_24k", reusableOut, 0);
                sink[0] += PcmWavCodec.decodeToMono48kInto(wav24k, "wav", reusableOut, 0);
                sink[0] += PcmWavCodec.encodeWavMono16Into(pcm24k, 0, pcm24k.length, 24_000, reusableWav, 0);
                sink[0] += PcmWavCodec.decodeWavInto(wav24k, reusableOut, 0);
            });
            Assertions.assertEquals(0L, codecIntoAlloc,
                    "PcmWavCodec *Into reusable-buffer methods must allocate 0 B/op (got "
                            + codecIntoAlloc + " B/op, sink=" + sink[0] + ")");
        }
    }

    private static long minAllocPerOp(int trials, int iters, Runnable op) {
        long best = Long.MAX_VALUE;
        for (int t = 0; t < trials; t++) {
            long before = currentThreadAllocatedBytes();
            for (int i = 0; i < iters; i++) {
                op.run();
            }
            long delta = currentThreadAllocatedBytes() - before;
            long perOp = delta / iters;
            if (perOp < best) {
                best = perOp;
            }
        }
        return best;
    }

    @Test
    void presenceWarmthEqBoostsVocalClarityWithoutBoostingHissOrBreakingShortClips() {
        int sr = 48_000;
        // Build composite containing equal-amplitude 400 Hz body + 4,500 Hz presence formant + 12,000 Hz hiss.
        short[] composite = new short[sr / 2]; // 500 ms
        for (int i = 0; i < composite.length; i++) {
            double t = i / (double) sr;
            double v = 2_000.0 * Math.sin(2.0 * Math.PI * 400.0 * t)
                    + 2_000.0 * Math.sin(2.0 * Math.PI * 4_500.0 * t)
                    + 2_000.0 * Math.sin(2.0 * Math.PI * 12_000.0 * t);
            composite[i] = (short) Math.round(v);
        }
        short[] mastered = VoiceAudioDsp.masterForPlayback(composite, 1.0f);

        // Measure steady-state interior magnitude at 400 Hz, 4,500 Hz, and 12,000 Hz via Goertzel/DFT dot product.
        double mag400 = toneMagnitude(mastered, sr, 400.0, 4_000, mastered.length - 4_000);
        double mag4500 = toneMagnitude(mastered, sr, 4_500.0, 4_000, mastered.length - 4_000);
        double mag12000 = toneMagnitude(mastered, sr, 12_000.0, 4_000, mastered.length - 4_000);

        // Presence band (4.5 kHz) gets a gentle clarity lift (+0.8..+1.6 dB -> ratio ~1.10..1.20) over 400 Hz.
        double presenceRatio = mag4500 / mag400;
        Assertions.assertTrue(presenceRatio > 1.08 && presenceRatio < 1.25,
                "Expected gentle vocal presence lift (1.08..1.25x), got " + presenceRatio);
        // 12 kHz hiss returns back to unity (NOT amplified above 400 Hz).
        double hissRatio = mag12000 / mag400;
        Assertions.assertTrue(hissRatio > 0.94 && hissRatio < 1.05,
                "Expected 12 kHz hiss not amplified (~1.0x), got " + hissRatio);

        // Ultra-short non-silent clips must never throw ArrayIndexOutOfBounds or hard-clip.
        int[] edgeLengths = {1, 2, 3, 4, 5, 7, 8, 9, 15, 16, 480, 767, 768, 769};
        for (int len : edgeLengths) {
            short[] clip = new short[len];
            for (int i = 0; i < len; i++) {
                clip[i] = (i % 2 == 0) ? (short) 20_000 : (short) -20_000;
            }
            short[] out = VoiceAudioDsp.masterForPlayback(clip, 2.0f);
            for (short s : out) {
                Assertions.assertTrue(s > Short.MIN_VALUE && s < Short.MAX_VALUE,
                        "Hard clip on edge len=" + len + ": " + s);
            }
            if (out.length >= 2) {
                Assertions.assertEquals(0, out[0], "First sample must be 0 on len=" + len);
                Assertions.assertEquals(0, out[out.length - 1], "Last sample must be 0 on len=" + len);
            }
        }
    }

    private static double toneMagnitude(short[] pcm, int sr, double freqHz, int start, int end) {
        double re = 0.0;
        double im = 0.0;
        double w = 2.0 * Math.PI * freqHz / sr;
        for (int i = start; i < end; i++) {
            double s = pcm[i];
            re += s * Math.cos(w * i);
            im += s * Math.sin(w * i);
        }
        return Math.hypot(re, im) * 2.0 / Math.max(1, end - start);
    }

    @Test
    void streamingWavEncodeDecodeAndFusedStereoDecodeMaintainExactBitParity() throws IOException {
        SplittableRandom rng = new SplittableRandom(0x57EA_3117L);

        // 1. Streaming writeWavMono16 & readWav match encodeWavMono16 & parseWav bit-for-bit
        //    across empty, tiny, and multi-chunk (>16 KB) clips even through a slow 7-byte stream.
        for (int len : new int[]{0, 1, 17, 2_047, 2_048, 2_049, 10_000}) {
            short[] pcm = new short[len];
            for (int i = 0; i < len; i++) {
                pcm[i] = (short) rng.nextInt(Short.MIN_VALUE, Short.MAX_VALUE + 1);
            }
            byte[] direct = PcmWavCodec.encodeWavMono16(pcm, 24_000);
            ByteArrayOutputStream baos = new ByteArrayOutputStream();
            PcmWavCodec.writeWavMono16(pcm, 0, pcm.length, 24_000, baos);
            byte[] streamed = baos.toByteArray();
            Assertions.assertArrayEquals(direct, streamed,
                    "writeWavMono16 must be bit-identical to encodeWavMono16 (len=" + len + ")");

            // Reusable encodeWavMono16Into at non-zero dstOffset.
            byte[] dst = new byte[direct.length + 11];
            int written = PcmWavCodec.encodeWavMono16Into(pcm, 0, pcm.length, 24_000, dst, 5);
            Assertions.assertEquals(direct.length, written);
            Assertions.assertArrayEquals(direct, Arrays.copyOfRange(dst, 5, 5 + written));

            if (len > 0) {
                PcmWavCodec.WavHeader hdr = PcmWavCodec.parseWavHeader(direct);
                Assertions.assertEquals(24_000, hdr.sampleRate());
                Assertions.assertEquals(1, hdr.channels());
                Assertions.assertEquals(len, hdr.frameCount());

                // Slow trickle InputStream returning at most 7 bytes per read().
                PcmWavCodec.WavData streamedDecoded = PcmWavCodec.readWav(new TrickleInputStream(direct, 7));
                Assertions.assertEquals(24_000, streamedDecoded.sampleRate());
                Assertions.assertEquals(1, streamedDecoded.sourceChannels());
                Assertions.assertArrayEquals(pcm, streamedDecoded.monoSamples());
            }
        }

        // 2. Streaming readWav handles data-before-fmt chunk order, odd JUNK chunk, and stereo WAV.
        short[] stereoInterleaved = new short[240];
        for (int i = 0; i < stereoInterleaved.length; i++) {
            stereoInterleaved[i] = (short) rng.nextInt(Short.MIN_VALUE, Short.MAX_VALUE + 1);
        }
        byte[] dataBeforeFmtStereoWav = buildStereoDataBeforeFmtWav(stereoInterleaved, 16_000);
        PcmWavCodec.WavData parsedBytes = PcmWavCodec.parseWav(dataBeforeFmtStereoWav);
        PcmWavCodec.WavData parsedStream = PcmWavCodec.readWav(new TrickleInputStream(dataBeforeFmtStereoWav, 13));
        Assertions.assertEquals(16_000, parsedStream.sampleRate());
        Assertions.assertEquals(2, parsedStream.sourceChannels());
        Assertions.assertArrayEquals(PcmWavCodec.stereoToMono(stereoInterleaved), parsedBytes.monoSamples());
        Assertions.assertArrayEquals(parsedBytes.monoSamples(), parsedStream.monoSamples());

        // 3. Fused stereo decodeToMono48k matches parseRawPcm16 + resampleCubic bit-for-bit (24k & 16k).
        byte[] rawStereo = PcmWavCodec.pcm16ToLittleEndianBytes(stereoInterleaved);
        short[] expected24Stereo = VoiceAudioDsp.resampleCubic(
                PcmWavCodec.stereoToMono(stereoInterleaved), 24_000, 48_000);
        short[] expected16Stereo = VoiceAudioDsp.resampleCubic(
                PcmWavCodec.stereoToMono(stereoInterleaved), 16_000, 48_000);
        Assertions.assertArrayEquals(expected24Stereo, PcmWavCodec.decodeToMono48k(rawStereo, "pcm16_24k_stereo"));
        Assertions.assertArrayEquals(expected16Stereo, PcmWavCodec.decodeToMono48k(rawStereo, "pcm16_16k_stereo"));
        Assertions.assertArrayEquals(expected16Stereo, PcmWavCodec.decodeToMono48k(dataBeforeFmtStereoWav, "wav"));

        // 4. Fused mono48kToWav16k matches encodeWavMono16(resampleLinear(48k->16k)) bit-for-bit.
        for (int len : new int[]{1, 2, 3, 4, 960, 4_801}) {
            short[] pcm48 = new short[len];
            for (int i = 0; i < len; i++) {
                pcm48[i] = (short) rng.nextInt(Short.MIN_VALUE, Short.MAX_VALUE + 1);
            }
            byte[] fused = PcmWavCodec.mono48kToWav16k(pcm48);
            byte[] ref = PcmWavCodec.encodeWavMono16(
                    PcmWavCodec.resampleLinear(pcm48, 48_000, 16_000), 16_000);
            Assertions.assertArrayEquals(ref, fused, "mono48kToWav16k mismatch at len=" + len);
        }

        // 5. Streaming readWav rejects truncated and empty streams cleanly.
        Assertions.assertThrows(IllegalArgumentException.class,
                () -> PcmWavCodec.readWav(new ByteArrayInputStream(new byte[0])));
        byte[] valid = PcmWavCodec.encodeWavMono16(sineWave(16_000, 50, 440.0, 5_000.0), 16_000);
        byte[] trunc = Arrays.copyOf(valid, valid.length - 6);
        Assertions.assertThrows(IllegalArgumentException.class,
                () -> PcmWavCodec.readWav(new TrickleInputStream(trunc, 11)));
    }

    @Test
    void concurrentThreadLocalMasteringAndResamplingProduceDeterministicResults() throws Exception {
        int threads = 8;
        short[][] inputs = new short[threads][];
        short[][] expected = new short[threads][];
        for (int t = 0; t < threads; t++) {
            inputs[t] = sineWave(48_000, 250, 280.0 + t * 90.0, 1_500.0 + t * 200.0);
            expected[t] = VoiceAudioDsp.masterForPlayback(inputs[t], 1.0f);
        }

        ExecutorService pool = Executors.newFixedThreadPool(threads);
        try {
            @SuppressWarnings("unchecked")
            Future<Boolean>[] futures = new Future[threads];
            for (int t = 0; t < threads; t++) {
                final int idx = t;
                Callable<Boolean> task = () -> {
                    for (int iter = 0; iter < 40; iter++) {
                        short[] got = VoiceAudioDsp.masterForPlayback(inputs[idx], 1.0f);
                        if (!Arrays.equals(expected[idx], got)) {
                            return false;
                        }
                    }
                    return true;
                };
                futures[t] = pool.submit(task);
            }
            for (int t = 0; t < threads; t++) {
                Assertions.assertTrue(futures[t].get(), "Concurrent mismatch on thread " + t);
            }
        } finally {
            pool.shutdownNow();
        }
    }

    private static byte[] buildStereoDataBeforeFmtWav(short[] interleavedStereo, int sampleRate) {
        int dataBytes = interleavedStereo.length * 2;
        int junkLen = 5; // odd size -> 1 RIFF pad byte
        int totalBytes = 12 + (8 + junkLen + 1) + (8 + dataBytes) + (8 + 16);
        byte[] out = new byte[totalBytes];
        ByteBuffer buf = ByteBuffer.wrap(out).order(ByteOrder.LITTLE_ENDIAN);
        buf.put("RIFF".getBytes(StandardCharsets.US_ASCII));
        buf.putInt(totalBytes - 8);
        buf.put("WAVE".getBytes(StandardCharsets.US_ASCII));
        buf.put("JUNK".getBytes(StandardCharsets.US_ASCII));
        buf.putInt(junkLen);
        buf.put(new byte[]{1, 2, 3, 4, 5, 0});
        buf.put("data".getBytes(StandardCharsets.US_ASCII));
        buf.putInt(dataBytes);
        for (short s : interleavedStereo) {
            buf.putShort(s);
        }
        buf.put("fmt ".getBytes(StandardCharsets.US_ASCII));
        buf.putInt(16);
        buf.putShort((short) 1);
        buf.putShort((short) 2);
        buf.putInt(sampleRate);
        buf.putInt(sampleRate * 4);
        buf.putShort((short) 4);
        buf.putShort((short) 16);
        return out;
    }

    private static final class TrickleInputStream extends InputStream {
        private final byte[] data;
        private final int maxChunk;
        private int pos;

        private TrickleInputStream(byte[] data, int maxChunk) {
            this.data = data;
            this.maxChunk = maxChunk;
        }

        @Override
        public int read() {
            return (pos < data.length) ? (data[pos++] & 0xFF) : -1;
        }

        @Override
        public int read(byte[] b, int off, int len) {
            if (pos >= data.length) {
                return -1;
            }
            int n = Math.min(Math.min(len, maxChunk), data.length - pos);
            System.arraycopy(data, pos, b, off, n);
            pos += n;
            return n;
        }
    }
}
