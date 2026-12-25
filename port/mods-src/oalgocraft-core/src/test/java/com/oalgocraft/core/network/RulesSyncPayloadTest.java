package com.oalgocraft.core.network;

import io.netty.buffer.Unpooled;
import net.minecraft.network.RegistryFriendlyByteBuf;
import org.junit.jupiter.api.Test;

import java.nio.file.Files;
import java.nio.file.Path;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

class RulesSyncPayloadTest {
    @Test
    void roundTripsLargeJsonExceeding65535Chars() {
        String large = "{\"pad\":\"" + "a".repeat(80_000) + "\"}";
        assertTrue(large.length() > 65_535);

        RegistryFriendlyByteBuf buf = new RegistryFriendlyByteBuf(
                Unpooled.buffer(),
                (net.minecraft.core.RegistryAccess) null,
                (net.neoforged.neoforge.network.connection.ConnectionType) null);
        try {
            RulesSyncPayload.STREAM_CODEC.encode(buf, new RulesSyncPayload(large));
            RulesSyncPayload decoded = RulesSyncPayload.STREAM_CODEC.decode(buf);
            assertEquals(large, decoded.json());
        } finally {
            buf.release();
        }
    }

    @Test
    void roundTripsShippedAgesJsonIfPresent() throws Exception {
        Path agesJson = Path.of("..", "..", "..", "config", "oalgocraft", "ages.json");
        if (!Files.isRegularFile(agesJson)) {
            return;
        }
        String raw = Files.readString(agesJson);
        assertTrue(raw.length() < RulesSyncPayload.MAX_JSON_CHARS,
                "shipped ages.json (" + raw.length() + " chars) must fit within MAX_JSON_CHARS");

        RegistryFriendlyByteBuf buf = new RegistryFriendlyByteBuf(
                Unpooled.buffer(),
                (net.minecraft.core.RegistryAccess) null,
                (net.neoforged.neoforge.network.connection.ConnectionType) null);
        try {
            RulesSyncPayload.STREAM_CODEC.encode(buf, new RulesSyncPayload(raw));
            RulesSyncPayload decoded = RulesSyncPayload.STREAM_CODEC.decode(buf);
            assertEquals(raw, decoded.json());
        } finally {
            buf.release();
        }
    }
}
