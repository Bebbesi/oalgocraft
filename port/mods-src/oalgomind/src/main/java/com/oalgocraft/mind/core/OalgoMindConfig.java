package com.oalgocraft.mind.core;

import com.google.gson.JsonObject;
import java.util.Objects;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Consumer;
import java.util.function.Function;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Immutable runtime configuration for OalgoMind with system property overrides and a
 * zero-allocation volatile hot-field cache updated atomically on config reload.
 * All network bindings are strictly restricted to loopback ({@code 127.0.0.1}).
 */
public final class OalgoMindConfig {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.config");

    public static final String MOD_ID = "oalgomind";
    public static final String MC_VERSION = "26.4";
    public static final String MOD_VERSION = "1.0.0-mc26.4";
    public static final String LOOPBACK_HOST = "127.0.0.1";
    public static final String SESSION_FILE_NAME = ".oalgomind-session.json";
    public static final String SERVER_SESSION_FILE_NAME = ".oalgomind-server-session.json";

    public static final int DEFAULT_HTTP_PORT = 28765;
    public static final int DEFAULT_TCP_PORT = 28766;
    public static final int DEFAULT_SERVER_HTTP_PORT = 28767;
    public static final boolean DEFAULT_ENABLED = true;
    public static final boolean DEFAULT_AUTO_START = false;
    public static final boolean DEFAULT_CONSOLE_AUTO = false;
    public static final boolean DEFAULT_CRASH_SHIELD = false;
    public static final boolean DEFAULT_SERVER_BRIDGE = false;
    public static final int DEFAULT_MAX_COMPANIONS_PER_PLAYER = 4;
    public static final boolean DEFAULT_COMPANION_AUTO_CHAT = true;
    public static final boolean DEFAULT_COMPANION_OP_ONLY = true;
    public static final long DEFAULT_COMPANION_EXTERNAL_REPLY_GRACE_MS = 4000L;
    public static final boolean DEFAULT_COMPANION_VOICE_ENABLED = true;
    public static final double DEFAULT_COMPANION_VOICE_HEARING_RADIUS = 28.0;
    public static final double DEFAULT_COMPANION_VOICE_DISTANCE = 32.0;
    public static final String DEFAULT_COMPANION_FBX_MODEL = "";

    public static final int DEFAULT_EVENT_RING_SIZE = 8192;
    public static final int DEFAULT_LOG_RING_SIZE = 10000;
    public static final int DEFAULT_CHAT_RING_SIZE = 2000;
    public static final int DEFAULT_AUDIO_RING_SIZE = 1000;
    public static final int DEFAULT_ERROR_RING_SIZE = 500;

    public static final int DEFAULT_SPATIAL_RADIUS_X = 12;
    public static final int DEFAULT_SPATIAL_RADIUS_Y = 8;
    public static final int DEFAULT_SPATIAL_RADIUS_Z = 12;
    public static final long DEFAULT_MAIN_THREAD_TIMEOUT_MS = 5000L;

    public static final String PROP_ENABLED = "oalgomind.enabled";
    public static final String PROP_AUTO_START = "oalgomind.autoStart";
    public static final String PROP_HTTP_PORT = "oalgomind.httpPort";
    public static final String PROP_TCP_PORT = "oalgomind.tcpPort";
    public static final String PROP_CONSOLE_AUTO = "oalgomind.consoleAuto";
    public static final String PROP_CRASH_SHIELD = "oalgomind.crashShield";
    public static final String PROP_EVENT_RING_SIZE = "oalgomind.eventRingSize";
    public static final String PROP_LOG_RING_SIZE = "oalgomind.logRingSize";
    public static final String PROP_CHAT_RING_SIZE = "oalgomind.chatRingSize";
    public static final String PROP_AUDIO_RING_SIZE = "oalgomind.audioRingSize";
    public static final String PROP_ERROR_RING_SIZE = "oalgomind.errorRingSize";
    public static final String PROP_SPATIAL_RADIUS_X = "oalgomind.spatialRadiusX";
    public static final String PROP_SPATIAL_RADIUS_Y = "oalgomind.spatialRadiusY";
    public static final String PROP_SPATIAL_RADIUS_Z = "oalgomind.spatialRadiusZ";
    public static final String PROP_MAIN_THREAD_TIMEOUT_MS = "oalgomind.mainThreadTimeoutMs";
    public static final String PROP_SERVER_BRIDGE = "oalgomind.serverBridge";
    public static final String PROP_SERVER_HTTP_PORT = "oalgomind.serverHttpPort";
    public static final String PROP_MAX_COMPANIONS_PER_PLAYER = "oalgomind.maxCompanionsPerPlayer";
    public static final String PROP_COMPANION_AUTO_CHAT = "oalgomind.companionAutoChat";
    public static final String PROP_COMPANION_OP_ONLY = "oalgomind.opOnly";
    public static final String PROP_COMPANION_EXTERNAL_REPLY_GRACE_MS = "oalgomind.companionExternalReplyGraceMs";
    public static final String PROP_COMPANION_VOICE_ENABLED = "oalgomind.companionVoiceEnabled";
    public static final String PROP_COMPANION_VOICE_HEARING_RADIUS = "oalgomind.companionVoiceHearingRadius";
    public static final String PROP_COMPANION_VOICE_DISTANCE = "oalgomind.companionVoiceDistance";
    public static final String PROP_DEFAULT_FBX_MODEL = "oalgomind.defaultFbxModel";

    private static final OalgoMindConfig DEFAULTS = builder().build();
    private static final Object RELOAD_LOCK = new Object();
    private static final AtomicLong RELOAD_GENERATION = new AtomicLong(0L);
    private static final CopyOnWriteArrayList<Consumer<OalgoMindConfig>> RELOAD_LISTENERS =
            new CopyOnWriteArrayList<>();

    // Volatile active snapshot & hot primitive/String cache (zero per-tick lookup/parsing overhead).
    private static volatile OalgoMindConfig activeConfig = DEFAULTS;
    private static volatile boolean cachedEnabled = DEFAULT_ENABLED;
    private static volatile boolean cachedAutoStart = DEFAULT_AUTO_START;
    private static volatile int cachedHttpPort = DEFAULT_HTTP_PORT;
    private static volatile int cachedTcpPort = DEFAULT_TCP_PORT;
    private static volatile boolean cachedConsoleAuto = DEFAULT_CONSOLE_AUTO;
    private static volatile boolean cachedCrashShield = DEFAULT_CRASH_SHIELD;
    private static volatile int cachedEventRingSize = DEFAULT_EVENT_RING_SIZE;
    private static volatile int cachedLogRingSize = DEFAULT_LOG_RING_SIZE;
    private static volatile int cachedChatRingSize = DEFAULT_CHAT_RING_SIZE;
    private static volatile int cachedAudioRingSize = DEFAULT_AUDIO_RING_SIZE;
    private static volatile int cachedErrorRingSize = DEFAULT_ERROR_RING_SIZE;
    private static volatile int cachedSpatialRadiusX = DEFAULT_SPATIAL_RADIUS_X;
    private static volatile int cachedSpatialRadiusY = DEFAULT_SPATIAL_RADIUS_Y;
    private static volatile int cachedSpatialRadiusZ = DEFAULT_SPATIAL_RADIUS_Z;
    private static volatile long cachedMainThreadTimeoutMs = DEFAULT_MAIN_THREAD_TIMEOUT_MS;
    private static volatile boolean cachedServerBridge = DEFAULT_SERVER_BRIDGE;
    private static volatile int cachedServerHttpPort = DEFAULT_SERVER_HTTP_PORT;
    private static volatile int cachedMaxCompanionsPerPlayer = DEFAULT_MAX_COMPANIONS_PER_PLAYER;
    private static volatile boolean cachedCompanionAutoChat = DEFAULT_COMPANION_AUTO_CHAT;
    private static volatile boolean cachedCompanionOpOnly = DEFAULT_COMPANION_OP_ONLY;
    private static volatile long cachedCompanionExternalReplyGraceMs = DEFAULT_COMPANION_EXTERNAL_REPLY_GRACE_MS;
    private static volatile boolean cachedCompanionVoiceEnabled = DEFAULT_COMPANION_VOICE_ENABLED;
    private static volatile double cachedCompanionVoiceHearingRadius = DEFAULT_COMPANION_VOICE_HEARING_RADIUS;
    private static volatile double cachedCompanionVoiceDistance = DEFAULT_COMPANION_VOICE_DISTANCE;
    private static volatile String cachedDefaultFbxModel = DEFAULT_COMPANION_FBX_MODEL;

    private final boolean enabled;
    private final boolean autoStart;
    private final int httpPort;
    private final int tcpPort;
    private final boolean consoleAuto;
    private final boolean crashShield;
    private final int eventRingSize;
    private final int logRingSize;
    private final int chatRingSize;
    private final int audioRingSize;
    private final int errorRingSize;
    private final int spatialRadiusX;
    private final int spatialRadiusY;
    private final int spatialRadiusZ;
    private final long mainThreadTimeoutMs;
    private final boolean serverBridge;
    private final int serverHttpPort;
    private final int maxCompanionsPerPlayer;
    private final boolean companionAutoChat;
    private final boolean companionOpOnly;
    private final long companionExternalReplyGraceMs;
    private final boolean companionVoiceEnabled;
    private final double companionVoiceHearingRadius;
    private final double companionVoiceDistance;
    private final String defaultFbxModel;
    private transient String cachedToString;

    private OalgoMindConfig(Builder builder) {
        this.enabled = builder.enabled;
        this.autoStart = builder.autoStart;
        this.httpPort = validatePort(builder.httpPort, DEFAULT_HTTP_PORT, PROP_HTTP_PORT);
        this.tcpPort = validatePort(builder.tcpPort, DEFAULT_TCP_PORT, PROP_TCP_PORT);
        this.consoleAuto = builder.consoleAuto;
        this.crashShield = builder.crashShield;
        this.eventRingSize = clamp(builder.eventRingSize, 64, 262_144);
        this.logRingSize = clamp(builder.logRingSize, 64, 262_144);
        this.chatRingSize = clamp(builder.chatRingSize, 32, 65_536);
        this.audioRingSize = clamp(builder.audioRingSize, 32, 65_536);
        this.errorRingSize = clamp(builder.errorRingSize, 32, 16_384);
        this.spatialRadiusX = clamp(builder.spatialRadiusX, 1, 24);
        this.spatialRadiusY = clamp(builder.spatialRadiusY, 1, 16);
        this.spatialRadiusZ = clamp(builder.spatialRadiusZ, 1, 24);
        this.mainThreadTimeoutMs = clampLong(builder.mainThreadTimeoutMs, 100L, 60_000L);
        this.serverBridge = builder.serverBridge;
        this.serverHttpPort = validatePort(builder.serverHttpPort, DEFAULT_SERVER_HTTP_PORT, PROP_SERVER_HTTP_PORT);
        this.maxCompanionsPerPlayer = clamp(builder.maxCompanionsPerPlayer, 1, 16);
        this.companionAutoChat = builder.companionAutoChat;
        this.companionOpOnly = builder.companionOpOnly;
        this.companionExternalReplyGraceMs = clampLong(builder.companionExternalReplyGraceMs, 0L, 60_000L);
        this.companionVoiceEnabled = builder.companionVoiceEnabled;
        this.companionVoiceHearingRadius = clampDouble(builder.companionVoiceHearingRadius, 2.0, 96.0);
        this.companionVoiceDistance = clampDouble(builder.companionVoiceDistance, 4.0, 128.0);
        this.defaultFbxModel = sanitizeModelKey(builder.defaultFbxModel);
    }

    public static OalgoMindConfig defaults() {
        return DEFAULTS;
    }

    /**
     * Returns the active cached configuration snapshot (single volatile read, zero allocation).
     */
    public static OalgoMindConfig current() {
        return activeConfig;
    }

    /**
     * Returns how many times the active volatile config cache has been reloaded or applied.
     */
    public static long reloadGeneration() {
        return RELOAD_GENERATION.get();
    }

    /**
     * Re-parses system properties, atomically refreshes all volatile hot fields and
     * {@link #current()}, and notifies registered reload listeners.
     */
    public static OalgoMindConfig reload() {
        return applyActive(loadFromSystemProperties());
    }

    /**
     * Re-parses properties from a custom lookup function, atomically refreshes all volatile hot
     * fields and {@link #current()}, and notifies registered reload listeners.
     */
    public static OalgoMindConfig reloadFrom(Function<String, String> lookup) {
        return applyActive(loadFrom(lookup));
    }

    /**
     * Publishes {@code config} (or {@link #defaults()} if null) as the active configuration and
     * refreshes every cached volatile primitive/String hot field in one synchronized update.
     */
    public static OalgoMindConfig applyActive(OalgoMindConfig config) {
        OalgoMindConfig next = config != null ? config : DEFAULTS;
        synchronized (RELOAD_LOCK) {
            cachedEnabled = next.enabled;
            cachedAutoStart = next.autoStart;
            cachedHttpPort = next.httpPort;
            cachedTcpPort = next.tcpPort;
            cachedConsoleAuto = next.consoleAuto;
            cachedCrashShield = next.crashShield;
            cachedEventRingSize = next.eventRingSize;
            cachedLogRingSize = next.logRingSize;
            cachedChatRingSize = next.chatRingSize;
            cachedAudioRingSize = next.audioRingSize;
            cachedErrorRingSize = next.errorRingSize;
            cachedSpatialRadiusX = next.spatialRadiusX;
            cachedSpatialRadiusY = next.spatialRadiusY;
            cachedSpatialRadiusZ = next.spatialRadiusZ;
            cachedMainThreadTimeoutMs = next.mainThreadTimeoutMs;
            cachedServerBridge = next.serverBridge;
            cachedServerHttpPort = next.serverHttpPort;
            cachedMaxCompanionsPerPlayer = next.maxCompanionsPerPlayer;
            cachedCompanionAutoChat = next.companionAutoChat;
            cachedCompanionOpOnly = next.companionOpOnly;
            cachedCompanionExternalReplyGraceMs = next.companionExternalReplyGraceMs;
            cachedCompanionVoiceEnabled = next.companionVoiceEnabled;
            cachedCompanionVoiceHearingRadius = next.companionVoiceHearingRadius;
            cachedCompanionVoiceDistance = next.companionVoiceDistance;
            cachedDefaultFbxModel = next.defaultFbxModel;
            activeConfig = next;
            RELOAD_GENERATION.incrementAndGet();
        }
        for (Consumer<OalgoMindConfig> listener : RELOAD_LISTENERS) {
            try {
                listener.accept(next);
            } catch (Throwable t) {
                LOG.warn("[oalgomind] Config reload listener failed: {}", t.getMessage());
            }
        }
        return next;
    }

    /**
     * Resets the active volatile cache back to {@link #defaults()}. Primarily intended for tests.
     */
    public static OalgoMindConfig resetActiveToDefaults() {
        return applyActive(DEFAULTS);
    }

    public static void addReloadListener(Consumer<OalgoMindConfig> listener) {
        if (listener != null) {
            RELOAD_LISTENERS.addIfAbsent(listener);
        }
    }

    public static void removeReloadListener(Consumer<OalgoMindConfig> listener) {
        if (listener != null) {
            RELOAD_LISTENERS.remove(listener);
        }
    }

    public static int reloadListenerCount() {
        return RELOAD_LISTENERS.size();
    }

    // Zero-allocation volatile hot-field accessors for per-tick and hot-path readers.
    public static String getBindHost() { return LOOPBACK_HOST; }
    public static boolean isEnabled() { return cachedEnabled; }
    public static boolean isAutoStart() { return cachedAutoStart; }
    public static int getHttpPort() { return cachedHttpPort; }
    public static int getTcpPort() { return cachedTcpPort; }
    public static boolean isConsoleAuto() { return cachedConsoleAuto; }
    public static boolean isCrashShield() { return cachedCrashShield; }
    public static int getEventRingSize() { return cachedEventRingSize; }
    public static int getLogRingSize() { return cachedLogRingSize; }
    public static int getChatRingSize() { return cachedChatRingSize; }
    public static int getAudioRingSize() { return cachedAudioRingSize; }
    public static int getErrorRingSize() { return cachedErrorRingSize; }
    public static int getSpatialRadiusX() { return cachedSpatialRadiusX; }
    public static int getSpatialRadiusY() { return cachedSpatialRadiusY; }
    public static int getSpatialRadiusZ() { return cachedSpatialRadiusZ; }
    public static long getMainThreadTimeoutMs() { return cachedMainThreadTimeoutMs; }
    public static boolean isServerBridge() { return cachedServerBridge; }
    public static int getServerHttpPort() { return cachedServerHttpPort; }
    public static int getMaxCompanionsPerPlayer() { return cachedMaxCompanionsPerPlayer; }
    public static boolean isCompanionAutoChat() { return cachedCompanionAutoChat; }
    public static boolean isCompanionOpOnly() { return cachedCompanionOpOnly; }
    public static long getCompanionExternalReplyGraceMs() { return cachedCompanionExternalReplyGraceMs; }
    public static boolean isCompanionVoiceEnabled() { return cachedCompanionVoiceEnabled; }
    public static double getCompanionVoiceHearingRadius() { return cachedCompanionVoiceHearingRadius; }
    public static double getCompanionVoiceDistance() { return cachedCompanionVoiceDistance; }
    public static String getDefaultFbxModel() { return cachedDefaultFbxModel; }

    public static OalgoMindConfig loadFromSystemProperties() {
        return loadFrom(System::getProperty);
    }

    /**
     * Parses a configuration snapshot from a property lookup function. When no {@code oalgomind.*}
     * overrides are present, returns the cached {@link #defaults()} singleton with zero heap allocations.
     */
    public static OalgoMindConfig loadFrom(Function<String, String> lookup) {
        if (lookup == null) {
            return DEFAULTS;
        }
        String pEnabled = lookup.apply(PROP_ENABLED);
        String pAutoStart = lookup.apply(PROP_AUTO_START);
        String pHttpPort = lookup.apply(PROP_HTTP_PORT);
        String pTcpPort = lookup.apply(PROP_TCP_PORT);
        String pConsoleAuto = lookup.apply(PROP_CONSOLE_AUTO);
        String pCrashShield = lookup.apply(PROP_CRASH_SHIELD);
        String pEventRing = lookup.apply(PROP_EVENT_RING_SIZE);
        String pLogRing = lookup.apply(PROP_LOG_RING_SIZE);
        String pChatRing = lookup.apply(PROP_CHAT_RING_SIZE);
        String pAudioRing = lookup.apply(PROP_AUDIO_RING_SIZE);
        String pErrorRing = lookup.apply(PROP_ERROR_RING_SIZE);
        String pSpatialX = lookup.apply(PROP_SPATIAL_RADIUS_X);
        String pSpatialY = lookup.apply(PROP_SPATIAL_RADIUS_Y);
        String pSpatialZ = lookup.apply(PROP_SPATIAL_RADIUS_Z);
        String pMainTimeout = lookup.apply(PROP_MAIN_THREAD_TIMEOUT_MS);
        String pServerBridge = lookup.apply(PROP_SERVER_BRIDGE);
        String pServerHttpPort = lookup.apply(PROP_SERVER_HTTP_PORT);
        String pMaxCompanions = lookup.apply(PROP_MAX_COMPANIONS_PER_PLAYER);
        String pCompAutoChat = lookup.apply(PROP_COMPANION_AUTO_CHAT);
        String pCompOpOnly = lookup.apply(PROP_COMPANION_OP_ONLY);
        String pCompGraceMs = lookup.apply(PROP_COMPANION_EXTERNAL_REPLY_GRACE_MS);
        String pCompVoiceEnabled = lookup.apply(PROP_COMPANION_VOICE_ENABLED);
        String pCompVoiceHearing = lookup.apply(PROP_COMPANION_VOICE_HEARING_RADIUS);
        String pCompVoiceDist = lookup.apply(PROP_COMPANION_VOICE_DISTANCE);
        String pDefaultFbx = lookup.apply(PROP_DEFAULT_FBX_MODEL);

        if (pEnabled == null && pAutoStart == null && pHttpPort == null && pTcpPort == null
                && pConsoleAuto == null && pCrashShield == null && pEventRing == null && pLogRing == null
                && pChatRing == null && pAudioRing == null && pErrorRing == null && pSpatialX == null
                && pSpatialY == null && pSpatialZ == null && pMainTimeout == null && pServerBridge == null
                && pServerHttpPort == null && pMaxCompanions == null && pCompAutoChat == null
                && pCompOpOnly == null && pCompGraceMs == null && pCompVoiceEnabled == null
                && pCompVoiceHearing == null && pCompVoiceDist == null && pDefaultFbx == null) {
            return DEFAULTS;
        }

        return builder()
                .enabled(parseBoolValue(PROP_ENABLED, pEnabled, DEFAULT_ENABLED))
                .autoStart(parseBoolValue(PROP_AUTO_START, pAutoStart, DEFAULT_AUTO_START))
                .httpPort(parsePortValue(PROP_HTTP_PORT, pHttpPort, DEFAULT_HTTP_PORT))
                .tcpPort(parsePortValue(PROP_TCP_PORT, pTcpPort, DEFAULT_TCP_PORT))
                .consoleAuto(parseBoolValue(PROP_CONSOLE_AUTO, pConsoleAuto, DEFAULT_CONSOLE_AUTO))
                .crashShield(parseBoolValue(PROP_CRASH_SHIELD, pCrashShield, DEFAULT_CRASH_SHIELD))
                .eventRingSize(parseIntValue(PROP_EVENT_RING_SIZE, pEventRing, DEFAULT_EVENT_RING_SIZE, 64, 262_144))
                .logRingSize(parseIntValue(PROP_LOG_RING_SIZE, pLogRing, DEFAULT_LOG_RING_SIZE, 64, 262_144))
                .chatRingSize(parseIntValue(PROP_CHAT_RING_SIZE, pChatRing, DEFAULT_CHAT_RING_SIZE, 32, 65_536))
                .audioRingSize(parseIntValue(PROP_AUDIO_RING_SIZE, pAudioRing, DEFAULT_AUDIO_RING_SIZE, 32, 65_536))
                .errorRingSize(parseIntValue(PROP_ERROR_RING_SIZE, pErrorRing, DEFAULT_ERROR_RING_SIZE, 32, 16_384))
                .spatialRadiusX(parseIntValue(PROP_SPATIAL_RADIUS_X, pSpatialX, DEFAULT_SPATIAL_RADIUS_X, 1, 24))
                .spatialRadiusY(parseIntValue(PROP_SPATIAL_RADIUS_Y, pSpatialY, DEFAULT_SPATIAL_RADIUS_Y, 1, 16))
                .spatialRadiusZ(parseIntValue(PROP_SPATIAL_RADIUS_Z, pSpatialZ, DEFAULT_SPATIAL_RADIUS_Z, 1, 24))
                .mainThreadTimeoutMs(parseLongValue(PROP_MAIN_THREAD_TIMEOUT_MS, pMainTimeout, DEFAULT_MAIN_THREAD_TIMEOUT_MS, 100L, 60_000L))
                .serverBridge(parseBoolValue(PROP_SERVER_BRIDGE, pServerBridge, DEFAULT_SERVER_BRIDGE))
                .serverHttpPort(parsePortValue(PROP_SERVER_HTTP_PORT, pServerHttpPort, DEFAULT_SERVER_HTTP_PORT))
                .maxCompanionsPerPlayer(parseIntValue(PROP_MAX_COMPANIONS_PER_PLAYER, pMaxCompanions, DEFAULT_MAX_COMPANIONS_PER_PLAYER, 1, 16))
                .companionAutoChat(parseBoolValue(PROP_COMPANION_AUTO_CHAT, pCompAutoChat, DEFAULT_COMPANION_AUTO_CHAT))
                .companionOpOnly(parseBoolValue(PROP_COMPANION_OP_ONLY, pCompOpOnly, DEFAULT_COMPANION_OP_ONLY))
                .companionExternalReplyGraceMs(parseLongValue(PROP_COMPANION_EXTERNAL_REPLY_GRACE_MS, pCompGraceMs, DEFAULT_COMPANION_EXTERNAL_REPLY_GRACE_MS, 0L, 60_000L))
                .companionVoiceEnabled(parseBoolValue(PROP_COMPANION_VOICE_ENABLED, pCompVoiceEnabled, DEFAULT_COMPANION_VOICE_ENABLED))
                .companionVoiceHearingRadius(parseDoubleValue(PROP_COMPANION_VOICE_HEARING_RADIUS, pCompVoiceHearing, DEFAULT_COMPANION_VOICE_HEARING_RADIUS, 2.0, 96.0))
                .companionVoiceDistance(parseDoubleValue(PROP_COMPANION_VOICE_DISTANCE, pCompVoiceDist, DEFAULT_COMPANION_VOICE_DISTANCE, 4.0, 128.0))
                .defaultFbxModel(parseStringValue(pDefaultFbx, DEFAULT_COMPANION_FBX_MODEL))
                .build();
    }

    public static Builder builder() {
        return new Builder();
    }

    public String bindHost() {
        return LOOPBACK_HOST;
    }

    public boolean enabled() {
        return enabled;
    }

    public boolean autoStart() {
        return autoStart;
    }

    public int httpPort() {
        return httpPort;
    }

    public int tcpPort() {
        return tcpPort;
    }

    public boolean consoleAuto() {
        return consoleAuto;
    }

    public boolean crashShield() {
        return crashShield;
    }

    public int eventRingSize() {
        return eventRingSize;
    }

    public int logRingSize() {
        return logRingSize;
    }

    public int chatRingSize() {
        return chatRingSize;
    }

    public int audioRingSize() {
        return audioRingSize;
    }

    public int errorRingSize() {
        return errorRingSize;
    }

    public int spatialRadiusX() {
        return spatialRadiusX;
    }

    public int spatialRadiusY() {
        return spatialRadiusY;
    }

    public int spatialRadiusZ() {
        return spatialRadiusZ;
    }

    public long mainThreadTimeoutMs() {
        return mainThreadTimeoutMs;
    }

    public boolean serverBridge() {
        return serverBridge;
    }

    public int serverHttpPort() {
        return serverHttpPort;
    }

    public int maxCompanionsPerPlayer() {
        return maxCompanionsPerPlayer;
    }

    public boolean companionAutoChat() {
        return companionAutoChat;
    }

    public boolean companionOpOnly() {
        return companionOpOnly;
    }

    public long companionExternalReplyGraceMs() {
        return companionExternalReplyGraceMs;
    }

    public boolean companionVoiceEnabled() {
        return companionVoiceEnabled;
    }

    public double companionVoiceHearingRadius() {
        return companionVoiceHearingRadius;
    }

    public double companionVoiceDistance() {
        return companionVoiceDistance;
    }

    public String defaultFbxModel() {
        return defaultFbxModel;
    }

    public JsonObject toJson() {
        JsonObject o = new JsonObject();
        o.addProperty("enabled", enabled);
        o.addProperty("autoStart", autoStart);
        o.addProperty("bindHost", LOOPBACK_HOST);
        o.addProperty("httpPort", httpPort);
        o.addProperty("tcpPort", tcpPort);
        o.addProperty("serverBridge", serverBridge);
        o.addProperty("serverHttpPort", serverHttpPort);
        o.addProperty("consoleAuto", consoleAuto);
        o.addProperty("crashShield", crashShield);
        o.addProperty("eventRingSize", eventRingSize);
        o.addProperty("logRingSize", logRingSize);
        o.addProperty("chatRingSize", chatRingSize);
        o.addProperty("audioRingSize", audioRingSize);
        o.addProperty("errorRingSize", errorRingSize);
        o.addProperty("spatialRadiusX", spatialRadiusX);
        o.addProperty("spatialRadiusY", spatialRadiusY);
        o.addProperty("spatialRadiusZ", spatialRadiusZ);
        o.addProperty("mainThreadTimeoutMs", mainThreadTimeoutMs);
        o.addProperty("maxCompanionsPerPlayer", maxCompanionsPerPlayer);
        o.addProperty("companionAutoChat", companionAutoChat);
        o.addProperty("companionOpOnly", companionOpOnly);
        o.addProperty("companionExternalReplyGraceMs", companionExternalReplyGraceMs);
        o.addProperty("companionVoiceEnabled", companionVoiceEnabled);
        o.addProperty("companionVoiceHearingRadius", companionVoiceHearingRadius);
        o.addProperty("companionVoiceDistance", companionVoiceDistance);
        o.addProperty("defaultFbxModel", defaultFbxModel);
        return o;
    }

    @Override
    public boolean equals(Object obj) {
        if (this == obj) {
            return true;
        }
        if (!(obj instanceof OalgoMindConfig other)) {
            return false;
        }
        return enabled == other.enabled
                && autoStart == other.autoStart
                && httpPort == other.httpPort
                && tcpPort == other.tcpPort
                && consoleAuto == other.consoleAuto
                && crashShield == other.crashShield
                && eventRingSize == other.eventRingSize
                && logRingSize == other.logRingSize
                && chatRingSize == other.chatRingSize
                && audioRingSize == other.audioRingSize
                && errorRingSize == other.errorRingSize
                && spatialRadiusX == other.spatialRadiusX
                && spatialRadiusY == other.spatialRadiusY
                && spatialRadiusZ == other.spatialRadiusZ
                && mainThreadTimeoutMs == other.mainThreadTimeoutMs
                && serverBridge == other.serverBridge
                && serverHttpPort == other.serverHttpPort
                && maxCompanionsPerPlayer == other.maxCompanionsPerPlayer
                && companionAutoChat == other.companionAutoChat
                && companionOpOnly == other.companionOpOnly
                && companionExternalReplyGraceMs == other.companionExternalReplyGraceMs
                && companionVoiceEnabled == other.companionVoiceEnabled
                && Double.compare(companionVoiceHearingRadius, other.companionVoiceHearingRadius) == 0
                && Double.compare(companionVoiceDistance, other.companionVoiceDistance) == 0
                && Objects.equals(defaultFbxModel, other.defaultFbxModel);
    }

    @Override
    public int hashCode() {
        return Objects.hash(
                enabled, autoStart, httpPort, tcpPort, consoleAuto, crashShield,
                eventRingSize, logRingSize, chatRingSize, audioRingSize, errorRingSize,
                spatialRadiusX, spatialRadiusY, spatialRadiusZ, mainThreadTimeoutMs,
                serverBridge, serverHttpPort, maxCompanionsPerPlayer,
                companionAutoChat, companionOpOnly, companionExternalReplyGraceMs,
                companionVoiceEnabled, companionVoiceHearingRadius, companionVoiceDistance,
                defaultFbxModel
        );
    }

    @Override
    public String toString() {
        String s = cachedToString;
        if (s == null) {
            s = "OalgoMindConfig{enabled=" + enabled
                    + ", autoStart=" + autoStart
                    + ", host=" + LOOPBACK_HOST
                    + ", httpPort=" + httpPort
                    + ", tcpPort=" + tcpPort
                    + ", serverBridge=" + serverBridge
                    + ", serverHttpPort=" + serverHttpPort
                    + ", consoleAuto=" + consoleAuto
                    + ", crashShield=" + crashShield
                    + ", rings=[ev=" + eventRingSize + ",log=" + logRingSize + ",chat=" + chatRingSize
                    + ",audio=" + audioRingSize + ",err=" + errorRingSize + "]"
                    + ", spatial=[" + spatialRadiusX + "," + spatialRadiusY + "," + spatialRadiusZ + "]"
                    + ", mainThreadTimeoutMs=" + mainThreadTimeoutMs
                    + ", maxCompanionsPerPlayer=" + maxCompanionsPerPlayer
                    + ", companionAutoChat=" + companionAutoChat
                    + ", companionOpOnly=" + companionOpOnly
                    + ", companionExternalReplyGraceMs=" + companionExternalReplyGraceMs
                    + ", companionVoiceEnabled=" + companionVoiceEnabled
                    + ", companionVoiceHearingRadius=" + companionVoiceHearingRadius
                    + ", companionVoiceDistance=" + companionVoiceDistance
                    + ", defaultFbxModel=" + defaultFbxModel + "}";
            cachedToString = s;
        }
        return s;
    }

    private static boolean parseBoolValue(String key, String raw, boolean fallback) {
        if (raw == null || raw.isBlank()) {
            return fallback;
        }
        String trimmed = trimFast(raw);
        if ("true".equalsIgnoreCase(trimmed) || "1".equals(trimmed) || "yes".equalsIgnoreCase(trimmed)) {
            return true;
        }
        if ("false".equalsIgnoreCase(trimmed) || "0".equals(trimmed) || "no".equalsIgnoreCase(trimmed)) {
            return false;
        }
        LOG.warn("[oalgomind] Invalid boolean property {}='{}', using default {}", key, raw, fallback);
        return fallback;
    }

    private static int parsePortValue(String key, String raw, int fallback) {
        if (raw == null || raw.isBlank()) {
            return fallback;
        }
        try {
            int parsed = Integer.parseInt(trimFast(raw));
            return validatePort(parsed, fallback, key);
        } catch (NumberFormatException e) {
            LOG.warn("[oalgomind] Invalid port property {}='{}', using default {}", key, raw, fallback);
            return fallback;
        }
    }

    private static int validatePort(int port, int fallback, String key) {
        if (port < 0 || port > 65535) {
            LOG.warn("[oalgomind] Out-of-range port {}={} (must be 0..65535), using default {}", key, port, fallback);
            return fallback;
        }
        return port;
    }

    private static int parseIntValue(String key, String raw, int fallback, int min, int max) {
        if (raw == null || raw.isBlank()) {
            return fallback;
        }
        try {
            return clamp(Integer.parseInt(trimFast(raw)), min, max);
        } catch (NumberFormatException e) {
            LOG.warn("[oalgomind] Invalid integer property {}='{}', using default {}", key, raw, fallback);
            return fallback;
        }
    }

    private static long parseLongValue(String key, String raw, long fallback, long min, long max) {
        if (raw == null || raw.isBlank()) {
            return fallback;
        }
        try {
            return clampLong(Long.parseLong(trimFast(raw)), min, max);
        } catch (NumberFormatException e) {
            LOG.warn("[oalgomind] Invalid long property {}='{}', using default {}", key, raw, fallback);
            return fallback;
        }
    }

    private static double parseDoubleValue(String key, String raw, double fallback, double min, double max) {
        if (raw == null || raw.isBlank()) {
            return fallback;
        }
        try {
            double parsed = Double.parseDouble(trimFast(raw));
            if (!Double.isFinite(parsed)) {
                LOG.warn("[oalgomind] Non-finite double property {}='{}', using default {}", key, raw, fallback);
                return fallback;
            }
            return clampDouble(parsed, min, max);
        } catch (NumberFormatException e) {
            LOG.warn("[oalgomind] Invalid double property {}='{}', using default {}", key, raw, fallback);
            return fallback;
        }
    }

    private static String parseStringValue(String raw, String fallback) {
        if (raw == null) {
            return fallback;
        }
        return trimFast(raw);
    }

    private static String trimFast(String raw) {
        int len = raw.length();
        if (len == 0) {
            return raw;
        }
        if (raw.charAt(0) > ' ' && raw.charAt(len - 1) > ' ') {
            return raw;
        }
        return raw.trim();
    }

    private static int clamp(int value, int min, int max) {
        return Math.max(min, Math.min(max, value));
    }

    private static long clampLong(long value, long min, long max) {
        return Math.max(min, Math.min(max, value));
    }

    private static String sanitizeModelKey(String raw) {
        if (raw == null) {
            return "";
        }
        String trimmed = raw.trim();
        if (trimmed.isEmpty()
                || trimmed.contains("..")
                || trimmed.contains("/")
                || trimmed.contains("\\")
                || trimmed.indexOf('\0') >= 0) {
            return "";
        }
        return trimmed.length() > 64 ? trimmed.substring(0, 64) : trimmed;
    }

    private static double clampDouble(double value, double min, double max) {
        return Math.max(min, Math.min(max, value));
    }

    public static final class Builder {
        private boolean enabled = DEFAULT_ENABLED;
        private boolean autoStart = DEFAULT_AUTO_START;
        private int httpPort = DEFAULT_HTTP_PORT;
        private int tcpPort = DEFAULT_TCP_PORT;
        private boolean consoleAuto = DEFAULT_CONSOLE_AUTO;
        private boolean crashShield = DEFAULT_CRASH_SHIELD;
        private int eventRingSize = DEFAULT_EVENT_RING_SIZE;
        private int logRingSize = DEFAULT_LOG_RING_SIZE;
        private int chatRingSize = DEFAULT_CHAT_RING_SIZE;
        private int audioRingSize = DEFAULT_AUDIO_RING_SIZE;
        private int errorRingSize = DEFAULT_ERROR_RING_SIZE;
        private int spatialRadiusX = DEFAULT_SPATIAL_RADIUS_X;
        private int spatialRadiusY = DEFAULT_SPATIAL_RADIUS_Y;
        private int spatialRadiusZ = DEFAULT_SPATIAL_RADIUS_Z;
        private long mainThreadTimeoutMs = DEFAULT_MAIN_THREAD_TIMEOUT_MS;
        private boolean serverBridge = DEFAULT_SERVER_BRIDGE;
        private int serverHttpPort = DEFAULT_SERVER_HTTP_PORT;
        private int maxCompanionsPerPlayer = DEFAULT_MAX_COMPANIONS_PER_PLAYER;
        private boolean companionAutoChat = DEFAULT_COMPANION_AUTO_CHAT;
        private boolean companionOpOnly = DEFAULT_COMPANION_OP_ONLY;
        private long companionExternalReplyGraceMs = DEFAULT_COMPANION_EXTERNAL_REPLY_GRACE_MS;
        private boolean companionVoiceEnabled = DEFAULT_COMPANION_VOICE_ENABLED;
        private double companionVoiceHearingRadius = DEFAULT_COMPANION_VOICE_HEARING_RADIUS;
        private double companionVoiceDistance = DEFAULT_COMPANION_VOICE_DISTANCE;
        private String defaultFbxModel = DEFAULT_COMPANION_FBX_MODEL;

        public Builder enabled(boolean enabled) {
            this.enabled = enabled;
            return this;
        }

        public Builder autoStart(boolean autoStart) {
            this.autoStart = autoStart;
            return this;
        }

        public Builder httpPort(int httpPort) {
            this.httpPort = httpPort;
            return this;
        }

        public Builder tcpPort(int tcpPort) {
            this.tcpPort = tcpPort;
            return this;
        }

        public Builder consoleAuto(boolean consoleAuto) {
            this.consoleAuto = consoleAuto;
            return this;
        }

        public Builder crashShield(boolean crashShield) {
            this.crashShield = crashShield;
            return this;
        }

        public Builder eventRingSize(int eventRingSize) {
            this.eventRingSize = eventRingSize;
            return this;
        }

        public Builder logRingSize(int logRingSize) {
            this.logRingSize = logRingSize;
            return this;
        }

        public Builder chatRingSize(int chatRingSize) {
            this.chatRingSize = chatRingSize;
            return this;
        }

        public Builder audioRingSize(int audioRingSize) {
            this.audioRingSize = audioRingSize;
            return this;
        }

        public Builder errorRingSize(int errorRingSize) {
            this.errorRingSize = errorRingSize;
            return this;
        }

        public Builder spatialRadiusX(int spatialRadiusX) {
            this.spatialRadiusX = spatialRadiusX;
            return this;
        }

        public Builder spatialRadiusY(int spatialRadiusY) {
            this.spatialRadiusY = spatialRadiusY;
            return this;
        }

        public Builder spatialRadiusZ(int spatialRadiusZ) {
            this.spatialRadiusZ = spatialRadiusZ;
            return this;
        }

        public Builder mainThreadTimeoutMs(long mainThreadTimeoutMs) {
            this.mainThreadTimeoutMs = mainThreadTimeoutMs;
            return this;
        }

        public Builder serverBridge(boolean serverBridge) {
            this.serverBridge = serverBridge;
            return this;
        }

        public Builder serverHttpPort(int serverHttpPort) {
            this.serverHttpPort = serverHttpPort;
            return this;
        }

        public Builder maxCompanionsPerPlayer(int maxCompanionsPerPlayer) {
            this.maxCompanionsPerPlayer = maxCompanionsPerPlayer;
            return this;
        }

        public Builder companionAutoChat(boolean companionAutoChat) {
            this.companionAutoChat = companionAutoChat;
            return this;
        }

        public Builder companionOpOnly(boolean companionOpOnly) {
            this.companionOpOnly = companionOpOnly;
            return this;
        }

        public Builder companionExternalReplyGraceMs(long companionExternalReplyGraceMs) {
            this.companionExternalReplyGraceMs = companionExternalReplyGraceMs;
            return this;
        }

        public Builder companionVoiceEnabled(boolean companionVoiceEnabled) {
            this.companionVoiceEnabled = companionVoiceEnabled;
            return this;
        }

        public Builder companionVoiceHearingRadius(double companionVoiceHearingRadius) {
            this.companionVoiceHearingRadius = companionVoiceHearingRadius;
            return this;
        }

        public Builder companionVoiceDistance(double companionVoiceDistance) {
            this.companionVoiceDistance = companionVoiceDistance;
            return this;
        }

        public Builder defaultFbxModel(String defaultFbxModel) {
            this.defaultFbxModel = defaultFbxModel;
            return this;
        }

        public OalgoMindConfig build() {
            return new OalgoMindConfig(this);
        }
    }
}
