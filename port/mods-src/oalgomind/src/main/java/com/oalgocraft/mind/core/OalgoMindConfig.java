package com.oalgocraft.mind.core;

import com.google.gson.JsonObject;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Immutable runtime configuration for OalgoMind with system property overrides.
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
        return builder().build();
    }

    public static OalgoMindConfig loadFromSystemProperties() {
        return builder()
                .enabled(parseBool(PROP_ENABLED, DEFAULT_ENABLED))
                .autoStart(parseBool(PROP_AUTO_START, DEFAULT_AUTO_START))
                .httpPort(parsePort(PROP_HTTP_PORT, DEFAULT_HTTP_PORT))
                .tcpPort(parsePort(PROP_TCP_PORT, DEFAULT_TCP_PORT))
                .consoleAuto(parseBool(PROP_CONSOLE_AUTO, DEFAULT_CONSOLE_AUTO))
                .crashShield(parseBool(PROP_CRASH_SHIELD, DEFAULT_CRASH_SHIELD))
                .eventRingSize(parseInt(PROP_EVENT_RING_SIZE, DEFAULT_EVENT_RING_SIZE, 64, 262_144))
                .logRingSize(parseInt(PROP_LOG_RING_SIZE, DEFAULT_LOG_RING_SIZE, 64, 262_144))
                .chatRingSize(parseInt(PROP_CHAT_RING_SIZE, DEFAULT_CHAT_RING_SIZE, 32, 65_536))
                .audioRingSize(parseInt(PROP_AUDIO_RING_SIZE, DEFAULT_AUDIO_RING_SIZE, 32, 65_536))
                .errorRingSize(parseInt(PROP_ERROR_RING_SIZE, DEFAULT_ERROR_RING_SIZE, 32, 16_384))
                .spatialRadiusX(parseInt(PROP_SPATIAL_RADIUS_X, DEFAULT_SPATIAL_RADIUS_X, 1, 24))
                .spatialRadiusY(parseInt(PROP_SPATIAL_RADIUS_Y, DEFAULT_SPATIAL_RADIUS_Y, 1, 16))
                .spatialRadiusZ(parseInt(PROP_SPATIAL_RADIUS_Z, DEFAULT_SPATIAL_RADIUS_Z, 1, 24))
                .mainThreadTimeoutMs(parseLong(PROP_MAIN_THREAD_TIMEOUT_MS, DEFAULT_MAIN_THREAD_TIMEOUT_MS, 100L, 60_000L))
                .serverBridge(parseBool(PROP_SERVER_BRIDGE, DEFAULT_SERVER_BRIDGE))
                .serverHttpPort(parsePort(PROP_SERVER_HTTP_PORT, DEFAULT_SERVER_HTTP_PORT))
                .maxCompanionsPerPlayer(parseInt(PROP_MAX_COMPANIONS_PER_PLAYER, DEFAULT_MAX_COMPANIONS_PER_PLAYER, 1, 16))
                .companionAutoChat(parseBool(PROP_COMPANION_AUTO_CHAT, DEFAULT_COMPANION_AUTO_CHAT))
                .companionOpOnly(parseBool(PROP_COMPANION_OP_ONLY, DEFAULT_COMPANION_OP_ONLY))
                .companionExternalReplyGraceMs(parseLong(PROP_COMPANION_EXTERNAL_REPLY_GRACE_MS, DEFAULT_COMPANION_EXTERNAL_REPLY_GRACE_MS, 0L, 60_000L))
                .companionVoiceEnabled(parseBool(PROP_COMPANION_VOICE_ENABLED, DEFAULT_COMPANION_VOICE_ENABLED))
                .companionVoiceHearingRadius(parseDouble(PROP_COMPANION_VOICE_HEARING_RADIUS, DEFAULT_COMPANION_VOICE_HEARING_RADIUS, 2.0, 96.0))
                .companionVoiceDistance(parseDouble(PROP_COMPANION_VOICE_DISTANCE, DEFAULT_COMPANION_VOICE_DISTANCE, 4.0, 128.0))
                .defaultFbxModel(parseString(PROP_DEFAULT_FBX_MODEL, DEFAULT_COMPANION_FBX_MODEL))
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
    public String toString() {
        return "OalgoMindConfig{enabled=" + enabled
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
    }

    private static boolean parseBool(String key, boolean fallback) {
        String raw = System.getProperty(key);
        if (raw == null || raw.isBlank()) {
            return fallback;
        }
        String trimmed = raw.trim();
        if ("true".equalsIgnoreCase(trimmed) || "1".equals(trimmed) || "yes".equalsIgnoreCase(trimmed)) {
            return true;
        }
        if ("false".equalsIgnoreCase(trimmed) || "0".equals(trimmed) || "no".equalsIgnoreCase(trimmed)) {
            return false;
        }
        LOG.warn("[oalgomind] Invalid boolean property {}='{}', using default {}", key, raw, fallback);
        return fallback;
    }

    private static int parsePort(String key, int fallback) {
        String raw = System.getProperty(key);
        if (raw == null || raw.isBlank()) {
            return fallback;
        }
        try {
            int parsed = Integer.parseInt(raw.trim());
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

    private static int parseInt(String key, int fallback, int min, int max) {
        String raw = System.getProperty(key);
        if (raw == null || raw.isBlank()) {
            return fallback;
        }
        try {
            return clamp(Integer.parseInt(raw.trim()), min, max);
        } catch (NumberFormatException e) {
            LOG.warn("[oalgomind] Invalid integer property {}='{}', using default {}", key, raw, fallback);
            return fallback;
        }
    }

    private static long parseLong(String key, long fallback, long min, long max) {
        String raw = System.getProperty(key);
        if (raw == null || raw.isBlank()) {
            return fallback;
        }
        try {
            return clampLong(Long.parseLong(raw.trim()), min, max);
        } catch (NumberFormatException e) {
            LOG.warn("[oalgomind] Invalid long property {}='{}', using default {}", key, raw, fallback);
            return fallback;
        }
    }

    private static double parseDouble(String key, double fallback, double min, double max) {
        String raw = System.getProperty(key);
        if (raw == null || raw.isBlank()) {
            return fallback;
        }
        try {
            double parsed = Double.parseDouble(raw.trim());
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

    private static int clamp(int value, int min, int max) {
        return Math.max(min, Math.min(max, value));
    }

    private static long clampLong(long value, long min, long max) {
        return Math.max(min, Math.min(max, value));
    }

    private static String parseString(String key, String fallback) {
        String raw = System.getProperty(key);
        if (raw == null) {
            return fallback;
        }
        return raw.trim();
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
