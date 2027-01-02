package com.oalgocraft.mind.companion.net;

import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.core.OalgoMindConfig;
import io.netty.handler.codec.DecoderException;
import java.nio.charset.StandardCharsets;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.resources.Identifier;

/**
 * Custom network payloads for OalgoMind AI companions, co-op debug, and optional SVC voice relay.
 *
 * <p>All string and byte array sizes are strictly bounded during decode to prevent oversized packet
 * abuse on multiplayer servers. Contains zero client or voicechat imports.
 */
public final class CompanionPayloads {
    public static final String PROTOCOL_VERSION = "1";
    public static final int MAX_VOICE_CHUNK_BYTES = 32 * 1024;
    /** Hard upper bound on chunked voice transfers (4x headroom over 2 MiB / 32 KiB = 64 chunks). */
    public static final int MAX_VOICE_CHUNKS = 256;
    public static final int MAX_CATALOG_JSON_BYTES = 32 * 1024;
    public static final int MAX_JSON_CHARS = 262_144;
    public static final int MAX_SHORT_CHARS = 256;
    public static final int MAX_TOPIC_CHARS = 128;

    private static final byte[] EMPTY_BYTES = new byte[0];
    private static final ThreadLocal<OwnedArraySlot> OWNED_ARRAY_SLOT =
            ThreadLocal.withInitial(OwnedArraySlot::new);

    private CompanionPayloads() {
    }

    private static final class OwnedArraySlot {
        byte[] array;
    }

    private static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(OalgoMindConfig.MOD_ID, path);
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

    /**
     * Computes exact UTF-8 byte length of {@code s} matching {@link StandardCharsets#UTF_8}
     * without allocating an intermediate {@code byte[]}.
     */
    public static int utf8ByteLength(String s) {
        if (s == null || s.isEmpty()) {
            return 0;
        }
        int len = s.length();
        int bytes = 0;
        for (int i = 0; i < len; i++) {
            char c = s.charAt(i);
            if (c < 0x80) {
                bytes++;
            } else if (c < 0x800) {
                bytes += 2;
            } else if (Character.isHighSurrogate(c)) {
                if (i + 1 < len && Character.isLowSurrogate(s.charAt(i + 1))) {
                    bytes += 4;
                    i++;
                } else {
                    // StandardCharsets.UTF_8 replaces unpaired surrogates with '?' (0x3F).
                    bytes++;
                }
            } else if (Character.isLowSurrogate(c)) {
                bytes++;
            } else {
                bytes += 3;
            }
        }
        return bytes;
    }

    private static void writeUtf8ByteArrayDirect(
            RegistryFriendlyByteBuf buf,
            String s,
            int maxBytes,
            String field
    ) {
        if (s == null || s.isEmpty()) {
            buf.writeVarInt(0);
            return;
        }
        int utf8Len = utf8ByteLength(s);
        if (utf8Len > maxBytes) {
            throw new IllegalArgumentException(field + " exceeds cap (" + utf8Len + " > " + maxBytes + ")");
        }
        buf.writeVarInt(utf8Len);
        int len = s.length();
        for (int i = 0; i < len; i++) {
            char c = s.charAt(i);
            if (c < 0x80) {
                buf.writeByte(c);
            } else if (c < 0x800) {
                buf.writeByte(0xC0 | (c >> 6));
                buf.writeByte(0x80 | (c & 0x3F));
            } else if (Character.isHighSurrogate(c)) {
                if (i + 1 < len && Character.isLowSurrogate(s.charAt(i + 1))) {
                    int cp = Character.toCodePoint(c, s.charAt(++i));
                    buf.writeByte(0xF0 | (cp >> 18));
                    buf.writeByte(0x80 | ((cp >> 12) & 0x3F));
                    buf.writeByte(0x80 | ((cp >> 6) & 0x3F));
                    buf.writeByte(0x80 | (cp & 0x3F));
                } else {
                    buf.writeByte('?');
                }
            } else if (Character.isLowSurrogate(c)) {
                buf.writeByte('?');
            } else {
                buf.writeByte(0xE0 | (c >> 12));
                buf.writeByte(0x80 | ((c >> 6) & 0x3F));
                buf.writeByte(0x80 | (c & 0x3F));
            }
        }
    }

    private static String readUtf8ByteArrayDirect(RegistryFriendlyByteBuf buf, int maxBytes) {
        int len = buf.readVarInt();
        if (len < 0 || len > maxBytes) {
            throw new DecoderException("ByteArray with size " + len + " is bigger than allowed " + maxBytes);
        }
        if (len == 0) {
            return "";
        }
        if (buf.readableBytes() < len) {
            throw new DecoderException(
                    "Not enough readable bytes for ByteArray of size " + len + " (readable=" + buf.readableBytes() + ")");
        }
        String result = buf.toString(buf.readerIndex(), len, StandardCharsets.UTF_8);
        buf.skipBytes(len);
        return result;
    }

    public static boolean isValidVoiceChunkRange(int chunkIndex, int totalChunks) {
        return totalChunks >= 1
                && totalChunks <= MAX_VOICE_CHUNKS
                && chunkIndex >= 0
                && chunkIndex < totalChunks;
    }

    private static void validateVoiceChunkBounds(int chunkIndex, int totalChunks, String field) {
        if (!isValidVoiceChunkRange(chunkIndex, totalChunks)) {
            throw new IllegalArgumentException(
                    field + " chunk bounds invalid (chunkIndex=" + chunkIndex
                            + ", totalChunks=" + totalChunks
                            + ", maxChunks=" + MAX_VOICE_CHUNKS + ")"
            );
        }
    }

    private static String safeString(String s, int maxLen) {
        if (s == null) {
            return "";
        }
        return s.length() > maxLen ? s.substring(0, maxLen) : s;
    }

    /**
     * Package-private fast constructor accepting a freshly allocated, unshared {@code byte[]} slice
     * without making a redundant defensive clone.
     */
    static CompanionVoiceChunkC2SPayload createVoiceChunkOwned(
            String requestId,
            String companionUuid,
            int chunkIndex,
            int totalChunks,
            String format,
            String label,
            boolean interrupt,
            byte[] ownedSlice
    ) {
        OwnedArraySlot slot = OWNED_ARRAY_SLOT.get();
        slot.array = ownedSlice;
        try {
            return new CompanionVoiceChunkC2SPayload(
                    requestId, companionUuid, chunkIndex, totalChunks, format, label, interrupt, ownedSlice);
        } finally {
            slot.array = null;
        }
    }

    /**
     * Package-private fast constructor accepting a freshly allocated, unshared {@code byte[]} slice
     * without making a redundant defensive clone.
     */
    static CompanionVoiceUtteranceS2CPayload createVoiceUtteranceOwned(
            String utteranceId,
            int chunkIndex,
            int totalChunks,
            String metaJson,
            byte[] ownedSlice
    ) {
        OwnedArraySlot slot = OWNED_ARRAY_SLOT.get();
        slot.array = ownedSlice;
        try {
            return new CompanionVoiceUtteranceS2CPayload(
                    utteranceId, chunkIndex, totalChunks, metaJson, ownedSlice);
        } finally {
            slot.array = null;
        }
    }

    /**
     * Client-to-server companion / debug / voice RPC action request.
     * Server strictly enforces owner-or-OP permission on mutating actions.
     */
    public record CompanionActionC2SPayload(String requestId, String actionJson) implements CustomPacketPayload {
        public static final Type<CompanionActionC2SPayload> TYPE = new Type<>(id("companion_action_c2s"));
        public static final StreamCodec<RegistryFriendlyByteBuf, CompanionActionC2SPayload> CODEC =
                StreamCodec.of(
                        (buf, msg) -> {
                            buf.writeUtf(safeString(msg.requestId(), MAX_SHORT_CHARS), MAX_SHORT_CHARS);
                            buf.writeUtf(safeString(msg.actionJson(), MAX_JSON_CHARS), MAX_JSON_CHARS);
                        },
                        buf -> new CompanionActionC2SPayload(
                                buf.readUtf(MAX_SHORT_CHARS),
                                buf.readUtf(MAX_JSON_CHARS)
                        )
                );

        @Override
        public Type<? extends CustomPacketPayload> type() {
            return TYPE;
        }
    }

    /**
     * Server-to-client correlated RPC response for {@link CompanionActionC2SPayload}.
     */
    public record CompanionResponseS2CPayload(String requestId, String resultJson) implements CustomPacketPayload {
        public static final Type<CompanionResponseS2CPayload> TYPE = new Type<>(id("companion_response_s2c"));
        public static final StreamCodec<RegistryFriendlyByteBuf, CompanionResponseS2CPayload> CODEC =
                StreamCodec.of(
                        (buf, msg) -> {
                            buf.writeUtf(safeString(msg.requestId(), MAX_SHORT_CHARS), MAX_SHORT_CHARS);
                            buf.writeUtf(safeString(msg.resultJson(), MAX_JSON_CHARS), MAX_JSON_CHARS);
                        },
                        buf -> new CompanionResponseS2CPayload(
                                buf.readUtf(MAX_SHORT_CHARS),
                                buf.readUtf(MAX_JSON_CHARS)
                        )
                );

        @Override
        public Type<? extends CustomPacketPayload> type() {
            return TYPE;
        }
    }

    /**
     * Server-to-client periodic/on-change roster &amp; voice status sync for HUD and Hub UI.
     */
    public record CompanionRosterS2CPayload(String rosterJson, String voiceStatusJson) implements CustomPacketPayload {
        public static final Type<CompanionRosterS2CPayload> TYPE = new Type<>(id("companion_roster_s2c"));
        public static final StreamCodec<RegistryFriendlyByteBuf, CompanionRosterS2CPayload> CODEC =
                StreamCodec.of(
                        (buf, msg) -> {
                            buf.writeUtf(safeString(msg.rosterJson(), MAX_JSON_CHARS), MAX_JSON_CHARS);
                            buf.writeUtf(safeString(msg.voiceStatusJson(), MAX_JSON_CHARS), MAX_JSON_CHARS);
                        },
                        buf -> new CompanionRosterS2CPayload(
                                buf.readUtf(MAX_JSON_CHARS),
                                buf.readUtf(MAX_JSON_CHARS)
                        )
                );

        @Override
        public Type<? extends CustomPacketPayload> type() {
            return TYPE;
        }
    }

    /**
     * Server-to-client event forwarding payload ({@code companion.chat}, {@code companion.task},
     * {@code companion.alert}, {@code companion.voice_heard}).
     */
    public record CompanionEventS2CPayload(String topic, String eventJson) implements CustomPacketPayload {
        public static final Type<CompanionEventS2CPayload> TYPE = new Type<>(id("companion_event_s2c"));
        public static final StreamCodec<RegistryFriendlyByteBuf, CompanionEventS2CPayload> CODEC =
                StreamCodec.of(
                        (buf, msg) -> {
                            buf.writeUtf(safeString(msg.topic(), MAX_TOPIC_CHARS), MAX_TOPIC_CHARS);
                            buf.writeUtf(safeString(msg.eventJson(), MAX_JSON_CHARS), MAX_JSON_CHARS);
                        },
                        buf -> new CompanionEventS2CPayload(
                                buf.readUtf(MAX_TOPIC_CHARS),
                                buf.readUtf(MAX_JSON_CHARS)
                        )
                );

        @Override
        public Type<? extends CustomPacketPayload> type() {
            return TYPE;
        }
    }

    /**
     * Client-to-server chunked voice playback upload ({@code <= 32 KiB} per chunk, assembled
     * {@code <= 2 MiB} inside {@code CompanionVoiceManager}).
     */
    public record CompanionVoiceChunkC2SPayload(
            String requestId,
            String companionUuid,
            int chunkIndex,
            int totalChunks,
            String format,
            String label,
            boolean interrupt,
            byte[] data
    ) implements CustomPacketPayload {
        public static final Type<CompanionVoiceChunkC2SPayload> TYPE = new Type<>(id("companion_voice_chunk_c2s"));
        public static final StreamCodec<RegistryFriendlyByteBuf, CompanionVoiceChunkC2SPayload> CODEC =
                StreamCodec.of(
                        (buf, msg) -> {
                            buf.writeUtf(safeString(msg.requestId(), MAX_SHORT_CHARS), MAX_SHORT_CHARS);
                            buf.writeUtf(safeString(msg.companionUuid(), MAX_SHORT_CHARS), MAX_SHORT_CHARS);
                            buf.writeVarInt(Math.max(0, msg.chunkIndex()));
                            buf.writeVarInt(Math.max(1, msg.totalChunks()));
                            buf.writeUtf(safeString(msg.format(), 32), 32);
                            buf.writeUtf(safeString(msg.label(), MAX_SHORT_CHARS), MAX_SHORT_CHARS);
                            buf.writeBoolean(msg.interrupt());
                            writeCappedByteArrayDirect(buf, msg.data(), MAX_VOICE_CHUNK_BYTES, "voiceChunk");
                        },
                        buf -> {
                            String reqId = buf.readUtf(MAX_SHORT_CHARS);
                            String compUuid = buf.readUtf(MAX_SHORT_CHARS);
                            int chunkIndex = buf.readVarInt();
                            int totalChunks = buf.readVarInt();
                            validateVoiceChunkBounds(chunkIndex, totalChunks, "voiceChunk");
                            String format = buf.readUtf(32);
                            String label = buf.readUtf(MAX_SHORT_CHARS);
                            boolean interrupt = buf.readBoolean();
                            byte[] decoded = buf.readByteArray(MAX_VOICE_CHUNK_BYTES);
                            return createVoiceChunkOwned(
                                    reqId, compUuid, chunkIndex, totalChunks, format, label, interrupt, decoded);
                        }
                );

        public CompanionVoiceChunkC2SPayload {
            validateVoiceChunkBounds(chunkIndex, totalChunks, "voiceChunk");
            data = acceptOrCopyCapped(data, MAX_VOICE_CHUNK_BYTES, "voiceChunk");
        }

        @Override
        public Type<? extends CustomPacketPayload> type() {
            return TYPE;
        }
    }

    /**
     * Server-to-client chunked heard player utterance delivery ({@code <= 32 KiB} per chunk)
     * so client-side MCP / {@code oalgomind_companion_brain.py} can transcribe in-memory WAV audio.
     */
    public record CompanionVoiceUtteranceS2CPayload(
            String utteranceId,
            int chunkIndex,
            int totalChunks,
            String metaJson,
            byte[] data
    ) implements CustomPacketPayload {
        public static final Type<CompanionVoiceUtteranceS2CPayload> TYPE = new Type<>(id("companion_voice_utterance_s2c"));
        public static final StreamCodec<RegistryFriendlyByteBuf, CompanionVoiceUtteranceS2CPayload> CODEC =
                StreamCodec.of(
                        (buf, msg) -> {
                            buf.writeUtf(safeString(msg.utteranceId(), MAX_SHORT_CHARS), MAX_SHORT_CHARS);
                            buf.writeVarInt(Math.max(0, msg.chunkIndex()));
                            buf.writeVarInt(Math.max(1, msg.totalChunks()));
                            buf.writeUtf(safeString(msg.metaJson(), MAX_JSON_CHARS), MAX_JSON_CHARS);
                            writeCappedByteArrayDirect(buf, msg.data(), MAX_VOICE_CHUNK_BYTES, "voiceUtterance");
                        },
                        buf -> {
                            String utteranceId = buf.readUtf(MAX_SHORT_CHARS);
                            int chunkIndex = buf.readVarInt();
                            int totalChunks = buf.readVarInt();
                            validateVoiceChunkBounds(chunkIndex, totalChunks, "voiceUtterance");
                            String metaJson = buf.readUtf(MAX_JSON_CHARS);
                            byte[] decoded = buf.readByteArray(MAX_VOICE_CHUNK_BYTES);
                            return createVoiceUtteranceOwned(
                                    utteranceId, chunkIndex, totalChunks, metaJson, decoded);
                        }
                );

        public CompanionVoiceUtteranceS2CPayload {
            validateVoiceChunkBounds(chunkIndex, totalChunks, "voiceUtterance");
            data = acceptOrCopyCapped(data, MAX_VOICE_CHUNK_BYTES, "voiceUtterance");
        }

        @Override
        public Type<? extends CustomPacketPayload> type() {
            return TYPE;
        }
    }

    /**
     * Client-to-server compact, sanitized FBX avatar catalog summary ({@code <= 32 KiB} UTF-8)
     * populating {@code FbxModelCatalogReader}'s server-side in-memory cache so dedicated servers
     * without local {@code config/fbxskins/<model>/<model>.json} files still resolve Outfit Sets,
     * toggles, sliders, expressions, and exclusive radio groups for AI LLM prompts and RPCs.
     */
    public record FbxCatalogSyncPayload(String modelKey, String catalogJson) implements CustomPacketPayload {
        public static final Type<FbxCatalogSyncPayload> TYPE = new Type<>(id("fbx_catalog_sync_c2s"));
        public static final StreamCodec<RegistryFriendlyByteBuf, FbxCatalogSyncPayload> CODEC =
                StreamCodec.of(
                        (buf, msg) -> {
                            buf.writeUtf(safeString(msg.modelKey(), 64), 64);
                            writeUtf8ByteArrayDirect(buf, msg.catalogJson(), MAX_CATALOG_JSON_BYTES, "catalogJson");
                        },
                        buf -> new FbxCatalogSyncPayload(
                                buf.readUtf(64),
                                readUtf8ByteArrayDirect(buf, MAX_CATALOG_JSON_BYTES)
                        )
                );

        public FbxCatalogSyncPayload {
            modelKey = CompanionProfile.normalizeFbxModel(modelKey);
            if (modelKey.isEmpty() || CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(modelKey)) {
                throw new IllegalArgumentException("FbxCatalogSyncPayload requires a valid non-empty modelKey");
            }
            catalogJson = catalogJson == null ? "" : catalogJson;
            int byteLen = utf8ByteLength(catalogJson);
            if (byteLen > MAX_CATALOG_JSON_BYTES) {
                throw new IllegalArgumentException(
                        "catalogJson exceeds cap (" + byteLen + " > " + MAX_CATALOG_JSON_BYTES + ")");
            }
        }

        @Override
        public Type<? extends CustomPacketPayload> type() {
            return TYPE;
        }
    }
}
