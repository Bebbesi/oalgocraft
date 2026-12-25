package com.oalgocraft.mind.core;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonObject;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.attribute.PosixFilePermission;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.EnumSet;
import java.util.HexFormat;
import java.util.Objects;
import java.util.Set;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Generates an ephemeral 256-bit Bearer token and atomically publishes/cleans
 * {@code <gameDir>/.oalgomind-session.json} for local MCP/CLI/console discovery.
 */
public final class SessionDiscovery {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.session");
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().disableHtmlEscaping().create();
    private static final SecureRandom RNG = new SecureRandom();
    private static final HexFormat HEX = HexFormat.of();

    private final Path gameDir;
    private final Path sessionFile;
    private final String host;
    private final long pid;
    private final String token;
    private final byte[] tokenBytes;
    private final String mcVersion;
    private final String modVersion;
    private final long startedAtMs;

    private volatile int httpPort;
    private volatile int tcpPort;
    private volatile boolean written;
    private Thread shutdownHook;

    public SessionDiscovery(Path gameDir, OalgoMindConfig config) {
        this(
                Objects.requireNonNull(gameDir, "gameDir"),
                config != null ? config.httpPort() : OalgoMindConfig.DEFAULT_HTTP_PORT,
                config != null ? config.tcpPort() : OalgoMindConfig.DEFAULT_TCP_PORT,
                OalgoMindConfig.MC_VERSION,
                OalgoMindConfig.MOD_VERSION,
                generateToken()
        );
    }

    public SessionDiscovery(Path gameDir, int httpPort, int tcpPort) {
        this(gameDir, httpPort, tcpPort, OalgoMindConfig.MC_VERSION, OalgoMindConfig.MOD_VERSION, generateToken());
    }

    public SessionDiscovery(
            Path gameDir,
            int httpPort,
            int tcpPort,
            String mcVersion,
            String modVersion,
            String token
    ) {
        this.gameDir = Objects.requireNonNull(gameDir, "gameDir").toAbsolutePath().normalize();
        this.sessionFile = this.gameDir.resolve(OalgoMindConfig.SESSION_FILE_NAME);
        this.host = OalgoMindConfig.LOOPBACK_HOST;
        this.pid = ProcessHandle.current().pid();
        this.httpPort = httpPort;
        this.tcpPort = tcpPort;
        this.mcVersion = mcVersion != null ? mcVersion : OalgoMindConfig.MC_VERSION;
        this.modVersion = modVersion != null ? modVersion : OalgoMindConfig.MOD_VERSION;
        this.token = (token != null && !token.isBlank()) ? token : generateToken();
        this.tokenBytes = this.token.getBytes(StandardCharsets.UTF_8);
        this.startedAtMs = System.currentTimeMillis();
    }

    /**
     * Generates a cryptographically strong 256-bit (64 lowercase hex char) Bearer token.
     */
    public static String generateToken() {
        byte[] bytes = new byte[32];
        RNG.nextBytes(bytes);
        return HEX.formatHex(bytes);
    }

    public String token() {
        return token;
    }

    /**
     * Constant-time token verification to prevent timing side channels.
     */
    public boolean verifyToken(String candidate) {
        if (candidate == null || candidate.isEmpty()) {
            return false;
        }
        return MessageDigest.isEqual(tokenBytes, candidate.getBytes(StandardCharsets.UTF_8));
    }

    public Path gameDir() {
        return gameDir;
    }

    public Path sessionFile() {
        return sessionFile;
    }

    public String host() {
        return host;
    }

    public long pid() {
        return pid;
    }

    public int httpPort() {
        return httpPort;
    }

    public int tcpPort() {
        return tcpPort;
    }

    public String mcVersion() {
        return mcVersion;
    }

    public String modVersion() {
        return modVersion;
    }

    public long startedAtMs() {
        return startedAtMs;
    }

    public boolean isWritten() {
        return written;
    }

    public void updatePorts(int actualHttpPort, int actualTcpPort) {
        if (actualHttpPort > 0) {
            this.httpPort = actualHttpPort;
        }
        if (actualTcpPort > 0) {
            this.tcpPort = actualTcpPort;
        }
    }

    public JsonObject endpointsJson() {
        String base = "http://" + host + ":" + httpPort;
        JsonObject endpoints = new JsonObject();
        endpoints.addProperty("health", base + "/health");
        endpoints.addProperty("rpc", base + "/rpc");
        endpoints.addProperty("rpcMethods", base + "/rpc/methods");
        endpoints.addProperty("events", base + "/events");
        endpoints.addProperty("state", base + "/state");
        endpoints.addProperty("framePng", base + "/frame.png");
        endpoints.addProperty("frameJpg", base + "/frame.jpg");
        endpoints.addProperty("ui", base + "/ui");
        endpoints.addProperty("spatial", base + "/spatial");
        endpoints.addProperty("audio", base + "/audio");
        endpoints.addProperty("chat", base + "/chat");
        endpoints.addProperty("logs", base + "/logs");
        endpoints.addProperty("knowledgeSearch", base + "/knowledge/search");
        endpoints.addProperty("knowledgeRecipe", base + "/knowledge/recipe");
        endpoints.addProperty("knowledgePlaybook", base + "/knowledge/playbook");
        endpoints.addProperty("tasks", base + "/tasks");
        endpoints.addProperty("tasksCancel", base + "/tasks/cancel");
        endpoints.addProperty("console", base + "/console");
        endpoints.addProperty("tcp", "tcp://" + host + ":" + tcpPort);
        return endpoints;
    }

    /**
     * Full session payload written to {@code .oalgomind-session.json} (includes secret token).
     */
    public JsonObject toJson() {
        JsonObject o = toPublicJson();
        o.addProperty("token", token);
        return o;
    }

    /**
     * Redacted session metadata safe for RPC responses and diagnostics (omits Bearer token).
     */
    public JsonObject toPublicJson() {
        JsonObject o = new JsonObject();
        o.addProperty("pid", pid);
        o.addProperty("host", host);
        o.addProperty("httpPort", httpPort);
        o.addProperty("tcpPort", tcpPort);
        o.addProperty("mcVersion", mcVersion);
        o.addProperty("modVersion", modVersion);
        o.addProperty("startedAtMs", startedAtMs);
        o.addProperty("sessionFile", sessionFile.toString());
        o.add("endpoints", endpointsJson());
        return o;
    }

    public synchronized Path write(int actualHttpPort, int actualTcpPort) throws IOException {
        updatePorts(actualHttpPort, actualTcpPort);
        return write();
    }

    public synchronized Path write() throws IOException {
        Files.createDirectories(gameDir);
        Path tmp = gameDir.resolve(OalgoMindConfig.SESSION_FILE_NAME + "." + pid + ".tmp");
        String json = GSON.toJson(toJson());
        Files.writeString(tmp, json, StandardCharsets.UTF_8);
        restrictPosixPermissions(tmp);
        try {
            Files.move(tmp, sessionFile, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } catch (AtomicMoveNotSupportedException e) {
            Files.move(tmp, sessionFile, StandardCopyOption.REPLACE_EXISTING);
        }
        restrictPosixPermissions(sessionFile);
        this.written = true;
        LOG.info("[oalgomind] Session discovery written to {} (http={}:{}, tcp={}:{})",
                sessionFile, host, httpPort, host, tcpPort);
        return sessionFile;
    }

    public synchronized void installShutdownHook() {
        if (shutdownHook != null) {
            return;
        }
        Thread hook = new Thread(this::deleteFileQuietly, "oalgomind-session-cleanup");
        hook.setDaemon(true);
        try {
            Runtime.getRuntime().addShutdownHook(hook);
            this.shutdownHook = hook;
        } catch (IllegalStateException ignored) {
            // JVM is already shutting down
        }
    }

    public synchronized void cleanup() {
        Thread hook = this.shutdownHook;
        this.shutdownHook = null;
        if (hook != null) {
            try {
                Runtime.getRuntime().removeShutdownHook(hook);
            } catch (IllegalStateException ignored) {
                // Already executing shutdown hooks
            }
        }
        deleteFileQuietly();
    }

    private void deleteFileQuietly() {
        try {
            boolean deleted = Files.deleteIfExists(sessionFile);
            this.written = false;
            if (deleted) {
                LOG.info("[oalgomind] Removed session discovery file {}", sessionFile);
            }
        } catch (IOException e) {
            LOG.warn("[oalgomind] Failed to remove session discovery file {}: {}", sessionFile, e.getMessage());
        }
    }

    private static void restrictPosixPermissions(Path path) {
        try {
            Set<PosixFilePermission> perms = EnumSet.of(
                    PosixFilePermission.OWNER_READ,
                    PosixFilePermission.OWNER_WRITE
            );
            Files.setPosixFilePermissions(path, perms);
        } catch (UnsupportedOperationException | IOException ignored) {
            // Windows / non-POSIX filesystems
        }
    }
}
