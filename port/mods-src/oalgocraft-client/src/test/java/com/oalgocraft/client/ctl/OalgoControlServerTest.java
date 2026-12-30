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
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;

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
        assertEquals("TimeoutException: render thread busy", resp.get("error").getAsString());

        OalgoControlServer nullMsgServer = new OalgoControlServer(tempDir, 0, (cmd, args) -> {
            throw new TimeoutException();
        });
        JsonObject nullMsgResp = nullMsgServer.processLine("{\"token\":\"" + nullMsgServer.getToken() + "\",\"cmd\":\"status\"}");
        assertFalse(nullMsgResp.get("ok").getAsBoolean());
        assertEquals("TimeoutException", nullMsgResp.get("error").getAsString());
    }

    @Test
    void bootingResponsesReturnCleanUninitializedPayloads() {
        JsonObject status = ControlCommands.bootingStatusResponse();
        assertFalse(status.get("initialized").getAsBoolean());
        assertFalse(status.get("inWorld").getAsBoolean());
        assertEquals(0, status.get("fps").getAsInt());
        assertEquals("", status.get("screenClass").getAsString());
        assertEquals("", status.get("screenTitle").getAsString());

        JsonObject screen = ControlCommands.bootingScreenResponse();
        assertFalse(screen.get("initialized").getAsBoolean());
        assertFalse(screen.get("open").getAsBoolean());
        assertEquals("", screen.get("screenClass").getAsString());
        assertEquals("", screen.get("title").getAsString());
        assertTrue(screen.getAsJsonArray("widgets").isEmpty());

        JsonObject memory = ControlCommands.bootingMemoryResponse();
        assertFalse(memory.get("initialized").getAsBoolean());
        assertTrue(memory.getAsJsonObject("jvm").getAsJsonObject("heap").get("usedBytes").getAsLong() > 0);
    }

    @Test
    void clientNotReadyAndNonObjectArgsReturnCleanErrors(@TempDir Path tempDir) {
        OalgoControlServer server = new OalgoControlServer(tempDir, 0, (cmd, args) -> {
            throw new ControlCommands.ClientNotReadyException("Minecraft instance not initialized");
        });
        JsonObject deferred = server.processLine("{\"token\":\"" + server.getToken() + "\",\"cmd\":\"action\",\"args\":{\"type\":\"open_inventory\"}}");
        assertFalse(deferred.get("ok").getAsBoolean());
        assertEquals("ClientNotReadyException: Minecraft instance not initialized", deferred.get("error").getAsString());

        JsonObject badArgs = server.processLine("{\"token\":\"" + server.getToken() + "\",\"cmd\":\"ping\",\"args\":\"not-an-object\"}");
        assertFalse(badArgs.get("ok").getAsBoolean());
        assertTrue(badArgs.get("error").getAsString().contains("JSON object"));
    }

    @Test
    void runOnExecutorUnwrapsExceptionsAndCancelsTimedOutTasks() throws Exception {
        ExecutorService exec = Executors.newSingleThreadExecutor();
        try {
            assertThrows(IllegalArgumentException.class, () ->
                    ControlCommands.runOnExecutor(exec, false, () -> {
                        throw new IllegalArgumentException("bad widget");
                    }, 1000L));

            CountDownLatch gate = new CountDownLatch(1);
            CountDownLatch started = new CountDownLatch(1);
            AtomicBoolean timedOutTaskRan = new AtomicBoolean(false);
            exec.execute(() -> {
                started.countDown();
                try {
                    gate.await(5, TimeUnit.SECONDS);
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                }
            });
            assertTrue(started.await(2, TimeUnit.SECONDS));

            assertThrows(TimeoutException.class, () ->
                    ControlCommands.runOnExecutor(exec, false, () -> {
                        timedOutTaskRan.set(true);
                        return "late";
                    }, 50L));

            gate.countDown();
            String sentinel = ControlCommands.runOnExecutor(exec, false, () -> "ok", 2000L);
            assertEquals("ok", sentinel);
            assertFalse(timedOutTaskRan.get(), "Timed-out task must not execute after caller timed out");
        } finally {
            exec.shutdownNow();
        }
    }

    @Test
    void oversizedLineAndCarriageReturnFloodReturnErrorEnvelope(@TempDir Path tempDir) throws Exception {
        try (OalgoControlServer server = new OalgoControlServer(tempDir, 0, (cmd, args) -> new JsonObject())) {
            server.start();

            try (Socket sock = new Socket("127.0.0.1", server.getPort());
                 BufferedWriter out = new BufferedWriter(new OutputStreamWriter(sock.getOutputStream(), StandardCharsets.UTF_8));
                 BufferedReader in = new BufferedReader(new InputStreamReader(sock.getInputStream(), StandardCharsets.UTF_8))) {
                out.write("x".repeat(65_540));
                out.write('\n');
                out.flush();
                String line = in.readLine();
                assertNotNull(line);
                JsonObject resp = JsonParser.parseString(line).getAsJsonObject();
                assertFalse(resp.get("ok").getAsBoolean());
                assertTrue(resp.get("error").getAsString().contains("max length"));
            }

            try (Socket sock = new Socket("127.0.0.1", server.getPort());
                 BufferedWriter out = new BufferedWriter(new OutputStreamWriter(sock.getOutputStream(), StandardCharsets.UTF_8));
                 BufferedReader in = new BufferedReader(new InputStreamReader(sock.getInputStream(), StandardCharsets.UTF_8))) {
                out.write("\r".repeat(65_540));
                out.flush();
                String line = in.readLine();
                assertNotNull(line);
                JsonObject resp = JsonParser.parseString(line).getAsJsonObject();
                assertFalse(resp.get("ok").getAsBoolean());
                assertTrue(resp.get("error").getAsString().contains("max length"));
            }
        }
    }

    @Test
    void staleServerCloseDoesNotDeleteNewerDiscoveryFile(@TempDir Path tempDir) throws Exception {
        OalgoControlServer oldServer = new OalgoControlServer(tempDir, 0, (cmd, args) -> new JsonObject());
        OalgoControlServer newServer = new OalgoControlServer(tempDir, 0, (cmd, args) -> new JsonObject());
        try {
            oldServer.start();
            newServer.start();
            Path discovery = newServer.getDiscoveryFile();
            assertTrue(Files.isRegularFile(discovery));

            oldServer.close();
            assertTrue(Files.isRegularFile(discovery), "Closing older server must not clobber newer discovery file");
            JsonObject disc = JsonParser.parseString(Files.readString(discovery, StandardCharsets.UTF_8)).getAsJsonObject();
            assertEquals(newServer.getToken(), disc.get("token").getAsString());
        } finally {
            oldServer.close();
            newServer.close();
        }
        assertFalse(Files.exists(newServer.getDiscoveryFile()));
    }

    private static void restoreProp(String key, String prev) {
        if (prev == null) {
            System.clearProperty(key);
        } else {
            System.setProperty(key, prev);
        }
    }
}
