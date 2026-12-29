package com.oalgocraft.client.ctl;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.concurrent.TimeoutException;

import static org.junit.jupiter.api.Assertions.*;

class OalgoControlServerTest {

    @Test
    void disabledByDefaultWhenPropertiesUnset() {
        String prevEnabled = System.getProperty(OalgoControlServer.PROP_ENABLED);
        String prevPort = System.getProperty(OalgoControlServer.PROP_PORT);
        try {
            System.clearProperty(OalgoControlServer.PROP_ENABLED);
            System.clearProperty(OalgoControlServer.PROP_PORT);
            assertFalse(OalgoControlServer.isEnabledBySystemProperties());
            assertEquals(0, OalgoControlServer.resolveRequestedPort());

            System.setProperty(OalgoControlServer.PROP_ENABLED, "1");
            assertTrue(OalgoControlServer.isEnabledBySystemProperties());

            System.clearProperty(OalgoControlServer.PROP_ENABLED);
            System.setProperty(OalgoControlServer.PROP_PORT, "25999");
            assertTrue(OalgoControlServer.isEnabledBySystemProperties());
            assertEquals(25999, OalgoControlServer.resolveRequestedPort());
        } finally {
            restoreProp(OalgoControlServer.PROP_ENABLED, prevEnabled);
            restoreProp(OalgoControlServer.PROP_PORT, prevPort);
        }
    }

    @Test
    void tokenIs256BitHexAndUnique() {
        String t1 = OalgoControlServer.generateTokenHex();
        String t2 = OalgoControlServer.generateTokenHex();
        assertEquals(64, t1.length());
        assertTrue(t1.matches("[0-9a-f]{64}"));
        assertNotEquals(t1, t2);
    }

    @Test
    void discoveryFileAuthAndProtocolRoundTrip(@TempDir Path tempDir) throws Exception {
        OalgoControlServer.CommandHandler echoHandler = (cmd, args) -> {
            if ("ping".equals(cmd)) {
                JsonObject o = new JsonObject();
                o.addProperty("pong", true);
                return o;
            }
            if ("memory".equals(cmd)) {
                return MemoryCensus.collectJvmMetrics();
            }
            throw new IllegalArgumentException("Unknown command: " + cmd);
        };

        Path discovery;
        try (OalgoControlServer server = new OalgoControlServer(tempDir, 0, echoHandler)) {
            server.start();
            assertTrue(server.isRunning());
            assertTrue(server.getPort() > 0);

            discovery = server.getDiscoveryFile();
            assertTrue(Files.isRegularFile(discovery));

            JsonObject disc = JsonParser.parseString(Files.readString(discovery, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            assertEquals(server.getPort(), disc.get("port").getAsInt());
            assertEquals(server.getToken(), disc.get("token").getAsString());
            assertEquals(ProcessHandle.current().pid(), disc.get("pid").getAsLong());
            assertFalse(disc.get("startedAt").getAsString().isBlank());

            try (Socket sock = new Socket("127.0.0.1", server.getPort());
                 BufferedWriter out = new BufferedWriter(new OutputStreamWriter(sock.getOutputStream(), StandardCharsets.UTF_8));
                 BufferedReader in = new BufferedReader(new InputStreamReader(sock.getInputStream(), StandardCharsets.UTF_8))) {

                // 1. Missing token -> unauthorized
                out.write("{\"cmd\":\"ping\"}\n");
                out.flush();
                JsonObject r1 = JsonParser.parseString(in.readLine()).getAsJsonObject();
                assertFalse(r1.get("ok").getAsBoolean());
                assertTrue(r1.get("error").getAsString().toLowerCase().contains("unauthorized"));

                // 2. Wrong token -> unauthorized
                out.write("{\"token\":\"deadbeef\",\"cmd\":\"ping\"}\n");
                out.flush();
                JsonObject r2 = JsonParser.parseString(in.readLine()).getAsJsonObject();
                assertFalse(r2.get("ok").getAsBoolean());

                // 3. Malformed JSON -> error
                out.write("{not-json\n");
                out.flush();
                JsonObject r3 = JsonParser.parseString(in.readLine()).getAsJsonObject();
                assertFalse(r3.get("ok").getAsBoolean());
                assertTrue(r3.get("error").getAsString().contains("Invalid JSON"));

                // 4. Valid ping
                out.write("{\"token\":\"" + server.getToken() + "\",\"cmd\":\"ping\"}\n");
                out.flush();
                JsonObject r4 = JsonParser.parseString(in.readLine()).getAsJsonObject();
                assertTrue(r4.get("ok").getAsBoolean());
                assertTrue(r4.getAsJsonObject("data").get("pong").getAsBoolean());

                // 5. Valid memory census
                out.write("{\"token\":\"" + server.getToken() + "\",\"cmd\":\"memory\"}\n");
                out.flush();
                JsonObject r5 = JsonParser.parseString(in.readLine()).getAsJsonObject();
                assertTrue(r5.get("ok").getAsBoolean());
                JsonObject mem = r5.getAsJsonObject("data");
                assertTrue(mem.getAsJsonObject("heap").get("usedBytes").getAsLong() > 0);
                assertTrue(mem.getAsJsonArray("bufferPools").size() >= 1);

                // 6. Unknown command -> ok:false
                out.write("{\"token\":\"" + server.getToken() + "\",\"cmd\":\"does_not_exist\"}\n");
                out.flush();
                JsonObject r6 = JsonParser.parseString(in.readLine()).getAsJsonObject();
                assertFalse(r6.get("ok").getAsBoolean());
                assertTrue(r6.get("error").getAsString().contains("Unknown command"));
            }
        }

        // Discovery file must be cleanly removed on close()
        assertFalse(Files.exists(discovery));
    }

    @Test
    void memoryCensusTopEntriesOrdersDescendingAndLimits() {
        Map<String, Integer> counts = Map.of(
                "minecraft:zombie", 12,
                "minecraft:skeleton", 45,
                "minecraft:creeper", 12,
                "minecraft:sheep", 3
        );
        JsonArray top = MemoryCensus.topEntriesToJson(counts, 3);
        assertEquals(3, top.size());
        assertEquals("minecraft:skeleton", top.get(0).getAsJsonObject().get("type").getAsString());
        assertEquals(45, top.get(0).getAsJsonObject().get("count").getAsInt());
        assertEquals("minecraft:creeper", top.get(1).getAsJsonObject().get("type").getAsString());
        assertEquals("minecraft:zombie", top.get(2).getAsJsonObject().get("type").getAsString());
    }

    @Test
    void timeoutExceptionReturnsErrorEnvelopeCleanly(@TempDir Path tempDir) {
        OalgoControlServer.CommandHandler timeoutHandler = (cmd, args) -> {
            throw new TimeoutException("render thread busy");
        };
        OalgoControlServer server = new OalgoControlServer(tempDir, 0, timeoutHandler);
        JsonObject resp = server.processLine("{\"token\":\"" + server.getToken() + "\",\"cmd\":\"status\"}");
        assertFalse(resp.get("ok").getAsBoolean());
        assertTrue(resp.get("error").getAsString().contains("TimeoutException"));
    }

    private static void restoreProp(String key, String prev) {
        if (prev == null) {
            System.clearProperty(key);
        } else {
            System.setProperty(key, prev);
        }
    }
}
