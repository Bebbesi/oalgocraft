package com.oalgocraft.core.network;

import com.oalgocraft.core.OalgoCraft;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.resources.Identifier;

public record RulesSyncPayload(String json) implements CustomPacketPayload {
    public static final int MAX_JSON_CHARS = 524_288;
    public static final Type<RulesSyncPayload> TYPE = new Type<>(Identifier.fromNamespaceAndPath(OalgoCraft.MOD_ID, "age_rules"));
    public static final StreamCodec<RegistryFriendlyByteBuf, RulesSyncPayload> STREAM_CODEC = StreamCodec.of(
            (buffer, payload) -> buffer.writeUtf(payload.json(), MAX_JSON_CHARS),
            buffer -> new RulesSyncPayload(buffer.readUtf(MAX_JSON_CHARS)));

    @Override
    public Type<? extends CustomPacketPayload> type() {
        return TYPE;
    }
}
