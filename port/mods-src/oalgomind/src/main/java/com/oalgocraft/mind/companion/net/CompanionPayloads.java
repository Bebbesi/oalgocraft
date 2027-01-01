package com.oalgocraft.mind.companion.net;

import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.core.OalgoMindConfig;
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

    private CompanionPayloads() {
    }

    private static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(OalgoMindConfig.MOD_ID, path);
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
                            buf.writeByteArray(copyCapped(msg.data(), MAX_VOICE_CHUNK_BYTES, "voiceChunk"));
                        },
                        buf -> {
                            String reqId = buf.readUtf(MAX_SHORT_CHARS);
                            String compUuid = buf.readUtf(MAX_SHORT_CHARS);
                            int chunkIndex = buf.readVarInt();
                            int totalChunks = buf.readVarInt();
                            validateVoiceChunkBounds(chunkIndex, totalChunks, "voiceChunk");
                            return new CompanionVoiceChunkC2SPayload(
                                    reqId,
                                    compUuid,
                                    chunkIndex,
                                    totalChunks,
                                    buf.readUtf(32),
                                    buf.readUtf(MAX_SHORT_CHARS),
                                    buf.readBoolean(),
                                    buf.readByteArray(MAX_VOICE_CHUNK_BYTES)
                            );
                        }
                );

        public CompanionVoiceChunkC2SPayload {
            validateVoiceChunkBounds(chunkIndex, totalChunks, "voiceChunk");
            data = copyCapped(data, MAX_VOICE_CHUNK_BYTES, "voiceChunk");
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
                            buf.writeByteArray(copyCapped(msg.data(), MAX_VOICE_CHUNK_BYTES, "voiceUtterance"));
                        },
                        buf -> {
                            String utteranceId = buf.readUtf(MAX_SHORT_CHARS);
                            int chunkIndex = buf.readVarInt();
                            int totalChunks = buf.readVarInt();
                            validateVoiceChunkBounds(chunkIndex, totalChunks, "voiceUtterance");
                            return new CompanionVoiceUtteranceS2CPayload(
                                    utteranceId,
                                    chunkIndex,
                                    totalChunks,
                                    buf.readUtf(MAX_JSON_CHARS),
                                    buf.readByteArray(MAX_VOICE_CHUNK_BYTES)
                            );
                        }
                );

        public CompanionVoiceUtteranceS2CPayload {
            validateVoiceChunkBounds(chunkIndex, totalChunks, "voiceUtterance");
            data = copyCapped(data, MAX_VOICE_CHUNK_BYTES, "voiceUtterance");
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
                            byte[] utf8 = (msg.catalogJson() != null ? msg.catalogJson() : "")
                                    .getBytes(StandardCharsets.UTF_8);
                            buf.writeByteArray(copyCapped(utf8, MAX_CATALOG_JSON_BYTES, "catalogJson"));
                        },
                        buf -> new FbxCatalogSyncPayload(
                                buf.readUtf(64),
                                new String(buf.readByteArray(MAX_CATALOG_JSON_BYTES), StandardCharsets.UTF_8)
                        )
                );

        public FbxCatalogSyncPayload {
            modelKey = CompanionProfile.normalizeFbxModel(modelKey);
            if (modelKey.isEmpty() || CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(modelKey)) {
                throw new IllegalArgumentException("FbxCatalogSyncPayload requires a valid non-empty modelKey");
            }
            catalogJson = catalogJson == null ? "" : catalogJson;
            int byteLen = catalogJson.getBytes(StandardCharsets.UTF_8).length;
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
