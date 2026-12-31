package com.oalgocraft.mind.companion.bridge;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.bridge.CommandRegistry;
import com.oalgocraft.mind.bridge.EventBusStream;
import com.oalgocraft.mind.bridge.HttpApiServer;
import com.oalgocraft.mind.bridge.JsonRpcDispatcher;
import com.oalgocraft.mind.bridge.SseStreamHandler;
import com.oalgocraft.mind.core.OalgoMindConfig;
import com.oalgocraft.mind.core.SessionDiscovery;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.attribute.PosixFilePermission;
import java.util.EnumSet;
import java.util.Objects;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Optional dedicated-server loopback HTTP/JSON-RPC/SSE bridge for OalgoMind.
 *
 * <p>Disabled by default; enable with {@code -Doalgomind.serverBridge=true}. Strictly binds to
 * {@code 127.0.0.1} (default port {@code 28767}), generates a fresh 256-bit Bearer token, writes
 * {@code .oalgomind-server-session.json} atomically, and cleans up cleanly on server shutdown.
 * Contains zero client or voicechat imports.
 */
public final class ServerBridgeBootstrap implements AutoCloseable {
    public static final String SERVER_SESSION_FILE_NAME = OalgoMindConfig.SERVER_SESSION_FILE_NAME;

    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.server_bridge");
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().disableHtmlEscaping().create();

    private final Path serverDir;
    private final Path sessionFile;
    private final OalgoMindConfig config;
    private final MindContext context;
    private final String token;
    private final long pid;
    private final long startedAtMs;
    private final AtomicBoolean started = new AtomicBoolean(false);
    private final AtomicBoolean stopped = new AtomicBoolean(false);

    private volatile EventBusStream eventBus;
    private volatile JsonRpcDispatcher dispatcher;
    private volatile CommandRegistry commandRegistry;
    private volatile SseStreamHandler sseHandler;
    private volatile HttpApiServer httpServer;
    private volatile int boundPort;
    private volatile Thread shutdownHook;

    public ServerBridgeBootstrap(Path serverDir, OalgoMindConfig config) {
        this(serverDir, config, MindContext.get(), SessionDiscovery.generateToken());
    }

    public ServerBridgeBootstrap(Path serverDir, OalgoMindConfig config, MindContext context, String token) {
        this.serverDir = Objects.requireNonNull(serverDir, "serverDir").toAbsolutePath().normalize();
        this.config = config != null ? config : OalgoMindConfig.defaults();
        this.context = Objects.requireNonNull(context, "context");
        this.sessionFile = this.serverDir.resolve(SERVER_SESSION_FILE_NAME);
        this.token = (token != null && !token.isBlank()) ? token.trim() : SessionDiscovery.generateToken();
        this.pid = ProcessHandle.current().pid();
        this.startedAtMs = System.currentTimeMillis();
        this.boundPort = this.config.serverHttpPort();
    }

    public boolean start() throws IOException {
        if (stopped.get() || !started.compareAndSet(false, true)) {
            return isRunning();
        }

        this.eventBus = context.findService(EventBusStream.class)
                .orElseGet(() -> new EventBusStream(config.eventRingSize(), EventBusStream.DEFAULT_SUBSCRIBER_QUEUE_CAPACITY, context));
        this.dispatcher = context.findService(JsonRpcDispatcher.class)
                .orElseGet(() -> new JsonRpcDispatcher(context));
        this.commandRegistry = context.findService(CommandRegistry.class)
                .orElseGet(() -> new CommandRegistry(context, dispatcher));
        this.commandRegistry.setSessionInfoSupplier(this::toPublicJson);

        this.sseHandler = context.findService(SseStreamHandler.class)
                .orElseGet(() -> new SseStreamHandler(
                        eventBus,
                        SseStreamHandler.DEFAULT_KEEPALIVE_MS,
                        SseStreamHandler.DEFAULT_CLIENT_QUEUE_CAPACITY,
                        () -> token,
                        context
                ));

        HttpApiServer server = new HttpApiServer(
                config.serverHttpPort(),
                token,
                OalgoMindConfig.MOD_ID,
                OalgoMindConfig.MOD_VERSION
        );
        try {
            server.start();
        } catch (Throwable t) {
            started.set(false);
            if (t instanceof IOException io) {
                throw io;
            }
            throw new IOException("Failed to start dedicated server HTTP bridge", t);
        }

        this.httpServer = server;
        this.boundPort = server.port();
        context.registerService(HttpApiServer.class, server);
        context.registerService(ServerBridgeBootstrap.class, this);

        writeSessionFile();
        installShutdownHook();

        JsonObject startedEvent = JsonUtil.ok();
        startedEvent.addProperty("event", "server_bridge_started");
        startedEvent.addProperty("host", OalgoMindConfig.LOOPBACK_HOST);
        startedEvent.addProperty("httpPort", boundPort);
        startedEvent.addProperty("rpcCount", context.listRpcMethods().size());
        context.publish("session", "INFO", startedEvent);

        LOG.info("[oalgomind] Dedicated server bridge listening on http://{}:{} (session={})",
                OalgoMindConfig.LOOPBACK_HOST, boundPort, sessionFile);
        return true;
    }

    public boolean isRunning() {
        HttpApiServer s = this.httpServer;
        return s != null && s.isRunning() && !stopped.get();
    }

    public int port() {
        return boundPort;
    }

    public Path sessionFile() {
        return sessionFile;
    }

    public String token() {
        return token;
    }

    public JsonObject toPublicJson() {
        String base = "http://" + OalgoMindConfig.LOOPBACK_HOST + ":" + boundPort;
        JsonObject endpoints = new JsonObject();
        endpoints.addProperty("health", base + "/health");
        endpoints.addProperty("rpc", base + "/rpc");
        endpoints.addProperty("rpcMethods", base + "/rpc/methods");
        endpoints.addProperty("events", base + "/events");
        endpoints.addProperty("console", base + "/console");

        JsonObject o = JsonUtil.ok();
        o.addProperty("role", "dedicated_server");
        o.addProperty("pid", pid);
        o.addProperty("host", OalgoMindConfig.LOOPBACK_HOST);
        o.addProperty("httpPort", boundPort);
        o.addProperty("mcVersion", OalgoMindConfig.MC_VERSION);
        o.addProperty("modVersion", OalgoMindConfig.MOD_VERSION);
        o.addProperty("startedAtMs", startedAtMs);
        o.addProperty("uptimeMs", Math.max(0L, System.currentTimeMillis() - startedAtMs));
        o.addProperty("sessionFile", sessionFile.toString());
        o.addProperty("rpcCount", context.listRpcMethods().size());
        o.add("endpoints", endpoints);
        return o;
    }

    private JsonObject toSessionFileJson() {
        JsonObject o = toPublicJson();
        o.remove("ok");
        o.addProperty("token", token);
        return o;
    }

    private synchronized void writeSessionFile() throws IOException {
        Files.createDirectories(serverDir);
        Path tmp = serverDir.resolve(SERVER_SESSION_FILE_NAME + "." + pid + ".tmp");
        Files.writeString(tmp, GSON.toJson(toSessionFileJson()), StandardCharsets.UTF_8);
        restrictPosixPermissions(tmp);
        try {
            Files.move(tmp, sessionFile, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } catch (AtomicMoveNotSupportedException e) {
            Files.move(tmp, sessionFile, StandardCopyOption.REPLACE_EXISTING);
        }
        restrictPosixPermissions(sessionFile);
    }

    private synchronized void installShutdownHook() {
        if (shutdownHook != null) {
            return;
        }
        Thread hook = new Thread(this::deleteSessionFileQuietly, "oalgomind-server-session-cleanup");
        hook.setDaemon(true);
        try {
            Runtime.getRuntime().addShutdownHook(hook);
            this.shutdownHook = hook;
        } catch (IllegalStateException ignored) {
        }
    }

    public void stop() {
        if (!stopped.compareAndSet(false, true)) {
            return;
        }
        Thread hook = this.shutdownHook;
        this.shutdownHook = null;
        if (hook != null) {
            try {
                Runtime.getRuntime().removeShutdownHook(hook);
            } catch (IllegalStateException ignored) {
            }
        }
        HttpApiServer s = this.httpServer;
        this.httpServer = null;
        if (s != null) {
            try {
                s.stop();
            } catch (Throwable t) {
                LOG.warn("[oalgomind] Error stopping dedicated server HTTP bridge: {}", t.getMessage());
            }
        }
        SseStreamHandler sse = this.sseHandler;
        this.sseHandler = null;
        if (sse != null) {
            try {
                sse.close();
            } catch (Throwable ignored) {
            }
        }
        EventBusStream bus = this.eventBus;
        this.eventBus = null;
        if (bus != null) {
            try {
                bus.close();
            } catch (Throwable ignored) {
            }
        }
        deleteSessionFileQuietly();
        LOG.info("[oalgomind] Dedicated server bridge stopped");
    }

    @Override
    public void close() {
        stop();
    }

    private void deleteSessionFileQuietly() {
        try {
            Files.deleteIfExists(sessionFile);
        } catch (IOException e) {
            LOG.warn("[oalgomind] Failed to delete {}: {}", sessionFile, e.getMessage());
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
            // Windows / non-POSIX filesystem
        }
    }
}
