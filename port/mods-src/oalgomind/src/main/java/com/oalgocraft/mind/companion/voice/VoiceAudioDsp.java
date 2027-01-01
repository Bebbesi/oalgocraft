package com.oalgocraft.mind.companion.voice;

import java.util.Arrays;

/**
 * Pure-Java voice DSP mastering and amplitude envelope pipeline.
 *
 * <p>Provides Catmull-Rom cubic resampling, 80 Hz DC/rumble high-pass filtering,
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

    private static final int TRIM_ANALYSIS_FRAME_MS = 10;
    private static final double MIN_NORMALIZE_RMS = 1e-6;
    private static final float MAX_VOLUME_SCALE = 2.0f;

    private VoiceAudioDsp() {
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
        validateSampleRate(srcRate);
        validateSampleRate(dstRate);
        if (samples.length == 0) {
            return new short[0];
        }
        if (srcRate == dstRate) {
            return Arrays.copyOf(samples, samples.length);
        }

        // Exact box-filter downsampling when reducing sample rate.
        if (srcRate > dstRate) {
            if (srcRate % dstRate == 0) {
                int factor = srcRate / dstRate;
                int outLen = Math.max(1, samples.length / factor);
                if (outLen > PcmWavCodec.MAX_RESAMPLED_SAMPLES) {
                    throw new IllegalArgumentException("Resampled audio exceeds max sample cap: " + outLen);
                }
                short[] out = new short[outLen];
                for (int i = 0; i < outLen; i++) {
                    int start = i * factor;
                    int end = Math.min(samples.length, start + factor);
                    long sum = 0L;
                    for (int j = start; j < end; j++) {
                        sum += samples[j];
                    }
                    out[i] = clampToShort((int) Math.round((double) sum / (end - start)));
                }
                return out;
            }

            long outLenLong = Math.max(1L, Math.round(((double) samples.length * dstRate) / srcRate));
            if (outLenLong > PcmWavCodec.MAX_RESAMPLED_SAMPLES) {
                throw new IllegalArgumentException("Resampled audio exceeds max sample cap: " + outLenLong);
            }
            int outLen = (int) outLenLong;
            short[] out = new short[outLen];
            double ratio = (double) srcRate / dstRate;
            for (int i = 0; i < outLen; i++) {
                double spanStart = i * ratio;
                double spanEnd = Math.min(samples.length, (i + 1) * ratio);
                int first = Math.min(samples.length - 1, (int) Math.floor(spanStart));
                int last = Math.min(samples.length - 1, Math.max(first, (int) Math.ceil(spanEnd) - 1));
                double weightedSum = 0.0;
                double weightTotal = 0.0;
                for (int j = first; j <= last; j++) {
                    double overlap = Math.min(spanEnd, j + 1.0) - Math.max(spanStart, j);
                    if (overlap > 0.0) {
                        weightedSum += samples[j] * overlap;
                        weightTotal += overlap;
                    }
                }
                double avg = weightTotal > 0.0 ? (weightedSum / weightTotal) : samples[first];
                out[i] = clampToShort((int) Math.round(avg));
            }
            return out;
        }

        // Upsampling via 4-point Catmull-Rom cubic spline interpolation.
        long outLenLong = Math.max(1L, Math.round(((double) samples.length * dstRate) / srcRate));
        if (outLenLong > PcmWavCodec.MAX_RESAMPLED_SAMPLES) {
            throw new IllegalArgumentException("Resampled audio exceeds max sample cap: " + outLenLong);
        }
        int outLen = (int) outLenLong;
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
            double interpolated = 0.5 * (
                    (2.0 * y1)
                    + (-y0 + y2) * t
                    + (2.0 * y0 - 5.0 * y1 + 4.0 * y2 - y3) * t2
                    + (-y0 + 3.0 * y1 - 3.0 * y2 + y3) * t3
            );
            out[i] = clampToShort((int) Math.round(interpolated));
        }
        return out;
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
            return new short[0];
        }

        double alpha = 1.0 / (1.0 + (2.0 * Math.PI * DEFAULT_HPF_CUTOFF_HZ) / sampleRate);
        short[] out = new short[pcm.length];
        double prevX = pcm[0];
        double prevY = 0.0;
        out[0] = 0;
        for (int i = 1; i < pcm.length; i++) {
            double x = pcm[i];
            double y = alpha * (prevY + x - prevX);
            out[i] = clampToShort((int) Math.round(y));
            prevX = x;
            prevY = y;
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
            return new short[0];
        }
        if (thresholdRms == 0.0) {
            return Arrays.copyOf(pcm, pcm.length);
        }

        int frameSamples = Math.max(1, (sampleRate * TRIM_ANALYSIS_FRAME_MS) / 1000);
        int frameCount = (pcm.length + frameSamples - 1) / frameSamples;

        int firstActiveFrame = -1;
        for (int f = 0; f < frameCount; f++) {
            int offset = f * frameSamples;
            int len = Math.min(frameSamples, pcm.length - offset);
            if (PcmWavCodec.computeRms(pcm, offset, len) >= thresholdRms) {
                firstActiveFrame = f;
                break;
            }
        }
        if (firstActiveFrame < 0) {
            return new short[0];
        }

        int lastActiveFrame = firstActiveFrame;
        for (int f = frameCount - 1; f > firstActiveFrame; f--) {
            int offset = f * frameSamples;
            int len = Math.min(frameSamples, pcm.length - offset);
            if (PcmWavCodec.computeRms(pcm, offset, len) >= thresholdRms) {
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
            return new short[0];
        }
        double safeTarget = (Double.isFinite(targetRms) && targetRms > 0.0) ? targetRms : DEFAULT_TARGET_RMS;
        double safeMaxGain = (Double.isFinite(maxGain) && maxGain > 0.0) ? maxGain : DEFAULT_MAX_GAIN;

        double rms = PcmWavCodec.computeRms(pcm);
        if (rms < MIN_NORMALIZE_RMS) {
            return Arrays.copyOf(pcm, pcm.length);
        }

        double gain = Math.min(safeMaxGain, safeTarget / rms);
        short[] out = new short[pcm.length];
        for (int i = 0; i < pcm.length; i++) {
            double scaled = pcm[i] * gain;
            out[i] = clampToShort((int) Math.round(softLimit(scaled)));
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
            return new short[0];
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

        for (int i = 0; i < fadeSamples; i++) {
            double weight = 0.5 * (1.0 - Math.cos((Math.PI * i) / fadeSamples));
            out[i] = clampToShort((int) Math.round(out[i] * weight));
            int tailIdx = out.length - 1 - i;
            out[tailIdx] = clampToShort((int) Math.round(out[tailIdx] * weight));
        }
        return out;
    }

    /**
     * Full 48 kHz voice mastering chain at unity volume scale ({@code 1.0f}).
     */
    public static short[] masterForPlayback(short[] pcm48k) {
        return masterForPlayback(pcm48k, 1.0f);
    }

    /**
     * Full 48 kHz voice mastering chain:
     * DC-blocker (80 Hz) -&gt; silence trim (40 ms pad) -&gt; RMS normalize (-18 dBFS, max 6x) +
     * {@code tanh} soft limiter -&gt; volume scale (soft-limited) -&gt; 8 ms raised-cosine fade de-click.
     */
    public static short[] masterForPlayback(short[] pcm48k, float volumeScale) {
        if (pcm48k == null) {
            throw new IllegalArgumentException("PCM48k array must not be null");
        }
        if (pcm48k.length == 0) {
            return new short[0];
        }

        short[] dcRemoved = removeDcAndRumble(pcm48k, PcmWavCodec.SAMPLE_RATE_SVC);
        short[] trimmed = trimSilence(dcRemoved, PcmWavCodec.SAMPLE_RATE_SVC,
                DEFAULT_TRIM_THRESHOLD_RMS, DEFAULT_TRIM_PAD_MS);
        if (trimmed.length == 0) {
            return new short[0];
        }

        short[] normalized = normalizeAndLimit(trimmed, DEFAULT_TARGET_RMS, DEFAULT_MAX_GAIN);

        float safeScale = Float.isFinite(volumeScale)
                ? Math.max(0.0f, Math.min(MAX_VOLUME_SCALE, volumeScale))
                : 1.0f;
        short[] scaled;
        if (safeScale == 1.0f) {
            scaled = normalized;
        } else if (safeScale == 0.0f) {
            scaled = new short[normalized.length];
        } else {
            scaled = new short[normalized.length];
            for (int i = 0; i < normalized.length; i++) {
                scaled[i] = clampToShort((int) Math.round(softLimit(normalized[i] * (double) safeScale)));
            }
        }

        return applyFadeDeclick(scaled, PcmWavCodec.SAMPLE_RATE_SVC, DEFAULT_FADE_MS);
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
            return new float[0];
        }

        int frameSamples = Math.max(1, (int) Math.round((frameMs * (double) PcmWavCodec.SAMPLE_RATE_SVC) / 1000.0));
        int frameCount = (pcm48k.length + frameSamples - 1) / frameSamples;
        float[] envelope = new float[frameCount];
        double span = ENVELOPE_REFERENCE_RMS - ENVELOPE_NOISE_FLOOR_RMS;

        for (int f = 0; f < frameCount; f++) {
            int offset = f * frameSamples;
            int len = Math.min(frameSamples, pcm48k.length - offset);
            double rms = PcmWavCodec.computeRms(pcm48k, offset, len);
            if (rms <= ENVELOPE_NOISE_FLOOR_RMS) {
                envelope[f] = 0.0f;
            } else {
                double linear = Math.min(1.0, (rms - ENVELOPE_NOISE_FLOOR_RMS) / span);
                envelope[f] = (float) Math.min(1.0, Math.pow(linear, ENVELOPE_GAMMA));
            }
        }
        return envelope;
    }

    /**
     * C1-continuous soft-knee {@code tanh} limiter.
     * Linear below {@link #LIMITER_KNEE_START}, smoothly saturating below {@link #LIMITER_CEILING}.
     */
    private static double softLimit(double sample) {
        double abs = Math.abs(sample);
        if (abs <= LIMITER_KNEE_START) {
            return sample;
        }
        double headroom = LIMITER_CEILING - LIMITER_KNEE_START;
        double excess = abs - LIMITER_KNEE_START;
        double limited = LIMITER_KNEE_START + headroom * Math.tanh(excess / headroom);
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
        if (value > Short.MAX_VALUE) {
            return Short.MAX_VALUE;
        }
        if (value < Short.MIN_VALUE) {
            return Short.MIN_VALUE;
        }
        return (short) value;
    }
}
