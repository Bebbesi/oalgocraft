package com.oalgocraft.client.ctl;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParseException;
import com.google.gson.JsonParser;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.SocketException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.Instant;
import java.util.Objects;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Opt-in loopback-only newline-delimited JSON control server for automated QA and diagnostics.
 * Disabled by default; only started when {@code -Doalgocraft.ctl=1} (or {@code true}) or
 * {@code -Doalgocraft.ctl.port=<port>} is configured.
 */
public final class OalgoControlServer implements AutoCloseable {
    public static final String PROP_ENABLED = "oalgocraft.ctl";
    public static final String PROP_PORT = "oalgocraft.ctl.port";
    public static final String DISCOVERY_FILENAME = ".oalgocraft-ctl.json";

    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-ctl");
    private static final Gson GSON = new GsonBuilder().disableHtmlEscaping().create();
    private static final int SOCKET_TIMEOUT_MS = 15_000;
    private static final int MAX_LINE_LENGTH = 65_536;
    private static final int MAX_CONCURRENT_CLIENTS = 32;

    private static volatile OalgoControlServer activeInstance;

    private static final class LineTooLongException extends IOException {
        LineTooLongException(String message) {
            super(message);
        }
    }

    @FunctionalInterface
    public interface CommandHandler {
        JsonObject handle(String cmd, JsonObject args) throws Exception;
    }

    private final Path discoveryFile;
    private final int requestedPort;
    private final CommandHandler handler;
    private final String token;
    private final byte[] tokenBytes;
    private final Instant startedAt;
    private final AtomicBoolean running = new AtomicBoolean(false);
    private final Semaphore clientPermits = new Semaphore(MAX_CONCURRENT_CLIENTS);
    private final Set<Socket> activeClients = ConcurrentHashMap.newKeySet();

    private ServerSocket serverSocket;
    private Thread acceptThread;
    private ExecutorService clientPool;
    private Thread shutdownHook;

    public OalgoControlServer(Path gameDir, int requestedPort, CommandHandler handler) {
        this.discoveryFile = Objects.requireNonNull(gameDir, "gameDir").resolve(DISCOVERY_FILENAME);
        this.requestedPort = requestedPort;
        this.handler = Objects.requireNonNull(handler, "handler");
        this.token = generateTokenHex();
        this.tokenBytes = this.token.getBytes(StandardCharsets.UTF_8);
        this.startedAt = Instant.now();
    }

    public static boolean isEnabledBySystemProperties() {
        String enabled = System.getProperty(PROP_ENABLED);
        if ("1".equals(enabled) || "true".equalsIgnoreCase(enabled)) {
            return true;
        }
        String portProp = System.getProperty(PROP_PORT);
        return portProp != null && !portProp.isBlank();
    }

    public static int resolveRequestedPort() {
        String portProp = System.getProperty(PROP_PORT);
        if (portProp == null || portProp.isBlank()) {
            return 0;
        }
        try {
            int p = Integer.parseInt(portProp.trim());
            return (p >= 0 && p <= 65535) ? p : 0;
        } catch (NumberFormatException e) {
            LOGGER.warn("Invalid {}='{}'; falling back to ephemeral port 0", PROP_PORT, portProp);
            return 0;
        }
    }

    /**
     * Starts the control server bound to the Minecraft game directory if opted in via system properties.
     * Does nothing when neither {@code -Doalgocraft.ctl=1} nor {@code -Doalgocraft.ctl.port} is set.
     */
    public static synchronized void startDefaultIfEnabled() {
        if (!isEnabledBySystemProperties() || activeInstance != null) {
            return;
        }
        try {
            Path gameDir = resolveMinecraftGameDir();
            int port = resolveRequestedPort();
            OalgoControlServer server = new OalgoControlServer(gameDir, port, ControlCommands::dispatch);
            server.start();
            activeInstance = server;
            ControlCommands.registerShutdownHook(server);
            LOGGER.info("OalgoCraft control socket listening on 127.0.0.1:{} (discovery: {})",
                    server.getPort(), server.getDiscoveryFile());
        } catch (Exception e) {
            LOGGER.error("Failed to start OalgoCraft control socket", e);
        }
    }

    private static Path resolveMinecraftGameDir() {
        try {
            net.minecraft.client.Minecraft mc = net.minecraft.client.Minecraft.getInstance();
            if (mc != null && mc.gameDirectory != null) {
                return mc.gameDirectory.toPath();
            }
        } catch (Throwable ignored) {
            // Early init or non-MC test context
        }
        return Path.of("").toAbsolutePath();
    }

    public static String generateTokenHex() {
        byte[] bytes = new byte[32];
        new SecureRandom().nextBytes(bytes);
        StringBuilder sb = new StringBuilder(64);
        for (byte b : bytes) {
            sb.append(Character.forDigit((b >>> 4) & 0xF, 16));
            sb.append(Character.forDigit(b & 0xF, 16));
        }
        return sb.toString();
    }

    public synchronized void start() throws IOException {
        if (running.get()) {
            return;
        }
        InetAddress loopback = InetAddress.getByName("127.0.0.1");
        this.serverSocket = new ServerSocket(requestedPort, 16, loopback);
        this.running.set(true);
        try {
            this.clientPool = Executors.newVirtualThreadPerTaskExecutor();
            writeDiscoveryFile();

            this.shutdownHook = new Thread(this::close, "OalgoControl-Shutdown");
            try {
                Runtime.getRuntime().addShutdownHook(this.shutdownHook);
            } catch (IllegalStateException ignored) {
                this.shutdownHook = null;
            }

            this.acceptThread = new Thread(this::acceptLoop, "OalgoControl-Accept");
            this.acceptThread.setDaemon(true);
            this.acceptThread.start();
        } catch (Throwable t) {
            close();
            throw t;
        }
    }

    public int getPort() {
        return serverSocket != null ? serverSocket.getLocalPort() : -1;
    }

    public String getToken() {
        return token;
    }

    public Path getDiscoveryFile() {
        return discoveryFile;
    }

    public boolean isRunning() {
        return running.get();
    }

    private void writeDiscoveryFile() throws IOException {
        Path parent = discoveryFile.toAbsolutePath().getParent();
        if (parent != null) {
            Files.createDirectories(parent);
        }
        JsonObject info = new JsonObject();
        info.addProperty("port", getPort());
        info.addProperty("token", token);
        info.addProperty("pid", ProcessHandle.current().pid());
        info.addProperty("startedAt", startedAt.toString());

        Path tmp = discoveryFile.resolveSibling(discoveryFile.getFileName().toString() + ".tmp");
        try {
            Files.writeString(tmp, GSON.toJson(info) + "\n", StandardCharsets.UTF_8);
            try {
                Files.move(tmp, discoveryFile, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            } catch (IOException e) {
                Files.move(tmp, discoveryFile, StandardCopyOption.REPLACE_EXISTING);
            }
        } catch (IOException e) {
            try {
                Files.deleteIfExists(tmp);
            } catch (IOException ignored) {
                // Best-effort temp cleanup
            }
            throw e;
        }
    }

    private void deleteDiscoveryFile() {
        try {
            if (!Files.isRegularFile(discoveryFile)) {
                return;
            }
            String raw = Files.readString(discoveryFile, StandardCharsets.UTF_8);
            JsonElement parsed = JsonParser.parseString(raw);
            if (!parsed.isJsonObject()) {
                return;
            }
            String fileToken = getAsString(parsed.getAsJsonObject(), "token");
            if (fileToken != null && MessageDigest.isEqual(
                    tokenBytes, fileToken.getBytes(StandardCharsets.UTF_8))) {
                Files.deleteIfExists(discoveryFile);
            }
        } catch (IOException | JsonParseException ignored) {
            // Best-effort cleanup on shutdown; never clobber a newer instance's discovery file
        }
    }

    private void acceptLoop() {
        while (running.get()) {
            try {
                Socket client = serverSocket.accept();
                if (!running.get()) {
                    closeQuietly(client);
                    break;
                }
                if (!clientPermits.tryAcquire()) {
                    rejectClient(client, "Too many concurrent control connections");
                    continue;
                }
                activeClients.add(client);
                try {
                    clientPool.submit(() -> handleClient(client));
                } catch (RejectedExecutionException e) {
                    activeClients.remove(client);
                    clientPermits.release();
                    closeQuietly(client);
                    if (!running.get()) {
                        break;
                    }
                }
            } catch (SocketException e) {
                if (running.get()) {
                    LOGGER.warn("Control socket accept error: {}", e.getMessage());
                }
                break;
            } catch (IOException e) {
                if (running.get()) {
                    LOGGER.warn("Control socket IO error: {}", e.getMessage());
                }
            }
        }
    }

    private static void rejectClient(Socket client, String reason) {
        try (Socket s = client) {
            s.setSoTimeout(1_000);
            BufferedWriter out = new BufferedWriter(new OutputStreamWriter(s.getOutputStream(), StandardCharsets.UTF_8));
            out.write(GSON.toJson(errorResponse(reason)));
            out.write('\n');
            out.flush();
        } catch (IOException ignored) {
            // Best-effort rejection response
        }
    }

    private void handleClient(Socket client) {
        try (Socket s = client) {
            s.setTcpNoDelay(true);
            s.setSoTimeout(SOCKET_TIMEOUT_MS);
            BufferedReader in = new BufferedReader(new InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8));
            BufferedWriter out = new BufferedWriter(new OutputStreamWriter(s.getOutputStream(), StandardCharsets.UTF_8));
            while (running.get()) {
                final String line;
                try {
                    line = readBoundedLine(in);
                } catch (LineTooLongException e) {
                    out.write(GSON.toJson(errorResponse(e.getMessage())));
                    out.write('\n');
                    out.flush();
                    break;
                }
                if (line == null) {
                    break;
                }
                if (line.isEmpty()) {
                    continue;
                }
                JsonObject resp = processLine(line);
                out.write(GSON.toJson(resp));
                out.write('\n');
                out.flush();
            }
        } catch (IOException ignored) {
            // Client disconnected or timed out
        } finally {
            activeClients.remove(client);
            clientPermits.release();
        }
    }

    private static String readBoundedLine(BufferedReader in) throws IOException {
        StringBuilder sb = new StringBuilder();
        int totalRead = 0;
        int ch;
        while ((ch = in.read()) != -1) {
            if (ch == '\n') {
                return sb.toString();
            }
            if (totalRead++ >= MAX_LINE_LENGTH) {
                throw new LineTooLongException("Request line exceeds max length (" + MAX_LINE_LENGTH + ")");
            }
            if (ch == '\r') {
                continue;
            }
            sb.append((char) ch);
        }
        return sb.length() > 0 ? sb.toString() : null;
    }

    JsonObject processLine(String line) {
        JsonObject req;
        try {
            JsonElement parsed = JsonParser.parseString(line);
            if (!parsed.isJsonObject()) {
                return errorResponse("Request must be a JSON object");
            }
            req = parsed.getAsJsonObject();
        } catch (JsonParseException e) {
            return errorResponse("Invalid JSON: " + e.getMessage());
        }

        String providedToken = getAsString(req, "token");
        if (providedToken == null || !MessageDigest.isEqual(
                tokenBytes, providedToken.getBytes(StandardCharsets.UTF_8))) {
            return errorResponse("Unauthorized: invalid token");
        }

        String cmd = getAsString(req, "cmd");
        if (cmd == null || cmd.isBlank()) {
            return errorResponse("Missing required 'cmd' field");
        }

        JsonObject args;
        if (!req.has("args") || req.get("args").isJsonNull()) {
            args = new JsonObject();
        } else if (req.get("args").isJsonObject()) {
            args = req.getAsJsonObject("args");
        } else {
            return errorResponse("Field 'args' must be a JSON object");
        }

        try {
            JsonObject data = handler.handle(cmd, args);
            JsonObject resp = new JsonObject();
            resp.addProperty("ok", true);
            resp.add("data", data != null ? data : new JsonObject());
            return resp;
        } catch (IllegalArgumentException e) {
            return errorResponse(e.getMessage());
        } catch (ControlCommands.ClientNotReadyException e) {
            LOGGER.debug("Control command '{}' deferred: {}", cmd, e.getMessage());
            return errorResponse(formatError(e));
        } catch (TimeoutException e) {
            LOGGER.debug("Control command '{}' timed out waiting for render thread", cmd);
            return errorResponse(formatError(e));
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            LOGGER.debug("Control command '{}' interrupted", cmd);
            return errorResponse(formatError(e));
        } catch (Exception e) {
            LOGGER.warn("Control command '{}' failed", cmd, e);
            return errorResponse(formatError(e));
        }
    }

    private static String formatError(Throwable e) {
        String simple = e.getClass().getSimpleName();
        String msg = e.getMessage();
        return (msg != null && !msg.isBlank()) ? simple + ": " + msg : simple;
    }

    private static void closeQuietly(Socket socket) {
        try {
            socket.close();
        } catch (IOException ignored) {
        }
    }

    private static String getAsString(JsonObject obj, String key) {
        if (!obj.has(key) || obj.get(key).isJsonNull()) {
            return null;
        }
        JsonElement el = obj.get(key);
        return el.isJsonPrimitive() ? el.getAsString() : null;
    }

    private static JsonObject errorResponse(String message) {
        JsonObject resp = new JsonObject();
        resp.addProperty("ok", false);
        resp.addProperty("error", message != null ? message : "Unknown error");
        return resp;
    }

    @Override
    public synchronized void close() {
        if (!running.compareAndSet(true, false)) {
            deleteDiscoveryFile();
            return;
        }
        deleteDiscoveryFile();
        if (serverSocket != null) {
            try {
                serverSocket.close();
            } catch (IOException ignored) {
            }
        }
        for (Socket client : activeClients) {
            closeQuietly(client);
        }
        activeClients.clear();
        if (clientPool != null) {
            clientPool.shutdownNow();
        }
        if (shutdownHook != null) {
            try {
                Runtime.getRuntime().removeShutdownHook(shutdownHook);
            } catch (IllegalStateException ignored) {
                // Already shutting down
            }
            shutdownHook = null;
        }
        if (activeInstance == this) {
            activeInstance = null;
        }
    }
}
