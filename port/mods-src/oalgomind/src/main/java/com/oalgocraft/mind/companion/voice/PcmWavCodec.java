package com.oalgocraft.mind.companion.voice;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;
import java.util.Locale;

/**
 * Pure-Java RIFF/WAVE PCM16 codec, stereo-to-mono downmixer, resampler,
 * and RMS helper with strict safety caps. Zero external or Minecraft dependencies.
 */
public final class PcmWavCodec {
    /** Strict transport/input safety cap: 2 MiB. */
    public static final int MAX_AUDIO_BYTES = 2 * 1024 * 1024;
    /** Maximum PCM16 mono sample count inside {@link #MAX_AUDIO_BYTES}. */
    public static final int MAX_PCM_SAMPLES = MAX_AUDIO_BYTES / 2;
    /** Maximum resampled 48 kHz mono buffer length (60 seconds) to prevent OOM while allowing long 16/24 kHz WAVs. */
    public static final int MAX_RESAMPLED_SAMPLES = 48_000 * 60;

    public static final int SAMPLE_RATE_SVC = 48_000;
    public static final int SAMPLE_RATE_STT = 16_000;
    public static final int MIN_SAMPLE_RATE = 8_000;
    public static final int MAX_SAMPLE_RATE = 48_000;

    private static final byte[] PCM_EXTENSIBLE_GUID = new byte[]{
            0x01, 0x00, 0x00, 0x00,
            0x00, 0x00,
            0x10, 0x00,
            (byte) 0x80, 0x00,
            0x00, (byte) 0xAA, 0x00, 0x38, (byte) 0x9B, 0x71
    };

    private PcmWavCodec() {
    }

    /**
     * Decoded mono PCM16 audio extracted from a RIFF/WAVE buffer.
     */
    public record WavData(short[] monoSamples, int sampleRate, int sourceChannels) {
        public WavData {
            if (monoSamples == null) {
                throw new IllegalArgumentException("monoSamples must not be null");
            }
            monoSamples = monoSamples.clone();
        }

        @Override
        public short[] monoSamples() {
            return monoSamples.clone();
        }

        public int sampleCount() {
            return monoSamples.length;
        }

        public long durationMs() {
            if (sampleRate <= 0 || monoSamples.length == 0) {
                return 0L;
            }
            return Math.round((monoSamples.length * 1000.0) / sampleRate);
        }
    }

    /**
     * Parses a RIFF/WAVE PCM16 (mono or stereo, 8-48 kHz) byte array into mono PCM16 samples.
     */
    public static WavData parseWav(byte[] wavBytes) {
        if (wavBytes == null || wavBytes.length == 0) {
            throw new IllegalArgumentException("WAV payload is empty");
        }
        if (wavBytes.length > MAX_AUDIO_BYTES) {
            throw new IllegalArgumentException("WAV payload exceeds max size of " + MAX_AUDIO_BYTES + " bytes: " + wavBytes.length);
        }
        if (wavBytes.length < 44) {
            throw new IllegalArgumentException("WAV payload too short: " + wavBytes.length + " bytes");
        }
        if (!matchesAscii(wavBytes, 0, "RIFF") || !matchesAscii(wavBytes, 8, "WAVE")) {
            throw new IllegalArgumentException("Invalid WAV header (expected RIFF/WAVE)");
        }

        ByteBuffer buf = ByteBuffer.wrap(wavBytes).order(ByteOrder.LITTLE_ENDIAN);
        boolean foundFmt = false;
        int audioFormat = 0;
        int channels = 0;
        int sampleRate = 0;
        int bitsPerSample = 0;
        int dataOffset = -1;
        int dataSize = -1;

        int offset = 12;
        while (offset + 8 <= wavBytes.length) {
            String chunkId = readAscii(wavBytes, offset, 4);
            long chunkSizeUnsigned = Integer.toUnsignedLong(buf.getInt(offset + 4));
            int payloadStart = offset + 8;
            if (payloadStart + chunkSizeUnsigned > wavBytes.length) {
                // Allow slightly overstated RIFF data chunk only if invalid? No: reject truncated/corrupt payloads strictly.
                throw new IllegalArgumentException("WAV chunk '" + chunkId + "' extends past end of buffer");
            }
            int chunkSize = (int) chunkSizeUnsigned;

            if ("fmt ".equals(chunkId)) {
                if (chunkSize < 16) {
                    throw new IllegalArgumentException("WAV fmt chunk too short: " + chunkSize);
                }
                audioFormat = Short.toUnsignedInt(buf.getShort(payloadStart));
                channels = Short.toUnsignedInt(buf.getShort(payloadStart + 2));
                sampleRate = buf.getInt(payloadStart + 4);
                bitsPerSample = Short.toUnsignedInt(buf.getShort(payloadStart + 14));

                if (audioFormat == 0xFFFE) {
                    if (chunkSize < 40) {
                        throw new IllegalArgumentException("WAV extensible fmt chunk too short: " + chunkSize);
                    }
                    boolean isPcmGuid = true;
                    for (int i = 0; i < PCM_EXTENSIBLE_GUID.length; i++) {
                        if (wavBytes[payloadStart + 24 + i] != PCM_EXTENSIBLE_GUID[i]) {
                            isPcmGuid = false;
                            break;
                        }
                    }
                    if (!isPcmGuid) {
                        throw new IllegalArgumentException("Unsupported WAV extensible sub-format (only PCM16 is supported)");
                    }
                    audioFormat = 1;
                }
                foundFmt = true;
            } else if ("data".equals(chunkId)) {
                dataOffset = payloadStart;
                dataSize = chunkSize;
                if (foundFmt) {
                    break;
                }
            }

            long nextOffset = (long) payloadStart + chunkSizeUnsigned + (chunkSizeUnsigned & 1L);
            if (nextOffset > wavBytes.length) {
                break;
            }
            offset = (int) nextOffset;
        }

        if (!foundFmt) {
            throw new IllegalArgumentException("WAV missing fmt chunk");
        }
        if (audioFormat != 1) {
            throw new IllegalArgumentException("Unsupported WAV audio format: " + audioFormat + " (only PCM=1 supported)");
        }
        if (bitsPerSample != 16) {
            throw new IllegalArgumentException("Unsupported WAV bit depth: " + bitsPerSample + " (only 16-bit PCM supported)");
        }
        if (channels != 1 && channels != 2) {
            throw new IllegalArgumentException("Unsupported WAV channel count: " + channels + " (only mono/stereo supported)");
        }
        validateSampleRate(sampleRate);

        if (dataOffset < 0 || dataSize <= 0) {
            throw new IllegalArgumentException("WAV missing or empty data chunk");
        }
        int frameBytes = channels * 2;
        if (dataSize % frameBytes != 0) {
            throw new IllegalArgumentException("WAV data size is not aligned to PCM16 frame size " + frameBytes);
        }
        int frameCount = dataSize / frameBytes;
        if (frameCount > MAX_PCM_SAMPLES) {
            throw new IllegalArgumentException("WAV sample count exceeds max limit: " + frameCount);
        }

        short[] mono = new short[frameCount];
        if (channels == 1) {
            for (int i = 0; i < frameCount; i++) {
                mono[i] = buf.getShort(dataOffset + i * 2);
            }
        } else {
            for (int i = 0; i < frameCount; i++) {
                int base = dataOffset + i * 4;
                int left = buf.getShort(base);
                int right = buf.getShort(base + 2);
                mono[i] = (short) ((left + right) / 2);
            }
        }
        return new WavData(mono, sampleRate, channels);
    }

    /**
     * Encodes mono PCM16 samples as a standard 44-byte-header RIFF/WAVE byte array.
     */
    public static byte[] encodeWavMono16(short[] pcm, int sampleRate) {
        if (pcm == null) {
            throw new IllegalArgumentException("PCM array must not be null");
        }
        validateSampleRate(sampleRate);
        long dataBytes = (long) pcm.length * 2L;
        long totalBytes = 44L + dataBytes;
        if (totalBytes > MAX_AUDIO_BYTES) {
            throw new IllegalArgumentException("Encoded WAV exceeds max size of " + MAX_AUDIO_BYTES + " bytes: " + totalBytes);
        }

        byte[] out = new byte[(int) totalBytes];
        ByteBuffer buf = ByteBuffer.wrap(out).order(ByteOrder.LITTLE_ENDIAN);
        buf.put((byte) 'R').put((byte) 'I').put((byte) 'F').put((byte) 'F');
        buf.putInt((int) (36L + dataBytes));
        buf.put((byte) 'W').put((byte) 'A').put((byte) 'V').put((byte) 'E');
        buf.put((byte) 'f').put((byte) 'm').put((byte) 't').put((byte) ' ');
        buf.putInt(16);
        buf.putShort((short) 1); // PCM
        buf.putShort((short) 1); // Mono
        buf.putInt(sampleRate);
        buf.putInt(sampleRate * 2); // Byte rate
        buf.putShort((short) 2); // Block align
        buf.putShort((short) 16); // Bits per sample
        buf.put((byte) 'd').put((byte) 'a').put((byte) 't').put((byte) 'a');
        buf.putInt((int) dataBytes);
        for (short s : pcm) {
            buf.putShort(s);
        }
        return out;
    }

    /**
     * Parses raw little-endian signed 16-bit PCM bytes into mono PCM16 samples.
     */
    public static short[] parseRawPcm16(byte[] pcmBytes, int channels) {
        if (pcmBytes == null || pcmBytes.length == 0) {
            throw new IllegalArgumentException("Raw PCM payload is empty");
        }
        if (pcmBytes.length > MAX_AUDIO_BYTES) {
            throw new IllegalArgumentException("Raw PCM payload exceeds max size of " + MAX_AUDIO_BYTES + " bytes: " + pcmBytes.length);
        }
        if (channels != 1 && channels != 2) {
            throw new IllegalArgumentException("Unsupported PCM channel count: " + channels);
        }
        int frameBytes = channels * 2;
        if (pcmBytes.length % frameBytes != 0) {
            throw new IllegalArgumentException("Raw PCM length " + pcmBytes.length + " not aligned to " + frameBytes + " bytes");
        }
        int frameCount = pcmBytes.length / frameBytes;
        ByteBuffer buf = ByteBuffer.wrap(pcmBytes).order(ByteOrder.LITTLE_ENDIAN);
        short[] mono = new short[frameCount];
        if (channels == 1) {
            for (int i = 0; i < frameCount; i++) {
                mono[i] = buf.getShort(i * 2);
            }
        } else {
            for (int i = 0; i < frameCount; i++) {
                int left = buf.getShort(i * 4);
                int right = buf.getShort(i * 4 + 2);
                mono[i] = (short) ((left + right) / 2);
            }
        }
        return mono;
    }

    /**
     * Converts mono PCM16 samples to little-endian bytes (enforces {@link #MAX_AUDIO_BYTES}).
     */
    public static byte[] pcm16ToLittleEndianBytes(short[] pcm) {
        if (pcm == null) {
            throw new IllegalArgumentException("PCM array must not be null");
        }
        long byteLen = (long) pcm.length * 2L;
        if (byteLen > MAX_AUDIO_BYTES) {
            throw new IllegalArgumentException("PCM payload exceeds max size of " + MAX_AUDIO_BYTES + " bytes: " + byteLen);
        }
        byte[] out = new byte[(int) byteLen];
        ByteBuffer buf = ByteBuffer.wrap(out).order(ByteOrder.LITTLE_ENDIAN);
        for (short s : pcm) {
            buf.putShort(s);
        }
        return out;
    }

    /**
     * Downmixes interleaved stereo PCM16 samples to mono.
     */
    public static short[] stereoToMono(short[] interleavedStereo) {
        if (interleavedStereo == null || interleavedStereo.length == 0) {
            return new short[0];
        }
        if ((interleavedStereo.length & 1) != 0) {
            throw new IllegalArgumentException("Stereo PCM sample count must be even: " + interleavedStereo.length);
        }
        int frames = interleavedStereo.length / 2;
        short[] mono = new short[frames];
        for (int i = 0; i < frames; i++) {
            int left = interleavedStereo[i * 2];
            int right = interleavedStereo[i * 2 + 1];
            mono[i] = (short) ((left + right) / 2);
        }
        return mono;
    }

    /**
     * Decodes a WAV or raw PCM16 payload (per {@code format}) and resamples it to 48 kHz mono PCM16
     * using Catmull-Rom cubic interpolation ({@link VoiceAudioDsp#resampleCubic}) for clean upsampling.
     */
    public static short[] decodeToMono48k(byte[] audioBytes, String format) {
        if (audioBytes == null || audioBytes.length == 0) {
            throw new IllegalArgumentException("Audio payload is empty");
        }
        if (audioBytes.length > MAX_AUDIO_BYTES) {
            throw new IllegalArgumentException("Audio payload exceeds max size of " + MAX_AUDIO_BYTES + " bytes: " + audioBytes.length);
        }
        String fmt = format == null ? "" : format.trim().toLowerCase(Locale.ROOT);
        if (fmt.isEmpty() || "auto".equals(fmt)) {
            fmt = isWavHeader(audioBytes) ? "wav" : "pcm16_48k";
        }
        return switch (fmt) {
            case "wav", "wave", "audio/wav", "audio/x-wav" -> {
                WavData wav = parseWav(audioBytes);
                yield VoiceAudioDsp.resampleCubic(wav.monoSamples(), wav.sampleRate(), SAMPLE_RATE_SVC);
            }
            case "pcm", "pcm16", "pcm48k", "pcm16_48k", "s16le_48k" -> parseRawPcm16(audioBytes, 1);
            case "pcm48k_stereo", "pcm16_48k_stereo" -> parseRawPcm16(audioBytes, 2);
            case "pcm24k", "pcm16_24k", "s16le_24k" ->
                    VoiceAudioDsp.resampleCubic(parseRawPcm16(audioBytes, 1), 24_000, SAMPLE_RATE_SVC);
            case "pcm24k_stereo", "pcm16_24k_stereo" ->
                    VoiceAudioDsp.resampleCubic(parseRawPcm16(audioBytes, 2), 24_000, SAMPLE_RATE_SVC);
            case "pcm16k", "pcm16_16k", "s16le_16k" ->
                    VoiceAudioDsp.resampleCubic(parseRawPcm16(audioBytes, 1), SAMPLE_RATE_STT, SAMPLE_RATE_SVC);
            case "pcm16k_stereo", "pcm16_16k_stereo" ->
                    VoiceAudioDsp.resampleCubic(parseRawPcm16(audioBytes, 2), SAMPLE_RATE_STT, SAMPLE_RATE_SVC);
            case "pcm8k", "pcm16_8k", "s16le_8k" ->
                    VoiceAudioDsp.resampleCubic(parseRawPcm16(audioBytes, 1), MIN_SAMPLE_RATE, SAMPLE_RATE_SVC);
            default -> throw new IllegalArgumentException("Unsupported audio format: " + format);
        };
    }

    /**
     * Converts 48 kHz mono PCM16 into a 16 kHz mono PCM16 WAV byte array.
     */
    public static byte[] mono48kToWav16k(short[] pcm48k) {
        if (pcm48k == null || pcm48k.length == 0) {
            throw new IllegalArgumentException("PCM48k audio is empty");
        }
        short[] pcm16k = resampleLinear(pcm48k, SAMPLE_RATE_SVC, SAMPLE_RATE_STT);
        return encodeWavMono16(pcm16k, SAMPLE_RATE_STT);
    }

    /**
     * Resamples mono PCM16 between sample rates in {@code [8000, 48000]}.
     * Uses exact box-filter averaging on integer downsampling ratios (e.g. 48 kHz -&gt; 16 kHz)
     * and linear interpolation otherwise.
     */
    public static short[] resampleLinear(short[] input, int srcRate, int dstRate) {
        if (input == null) {
            throw new IllegalArgumentException("Input PCM must not be null");
        }
        validateSampleRate(srcRate);
        validateSampleRate(dstRate);
        if (input.length == 0) {
            return new short[0];
        }
        if (srcRate == dstRate) {
            return Arrays.copyOf(input, input.length);
        }

        if (srcRate > dstRate && srcRate % dstRate == 0) {
            int factor = srcRate / dstRate;
            int outLen = Math.max(1, input.length / factor);
            if (outLen > MAX_RESAMPLED_SAMPLES) {
                throw new IllegalArgumentException("Resampled audio exceeds max sample cap: " + outLen);
            }
            short[] out = new short[outLen];
            for (int i = 0; i < outLen; i++) {
                int start = i * factor;
                int end = Math.min(input.length, start + factor);
                long sum = 0L;
                for (int j = start; j < end; j++) {
                    sum += input[j];
                }
                int count = end - start;
                out[i] = clampToShort((int) Math.round((double) sum / count));
            }
            return out;
        }

        long outLenLong = Math.max(1L, Math.round(((double) input.length * dstRate) / srcRate));
        if (outLenLong > MAX_RESAMPLED_SAMPLES) {
            throw new IllegalArgumentException("Resampled audio exceeds max sample cap: " + outLenLong);
        }
        int outLen = (int) outLenLong;
        short[] out = new short[outLen];
        double ratio = (double) srcRate / dstRate;
        int lastIdx = input.length - 1;
        for (int i = 0; i < outLen; i++) {
            double srcPos = i * ratio;
            int idx0 = (int) srcPos;
            if (idx0 >= lastIdx) {
                out[i] = input[lastIdx];
            } else {
                double frac = srcPos - idx0;
                double interpolated = input[idx0] * (1.0 - frac) + input[idx0 + 1] * frac;
                out[i] = clampToShort((int) Math.round(interpolated));
            }
        }
        return out;
    }

    /**
     * Computes root-mean-square amplitude over the full sample array.
     */
    public static double computeRms(short[] samples) {
        if (samples == null || samples.length == 0) {
            return 0.0;
        }
        return computeRms(samples, 0, samples.length);
    }

    /**
     * Computes root-mean-square amplitude over {@code [offset, offset + length)}.
     */
    public static double computeRms(short[] samples, int offset, int length) {
        if (samples == null || length <= 0 || offset < 0 || offset >= samples.length) {
            return 0.0;
        }
        int end = Math.min(samples.length, offset + length);
        int count = end - offset;
        if (count <= 0) {
            return 0.0;
        }
        double sumSq = 0.0;
        for (int i = offset; i < end; i++) {
            double s = samples[i];
            sumSq += s * s;
        }
        return Math.sqrt(sumSq / count);
    }

    public static boolean isWavHeader(byte[] bytes) {
        return bytes != null
                && bytes.length >= 12
                && matchesAscii(bytes, 0, "RIFF")
                && matchesAscii(bytes, 8, "WAVE");
    }

    private static void validateSampleRate(int sampleRate) {
        if (sampleRate < MIN_SAMPLE_RATE || sampleRate > MAX_SAMPLE_RATE) {
            throw new IllegalArgumentException(
                    "Sample rate out of supported range [" + MIN_SAMPLE_RATE + ", " + MAX_SAMPLE_RATE + "]: " + sampleRate);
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

    private static boolean matchesAscii(byte[] data, int offset, String ascii) {
        if (offset < 0 || offset + ascii.length() > data.length) {
            return false;
        }
        for (int i = 0; i < ascii.length(); i++) {
            if (data[offset + i] != (byte) ascii.charAt(i)) {
                return false;
            }
        }
        return true;
    }

    private static String readAscii(byte[] data, int offset, int length) {
        char[] chars = new char[length];
        for (int i = 0; i < length; i++) {
            chars[i] = (char) (data[offset + i] & 0xFF);
        }
        return new String(chars);
    }
}
