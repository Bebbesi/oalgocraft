package com.oalgocraft.mind.companion.net;

import com.oalgocraft.mind.core.OalgoMindConfig;
import io.netty.handler.codec.DecoderException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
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
 *
 * <p>Provides a bounded, lock-free byte-buffer pool for 32 KiB chunk slices and power-of-two frame
 * scratch buffers, eliminates redundant defensive copies on internal split/encode/decode paths, and
 * supports zero-copy slice encoding directly into {@link RegistryFriendlyByteBuf}.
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

    /** Maximum number of reusable 32 KiB chunk buffers retained in the bounded pool (1 MiB cap). */
    public static final int MAX_POOLED_CHUNK_BUFFERS = 32;
    /** Maximum number of reusable frame scratch buffers retained per size bucket. */
    public static final int MAX_POOLED_FRAME_BUFFERS_PER_BUCKET = 4;

    private static final int[] FRAME_POOL_BUCKET_SIZES = {
            32 * 1024,
            64 * 1024,
            128 * 1024,
            256 * 1024,
            MAX_FRAME_BYTES
    };

    private static final byte[] EMPTY_BYTES = new byte[0];
    private static final ThreadLocal<OwnedArraySlot> OWNED_ARRAY_SLOT =
            ThreadLocal.withInitial(OwnedArraySlot::new);

    private static final ConcurrentLinkedQueue<byte[]> CHUNK_BUFFER_POOL = new ConcurrentLinkedQueue<>();
    private static final AtomicInteger CHUNK_BUFFER_POOL_SIZE = new AtomicInteger(0);

    @SuppressWarnings("unchecked")
    private static final ConcurrentLinkedQueue<byte[]>[] FRAME_BUFFER_POOLS =
            new ConcurrentLinkedQueue[FRAME_POOL_BUCKET_SIZES.length];
    private static final AtomicInteger[] FRAME_BUFFER_POOL_SIZES =
            new AtomicInteger[FRAME_POOL_BUCKET_SIZES.length];

    static {
        for (int i = 0; i < FRAME_POOL_BUCKET_SIZES.length; i++) {
            FRAME_BUFFER_POOLS[i] = new ConcurrentLinkedQueue<>();
            FRAME_BUFFER_POOL_SIZES[i] = new AtomicInteger(0);
        }
    }

    private static final AtomicLong CHUNK_POOL_HITS = new AtomicLong(0L);
    private static final AtomicLong CHUNK_POOL_MISSES = new AtomicLong(0L);
    private static final AtomicLong FRAME_POOL_HITS = new AtomicLong(0L);
    private static final AtomicLong FRAME_POOL_MISSES = new AtomicLong(0L);

    private CompanionPovPayloads() {
    }

    private static final class OwnedArraySlot {
        byte[] array;
    }

    private static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(OalgoMindConfig.MOD_ID, path);
    }

    // -------------------------------------------------------------------------
    // Bounded lock-free byte-buffer pool for POV chunking & reassembly
    // -------------------------------------------------------------------------

    /**
     * Acquires a reusable {@value #MAX_CHUNK_BYTES}-byte buffer from the bounded pool, allocating
     * a new array only on pool miss. Always return buffers via {@link #releaseChunkBuffer(byte[])}
     * once their synchronous lifecycle ends.
     */
    public static byte[] acquireChunkBuffer() {
        byte[] pooled = CHUNK_BUFFER_POOL.poll();
        if (pooled != null) {
            CHUNK_BUFFER_POOL_SIZE.decrementAndGet();
            CHUNK_POOL_HITS.incrementAndGet();
            return pooled;
        }
        CHUNK_POOL_MISSES.incrementAndGet();
        return new byte[MAX_CHUNK_BYTES];
    }

    /**
     * Returns an exact {@value #MAX_CHUNK_BYTES}-byte buffer to the bounded pool. Safely ignores
     * {@code null}, wrong-sized arrays, or returns once the pool cap is reached.
     */
    public static void releaseChunkBuffer(byte[] buffer) {
        if (buffer == null || buffer.length != MAX_CHUNK_BYTES) {
            return;
        }
        while (true) {
            int cur = CHUNK_BUFFER_POOL_SIZE.get();
            if (cur >= MAX_POOLED_CHUNK_BUFFERS) {
                return;
            }
            if (CHUNK_BUFFER_POOL_SIZE.compareAndSet(cur, cur + 1)) {
                CHUNK_BUFFER_POOL.offer(buffer);
                return;
            }
        }
    }

    /**
     * Acquires a reusable scratch/assembly buffer with capacity at least {@code minCapacity}
     * (clamped to {@code [1, MAX_FRAME_BYTES]}). Callers should return it via
     * {@link #releaseFrameBuffer(byte[])} when finished.
     */
    public static byte[] acquireFrameBuffer(int minCapacity) {
        if (minCapacity <= 0 || minCapacity > MAX_FRAME_BYTES) {
            throw new IllegalArgumentException(
                    "POV frame buffer size out of range (" + minCapacity + ", max=" + MAX_FRAME_BYTES + ")");
        }
        int bucket = findFrameBucketIndex(minCapacity);
        byte[] pooled = FRAME_BUFFER_POOLS[bucket].poll();
        if (pooled != null) {
            FRAME_BUFFER_POOL_SIZES[bucket].decrementAndGet();
            FRAME_POOL_HITS.incrementAndGet();
            return pooled;
        }
        FRAME_POOL_MISSES.incrementAndGet();
        return new byte[FRAME_POOL_BUCKET_SIZES[bucket]];
    }

    /**
     * Returns a buffer previously obtained from {@link #acquireFrameBuffer(int)} to its size
     * bucket if capacity remains below {@link #MAX_POOLED_FRAME_BUFFERS_PER_BUCKET}.
     */
    public static void releaseFrameBuffer(byte[] buffer) {
        if (buffer == null) {
            return;
        }
        int bucket = exactFrameBucketIndex(buffer.length);
        if (bucket < 0) {
            return;
        }
        AtomicInteger counter = FRAME_BUFFER_POOL_SIZES[bucket];
        while (true) {
            int cur = counter.get();
            if (cur >= MAX_POOLED_FRAME_BUFFERS_PER_BUCKET) {
                return;
            }
            if (counter.compareAndSet(cur, cur + 1)) {
                FRAME_BUFFER_POOLS[bucket].offer(buffer);
                return;
            }
        }
    }

    /** Clears all retained chunk and frame scratch buffers (called on client/server cleanup). */
    public static void clearBufferPools() {
        while (CHUNK_BUFFER_POOL.poll() != null) {
            CHUNK_BUFFER_POOL_SIZE.decrementAndGet();
        }
        CHUNK_BUFFER_POOL_SIZE.set(0);
        for (int i = 0; i < FRAME_BUFFER_POOLS.length; i++) {
            while (FRAME_BUFFER_POOLS[i].poll() != null) {
                FRAME_BUFFER_POOL_SIZES[i].decrementAndGet();
            }
            FRAME_BUFFER_POOL_SIZES[i].set(0);
        }
    }

    public static int pooledChunkBufferCount() {
        return Math.max(0, CHUNK_BUFFER_POOL_SIZE.get());
    }

    public static int pooledFrameBufferCount() {
        int total = 0;
        for (AtomicInteger size : FRAME_BUFFER_POOL_SIZES) {
            total += Math.max(0, size.get());
        }
        return total;
    }

    public static long chunkBufferPoolHits() {
        return CHUNK_POOL_HITS.get();
    }

    public static long chunkBufferPoolMisses() {
        return CHUNK_POOL_MISSES.get();
    }

    public static long frameBufferPoolHits() {
        return FRAME_POOL_HITS.get();
    }

    public static long frameBufferPoolMisses() {
        return FRAME_POOL_MISSES.get();
    }

    public static void resetBufferPoolStatsForTest() {
        clearBufferPools();
        CHUNK_POOL_HITS.set(0L);
        CHUNK_POOL_MISSES.set(0L);
        FRAME_POOL_HITS.set(0L);
        FRAME_POOL_MISSES.set(0L);
    }

    private static int findFrameBucketIndex(int minCapacity) {
        for (int i = 0; i < FRAME_POOL_BUCKET_SIZES.length; i++) {
            if (minCapacity <= FRAME_POOL_BUCKET_SIZES[i]) {
                return i;
            }
        }
        return FRAME_POOL_BUCKET_SIZES.length - 1;
    }

    private static int exactFrameBucketIndex(int exactLength) {
        for (int i = 0; i < FRAME_POOL_BUCKET_SIZES.length; i++) {
            if (exactLength == FRAME_POOL_BUCKET_SIZES[i]) {
                return i;
            }
        }
        return -1;
    }

    // -------------------------------------------------------------------------
    // Bounds validation & chunking helpers
    // -------------------------------------------------------------------------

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
     * {@link PovFrameChunkPayload} packets of at most {@link #MAX_CHUNK_BYTES} bytes each,
     * making only a single exact slice copy per chunk (eliminating redundant constructor cloning).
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
        String safeReqId = safeString(requestId, MAX_SHORT_CHARS);
        String safeCompUuid = safeString(companionUuid, MAX_SHORT_CHARS);
        int clampedW = clampFrameMetaDim(width, MAX_WIDTH);
        int clampedH = clampFrameMetaDim(height, MAX_HEIGHT);
        String safeEngine = safeString(engine, MAX_ENGINE_CHARS);
        int clampedCaptureMs = Math.max(0, Math.min(MAX_CAPTURE_MS, captureMs));
        float safeYaw = sanitizeFinite(yaw, 0.0f);
        float safePitch = clampPitch(pitch);

        int totalChunks = (frameBytes.length + MAX_CHUNK_BYTES - 1) / MAX_CHUNK_BYTES;
        List<PovFrameChunkPayload> chunks = new ArrayList<>(totalChunks);
        OwnedArraySlot slot = OWNED_ARRAY_SLOT.get();
        for (int i = 0; i < totalChunks; i++) {
            int offset = i * MAX_CHUNK_BYTES;
            int len = Math.min(MAX_CHUNK_BYTES, frameBytes.length - offset);
            byte[] slice = new byte[len];
            System.arraycopy(frameBytes, offset, slice, 0, len);
            slot.array = slice;
            try {
                chunks.add(new PovFrameChunkPayload(
                        safeReqId,
                        safeCompUuid,
                        i,
                        totalChunks,
                        clampedW,
                        clampedH,
                        safeEngine,
                        clampedCaptureMs,
                        safeYaw,
                        safePitch,
                        slice
                ));
            } finally {
                slot.array = null;
            }
        }
        return chunks;
    }

    /**
     * Copies a bounded POV frame into pooled {@value #MAX_CHUNK_BYTES}-byte buffers acquired from
     * {@link #acquireChunkBuffer()}, storing each buffer in {@code outBuffers[i]} and its valid
     * byte count in {@code outLengths[i]}. Returns the number of populated chunks. Callers must
     * release every populated buffer via {@link #releaseChunkBuffer(byte[])} once done.
     */
    public static int splitFrameIntoPooledBuffers(
            byte[] frameBytes,
            byte[][] outBuffers,
            int[] outLengths
    ) {
        if (frameBytes == null || frameBytes.length == 0) {
            throw new IllegalArgumentException("POV frame bytes cannot be empty");
        }
        if (frameBytes.length > MAX_FRAME_BYTES) {
            throw new IllegalArgumentException(
                    "POV frame exceeds cap (" + frameBytes.length + " > " + MAX_FRAME_BYTES + ")");
        }
        int totalChunks = (frameBytes.length + MAX_CHUNK_BYTES - 1) / MAX_CHUNK_BYTES;
        if (outBuffers == null || outLengths == null
                || outBuffers.length < totalChunks || outLengths.length < totalChunks) {
            throw new IllegalArgumentException(
                    "Output arrays too small for " + totalChunks + " POV chunks");
        }
        for (int i = 0; i < totalChunks; i++) {
            int offset = i * MAX_CHUNK_BYTES;
            int len = Math.min(MAX_CHUNK_BYTES, frameBytes.length - offset);
            byte[] buf = acquireChunkBuffer();
            System.arraycopy(frameBytes, offset, buf, 0, len);
            outBuffers[i] = buf;
            outLengths[i] = len;
        }
        return totalChunks;
    }

    /**
     * Encodes a slice of {@code frameBytes[offset .. offset + length)} directly into
     * {@code buf} using the exact {@link PovFrameChunkPayload#CODEC} wire layout with
     * zero intermediate {@code byte[]} allocations.
     */
    public static void encodeFrameChunkSlice(
            RegistryFriendlyByteBuf buf,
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
            byte[] frameBytes,
            int offset,
            int length
    ) {
        validateChunkBounds(chunkIndex, totalChunks);
        if (length < 0 || length > MAX_CHUNK_BYTES) {
            throw new IllegalArgumentException(
                    "povFrameChunk length out of range (" + length + ", max=" + MAX_CHUNK_BYTES + ")");
        }
        if (length > 0 && (frameBytes == null || offset < 0 || offset + length > frameBytes.length)) {
            throw new IllegalArgumentException("povFrameChunk slice bounds invalid");
        }
        buf.writeUtf(safeString(requestId, MAX_SHORT_CHARS), MAX_SHORT_CHARS);
        buf.writeUtf(safeString(companionUuid, MAX_SHORT_CHARS), MAX_SHORT_CHARS);
        buf.writeVarInt(chunkIndex);
        buf.writeVarInt(totalChunks);
        buf.writeVarInt(clampFrameMetaDim(width, MAX_WIDTH));
        buf.writeVarInt(clampFrameMetaDim(height, MAX_HEIGHT));
        buf.writeUtf(safeString(engine, MAX_ENGINE_CHARS), MAX_ENGINE_CHARS);
        buf.writeVarInt(Math.max(0, Math.min(MAX_CAPTURE_MS, captureMs)));
        buf.writeFloat(sanitizeFinite(yaw, 0.0f));
        buf.writeFloat(clampPitch(pitch));
        buf.writeVarInt(length);
        if (length > 0) {
            buf.writeBytes(frameBytes, offset, length);
        }
    }

    /**
     * Decoded metadata header for {@link #decodeChunkIntoBuffer(RegistryFriendlyByteBuf, byte[])},
     * allowing zero-allocation wire decoding directly into a pooled {@code byte[MAX_CHUNK_BYTES]}.
     */
    public record DecodedChunkHeader(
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
            int dataLength
    ) {
    }

    /**
     * Decodes a {@link PovFrameChunkPayload} wire message directly into caller-provided
     * {@code destBuffer} (e.g. from {@link #acquireChunkBuffer()}), avoiding per-chunk
     * {@code byte[]} allocations while enforcing identical wire bounds checks.
     */
    public static DecodedChunkHeader decodeChunkIntoBuffer(
            RegistryFriendlyByteBuf buf,
            byte[] destBuffer
    ) {
        if (destBuffer == null || destBuffer.length < MAX_CHUNK_BYTES) {
            throw new IllegalArgumentException(
                    "Destination buffer must hold at least " + MAX_CHUNK_BYTES + " bytes");
        }
        String requestId = safeString(buf.readUtf(MAX_SHORT_CHARS), MAX_SHORT_CHARS);
        String companionUuid = safeString(buf.readUtf(MAX_SHORT_CHARS), MAX_SHORT_CHARS);
        int chunkIndex = buf.readVarInt();
        int totalChunks = buf.readVarInt();
        validateChunkBounds(chunkIndex, totalChunks);
        int width = clampFrameMetaDim(buf.readVarInt(), MAX_WIDTH);
        int height = clampFrameMetaDim(buf.readVarInt(), MAX_HEIGHT);
        String engine = safeString(buf.readUtf(MAX_ENGINE_CHARS), MAX_ENGINE_CHARS);
        int captureMs = Math.max(0, Math.min(MAX_CAPTURE_MS, buf.readVarInt()));
        float yaw = sanitizeFinite(buf.readFloat(), 0.0f);
        float pitch = clampPitch(buf.readFloat());
        int len = buf.readVarInt();
        if (len < 0 || len > MAX_CHUNK_BYTES) {
            throw new DecoderException(
                    "ByteArray with size " + len + " is bigger than allowed " + MAX_CHUNK_BYTES);
        }
        if (buf.readableBytes() < len) {
            throw new DecoderException(
                    "Not enough readable bytes for POV chunk of size " + len + " (readable=" + buf.readableBytes() + ")");
        }
        if (len > 0) {
            buf.readBytes(destBuffer, 0, len);
        }
        return new DecodedChunkHeader(
                requestId, companionUuid, chunkIndex, totalChunks,
                width, height, engine, captureMs, yaw, pitch, len
        );
    }

    /**
     * Reassembles an ordered or unordered list of {@link PovFrameChunkPayload} chunks into a
     * single exact-sized frame array with one allocation and zero intermediate stream copying.
     */
    public static byte[] reassembleChunks(List<PovFrameChunkPayload> chunks) {
        if (chunks == null || chunks.isEmpty()) {
            throw new IllegalArgumentException("POV chunk list cannot be empty");
        }
        int totalChunks = chunks.get(0).totalChunks();
        if (!isValidChunkRange(0, totalChunks) || chunks.size() != totalChunks) {
            throw new IllegalArgumentException(
                    "POV chunk count mismatch (expected=" + totalChunks + ", actual=" + chunks.size() + ")");
        }
        PovFrameChunkPayload[] ordered = new PovFrameChunkPayload[totalChunks];
        int totalBytes = 0;
        for (int i = 0; i < totalChunks; i++) {
            PovFrameChunkPayload c = chunks.get(i);
            if (c == null || c.totalChunks() != totalChunks) {
                throw new IllegalArgumentException("Inconsistent POV chunk metadata at index " + i);
            }
            int idx = c.chunkIndex();
            if (ordered[idx] != null) {
                throw new IllegalArgumentException("Duplicate POV chunk index " + idx);
            }
            ordered[idx] = c;
            totalBytes += c.data().length;
            if (totalBytes > MAX_FRAME_BYTES) {
                throw new IllegalArgumentException(
                        "Reassembled POV frame exceeds cap (" + totalBytes + " > " + MAX_FRAME_BYTES + ")");
            }
        }
        byte[] result = new byte[totalBytes];
        int offset = 0;
        for (int i = 0; i < totalChunks; i++) {
            byte[] part = ordered[i].data();
            if (part.length > 0) {
                System.arraycopy(part, 0, result, offset, part.length);
                offset += part.length;
            }
        }
        return result;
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

    private static byte[] acceptOrCopyCapped(byte[] src, int maxLen, String field) {
        if (src == null || src.length == 0) {
            return EMPTY_BYTES;
        }
        if (src.length > maxLen) {
            throw new IllegalArgumentException(field + " exceeds cap (" + src.length + " > " + maxLen + ")");
        }
        OwnedArraySlot slot = OWNED_ARRAY_SLOT.get();
        if (slot.array == src) {
            slot.array = null;
            return src;
        }
        return src.clone();
    }

    private static void writeCappedByteArrayDirect(
            RegistryFriendlyByteBuf buf,
            byte[] data,
            int maxLen,
            String field
    ) {
        if (data == null || data.length == 0) {
            buf.writeByteArray(EMPTY_BYTES);
            return;
        }
        if (data.length > maxLen) {
            throw new IllegalArgumentException(field + " exceeds cap (" + data.length + " > " + maxLen + ")");
        }
        buf.writeByteArray(data);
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
                            writeCappedByteArrayDirect(buf, msg.data(), MAX_CHUNK_BYTES, "povFrameChunk");
                        },
                        buf -> {
                            String requestId = buf.readUtf(MAX_SHORT_CHARS);
                            String companionUuid = buf.readUtf(MAX_SHORT_CHARS);
                            int chunkIndex = buf.readVarInt();
                            int totalChunks = buf.readVarInt();
                            validateChunkBounds(chunkIndex, totalChunks);
                            int width = buf.readVarInt();
                            int height = buf.readVarInt();
                            String engine = buf.readUtf(MAX_ENGINE_CHARS);
                            int captureMs = buf.readVarInt();
                            float yaw = buf.readFloat();
                            float pitch = buf.readFloat();
                            byte[] decoded = buf.readByteArray(MAX_CHUNK_BYTES);
                            OwnedArraySlot slot = OWNED_ARRAY_SLOT.get();
                            slot.array = decoded;
                            try {
                                return new PovFrameChunkPayload(
                                        requestId,
                                        companionUuid,
                                        chunkIndex,
                                        totalChunks,
                                        width,
                                        height,
                                        engine,
                                        captureMs,
                                        yaw,
                                        pitch,
                                        decoded
                                );
                            } finally {
                                slot.array = null;
                            }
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
            data = acceptOrCopyCapped(data, MAX_CHUNK_BYTES, "povFrameChunk");
        }

        @Override
        public Type<? extends CustomPacketPayload> type() {
            return TYPE;
        }
    }
}
