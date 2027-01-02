package com.oalgocraft.mind.companion.voice;

import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.lang.ref.SoftReference;
import java.nio.ByteOrder;
import java.util.Arrays;

/**
 * Pure-Java voice DSP mastering and amplitude envelope pipeline.
 *
 * <p>Provides zero-alloc / reusable-buffer Catmull-Rom cubic resampling (with exact
 * fixed-point 2x {@code 24 kHz -> 48 kHz} and 3x {@code 16 kHz -> 48 kHz} polyphase kernels),
 * 80 Hz DC/rumble high-pass filtering, zero-phase gentle presence-warmth vocal EQ,
 * smart leading/trailing silence trimming with natural breath padding,
 * -18 dBFS RMS loudness normalization with a C1-smooth {@code tanh} soft-knee peak limiter,
 * raised-cosine fade-in/out de-clicking, and calibrated real-time RMS amplitude envelope
 * extraction for lip-sync.</p>
 *
 * <p>Zero external, Minecraft, Simple Voice Chat, or FBXCraft dependencies.</p>
 */
public final class VoiceAudioDsp {
    /** Default 1st-order high-pass DC-blocker / rumble cutoff frequency in Hz. */
    public static final double DEFAULT_HPF_CUTOFF_HZ = 80.0;
    /** Gentle vocal presence/intelligibility bell blend (+1.36 dB peak around 3.5-6.0 kHz, 0 dB warmth body & 12 kHz). */
    public static final double DEFAULT_PRESENCE_BLEND = 0.085;
    /** Default RMS threshold (~ -45 dBFS) used to detect speech activity when trimming silence. */
    public static final double DEFAULT_TRIM_THRESHOLD_RMS = 180.0;
    /** Default leading/trailing natural breath padding in milliseconds when trimming silence. */
    public static final int DEFAULT_TRIM_PAD_MS = 40;
    /** Default loudness target RMS (~ -18.27 dBFS). */
    public static final double DEFAULT_TARGET_RMS = 4_000.0;
    /** Default maximum gain cap (+15.56 dB) to avoid over-amplifying quiet noise floors. */
    public static final double DEFAULT_MAX_GAIN = 6.0;
    /** Soft-knee limiter onset threshold (~ -2.7 dBFS); samples below pass linearly without distortion. */
    public static final double LIMITER_KNEE_START = 24_000.0;
    /** Soft-knee limiter asymptotic ceiling (~ -0.62 dBFS), strictly below {@link Short#MAX_VALUE}. */
    public static final double LIMITER_CEILING = 30_500.0;
    /** Default raised-cosine fade-in/fade-out de-click duration in milliseconds. */
    public static final int DEFAULT_FADE_MS = 8;
    /** Default frame duration in milliseconds for amplitude envelope extraction (20 Hz lip-sync cadence). */
    public static final int DEFAULT_ENVELOPE_FRAME_MS = 50;

    /** Noise-gate floor RMS below which the amplitude envelope reports exact 0.0. */
    public static final double ENVELOPE_NOISE_FLOOR_RMS = 220.0;
    /** Reference RMS at which the calibrated amplitude envelope saturates to 1.0. */
    public static final double ENVELOPE_REFERENCE_RMS = 6_800.0;
    private static final double ENVELOPE_GAMMA = 0.68;
    private static final double ENVELOPE_NOISE_FLOOR_SQ = ENVELOPE_NOISE_FLOOR_RMS * ENVELOPE_NOISE_FLOOR_RMS;
    private static final double ENVELOPE_INV_SPAN = 1.0 / (ENVELOPE_REFERENCE_RMS - ENVELOPE_NOISE_FLOOR_RMS);

    private static final int TRIM_ANALYSIS_FRAME_MS = 10;
    private static final double MIN_NORMALIZE_RMS = 1e-6;
    private static final float MAX_VOLUME_SCALE = 2.0f;
    private static final float LIMITER_KNEE_F = (float) LIMITER_KNEE_START;
    private static final double LIMITER_HEADROOM = LIMITER_CEILING - LIMITER_KNEE_START;
    private static final double LIMITER_INV_HEADROOM = 1.0 / LIMITER_HEADROOM;

    // Exact Q32 fixed-point reciprocals for integer Catmull-Rom 3x upsampling (/27) and 3x box downsampling (/3).
    // Over the entire PCM16 numerator domain, quantization error is < 5e-5 (390x below the 1/54 tie margin).
    private static final long INV_27_Q32 = 159_072_863L;
    private static final long INV_3_Q32 = 1_431_655_765L;
    private static final long HALF_Q32 = 1L << 31;

    // Precomputed 48 kHz mastering constants (80 Hz DC/rumble HPF + zero-phase presence-warmth EQ + 40ms trim + 8ms fade).
    private static final int MASTER_FRAME_SAMPLES_48K = (PcmWavCodec.SAMPLE_RATE_SVC * TRIM_ANALYSIS_FRAME_MS) / 1000; // 480
    private static final int MASTER_PAD_FRAMES_48K = DEFAULT_TRIM_PAD_MS / TRIM_ANALYSIS_FRAME_MS; // 4
    private static final int MASTER_PAD_SAMPLES_48K = MASTER_FRAME_SAMPLES_48K * MASTER_PAD_FRAMES_48K; // 1920
    private static final double MASTER_TRIM_THRESH_SQ = DEFAULT_TRIM_THRESHOLD_RMS * DEFAULT_TRIM_THRESHOLD_RMS;

    private static final double HPF_A_48K_D = 1.0 / (1.0 + (2.0 * Math.PI * DEFAULT_HPF_CUTOFF_HZ) / PcmWavCodec.SAMPLE_RATE_SVC);
    private static final float HPF_A_48K = (float) HPF_A_48K_D;
    private static final float HPF_B_48K = (float) (1.0 - HPF_A_48K_D);
    private static final float HPF_A2_48K = (float) (HPF_A_48K_D * HPF_A_48K_D);
    private static final float HPF_A3_48K = (float) (HPF_A_48K_D * HPF_A_48K_D * HPF_A_48K_D);
    private static final float HPF_A4_48K = (float) (HPF_A_48K_D * HPF_A_48K_D * HPF_A_48K_D * HPF_A_48K_D);

    // Zero-phase symmetric 3-tap presence-warmth EQ (tap offsets 0, +/-4 @ 48 kHz, 0.083 ms half-width):
    //   H(f) = 1 + gP * (1 - cos(4 * w)) = (1 + gP) - (gP/2) * (z^-4 + z^+4)
    //   - 0 Hz DC: 0.0 (exact DC null after 80 Hz HPF)
    //   - 150-500 Hz vocal warmth & chest body: 0.0 dB (unity RMS calibration, natural & full)
    //   - 3.0-6.0 kHz vocal presence & consonant clarity: +0.9 .. +1.36 dB crisp studio lift
    //   - 12 kHz codec hiss / aliasing: 0.0 dB (never amplifies high-frequency hiss)
    //   - Exact linear phase (zero phase distortion) & 0.083 ms impulse (zero pause smear).
    private static final float EQ_W0 = (float) (1.0 + DEFAULT_PRESENCE_BLEND);
    private static final float EQ_W4 = (float) (-0.5 * DEFAULT_PRESENCE_BLEND);
    // Strict L1 norm upper bound (|w0| + 2|w4|) for per-frame peak-limiter bypass proof.
    private static final float EQ_L1_BOUND = Math.abs(EQ_W0) + 2.0f * Math.abs(EQ_W4);
    private static final int EQ_HALF_SPAN = 4;

    // Precomputed 8 ms @ 48 kHz raised-cosine fade ramp (384 samples, exact 0.0 at index 0).
    private static final int DEFAULT_FADE_SAMPLES_48K =
            (int) Math.round((DEFAULT_FADE_MS * (double) PcmWavCodec.SAMPLE_RATE_SVC) / 1000.0);
    private static final double[] DEFAULT_FADE_LUT_48K = buildRaisedCosineLut(DEFAULT_FADE_SAMPLES_48K);

    // Bounded SoftReference per-thread scratch workspace (up to ~5.46s @ 48 kHz = 1 MiB) so
    // masterForPlayback() avoids chained intermediate arrays while remaining GC-reclaimable.
    private static final int MAX_CACHED_SCRATCH_FLOATS = 262_144;
    private static final ThreadLocal<ScratchHolder> MASTER_SCRATCH = ThreadLocal.withInitial(ScratchHolder::new);

    private static final VarHandle LE_SHORT_VIEW =
            MethodHandles.byteArrayViewVarHandle(short[].class, ByteOrder.LITTLE_ENDIAN);

    private static final short[] EMPTY_SHORTS = new short[0];
    private static final float[] EMPTY_FLOATS = new float[0];

    private static final class ScratchHolder {
        SoftReference<float[]> sampleRef;
        float[] frameMax = new float[512];
        int firstActiveFrame;
        int lastActiveFrame;
        int trimStart;
        int trimEnd;
        int frameCount;
        double trimmedSumSq;

        float[] acquireSamples(int minSize) {
            SoftReference<float[]> r = this.sampleRef;
            float[] buf = (r != null) ? r.get() : null;
            if (buf != null && buf.length >= minSize) {
                return buf;
            }
            if (minSize > MAX_CACHED_SCRATCH_FLOATS) {
                return new float[minSize];
            }
            int cap = Math.min(MAX_CACHED_SCRATCH_FLOATS, Math.max(minSize, 16_384));
            buf = new float[cap];
            this.sampleRef = new SoftReference<>(buf);
            return buf;
        }

        float[] acquireFrameMax(int minFrames) {
            if (frameMax.length >= minFrames) {
                return frameMax;
            }
            int next = Math.max(minFrames, frameMax.length << 1);
            frameMax = new float[next];
            return frameMax;
        }
    }

    private VoiceAudioDsp() {
    }

    private static double[] buildRaisedCosineLut(int samples) {
        double[] lut = new double[samples];
        double step = Math.PI / samples;
        for (int i = 0; i < samples; i++) {
            lut[i] = 0.5 * (1.0 - Math.cos(step * i));
        }
        return lut;
    }

    /**
     * Computes the exact resampled output length for {@link #resampleCubic} and
     * {@link #resampleCubicInto} while enforcing {@link PcmWavCodec#MAX_RESAMPLED_SAMPLES}.
     */
    public static int computeResampledLength(int inputLength, int srcRate, int dstRate) {
        validateSampleRate(srcRate);
        validateSampleRate(dstRate);
        if (inputLength < 0) {
            throw new IllegalArgumentException("inputLength must be >= 0: " + inputLength);
        }
        if (inputLength == 0) {
            return 0;
        }
        if (srcRate == dstRate) {
            return inputLength;
        }
        long outLenLong;
        if (srcRate > dstRate && srcRate % dstRate == 0) {
            int factor = srcRate / dstRate;
            outLenLong = Math.max(1L, inputLength / factor);
        } else if (dstRate > srcRate && dstRate % srcRate == 0) {
            outLenLong = (long) inputLength * (dstRate / srcRate);
        } else {
            outLenLong = Math.max(1L, Math.round(((double) inputLength * dstRate) / srcRate));
        }
        if (outLenLong > PcmWavCodec.MAX_RESAMPLED_SAMPLES) {
            throw new IllegalArgumentException("Resampled audio exceeds max sample cap: " + outLenLong);
        }
        return (int) outLenLong;
    }

    /**
     * Resamples mono PCM16 between sample rates in {@code [8000, 48000]} using
     * 4-point Catmull-Rom cubic interpolation when upsampling (eliminating metallic
     * linear-interpolation aliasing on 16/24 kHz -&gt; 48 kHz TTS speech) and exact
     * anti-aliased box-filter averaging when downsampling.
     */
    public static short[] resampleCubic(short[] samples, int srcRate, int dstRate) {
        if (samples == null) {
            throw new IllegalArgumentException("Input PCM must not be null");
        }
        int outLen = computeResampledLength(samples.length, srcRate, dstRate);
        if (outLen == 0) {
            return EMPTY_SHORTS;
        }
        short[] out = new short[outLen];
        resampleCubicIntoUnchecked(samples, 0, samples.length, srcRate, dstRate, out, 0, outLen);
        return out;
    }

    /**
     * Zero-allocation reusable-buffer Catmull-Rom cubic resampler.
     * Writes resampled mono PCM16 directly into {@code dst[dstOffset..]} and returns the
     * number of samples written (matching {@link #computeResampledLength(int, int, int)}).
     */
    public static int resampleCubicInto(
            short[] samples,
            int srcOffset,
            int srcLength,
            int srcRate,
            int dstRate,
            short[] dst,
            int dstOffset
    ) {
        if (samples == null) {
            throw new IllegalArgumentException("Input PCM must not be null");
        }
        if (dst == null) {
            throw new IllegalArgumentException("Destination PCM buffer must not be null");
        }
        if (srcOffset < 0 || srcLength < 0 || srcOffset > samples.length - srcLength) {
            throw new IllegalArgumentException(
                    "Invalid source range: offset=" + srcOffset + ", length=" + srcLength + ", arrayLen=" + samples.length);
        }
        int outLen = computeResampledLength(srcLength, srcRate, dstRate);
        if (dstOffset < 0 || dstOffset > dst.length - outLen) {
            throw new IllegalArgumentException(
                    "Destination buffer too small: dstOffset=" + dstOffset + ", required=" + outLen + ", dstLen=" + dst.length);
        }
        if (outLen == 0) {
            return 0;
        }
        resampleCubicIntoUnchecked(samples, srcOffset, srcLength, srcRate, dstRate, dst, dstOffset, outLen);
        return outLen;
    }

    private static void resampleCubicIntoUnchecked(
            short[] samples,
            int srcOffset,
            int srcLength,
            int srcRate,
            int dstRate,
            short[] dst,
            int dstOffset,
            int outLen
    ) {
        if (srcRate == dstRate) {
            System.arraycopy(samples, srcOffset, dst, dstOffset, srcLength);
            return;
        }

        // Exact box-filter downsampling when reducing sample rate.
        if (srcRate > dstRate) {
            if (srcRate % dstRate == 0) {
                downsampleBoxInteger(samples, srcOffset, srcLength, srcRate / dstRate, dst, dstOffset, outLen);
                return;
            }
            downsampleBoxFractional(samples, srcOffset, srcLength, srcRate, dstRate, dst, dstOffset, outLen);
            return;
        }

        // Upsampling via 4-point Catmull-Rom cubic spline interpolation.
        if (srcLength == 1) {
            Arrays.fill(dst, dstOffset, dstOffset + outLen, samples[srcOffset]);
            return;
        }

        if (dstRate == srcRate * 2) {
            upsampleCatmullRom2x(samples, srcOffset, srcLength, dst, dstOffset);
            return;
        }
        if (dstRate == srcRate * 3) {
            upsampleCatmullRom3x(samples, srcOffset, srcLength, dst, dstOffset);
            return;
        }
        if (dstRate % srcRate == 0) {
            upsampleCatmullRomInteger(samples, srcOffset, srcLength, dstRate / srcRate, dst, dstOffset);
            return;
        }

        upsampleCatmullRomGeneral(samples, srcOffset, srcLength, srcRate, dstRate, dst, dstOffset, outLen);
    }

    /**
     * Exact integer-arithmetic 2x Catmull-Rom upsampler (e.g., 24 kHz -&gt; 48 kHz).
     * Direct-indexed loop (zero carried register shift chain) enables HotSpot C2 auto-vectorization.
     * At {@code t = 0}: exact sample {@code y1}.
     * At {@code t = 0.5}: exact half-band kernel {@code (9*(y1 + y2) - (y0 + y3) + 8) >> 4}.
     */
    private static void upsampleCatmullRom2x(
            short[] samples, int srcOffset, int srcLength, short[] dst, int dstOffset
    ) {
        int s0 = samples[srcOffset];
        int s1 = samples[srcOffset + 1];
        int s2 = (srcLength > 2) ? samples[srcOffset + 2] : s1;
        dst[dstOffset] = (short) s0;
        dst[dstOffset + 1] = clampToShort((9 * (s0 + s1) - (s0 + s2) + 8) >> 4);

        if (srcLength > 2) {
            int lim = srcLength - 2;
            if (srcOffset == 0 && dstOffset == 0) {
                for (int k = 1; k < lim; k++) {
                    int a = samples[k - 1];
                    int b = samples[k];
                    int c = samples[k + 1];
                    int d = samples[k + 2];
                    int v = (9 * (b + c) - (a + d) + 8) >> 4;
                    int o = k << 1;
                    dst[o] = (short) b;
                    dst[o | 1] = clampToShort(v);
                }
            } else {
                for (int k = 1; k < lim; k++) {
                    int p = srcOffset + k;
                    int a = samples[p - 1];
                    int b = samples[p];
                    int c = samples[p + 1];
                    int d = samples[p + 2];
                    int v = (9 * (b + c) - (a + d) + 8) >> 4;
                    int o = dstOffset + (k << 1);
                    dst[o] = (short) b;
                    dst[o + 1] = clampToShort(v);
                }
            }
            // Penultimate sample (k = srcLength - 2): y3 clamped to last sample.
            int pen = srcOffset + srcLength - 2;
            int a = samples[pen - 1];
            int b = samples[pen];
            int c = samples[pen + 1];
            int o = dstOffset + ((srcLength - 2) << 1);
            dst[o] = (short) b;
            dst[o + 1] = clampToShort((9 * (b + c) - (a + c) + 8) >> 4);
        }

        // Last sample (k = srcLength - 1): clamp both output phases to final input sample.
        short last = samples[srcOffset + srcLength - 1];
        int lastOut = dstOffset + ((srcLength - 1) << 1);
        dst[lastOut] = last;
        dst[lastOut + 1] = last;
    }

    /**
     * Exact fixed-point 3x Catmull-Rom upsampler (e.g., 16 kHz -&gt; 48 kHz).
     * Direct-indexed loop avoids carried shift dependencies for maximum C2 ILP/vectorization.
     * At {@code t = 0}: exact sample {@code y1}.
     * At {@code t = 1/3}: {@code (-2*y0 + 21*y1 + 9*y2 - y3) / 27}.
     * At {@code t = 2/3}: {@code (-y0 + 9*y1 + 21*y2 - 2*y3) / 27}.
     */
    private static void upsampleCatmullRom3x(
            short[] samples, int srcOffset, int srcLength, short[] dst, int dstOffset
    ) {
        int s0 = samples[srcOffset];
        int s1 = samples[srcOffset + 1];
        int s2 = (srcLength > 2) ? samples[srcOffset + 2] : s1;

        dst[dstOffset] = (short) s0;
        dst[dstOffset + 1] = clampToShort((int) (((19 * s0 + 9 * s1 - s2) * INV_27_Q32 + HALF_Q32) >> 32));
        dst[dstOffset + 2] = clampToShort((int) (((8 * s0 + 21 * s1 - 2 * s2) * INV_27_Q32 + HALF_Q32) >> 32));

        if (srcLength > 2) {
            int lim = srcLength - 2;
            if (srcOffset == 0 && dstOffset == 0) {
                for (int k = 1; k < lim; k++) {
                    int a = samples[k - 1];
                    int b = samples[k];
                    int c = samples[k + 1];
                    int d = samples[k + 2];
                    int n1 = -2 * a + 21 * b + 9 * c - d;
                    int n2 = -a + 9 * b + 21 * c - 2 * d;
                    int o = k * 3;
                    dst[o] = (short) b;
                    dst[o + 1] = clampToShort((int) ((n1 * INV_27_Q32 + HALF_Q32) >> 32));
                    dst[o + 2] = clampToShort((int) ((n2 * INV_27_Q32 + HALF_Q32) >> 32));
                }
            } else {
                for (int k = 1; k < lim; k++) {
                    int p = srcOffset + k;
                    int a = samples[p - 1];
                    int b = samples[p];
                    int c = samples[p + 1];
                    int d = samples[p + 2];
                    int n1 = -2 * a + 21 * b + 9 * c - d;
                    int n2 = -a + 9 * b + 21 * c - 2 * d;
                    int o = dstOffset + k * 3;
                    dst[o] = (short) b;
                    dst[o + 1] = clampToShort((int) ((n1 * INV_27_Q32 + HALF_Q32) >> 32));
                    dst[o + 2] = clampToShort((int) ((n2 * INV_27_Q32 + HALF_Q32) >> 32));
                }
            }
            // Penultimate sample (k = srcLength - 2): y3 clamped to last sample.
            int pen = srcOffset + srcLength - 2;
            int a = samples[pen - 1];
            int b = samples[pen];
            int c = samples[pen + 1];
            int o = dstOffset + (srcLength - 2) * 3;
            dst[o] = (short) b;
            dst[o + 1] = clampToShort((int) (((-2 * a + 21 * b + 8 * c) * INV_27_Q32 + HALF_Q32) >> 32));
            dst[o + 2] = clampToShort((int) (((-a + 9 * b + 19 * c) * INV_27_Q32 + HALF_Q32) >> 32));
        }

        short last = samples[srcOffset + srcLength - 1];
        int lastOut = dstOffset + (srcLength - 1) * 3;
        dst[lastOut] = last;
        dst[lastOut + 1] = last;
        dst[lastOut + 2] = last;
    }

    /**
     * Polyphase Catmull-Rom upsampler for exact integer factors M &gt;= 4 (e.g., 8 kHz -&gt; 48 kHz, M=6).
     */
    private static void upsampleCatmullRomInteger(
            short[] samples, int srcOffset, int srcLength, int factor, short[] dst, int dstOffset
    ) {
        double[] w0 = new double[factor];
        double[] w1 = new double[factor];
        double[] w2 = new double[factor];
        double[] w3 = new double[factor];
        for (int ph = 1; ph < factor; ph++) {
            double t = (double) ph / factor;
            double t2 = t * t;
            double t3 = t2 * t;
            w0[ph] = 0.5 * (-t + 2.0 * t2 - t3);
            w1[ph] = 0.5 * (2.0 - 5.0 * t2 + 3.0 * t3);
            w2[ph] = 0.5 * (t + 4.0 * t2 - 3.0 * t3);
            w3[ph] = 0.5 * (-t2 + t3);
        }

        int lastIdx = srcLength - 1;
        int outPos = dstOffset;
        for (int k = 0; k < lastIdx; k++) {
            double y0 = samples[srcOffset + (k > 0 ? k - 1 : 0)];
            double y1 = samples[srcOffset + k];
            double y2 = samples[srcOffset + k + 1];
            double y3 = samples[srcOffset + (k + 2 <= lastIdx ? k + 2 : lastIdx)];
            dst[outPos++] = (short) y1;
            for (int ph = 1; ph < factor; ph++) {
                double v = w0[ph] * y0 + w1[ph] * y1 + w2[ph] * y2 + w3[ph] * y3;
                dst[outPos++] = clampToShort((int) Math.round(v));
            }
        }
        short last = samples[srcOffset + lastIdx];
        for (int ph = 0; ph < factor; ph++) {
            dst[outPos++] = last;
        }
    }

    /**
     * General fractional-ratio Catmull-Rom cubic upsampler (e.g., 22.05 kHz or 44.1 kHz -&gt; 48 kHz)
     * using Horner evaluation.
     */
    private static void upsampleCatmullRomGeneral(
            short[] samples,
            int srcOffset,
            int srcLength,
            int srcRate,
            int dstRate,
            short[] dst,
            int dstOffset,
            int outLen
    ) {
        double ratio = (double) srcRate / dstRate;
        int lastIdx = srcLength - 1;
        short lastSample = samples[srcOffset + lastIdx];

        for (int i = 0; i < outLen; i++) {
            double srcPos = i * ratio;
            int idx = (int) srcPos;
            if (idx >= lastIdx) {
                dst[dstOffset + i] = lastSample;
                continue;
            }
            double t = srcPos - idx;
            double y0 = samples[srcOffset + (idx > 0 ? idx - 1 : 0)];
            double y1 = samples[srcOffset + idx];
            double y2 = samples[srcOffset + idx + 1];
            double y3 = samples[srcOffset + (idx + 2 <= lastIdx ? idx + 2 : lastIdx)];

            double c1 = y2 - y0;
            double c2 = 2.0 * y0 - 5.0 * y1 + 4.0 * y2 - y3;
            double c3 = -y0 + 3.0 * y1 - 3.0 * y2 + y3;
            double interpolated = y1 + 0.5 * t * (c1 + t * (c2 + t * c3));
            dst[dstOffset + i] = clampToShort((int) Math.round(interpolated));
        }
    }

    /**
     * Package-private fused streaming byte-to-48k Catmull-Rom decoder used by {@link PcmWavCodec}
     * to decode little-endian mono or stereo PCM16 bytes directly into a resampled output buffer
     * with ZERO intermediate {@code short[]} allocations for 2x and 3x upsampling ratios.
     */
    static int decodeLeBytesResampleCubicInto(
            byte[] srcBytes,
            int byteOffset,
            int frameCount,
            int channels,
            int srcRate,
            int dstRate,
            short[] dst,
            int dstOffset
    ) {
        int outLen = computeResampledLength(frameCount, srcRate, dstRate);
        if (dstOffset < 0 || dstOffset > dst.length - outLen) {
            throw new IllegalArgumentException(
                    "Destination buffer too small: dstOffset=" + dstOffset + ", required=" + outLen + ", dstLen=" + dst.length);
        }
        if (outLen == 0) {
            return 0;
        }
        if (srcRate == dstRate) {
            PcmWavCodec.decodeLePcm16IntoUnchecked(srcBytes, byteOffset, frameCount, channels, dst, dstOffset);
            return outLen;
        }
        if (frameCount == 1) {
            short s0 = readMonoFrameLe(srcBytes, byteOffset, channels);
            Arrays.fill(dst, dstOffset, dstOffset + outLen, s0);
            return outLen;
        }
        if (dstRate == srcRate * 2) {
            upsampleCatmullRom2xFromLeBytes(srcBytes, byteOffset, frameCount, channels, dst, dstOffset);
            return outLen;
        }
        if (dstRate == srcRate * 3) {
            upsampleCatmullRom3xFromLeBytes(srcBytes, byteOffset, frameCount, channels, dst, dstOffset);
            return outLen;
        }

        // General rate fallback: decode to temporary buffer and resample.
        short[] tmp = new short[frameCount];
        PcmWavCodec.decodeLePcm16IntoUnchecked(srcBytes, byteOffset, frameCount, channels, tmp, 0);
        resampleCubicIntoUnchecked(tmp, 0, frameCount, srcRate, dstRate, dst, dstOffset, outLen);
        return outLen;
    }

    private static short readMonoFrameLe(byte[] srcBytes, int bytePos, int channels) {
        if (channels == 1) {
            return (short) LE_SHORT_VIEW.get(srcBytes, bytePos);
        }
        int left = (short) LE_SHORT_VIEW.get(srcBytes, bytePos);
        int right = (short) LE_SHORT_VIEW.get(srcBytes, bytePos + 2);
        return (short) ((left + right) / 2);
    }

    private static void upsampleCatmullRom2xFromLeBytes(
            byte[] srcBytes, int byteOffset, int frameCount, int channels, short[] dst, int dstOffset
    ) {
        int stride = channels << 1;
        int s0 = readMonoFrameLe(srcBytes, byteOffset, channels);
        int s1 = readMonoFrameLe(srcBytes, byteOffset + stride, channels);
        int s2 = (frameCount > 2) ? readMonoFrameLe(srcBytes, byteOffset + (stride << 1), channels) : s1;

        dst[dstOffset] = (short) s0;
        dst[dstOffset + 1] = clampToShort((9 * (s0 + s1) - (s0 + s2) + 8) >> 4);

        if (frameCount > 2) {
            int lim = frameCount - 2;
            if (channels == 1) {
                for (int k = 1; k < lim; k++) {
                    int bp = byteOffset + (k << 1);
                    int a = (short) LE_SHORT_VIEW.get(srcBytes, bp - 2);
                    int b = (short) LE_SHORT_VIEW.get(srcBytes, bp);
                    int c = (short) LE_SHORT_VIEW.get(srcBytes, bp + 2);
                    int d = (short) LE_SHORT_VIEW.get(srcBytes, bp + 4);
                    int o = dstOffset + (k << 1);
                    dst[o] = (short) b;
                    dst[o + 1] = clampToShort((9 * (b + c) - (a + d) + 8) >> 4);
                }
            } else {
                int y0 = s0;
                int y1 = s1;
                int y2 = s2;
                int readPos = byteOffset + 12;
                int outPos = dstOffset + 2;
                for (int k = 1; k < lim; k++) {
                    int l = (short) LE_SHORT_VIEW.get(srcBytes, readPos);
                    int r = (short) LE_SHORT_VIEW.get(srcBytes, readPos + 2);
                    readPos += 4;
                    int y3 = (short) ((l + r) / 2);
                    dst[outPos] = (short) y1;
                    dst[outPos + 1] = clampToShort((9 * (y1 + y2) - (y0 + y3) + 8) >> 4);
                    outPos += 2;
                    y0 = y1;
                    y1 = y2;
                    y2 = y3;
                }
            }
            int penOff = byteOffset + (frameCount - 2) * stride;
            int a = readMonoFrameLe(srcBytes, penOff - stride, channels);
            int b = readMonoFrameLe(srcBytes, penOff, channels);
            int c = readMonoFrameLe(srcBytes, penOff + stride, channels);
            int o = dstOffset + ((frameCount - 2) << 1);
            dst[o] = (short) b;
            dst[o + 1] = clampToShort((9 * (b + c) - (a + c) + 8) >> 4);
        }

        short last = readMonoFrameLe(srcBytes, byteOffset + (frameCount - 1) * stride, channels);
        int lastOut = dstOffset + ((frameCount - 1) << 1);
        dst[lastOut] = last;
        dst[lastOut + 1] = last;
    }

    private static void upsampleCatmullRom3xFromLeBytes(
            byte[] srcBytes, int byteOffset, int frameCount, int channels, short[] dst, int dstOffset
    ) {
        int stride = channels << 1;
        int s0 = readMonoFrameLe(srcBytes, byteOffset, channels);
        int s1 = readMonoFrameLe(srcBytes, byteOffset + stride, channels);
        int s2 = (frameCount > 2) ? readMonoFrameLe(srcBytes, byteOffset + (stride << 1), channels) : s1;

        dst[dstOffset] = (short) s0;
        dst[dstOffset + 1] = clampToShort((int) (((19 * s0 + 9 * s1 - s2) * INV_27_Q32 + HALF_Q32) >> 32));
        dst[dstOffset + 2] = clampToShort((int) (((8 * s0 + 21 * s1 - 2 * s2) * INV_27_Q32 + HALF_Q32) >> 32));

        if (frameCount > 2) {
            int lim = frameCount - 2;
            if (channels == 1) {
                for (int k = 1; k < lim; k++) {
                    int bp = byteOffset + (k << 1);
                    int a = (short) LE_SHORT_VIEW.get(srcBytes, bp - 2);
                    int b = (short) LE_SHORT_VIEW.get(srcBytes, bp);
                    int c = (short) LE_SHORT_VIEW.get(srcBytes, bp + 2);
                    int d = (short) LE_SHORT_VIEW.get(srcBytes, bp + 4);
                    int n1 = -2 * a + 21 * b + 9 * c - d;
                    int n2 = -a + 9 * b + 21 * c - 2 * d;
                    int o = dstOffset + k * 3;
                    dst[o] = (short) b;
                    dst[o + 1] = clampToShort((int) ((n1 * INV_27_Q32 + HALF_Q32) >> 32));
                    dst[o + 2] = clampToShort((int) ((n2 * INV_27_Q32 + HALF_Q32) >> 32));
                }
            } else {
                int y0 = s0;
                int y1 = s1;
                int y2 = s2;
                int readPos = byteOffset + 12;
                int outPos = dstOffset + 3;
                for (int k = 1; k < lim; k++) {
                    int l = (short) LE_SHORT_VIEW.get(srcBytes, readPos);
                    int r = (short) LE_SHORT_VIEW.get(srcBytes, readPos + 2);
                    readPos += 4;
                    int y3 = (short) ((l + r) / 2);
                    int n1 = -2 * y0 + 21 * y1 + 9 * y2 - y3;
                    int n2 = -y0 + 9 * y1 + 21 * y2 - 2 * y3;
                    dst[outPos] = (short) y1;
                    dst[outPos + 1] = clampToShort((int) ((n1 * INV_27_Q32 + HALF_Q32) >> 32));
                    dst[outPos + 2] = clampToShort((int) ((n2 * INV_27_Q32 + HALF_Q32) >> 32));
                    outPos += 3;
                    y0 = y1;
                    y1 = y2;
                    y2 = y3;
                }
            }
            int penOff = byteOffset + (frameCount - 2) * stride;
            int a = readMonoFrameLe(srcBytes, penOff - stride, channels);
            int b = readMonoFrameLe(srcBytes, penOff, channels);
            int c = readMonoFrameLe(srcBytes, penOff + stride, channels);
            int o = dstOffset + (frameCount - 2) * 3;
            dst[o] = (short) b;
            dst[o + 1] = clampToShort((int) (((-2 * a + 21 * b + 8 * c) * INV_27_Q32 + HALF_Q32) >> 32));
            dst[o + 2] = clampToShort((int) (((-a + 9 * b + 19 * c) * INV_27_Q32 + HALF_Q32) >> 32));
        }

        short last = readMonoFrameLe(srcBytes, byteOffset + (frameCount - 1) * stride, channels);
        int lastOut = dstOffset + (frameCount - 1) * 3;
        dst[lastOut] = last;
        dst[lastOut + 1] = last;
        dst[lastOut + 2] = last;
    }

    private static void downsampleBoxInteger(
            short[] samples, int srcOffset, int srcLength, int factor, short[] dst, int dstOffset, int outLen
    ) {
        if (srcLength < factor) {
            long sum = 0L;
            for (int j = 0; j < srcLength; j++) {
                sum += samples[srcOffset + j];
            }
            dst[dstOffset] = clampToShort((int) Math.round((double) sum / srcLength));
            return;
        }
        if (factor == 2) {
            for (int i = 0; i < outLen; i++) {
                int p = srcOffset + (i << 1);
                dst[dstOffset + i] = (short) ((samples[p] + samples[p + 1] + 1) >> 1);
            }
            return;
        }
        if (factor == 3) {
            for (int i = 0; i < outLen; i++) {
                int p = srcOffset + i * 3;
                int sum = samples[p] + samples[p + 1] + samples[p + 2];
                dst[dstOffset + i] = (short) ((sum * INV_3_Q32 + HALF_Q32) >> 32);
            }
            return;
        }

        double invFactor = 1.0 / factor;
        int srcEnd = srcOffset + srcLength;
        for (int i = 0; i < outLen; i++) {
            int start = srcOffset + i * factor;
            int end = Math.min(srcEnd, start + factor);
            int sum = 0;
            for (int j = start; j < end; j++) {
                sum += samples[j];
            }
            int count = end - start;
            double avg = (count == factor) ? (sum * invFactor) : ((double) sum / count);
            dst[dstOffset + i] = clampToShort((int) Math.round(avg));
        }
    }

    private static void downsampleBoxFractional(
            short[] samples,
            int srcOffset,
            int srcLength,
            int srcRate,
            int dstRate,
            short[] dst,
            int dstOffset,
            int outLen
    ) {
        double ratio = (double) srcRate / dstRate;
        int lastIdx = srcLength - 1;
        for (int i = 0; i < outLen; i++) {
            double spanStart = i * ratio;
            double spanEnd = Math.min(srcLength, (i + 1) * ratio);
            int first = Math.min(lastIdx, (int) spanStart);
            int last = Math.min(lastIdx, Math.max(first, (int) Math.ceil(spanEnd) - 1));
            double weightedSum = 0.0;
            double weightTotal = 0.0;
            for (int j = first; j <= last; j++) {
                double overlap = Math.min(spanEnd, j + 1.0) - Math.max(spanStart, j);
                if (overlap > 0.0) {
                    weightedSum += samples[srcOffset + j] * overlap;
                    weightTotal += overlap;
                }
            }
            double avg = weightTotal > 0.0 ? (weightedSum / weightTotal) : samples[srcOffset + first];
            dst[dstOffset + i] = clampToShort((int) Math.round(avg));
        }
    }

    /**
     * Applies a 1st-order 80 Hz IIR high-pass filter to remove DC offset and
     * low-frequency rumble without coloring speech fundamentals.
     */
    public static short[] removeDcAndRumble(short[] pcm, int sampleRate) {
        if (pcm == null) {
            throw new IllegalArgumentException("PCM array must not be null");
        }
        validateSampleRate(sampleRate);
        if (pcm.length == 0) {
            return EMPTY_SHORTS;
        }

        double aD = 1.0 / (1.0 + (2.0 * Math.PI * DEFAULT_HPF_CUTOFF_HZ) / sampleRate);
        float a = (float) aD;
        float b = (float) (1.0 - aD);
        float a2 = (float) (aD * aD);
        float a3 = (float) (aD * aD * aD);
        float a4 = (float) (aD * aD * aD * aD);

        short[] out = new short[pcm.length];
        float x0 = pcm[0];
        float lp = 0.0f;
        out[0] = 0;

        // Algebraic identity: lp[n] = a*lp[n-1] + (1-a)*(x[n]-x0), y[n] = (x[n]-x0) - lp[n]
        // equals y[n] = a*(y[n-1] + x[n] - x[n-1]) identically, unrolled 4x with Kogge-Stone lookahead.
        int i = 1;
        int limit = pcm.length - 3;
        for (; i < limit; i += 4) {
            float dx0 = pcm[i] - x0;
            float dx1 = pcm[i + 1] - x0;
            float dx2 = pcm[i + 2] - x0;
            float dx3 = pcm[i + 3] - x0;

            float p0 = b * dx0;
            float p1 = b * dx1;
            float p2 = b * dx2;
            float p3 = b * dx3;

            float u1 = a * p0 + p1;
            float q3 = a * p2 + p3;
            float u2 = a * u1 + p2;
            float u3 = a2 * u1 + q3;

            float y0 = dx0 - (a * lp + p0);
            float y1 = dx1 - (a2 * lp + u1);
            float y2 = dx2 - (a3 * lp + u2);
            lp = a4 * lp + u3;
            float y3 = dx3 - lp;

            out[i] = clampRoundFloat(y0);
            out[i + 1] = clampRoundFloat(y1);
            out[i + 2] = clampRoundFloat(y2);
            out[i + 3] = clampRoundFloat(y3);
        }
        for (; i < pcm.length; i++) {
            float dx = pcm[i] - x0;
            lp = a * lp + b * dx;
            out[i] = clampRoundFloat(dx - lp);
        }
        return out;
    }

    /**
     * Trims leading and trailing silence below {@code thresholdRms} while preserving
     * {@code padMs} milliseconds of natural breath padding on both ends.
     *
     * <p>Returns an empty array if no frame meets {@code thresholdRms}.</p>
     */
    public static short[] trimSilence(short[] pcm, int sampleRate, double thresholdRms, int padMs) {
        if (pcm == null) {
            throw new IllegalArgumentException("PCM array must not be null");
        }
        validateSampleRate(sampleRate);
        if (!Double.isFinite(thresholdRms) || thresholdRms < 0.0) {
            throw new IllegalArgumentException("thresholdRms must be finite and >= 0: " + thresholdRms);
        }
        if (pcm.length == 0) {
            return EMPTY_SHORTS;
        }
        if (thresholdRms == 0.0) {
            return Arrays.copyOf(pcm, pcm.length);
        }

        int frameSamples = Math.max(1, (sampleRate * TRIM_ANALYSIS_FRAME_MS) / 1000);
        int frameCount = (pcm.length + frameSamples - 1) / frameSamples;
        double thresholdSq = thresholdRms * thresholdRms;

        int firstActiveFrame = -1;
        for (int f = 0; f < frameCount; f++) {
            int offset = f * frameSamples;
            int len = Math.min(frameSamples, pcm.length - offset);
            if ((double) PcmWavCodec.sumOfSquaresUnchecked(pcm, offset, offset + len) >= thresholdSq * len) {
                firstActiveFrame = f;
                break;
            }
        }
        if (firstActiveFrame < 0) {
            return EMPTY_SHORTS;
        }

        int lastActiveFrame = firstActiveFrame;
        for (int f = frameCount - 1; f > firstActiveFrame; f--) {
            int offset = f * frameSamples;
            int len = Math.min(frameSamples, pcm.length - offset);
            if ((double) PcmWavCodec.sumOfSquaresUnchecked(pcm, offset, offset + len) >= thresholdSq * len) {
                lastActiveFrame = f;
                break;
            }
        }

        int safePadMs = Math.max(0, padMs);
        int padSamples = (int) Math.round((safePadMs * (double) sampleRate) / 1000.0);
        int start = Math.max(0, firstActiveFrame * frameSamples - padSamples);
        int activeEnd = Math.min(pcm.length, (lastActiveFrame + 1) * frameSamples);
        int end = Math.min(pcm.length, activeEnd + padSamples);
        return Arrays.copyOfRange(pcm, start, end);
    }

    /**
     * Normalizes PCM16 loudness toward {@code targetRms} (default ~4000 / -18 dBFS)
     * with gain capped at {@code maxGain} (default &lt;= 6.0x), followed by a C1-smooth
     * {@code tanh} soft-knee peak limiter guaranteeing zero hard clipping.
     */
    public static short[] normalizeAndLimit(short[] pcm, double targetRms, double maxGain) {
        if (pcm == null) {
            throw new IllegalArgumentException("PCM array must not be null");
        }
        if (pcm.length == 0) {
            return EMPTY_SHORTS;
        }
        double safeTarget = (Double.isFinite(targetRms) && targetRms > 0.0) ? targetRms : DEFAULT_TARGET_RMS;
        double safeMaxGain = (Double.isFinite(maxGain) && maxGain > 0.0) ? maxGain : DEFAULT_MAX_GAIN;

        long sumSq = PcmWavCodec.sumOfSquaresUnchecked(pcm, 0, pcm.length);
        double rms = Math.sqrt((double) sumSq / pcm.length);
        if (rms < MIN_NORMALIZE_RMS) {
            return Arrays.copyOf(pcm, pcm.length);
        }

        double gain = Math.min(safeMaxGain, safeTarget / rms);
        short[] out = new short[pcm.length];
        for (int i = 0; i < pcm.length; i++) {
            double scaled = pcm[i] * gain;
            if (scaled > LIMITER_KNEE_START || scaled < -LIMITER_KNEE_START) {
                scaled = softLimitPeak(scaled);
            }
            out[i] = (short) ((int) (scaled + 32768.5) - 32768);
        }
        return out;
    }

    /**
     * Applies a smooth raised-cosine (half-Hann) fade-in and fade-out of {@code fadeMs}
     * milliseconds to eliminate boundary clicks and pops.
     */
    public static short[] applyFadeDeclick(short[] pcm, int sampleRate, int fadeMs) {
        if (pcm == null) {
            throw new IllegalArgumentException("PCM array must not be null");
        }
        validateSampleRate(sampleRate);
        if (pcm.length == 0) {
            return EMPTY_SHORTS;
        }

        short[] out = Arrays.copyOf(pcm, pcm.length);
        if (fadeMs <= 0) {
            return out;
        }

        int fadeSamples = (int) Math.round((fadeMs * (double) sampleRate) / 1000.0);
        fadeSamples = Math.min(fadeSamples, out.length / 2);
        if (fadeSamples <= 0) {
            return out;
        }

        applyFadeInPlace(out, 0, out.length, fadeSamples);
        return out;
    }

    private static void applyFadeInPlace(short[] buf, int offset, int length, int fadeSamples) {
        int last = offset + length - 1;
        if (fadeSamples == DEFAULT_FADE_SAMPLES_48K) {
            double[] lut = DEFAULT_FADE_LUT_48K;
            for (int i = 0; i < fadeSamples; i++) {
                double w = lut[i];
                buf[offset + i] = clampToShort((int) Math.round(buf[offset + i] * w));
                buf[last - i] = clampToShort((int) Math.round(buf[last - i] * w));
            }
            return;
        }
        double step = Math.PI / fadeSamples;
        double cosStep = Math.cos(step);
        double twoCosStep = 2.0 * cosStep;
        double cPrev = 1.0;
        double cCurr = cosStep;

        buf[offset] = 0;
        buf[last] = 0;
        for (int i = 1; i < fadeSamples; i++) {
            double w = 0.5 * (1.0 - cCurr);
            buf[offset + i] = clampToShort((int) Math.round(buf[offset + i] * w));
            buf[last - i] = clampToShort((int) Math.round(buf[last - i] * w));
            double cNext = twoCosStep * cCurr - cPrev;
            cPrev = cCurr;
            cCurr = cNext;
        }
    }

    /**
     * Full 48 kHz voice mastering chain at unity volume scale ({@code 1.0f}).
     */
    public static short[] masterForPlayback(short[] pcm48k) {
        return masterForPlayback(pcm48k, 1.0f);
    }

    /**
     * Full fused 48 kHz voice mastering chain with single output-array allocation
     * (&gt;75% lower heap allocation than chained multi-pass buffers):
     * 80 Hz DC/rumble blocker -&gt; silence trim (40 ms breath pad) -&gt;
     * zero-phase presence-warmth vocal EQ + -18 dBFS RMS loudness normalize (max 6x) +
     * {@code tanh} soft-knee limiter + volume scale + 8 ms raised-cosine fade de-click.
     */
    public static short[] masterForPlayback(short[] pcm48k, float volumeScale) {
        if (pcm48k == null) {
            throw new IllegalArgumentException("PCM48k array must not be null");
        }
        if (pcm48k.length == 0) {
            return EMPTY_SHORTS;
        }
        ScratchHolder holder = MASTER_SCRATCH.get();
        float[] scratch = holder.acquireSamples(pcm48k.length);
        if (!runMasterPass1(pcm48k, 0, pcm48k.length, scratch, holder)) {
            return EMPTY_SHORTS;
        }
        int trimStart = holder.trimStart;
        int outLen = holder.trimEnd - trimStart;
        short[] out = new short[outLen];

        float safeScale = Float.isFinite(volumeScale)
                ? Math.max(0.0f, Math.min(MAX_VOLUME_SCALE, volumeScale))
                : 1.0f;
        if (safeScale == 0.0f) {
            return out; // Already zero-initialized!
        }

        double rms = Math.sqrt(holder.trimmedSumSq / outLen);
        double gain = (rms < MIN_NORMALIZE_RMS) ? 1.0 : Math.min(DEFAULT_MAX_GAIN, DEFAULT_TARGET_RMS / rms);
        finishMasterPass2(scratch, pcm48k.length, holder, gain, safeScale, out, 0);
        return out;
    }

    /**
     * Zero-allocation reusable-buffer mastering into caller-supplied {@code dst[dstOffset..]}.
     * Returns the number of mastered samples written (0 if the clip trimmed to silence).
     */
    public static int masterForPlaybackInto(
            short[] pcm48k,
            int srcOffset,
            int srcLength,
            float volumeScale,
            short[] dst,
            int dstOffset
    ) {
        if (pcm48k == null) {
            throw new IllegalArgumentException("PCM48k array must not be null");
        }
        if (dst == null) {
            throw new IllegalArgumentException("Destination PCM buffer must not be null");
        }
        if (srcOffset < 0 || srcLength < 0 || srcOffset > pcm48k.length - srcLength) {
            throw new IllegalArgumentException(
                    "Invalid source range: offset=" + srcOffset + ", length=" + srcLength + ", arrayLen=" + pcm48k.length);
        }
        if (dstOffset < 0 || dstOffset > dst.length) {
            throw new IllegalArgumentException("Invalid dstOffset: " + dstOffset);
        }
        if (srcLength == 0) {
            return 0;
        }
        ScratchHolder holder = MASTER_SCRATCH.get();
        float[] scratch = holder.acquireSamples(srcLength);
        if (!runMasterPass1(pcm48k, srcOffset, srcLength, scratch, holder)) {
            return 0;
        }
        int trimStart = holder.trimStart;
        int outLen = holder.trimEnd - trimStart;
        if (dstOffset > dst.length - outLen) {
            throw new IllegalArgumentException(
                    "Destination buffer too small: dstOffset=" + dstOffset + ", required=" + outLen + ", dstLen=" + dst.length);
        }

        float safeScale = Float.isFinite(volumeScale)
                ? Math.max(0.0f, Math.min(MAX_VOLUME_SCALE, volumeScale))
                : 1.0f;
        if (safeScale == 0.0f) {
            Arrays.fill(dst, dstOffset, dstOffset + outLen, (short) 0);
            return outLen;
        }

        double rms = Math.sqrt(holder.trimmedSumSq / outLen);
        double gain = (rms < MIN_NORMALIZE_RMS) ? 1.0 : Math.min(DEFAULT_MAX_GAIN, DEFAULT_TARGET_RMS / rms);
        finishMasterPass2(scratch, srcLength, holder, gain, safeScale, dst, dstOffset);
        return outLen;
    }

    /**
     * Zero-allocation reusable-buffer mastering into {@code dst[0..]}, returning the number of
     * mastered samples written (0 if trimmed to silence).
     */
    public static int masterForPlaybackInto(short[] pcm48k, float volumeScale, short[] dst) {
        if (pcm48k == null) {
            throw new IllegalArgumentException("PCM48k array must not be null");
        }
        return masterForPlaybackInto(pcm48k, 0, pcm48k.length, volumeScale, dst, 0);
    }

    /**
     * Pass 1 of fused mastering: 4x-unrolled Kogge-Stone lookahead 80 Hz DC/rumble HPF in
     * {@code float} (zero XMM spills), computing 10 ms VAD trim bounds, exact trimmed energy,
     * and per-frame peak amplitudes for Pass 2's branchless AVX2 fast path.
     *
     * @return {@code true} if speech activity was detected, {@code false} if all silence.
     */
    private static boolean runMasterPass1(
            short[] pcm48k, int srcOffset, int srcLength, float[] scratch, ScratchHolder holder
    ) {
        int frameCount = (srcLength + MASTER_FRAME_SAMPLES_48K - 1) / MASTER_FRAME_SAMPLES_48K;
        float[] frameMaxArr = holder.acquireFrameMax(frameCount);

        int firstActiveFrame = -1;
        int lastActiveFrame = -1;
        double leadPad0 = 0.0;
        double leadPad1 = 0.0;
        double leadPad2 = 0.0;
        double leadPad3 = 0.0;
        double runningSumSq = 0.0;
        double trimmedSumSq = 0.0;

        float x0 = pcm48k[srcOffset];
        float lp = 0.0f;

        for (int f = 0; f < frameCount; f++) {
            int fStart = f * MASTER_FRAME_SAMPLES_48K;
            int fEnd = Math.min(srcLength, fStart + MASTER_FRAME_SAMPLES_48K);
            int fLen = fEnd - fStart;
            float fSum = 0.0f;
            float fMaxSq4 = 0.0f;

            int i = fStart;
            if (f == 0) {
                scratch[0] = 0.0f;
                i = 1;
            }
            int limit = fEnd - 3;
            for (; i < limit; i += 4) {
                int sIdx = srcOffset + i;
                float dx0 = pcm48k[sIdx] - x0;
                float dx1 = pcm48k[sIdx + 1] - x0;
                float dx2 = pcm48k[sIdx + 2] - x0;
                float dx3 = pcm48k[sIdx + 3] - x0;

                float p0 = HPF_B_48K * dx0;
                float p1 = HPF_B_48K * dx1;
                float p2 = HPF_B_48K * dx2;
                float p3 = HPF_B_48K * dx3;

                float u1 = HPF_A_48K * p0 + p1;
                float q3 = HPF_A_48K * p2 + p3;
                float u2 = HPF_A_48K * u1 + p2;
                float u3 = HPF_A2_48K * u1 + q3;

                float y0 = dx0 - (HPF_A_48K * lp + p0);
                float y1 = dx1 - (HPF_A2_48K * lp + u1);
                float y2 = dx2 - (HPF_A3_48K * lp + u2);
                lp = HPF_A4_48K * lp + u3;
                float y3 = dx3 - lp;

                scratch[i] = y0;
                scratch[i + 1] = y1;
                scratch[i + 2] = y2;
                scratch[i + 3] = y3;

                // sq4 >= max(|y0|, |y1|, |y2|, |y3|)^2 is an airtight upper bound with zero Math.max/Math.abs.
                float sq4 = (y0 * y0 + y1 * y1) + (y2 * y2 + y3 * y3);
                fSum += sq4;
                if (sq4 > fMaxSq4) {
                    fMaxSq4 = sq4;
                }
            }
            for (; i < fEnd; i++) {
                float dx = pcm48k[srcOffset + i] - x0;
                lp = HPF_A_48K * lp + HPF_B_48K * dx;
                float y = dx - lp;
                scratch[i] = y;
                float sq = y * y;
                fSum += sq;
                if (sq > fMaxSq4) {
                    fMaxSq4 = sq;
                }
            }

            frameMaxArr[f] = (float) Math.sqrt(fMaxSq4);
            double frameSumSq = fSum;
            boolean active = frameSumSq >= MASTER_TRIM_THRESH_SQ * fLen;
            if (firstActiveFrame < 0) {
                if (active) {
                    firstActiveFrame = f;
                    lastActiveFrame = f;
                    runningSumSq = leadPad0 + leadPad1 + leadPad2 + leadPad3 + frameSumSq;
                    trimmedSumSq = runningSumSq;
                } else {
                    leadPad0 = leadPad1;
                    leadPad1 = leadPad2;
                    leadPad2 = leadPad3;
                    leadPad3 = frameSumSq;
                }
            } else {
                runningSumSq += frameSumSq;
                if (active) {
                    lastActiveFrame = f;
                    trimmedSumSq = runningSumSq;
                } else if (f - lastActiveFrame <= MASTER_PAD_FRAMES_48K) {
                    trimmedSumSq = runningSumSq;
                }
            }
        }

        if (firstActiveFrame < 0) {
            return false;
        }

        holder.firstActiveFrame = firstActiveFrame;
        holder.lastActiveFrame = lastActiveFrame;
        holder.frameCount = frameCount;
        holder.trimStart = Math.max(0, firstActiveFrame * MASTER_FRAME_SAMPLES_48K - MASTER_PAD_SAMPLES_48K);
        int activeEnd = Math.min(srcLength, (lastActiveFrame + 1) * MASTER_FRAME_SAMPLES_48K);
        holder.trimEnd = Math.min(srcLength, activeEnd + MASTER_PAD_SAMPLES_48K);
        holder.trimmedSumSq = trimmedSumSq;
        return true;
    }

    /**
     * Pass 2 of fused mastering: applies zero-phase presence-warmth EQ, normalization gain,
     * optional volume scale, per-frame proven-safe AVX2 linear fast path (or C1-smooth
     * {@code tanh} soft-knee limiter on hot frames), and 8 ms raised-cosine fade-in/out.
     */
    private static void finishMasterPass2(
            float[] scratch,
            int srcLength,
            ScratchHolder holder,
            double gain,
            float safeScale,
            short[] out,
            int dstOffset
    ) {
        int trimStart = holder.trimStart;
        int outLen = holder.trimEnd - trimStart;
        int fadeSamples = Math.min(DEFAULT_FADE_SAMPLES_48K, outLen / 2);
        int tailStart = outLen - fadeSamples;

        boolean unityScale = (safeScale == 1.0f);
        double scaleD = safeScale;
        float gainF = (float) gain;
        float combinedGainF = (float) (gain * scaleD);

        // Pre-scaled zero-phase 3-tap EQ weights for linear (non-limiting) runs.
        float linC0 = EQ_W0 * combinedGainF;
        float linC4 = EQ_W4 * combinedGainF;

        // Pre-scaled zero-phase 3-tap EQ weights before limiter for hot frames.
        float limC0 = EQ_W0 * gainF;
        float limC4 = EQ_W4 * gainF;

        // Process interior [fadeSamples .. tailStart) in contiguous proven-safe AVX2 cold runs,
        // switching to softLimitPeak ONLY over hot frames (+/-4 sample stencil margin).
        float[] frameMaxArr = holder.frameMax;
        int totalFrames = holder.frameCount;
        float peakGainBound = EQ_L1_BOUND * Math.max(gainF, combinedGainF);

        int safeLo = Math.min(tailStart, Math.max(fadeSamples, EQ_HALF_SPAN - trimStart));
        int safeHi = Math.max(safeLo, Math.min(tailStart, srcLength - EQ_HALF_SPAN - trimStart));

        // Tiny boundary interior samples (only non-empty on ultra-short clips < 16 samples).
        if (fadeSamples < safeLo) {
            renderSampleRangeBounded(scratch, srcLength, trimStart, fadeSamples, safeLo,
                    gain, scaleD, unityScale, out, dstOffset);
        }

        if (safeLo < safeHi) {
            int firstFrame = Math.max(0, (trimStart + safeLo - EQ_HALF_SPAN) / MASTER_FRAME_SAMPLES_48K);
            int lastFrame = Math.min(totalFrames - 1, (trimStart + safeHi - 1 + EQ_HALF_SPAN) / MASTER_FRAME_SAMPLES_48K);

            int cursor = safeLo;
            for (int f = firstFrame; f <= lastFrame && cursor < safeHi; f++) {
                if (frameMaxArr[f] * peakGainBound <= LIMITER_KNEE_F) {
                    continue;
                }
                // Hot frame f: any sample in [hotLo, hotHi) has +/-4 stencil reaching frame f.
                int hotLo = Math.max(cursor, f * MASTER_FRAME_SAMPLES_48K - EQ_HALF_SPAN - trimStart);
                int hotHi = Math.min(safeHi, (f + 1) * MASTER_FRAME_SAMPLES_48K + EQ_HALF_SPAN - trimStart);
                if (cursor < hotLo) {
                    renderLinearEqRun(scratch, trimStart, cursor, hotLo, linC0, linC4, out, dstOffset);
                }
                if (hotLo < hotHi) {
                    renderLimitedEqRun(scratch, trimStart, hotLo, hotHi, limC0, limC4, scaleD, unityScale, out, dstOffset);
                    cursor = hotHi;
                }
            }
            if (cursor < safeHi) {
                renderLinearEqRun(scratch, trimStart, cursor, safeHi, linC0, linC4, out, dstOffset);
            }
        }

        if (safeHi < tailStart) {
            renderSampleRangeBounded(scratch, srcLength, trimStart, Math.max(fadeSamples, safeHi), tailStart,
                    gain, scaleD, unityScale, out, dstOffset);
        }

        // Raised-cosine fade-in [0 .. fadeSamples) and fade-out [tailStart .. outLen).
        applyFadedEdgesEq(scratch, srcLength, trimStart, outLen, fadeSamples, gain, scaleD, unityScale, out, dstOffset);
    }

    private static void renderLinearEqRun(
            float[] scratch, int trimStart, int lo, int hi, float linC0, float linC4, short[] out, int dstOffset
    ) {
        if (dstOffset == 0) {
            for (int i = lo; i < hi; i++) {
                int p = trimStart + i;
                float s = linC0 * scratch[p] + linC4 * (scratch[p - 4] + scratch[p + 4]);
                out[i] = (short) ((int) (s + 32768.5f) - 32768);
            }
            return;
        }
        for (int i = lo; i < hi; i++) {
            int p = trimStart + i;
            float s = linC0 * scratch[p] + linC4 * (scratch[p - 4] + scratch[p + 4]);
            out[dstOffset + i] = (short) ((int) (s + 32768.5f) - 32768);
        }
    }

    private static void renderLimitedEqRun(
            float[] scratch,
            int trimStart,
            int lo,
            int hi,
            float limC0,
            float limC4,
            double scaleD,
            boolean unityScale,
            short[] out,
            int dstOffset
    ) {
        if (unityScale) {
            for (int i = lo; i < hi; i++) {
                int p = trimStart + i;
                float s = limC0 * scratch[p] + limC4 * (scratch[p - 4] + scratch[p + 4]);
                if (s > LIMITER_KNEE_F || s < -LIMITER_KNEE_F) {
                    s = (float) softLimitPeak(s);
                }
                out[dstOffset + i] = (short) ((int) (s + 32768.5f) - 32768);
            }
            return;
        }
        for (int i = lo; i < hi; i++) {
            int p = trimStart + i;
            double s = limC0 * scratch[p] + limC4 * (scratch[p - 4] + scratch[p + 4]);
            if (s > LIMITER_KNEE_START || s < -LIMITER_KNEE_START) {
                s = softLimitPeak(s);
            }
            s *= scaleD;
            if (s > LIMITER_KNEE_START || s < -LIMITER_KNEE_START) {
                s = softLimitPeak(s);
            }
            out[dstOffset + i] = (short) ((int) (s + 32768.5) - 32768);
        }
    }

    private static void renderSampleRangeBounded(
            float[] scratch,
            int srcLength,
            int trimStart,
            int lo,
            int hi,
            double gain,
            double scaleD,
            boolean unityScale,
            short[] out,
            int dstOffset
    ) {
        int lastSrc = srcLength - 1;
        for (int i = lo; i < hi; i++) {
            int p = trimStart + i;
            double eq = evalEqBounded(scratch, p, lastSrc);
            double s = softLimit(eq * gain);
            if (!unityScale) {
                s = softLimit(s * scaleD);
            }
            out[dstOffset + i] = (short) ((int) (s + 32768.5) - 32768);
        }
    }

    private static void applyFadedEdgesEq(
            float[] scratch,
            int srcLength,
            int trimStart,
            int outLen,
            int fadeSamples,
            double gain,
            double scaleD,
            boolean unityScale,
            short[] out,
            int dstOffset
    ) {
        if (fadeSamples <= 0) {
            return;
        }
        int lastSrc = srcLength - 1;
        int lastTrimSrc = trimStart + outLen - 1;
        int lastDst = dstOffset + outLen - 1;

        out[dstOffset] = 0;
        out[lastDst] = 0;

        if (fadeSamples == DEFAULT_FADE_SAMPLES_48K) {
            double[] lut = DEFAULT_FADE_LUT_48K;
            for (int i = 1; i < fadeSamples; i++) {
                double w = lut[i];
                double head = softLimit(evalEqBounded(scratch, trimStart + i, lastSrc) * gain);
                double tail = softLimit(evalEqBounded(scratch, lastTrimSrc - i, lastSrc) * gain);
                if (!unityScale) {
                    head = softLimit(head * scaleD);
                    tail = softLimit(tail * scaleD);
                }
                out[dstOffset + i] = clampToShort((int) Math.round(head * w));
                out[lastDst - i] = clampToShort((int) Math.round(tail * w));
            }
            return;
        }

        double step = Math.PI / fadeSamples;
        double cosStep = Math.cos(step);
        double twoCosStep = 2.0 * cosStep;
        double cPrev = 1.0;
        double cCurr = cosStep;
        for (int i = 1; i < fadeSamples; i++) {
            double w = 0.5 * (1.0 - cCurr);
            double head = softLimit(evalEqBounded(scratch, trimStart + i, lastSrc) * gain);
            double tail = softLimit(evalEqBounded(scratch, lastTrimSrc - i, lastSrc) * gain);
            if (!unityScale) {
                head = softLimit(head * scaleD);
                tail = softLimit(tail * scaleD);
            }
            out[dstOffset + i] = clampToShort((int) Math.round(head * w));
            out[lastDst - i] = clampToShort((int) Math.round(tail * w));
            double cNext = twoCosStep * cCurr - cPrev;
            cPrev = cCurr;
            cCurr = cNext;
        }
    }

    private static double evalEqBounded(float[] scratch, int p, int lastSrc) {
        if (p >= EQ_HALF_SPAN && p + EQ_HALF_SPAN <= lastSrc) {
            return EQ_W0 * scratch[p] + EQ_W4 * (scratch[p - 4] + scratch[p + 4]);
        }
        int pm4 = Math.max(0, p - 4);
        int pp4 = Math.min(lastSrc, p + 4);
        return EQ_W0 * scratch[p] + EQ_W4 * (scratch[pm4] + scratch[pp4]);
    }

    /**
     * Computes the exact frame count for {@link #extractAmplitudeEnvelope(short[], int)}
     * and {@link #extractAmplitudeEnvelopeInto}.
     */
    public static int computeEnvelopeLength(int sampleCount, int frameMs) {
        if (frameMs <= 0) {
            throw new IllegalArgumentException("frameMs must be > 0: " + frameMs);
        }
        if (sampleCount <= 0) {
            return 0;
        }
        int frameSamples = Math.max(1, (int) Math.round((frameMs * (double) PcmWavCodec.SAMPLE_RATE_SVC) / 1000.0));
        return (sampleCount + frameSamples - 1) / frameSamples;
    }

    /**
     * Extracts a normalized {@code [0.0..1.0]} RMS amplitude envelope at the default
     * 50 ms frame cadence (20 Hz).
     */
    public static float[] extractAmplitudeEnvelope(short[] pcm48k) {
        return extractAmplitudeEnvelope(pcm48k, DEFAULT_ENVELOPE_FRAME_MS);
    }

    /**
     * Extracts a calibrated {@code [0.0..1.0]} RMS amplitude envelope from 48 kHz mono PCM16.
     *
     * <p>Calibrated for mastered speech (-18 dBFS / RMS ~4000) so active speech peaks
     * land in {@code 0.65..1.0} and silence pauses drop cleanly to {@code 0.0}.</p>
     */
    public static float[] extractAmplitudeEnvelope(short[] pcm48k, int frameMs) {
        if (pcm48k == null) {
            throw new IllegalArgumentException("PCM48k array must not be null");
        }
        if (frameMs <= 0) {
            throw new IllegalArgumentException("frameMs must be > 0: " + frameMs);
        }
        if (pcm48k.length == 0) {
            return EMPTY_FLOATS;
        }

        int frameSamples = Math.max(1, (int) Math.round((frameMs * (double) PcmWavCodec.SAMPLE_RATE_SVC) / 1000.0));
        int frameCount = (pcm48k.length + frameSamples - 1) / frameSamples;
        float[] envelope = new float[frameCount];
        extractEnvelopeUnchecked(pcm48k, 0, pcm48k.length, frameSamples, frameCount, envelope, 0);
        return envelope;
    }

    /**
     * Zero-allocation reusable-buffer amplitude envelope extraction into {@code dst[dstOffset..]}.
     * Returns the number of envelope frames written.
     */
    public static int extractAmplitudeEnvelopeInto(
            short[] pcm48k, int offset, int length, int frameMs, float[] dst, int dstOffset
    ) {
        if (pcm48k == null) {
            throw new IllegalArgumentException("PCM48k array must not be null");
        }
        if (dst == null) {
            throw new IllegalArgumentException("Destination envelope buffer must not be null");
        }
        if (frameMs <= 0) {
            throw new IllegalArgumentException("frameMs must be > 0: " + frameMs);
        }
        if (offset < 0 || length < 0 || offset > pcm48k.length - length) {
            throw new IllegalArgumentException(
                    "Invalid PCM range: offset=" + offset + ", length=" + length + ", arrayLen=" + pcm48k.length);
        }
        if (length == 0) {
            return 0;
        }
        int frameSamples = Math.max(1, (int) Math.round((frameMs * (double) PcmWavCodec.SAMPLE_RATE_SVC) / 1000.0));
        int frameCount = (length + frameSamples - 1) / frameSamples;
        if (dstOffset < 0 || dstOffset > dst.length - frameCount) {
            throw new IllegalArgumentException(
                    "Destination envelope buffer too small: dstOffset=" + dstOffset + ", required=" + frameCount + ", dstLen=" + dst.length);
        }
        extractEnvelopeUnchecked(pcm48k, offset, length, frameSamples, frameCount, dst, dstOffset);
        return frameCount;
    }

    private static void extractEnvelopeUnchecked(
            short[] pcm48k, int baseOffset, int totalLen, int frameSamples, int frameCount, float[] dst, int dstOffset
    ) {
        int endAll = baseOffset + totalLen;
        for (int f = 0; f < frameCount; f++) {
            int start = baseOffset + f * frameSamples;
            int end = Math.min(endAll, start + frameSamples);
            int len = end - start;
            long sumSq = PcmWavCodec.sumOfSquaresUnchecked(pcm48k, start, end);
            if ((double) sumSq <= ENVELOPE_NOISE_FLOOR_SQ * len) {
                dst[dstOffset + f] = 0.0f;
            } else {
                double rms = Math.sqrt((double) sumSq / len);
                double linear = Math.min(1.0, (rms - ENVELOPE_NOISE_FLOOR_RMS) * ENVELOPE_INV_SPAN);
                dst[dstOffset + f] = (float) Math.min(1.0, Math.pow(linear, ENVELOPE_GAMMA));
            }
        }
    }

    /**
     * C1-continuous soft-knee {@code tanh} limiter.
     * Linear below {@link #LIMITER_KNEE_START}, smoothly saturating strictly below {@link #LIMITER_CEILING}.
     */
    private static double softLimit(double sample) {
        if (sample <= LIMITER_KNEE_START && sample >= -LIMITER_KNEE_START) {
            return sample;
        }
        return softLimitPeak(sample);
    }

    private static double softLimitPeak(double sample) {
        double abs = Math.abs(sample);
        double excess = abs - LIMITER_KNEE_START;
        double limited = LIMITER_KNEE_START + LIMITER_HEADROOM * Math.tanh(excess * LIMITER_INV_HEADROOM);
        return Math.copySign(limited, sample);
    }

    private static void validateSampleRate(int sampleRate) {
        if (sampleRate < PcmWavCodec.MIN_SAMPLE_RATE || sampleRate > PcmWavCodec.MAX_SAMPLE_RATE) {
            throw new IllegalArgumentException(
                    "Sample rate out of supported range ["
                            + PcmWavCodec.MIN_SAMPLE_RATE + ", "
                            + PcmWavCodec.MAX_SAMPLE_RATE + "]: " + sampleRate);
        }
    }

    private static short clampToShort(int value) {
        return (short) Math.max(Short.MIN_VALUE, Math.min(Short.MAX_VALUE, value));
    }

    private static short clampRoundFloat(float value) {
        if (value >= 32767.0f) {
            return Short.MAX_VALUE;
        }
        if (value <= -32768.0f) {
            return Short.MIN_VALUE;
        }
        return (short) ((int) (value + 32768.5f) - 32768);
    }
}
