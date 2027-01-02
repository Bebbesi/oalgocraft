package com.oalgocraft.mind.core;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonObject;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.FileSystem;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.attribute.PosixFilePermission;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Collections;
import java.util.EnumSet;
import java.util.HexFormat;
import java.util.Objects;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Generates an ephemeral 256-bit Bearer token and atomically publishes/cleans
 * {@code <gameDir>/.oalgomind-session.json} for local MCP/CLI/console discovery.
 */
public final class SessionDiscovery implements AutoCloseable {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.session");
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().disableHtmlEscaping().create();
    private static final HexFormat HEX = HexFormat.of();
    private static final Set<PosixFilePermission> OWNER_RW_PERMS = Collections.unmodifiableSet(
            EnumSet.of(PosixFilePermission.OWNER_READ, PosixFilePermission.OWNER_WRITE));

    // Single shared bounded JVM shutdown hook cleaning up all active SessionDiscovery instances.
    private static final Set<SessionDiscovery> ACTIVE_HOOK_TARGETS = ConcurrentHashMap.newKeySet();
    private static final AtomicBoolean SHARED_HOOK_REGISTERED = new AtomicBoolean(false);

    private static final class RngHolder {
        static final SecureRandom RNG = new SecureRandom();
    }

    private final Path gameDir;
    private final Path sessionFile;
    private final Path tempFile;
    private final String sessionFileString;
    private final boolean posixSupported;
    private final String host;
    private final long pid;
    private final String token;
    private final byte[] tokenBytes;
    private final boolean tokenIsAscii;
    private final String mcVersion;
    private final String modVersion;
    private final long startedAtMs;

    private volatile int httpPort;
    private volatile int tcpPort;
    private volatile boolean written;
    private volatile EndpointStrings cachedEndpoints;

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
        this.sessionFileString = this.sessionFile.toString();
        this.posixSupported = supportsPosix(this.gameDir.getFileSystem());
        this.host = OalgoMindConfig.LOOPBACK_HOST;
        this.pid = ProcessHandle.current().pid();
        this.tempFile = this.gameDir.resolve(OalgoMindConfig.SESSION_FILE_NAME + "." + this.pid + ".tmp");
        this.httpPort = httpPort;
        this.tcpPort = tcpPort;
        this.mcVersion = mcVersion != null ? mcVersion : OalgoMindConfig.MC_VERSION;
        this.modVersion = modVersion != null ? modVersion : OalgoMindConfig.MOD_VERSION;
        this.token = (token != null && !token.isBlank()) ? token : generateToken();
        this.tokenBytes = this.token.getBytes(StandardCharsets.UTF_8);
        this.tokenIsAscii = isPureAscii(this.tokenBytes);
        this.startedAtMs = System.currentTimeMillis();
    }

    /**
     * Generates a cryptographically strong 256-bit (64 lowercase hex char) Bearer token.
     */
    public static String generateToken() {
        byte[] bytes = new byte[32];
        RngHolder.RNG.nextBytes(bytes);
        return HEX.formatHex(bytes);
    }

    public String token() {
        return token;
    }

    /**
     * Constant-time token verification to prevent timing side channels.
     * Uses a zero-allocation ASCII comparison path for standard hex/ASCII Bearer tokens.
     */
    public boolean verifyToken(String candidate) {
        if (candidate == null || candidate.isEmpty()) {
            return false;
        }
        if (tokenIsAscii) {
            byte[] expected = this.tokenBytes;
            int len = expected.length;
            int candLen = candidate.length();
            int diff = len ^ candLen;
            for (int i = 0; i < len; i++) {
                int c = i < candLen ? candidate.charAt(i) : 0;
                diff |= (expected[i] & 0xFF) ^ c;
            }
            return diff == 0;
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
        boolean changed = false;
        if (actualHttpPort > 0 && actualHttpPort != this.httpPort) {
            this.httpPort = actualHttpPort;
            changed = true;
        }
        if (actualTcpPort > 0 && actualTcpPort != this.tcpPort) {
            this.tcpPort = actualTcpPort;
            changed = true;
        }
        if (changed) {
            this.cachedEndpoints = null;
        }
    }

    public JsonObject endpointsJson() {
        int hp = this.httpPort;
        int tp = this.tcpPort;
        EndpointStrings ep = this.cachedEndpoints;
        if (ep == null || ep.httpPort != hp || ep.tcpPort != tp) {
            ep = new EndpointStrings(host, hp, tp);
            this.cachedEndpoints = ep;
        }
        return ep.toJson();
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
        o.addProperty("sessionFile", sessionFileString);
        o.add("endpoints", endpointsJson());
        return o;
    }

    public synchronized Path write(int actualHttpPort, int actualTcpPort) throws IOException {
        updatePorts(actualHttpPort, actualTcpPort);
        return write();
    }

    public synchronized Path write() throws IOException {
        Files.createDirectories(gameDir);
        String json = GSON.toJson(toJson());
        boolean moved = false;
        try {
            Files.writeString(tempFile, json, StandardCharsets.UTF_8);
            if (posixSupported) {
                restrictPosixPermissions(tempFile);
            }
            try {
                Files.move(tempFile, sessionFile, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
            } catch (AtomicMoveNotSupportedException e) {
                Files.move(tempFile, sessionFile, StandardCopyOption.REPLACE_EXISTING);
            }
            moved = true;
            if (posixSupported) {
                restrictPosixPermissions(sessionFile);
            }
        } finally {
            if (!moved) {
                try {
                    Files.deleteIfExists(tempFile);
                } catch (IOException ignored) {
                }
            }
        }
        this.written = true;
        LOG.info("[oalgomind] Session discovery written to {} (http={}:{}, tcp={}:{})",
                sessionFile, host, httpPort, host, tcpPort);
        return sessionFile;
    }

    public synchronized void installShutdownHook() {
        ACTIVE_HOOK_TARGETS.add(this);
        ensureSharedShutdownHookRegistered();
    }

    public synchronized void cleanup() {
        ACTIVE_HOOK_TARGETS.remove(this);
        deleteFileQuietly();
    }

    @Override
    public void close() {
        cleanup();
    }

    /**
     * Returns the number of active {@link SessionDiscovery} instances registered for JVM-exit cleanup.
     */
    public static int activeHookTargetCount() {
        return ACTIVE_HOOK_TARGETS.size();
    }

    private static void ensureSharedShutdownHookRegistered() {
        if (!SHARED_HOOK_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        Thread hook = new Thread(() -> {
            for (SessionDiscovery target : ACTIVE_HOOK_TARGETS) {
                ACTIVE_HOOK_TARGETS.remove(target);
                target.deleteFileQuietly();
            }
        }, "oalgomind-session-cleanup");
        hook.setDaemon(true);
        try {
            Runtime.getRuntime().addShutdownHook(hook);
        } catch (IllegalStateException ignored) {
            // JVM is already shutting down
            SHARED_HOOK_REGISTERED.set(false);
        }
    }

    private void deleteFileQuietly() {
        try {
            Files.deleteIfExists(tempFile);
        } catch (IOException ignored) {
        }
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

    private static boolean supportsPosix(FileSystem fs) {
        try {
            return fs != null && fs.supportedFileAttributeViews().contains("posix");
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean isPureAscii(byte[] bytes) {
        for (byte b : bytes) {
            if (b < 0) {
                return false;
            }
        }
        return true;
    }

    private static void restrictPosixPermissions(Path path) {
        try {
            Files.setPosixFilePermissions(path, OWNER_RW_PERMS);
        } catch (UnsupportedOperationException | IOException ignored) {
            // Windows / non-POSIX filesystems
        }
    }

    private static final class EndpointStrings {
        final int httpPort;
        final int tcpPort;
        final String health;
        final String rpc;
        final String rpcMethods;
        final String events;
        final String state;
        final String framePng;
        final String frameJpg;
        final String ui;
        final String spatial;
        final String audio;
        final String chat;
        final String logs;
        final String knowledgeSearch;
        final String knowledgeRecipe;
        final String knowledgePlaybook;
        final String tasks;
        final String tasksCancel;
        final String console;
        final String tcp;

        EndpointStrings(String host, int httpPort, int tcpPort) {
            this.httpPort = httpPort;
            this.tcpPort = tcpPort;
            String base = "http://" + host + ":" + httpPort;
            this.health = base + "/health";
            this.rpc = base + "/rpc";
            this.rpcMethods = base + "/rpc/methods";
            this.events = base + "/events";
            this.state = base + "/state";
            this.framePng = base + "/frame.png";
            this.frameJpg = base + "/frame.jpg";
            this.ui = base + "/ui";
            this.spatial = base + "/spatial";
            this.audio = base + "/audio";
            this.chat = base + "/chat";
            this.logs = base + "/logs";
            this.knowledgeSearch = base + "/knowledge/search";
            this.knowledgeRecipe = base + "/knowledge/recipe";
            this.knowledgePlaybook = base + "/knowledge/playbook";
            this.tasks = base + "/tasks";
            this.tasksCancel = base + "/tasks/cancel";
            this.console = base + "/console";
            this.tcp = "tcp://" + host + ":" + tcpPort;
        }

        JsonObject toJson() {
            JsonObject endpoints = new JsonObject();
            endpoints.addProperty("health", health);
            endpoints.addProperty("rpc", rpc);
            endpoints.addProperty("rpcMethods", rpcMethods);
            endpoints.addProperty("events", events);
            endpoints.addProperty("state", state);
            endpoints.addProperty("framePng", framePng);
            endpoints.addProperty("frameJpg", frameJpg);
            endpoints.addProperty("ui", ui);
            endpoints.addProperty("spatial", spatial);
            endpoints.addProperty("audio", audio);
            endpoints.addProperty("chat", chat);
            endpoints.addProperty("logs", logs);
            endpoints.addProperty("knowledgeSearch", knowledgeSearch);
            endpoints.addProperty("knowledgeRecipe", knowledgeRecipe);
            endpoints.addProperty("knowledgePlaybook", knowledgePlaybook);
            endpoints.addProperty("tasks", tasks);
            endpoints.addProperty("tasksCancel", tasksCancel);
            endpoints.addProperty("console", console);
            endpoints.addProperty("tcp", tcp);
            return endpoints;
        }
    }
}
