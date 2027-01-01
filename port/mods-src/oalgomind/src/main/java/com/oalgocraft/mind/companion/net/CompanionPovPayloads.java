package com.oalgocraft.mind.companion.net;

import com.oalgocraft.mind.core.OalgoMindConfig;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.resources.Identifier;

/**
 * Custom NeoForge 26.4 network payloads for companion POV capture requests, live POV stream
 * configuration, and chunked C2S JPEG frame delivery.
 *
 * <p>Strictly free of client-side imports so dedicated servers can register and validate every
 * payload safely. All string lengths, numeric ranges, chunk bounds, and byte arrays are strictly
 * capped both on construction and during wire decoding.
 */
public final class CompanionPovPayloads {
    public static final int MAX_CHUNK_BYTES = 32 * 1024;
    public static final int MAX_CHUNKS = 16;
    public static final int MAX_FRAME_BYTES = MAX_CHUNK_BYTES * MAX_CHUNKS;
    public static final int MAX_SHORT_CHARS = 256;
    public static final int MAX_ENGINE_CHARS = 64;

    public static final int MIN_WIDTH = 64;
    public static final int MAX_WIDTH = 1280;
    public static final int DEFAULT_WIDTH = 640;

    public static final int MIN_HEIGHT = 36;
    public static final int MAX_HEIGHT = 720;
    public static final int DEFAULT_HEIGHT = 360;

    public static final float MIN_QUALITY = 0.1f;
    public static final float MAX_QUALITY = 1.0f;
    public static final float DEFAULT_QUALITY = 0.78f;

    public static final float MIN_STREAM_FPS = 0.0f;
    public static final float MAX_STREAM_FPS = 2.0f;
    public static final int MAX_CAPTURE_MS = 60_000;

    private CompanionPovPayloads() {
    }

    private static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(OalgoMindConfig.MOD_ID, path);
    }

    public static boolean isValidChunkRange(int chunkIndex, int totalChunks) {
        return totalChunks >= 1
                && totalChunks <= MAX_CHUNKS
                && chunkIndex >= 0
                && chunkIndex < totalChunks;
    }

    public static int clampWidth(int width) {
        return clampDimension(width, MIN_WIDTH, MAX_WIDTH, DEFAULT_WIDTH);
    }

    public static int clampHeight(int height) {
        return clampDimension(height, MIN_HEIGHT, MAX_HEIGHT, DEFAULT_HEIGHT);
    }

    public static float normalizeQuality(float quality) {
        if (!Float.isFinite(quality) || quality <= 0.0f) {
            return DEFAULT_QUALITY;
        }
        float normalized = quality > 1.0f ? (quality / 100.0f) : quality;
        return Math.max(MIN_QUALITY, Math.min(MAX_QUALITY, normalized));
    }

    public static float normalizeTargetFps(float targetFps) {
        if (!Float.isFinite(targetFps) || targetFps <= 0.0f) {
            return MIN_STREAM_FPS;
        }
        return Math.max(MIN_STREAM_FPS, Math.min(MAX_STREAM_FPS, targetFps));
    }

    /**
     * Splits a bounded JPEG frame ({@code 1..MAX_FRAME_BYTES}) into ordered
     * {@link PovFrameChunkPayload} packets of at most {@link #MAX_CHUNK_BYTES} bytes each.
     */
    public static List<PovFrameChunkPayload> splitFrameToChunks(
            String requestId,
            String companionUuid,
            int width,
            int height,
            String engine,
            int captureMs,
            float yaw,
            float pitch,
            byte[] frameBytes
    ) {
        if (frameBytes == null || frameBytes.length == 0) {
            throw new IllegalArgumentException("POV frame bytes cannot be empty");
        }
        if (frameBytes.length > MAX_FRAME_BYTES) {
            throw new IllegalArgumentException(
                    "POV frame exceeds cap (" + frameBytes.length + " > " + MAX_FRAME_BYTES + ")");
        }
        int totalChunks = (frameBytes.length + MAX_CHUNK_BYTES - 1) / MAX_CHUNK_BYTES;
        List<PovFrameChunkPayload> chunks = new ArrayList<>(totalChunks);
        for (int i = 0; i < totalChunks; i++) {
            int offset = i * MAX_CHUNK_BYTES;
            int end = Math.min(frameBytes.length, offset + MAX_CHUNK_BYTES);
            byte[] slice = Arrays.copyOfRange(frameBytes, offset, end);
            chunks.add(new PovFrameChunkPayload(
                    requestId,
                    companionUuid,
                    i,
                    totalChunks,
                    width,
                    height,
                    engine,
                    captureMs,
                    yaw,
                    pitch,
                    slice
            ));
        }
        return chunks;
    }

    private static int clampDimension(int value, int min, int max, int fallback) {
        if (value <= 0) {
            return fallback;
        }
        return Math.max(min, Math.min(max, value));
    }

    private static int clampFrameMetaDim(int value, int max) {
        return Math.max(0, Math.min(max, value));
    }

    private static float sanitizeFinite(float value, float fallback) {
        return Float.isFinite(value) ? value : fallback;
    }

    private static float clampPitch(float pitch) {
        if (!Float.isFinite(pitch)) {
            return 0.0f;
        }
        return Math.max(-90.0f, Math.min(90.0f, pitch));
    }

    private static String safeString(String s, int maxLen) {
        if (s == null) {
            return "";
        }
        return s.length() > maxLen ? s.substring(0, maxLen) : s;
    }

    private static byte[] copyCapped(byte[] src, int maxLen, String field) {
        if (src == null) {
            return new byte[0];
        }
        if (src.length > maxLen) {
            throw new IllegalArgumentException(field + " exceeds cap (" + src.length + " > " + maxLen + ")");
        }
        return src.clone();
    }

    private static void validateChunkBounds(int chunkIndex, int totalChunks) {
        if (!isValidChunkRange(chunkIndex, totalChunks)) {
            throw new IllegalArgumentException(
                    "povFrameChunk bounds invalid (chunkIndex=" + chunkIndex
                            + ", totalChunks=" + totalChunks
                            + ", maxChunks=" + MAX_CHUNKS + ")"
            );
        }
    }

    /**
     * Server-to-client one-shot POV capture request dispatched to an authorized client observing
     * the target companion entity.
     */
    public record PovCaptureRequestPayload(
            String requestId,
            String companionUuid,
            String companionName,
            int width,
            int height,
            float quality,
            float overrideYaw,
            float overridePitch,
            boolean useOverrideAngles
    ) implements CustomPacketPayload {
        public static final Type<PovCaptureRequestPayload> TYPE = new Type<>(id("pov_capture_req_s2c"));
        public static final StreamCodec<RegistryFriendlyByteBuf, PovCaptureRequestPayload> CODEC =
                StreamCodec.of(
                        (buf, msg) -> {
                            buf.writeUtf(safeString(msg.requestId(), MAX_SHORT_CHARS), MAX_SHORT_CHARS);
                            buf.writeUtf(safeString(msg.companionUuid(), MAX_SHORT_CHARS), MAX_SHORT_CHARS);
                            buf.writeUtf(safeString(msg.companionName(), MAX_SHORT_CHARS), MAX_SHORT_CHARS);
                            buf.writeVarInt(msg.width());
                            buf.writeVarInt(msg.height());
                            buf.writeFloat(msg.quality());
                            buf.writeFloat(msg.overrideYaw());
                            buf.writeFloat(msg.overridePitch());
                            buf.writeBoolean(msg.useOverrideAngles());
                        },
                        buf -> new PovCaptureRequestPayload(
                                buf.readUtf(MAX_SHORT_CHARS),
                                buf.readUtf(MAX_SHORT_CHARS),
                                buf.readUtf(MAX_SHORT_CHARS),
                                buf.readVarInt(),
                                buf.readVarInt(),
                                buf.readFloat(),
                                buf.readFloat(),
                                buf.readFloat(),
                                buf.readBoolean()
                        )
                );

        public PovCaptureRequestPayload {
            requestId = safeString(requestId, MAX_SHORT_CHARS);
            companionUuid = safeString(companionUuid, MAX_SHORT_CHARS);
            companionName = safeString(companionName, MAX_SHORT_CHARS);
            width = clampWidth(width);
            height = clampHeight(height);
            quality = normalizeQuality(quality);
            overrideYaw = sanitizeFinite(overrideYaw, 0.0f);
            overridePitch = clampPitch(overridePitch);
        }

        @Override
        public Type<? extends CustomPacketPayload> type() {
            return TYPE;
        }
    }

    /**
     * Server-to-client continuous POV stream configuration toggle and cadence parameters.
     */
    public record PovStreamConfigPayload(
            String companionUuid,
            boolean enabled,
            float targetFps,
            int width,
            int height,
            float quality
    ) implements CustomPacketPayload {
        public static final Type<PovStreamConfigPayload> TYPE = new Type<>(id("pov_stream_cfg_s2c"));
        public static final StreamCodec<RegistryFriendlyByteBuf, PovStreamConfigPayload> CODEC =
                StreamCodec.of(
                        (buf, msg) -> {
                            buf.writeUtf(safeString(msg.companionUuid(), MAX_SHORT_CHARS), MAX_SHORT_CHARS);
                            buf.writeBoolean(msg.enabled());
                            buf.writeFloat(msg.targetFps());
                            buf.writeVarInt(msg.width());
                            buf.writeVarInt(msg.height());
                            buf.writeFloat(msg.quality());
                        },
                        buf -> new PovStreamConfigPayload(
                                buf.readUtf(MAX_SHORT_CHARS),
                                buf.readBoolean(),
                                buf.readFloat(),
                                buf.readVarInt(),
                                buf.readVarInt(),
                                buf.readFloat()
                        )
                );

        public PovStreamConfigPayload {
            companionUuid = safeString(companionUuid, MAX_SHORT_CHARS);
            targetFps = normalizeTargetFps(targetFps);
            width = clampWidth(width);
            height = clampHeight(height);
            quality = normalizeQuality(quality);
        }

        @Override
        public Type<? extends CustomPacketPayload> type() {
            return TYPE;
        }
    }

    /**
     * Client-to-server chunked POV JPEG frame upload ({@code <= 32 KiB} per chunk, up to
     * {@code 16} chunks = {@code 512 KiB} max assembled frame).
     */
    public record PovFrameChunkPayload(
            String requestId,
            String companionUuid,
            int chunkIndex,
            int totalChunks,
            int width,
            int height,
            String engine,
            int captureMs,
            float yaw,
            float pitch,
            byte[] data
    ) implements CustomPacketPayload {
        public static final Type<PovFrameChunkPayload> TYPE = new Type<>(id("pov_frame_chunk_c2s"));
        public static final StreamCodec<RegistryFriendlyByteBuf, PovFrameChunkPayload> CODEC =
                StreamCodec.of(
                        (buf, msg) -> {
                            buf.writeUtf(safeString(msg.requestId(), MAX_SHORT_CHARS), MAX_SHORT_CHARS);
                            buf.writeUtf(safeString(msg.companionUuid(), MAX_SHORT_CHARS), MAX_SHORT_CHARS);
                            buf.writeVarInt(msg.chunkIndex());
                            buf.writeVarInt(msg.totalChunks());
                            buf.writeVarInt(msg.width());
                            buf.writeVarInt(msg.height());
                            buf.writeUtf(safeString(msg.engine(), MAX_ENGINE_CHARS), MAX_ENGINE_CHARS);
                            buf.writeVarInt(msg.captureMs());
                            buf.writeFloat(msg.yaw());
                            buf.writeFloat(msg.pitch());
                            buf.writeByteArray(copyCapped(msg.data(), MAX_CHUNK_BYTES, "povFrameChunk"));
                        },
                        buf -> {
                            String requestId = buf.readUtf(MAX_SHORT_CHARS);
                            String companionUuid = buf.readUtf(MAX_SHORT_CHARS);
                            int chunkIndex = buf.readVarInt();
                            int totalChunks = buf.readVarInt();
                            validateChunkBounds(chunkIndex, totalChunks);
                            return new PovFrameChunkPayload(
                                    requestId,
                                    companionUuid,
                                    chunkIndex,
                                    totalChunks,
                                    buf.readVarInt(),
                                    buf.readVarInt(),
                                    buf.readUtf(MAX_ENGINE_CHARS),
                                    buf.readVarInt(),
                                    buf.readFloat(),
                                    buf.readFloat(),
                                    buf.readByteArray(MAX_CHUNK_BYTES)
                            );
                        }
                );

        public PovFrameChunkPayload {
            requestId = safeString(requestId, MAX_SHORT_CHARS);
            companionUuid = safeString(companionUuid, MAX_SHORT_CHARS);
            validateChunkBounds(chunkIndex, totalChunks);
            width = clampFrameMetaDim(width, MAX_WIDTH);
            height = clampFrameMetaDim(height, MAX_HEIGHT);
            engine = safeString(engine, MAX_ENGINE_CHARS);
            captureMs = Math.max(0, Math.min(MAX_CAPTURE_MS, captureMs));
            yaw = sanitizeFinite(yaw, 0.0f);
            pitch = clampPitch(pitch);
            data = copyCapped(data, MAX_CHUNK_BYTES, "povFrameChunk");
        }

        @Override
        public Type<? extends CustomPacketPayload> type() {
            return TYPE;
        }
    }
}
