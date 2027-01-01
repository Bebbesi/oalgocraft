package com.oalgocraft.mind.companion.entity;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.JsonUtil;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;

/**
 * Immutable profile describing an embodied OalgoMind AI companion.
 * <p>
 * Pure Java (Gson + {@link JsonUtil}) so it is safe to instantiate and unit-test without
 * bootstrapping Minecraft registries.
 */
public record CompanionProfile(
        String id,
        String name,
        String role,
        String skinId,
        boolean slim,
        String personality,
        String aiMode,
        boolean autoChat,
        boolean voiceEnabled,
        String ownerUuid,
        String ownerName,
        String fbxModel,
        String fbxPose,
        String fbxMenuJson,
        String fbxGoGoLocoJson
) {
    public static final String FBX_MODEL_NONE = "none";
    public static final String EMPTY_FBX_MENU_JSON = "{}";
    public static final int MAX_FBX_MENU_ENTRIES = 128;
    public static final int MAX_FBX_MENU_JSON_CHARS = 8192;

    public static final float MIN_GOGOLOCO_HEIGHT_OFFSET = -1.0f;
    public static final float MAX_GOGOLOCO_HEIGHT_OFFSET = 1.5f;
    public static final float DEFAULT_GOGOLOCO_HEIGHT_OFFSET = 0.0f;
    public static final boolean DEFAULT_GOGOLOCO_POSE_LOCK = false;
    public static final boolean DEFAULT_GOGOLOCO_AUTO_STAND = true;
    public static final int MAX_FBX_GOGOLOCO_JSON_CHARS = 512;
    public static final String DEFAULT_FBX_GOGOLOCO_JSON =
            "{\"heightOffset\":0.0,\"poseLock\":false,\"autoStand\":true}";
    /** Horizontal squared speed threshold (~0.05 blocks/tick) triggering GoGoLoco auto-stand. */
    public static final double AUTO_STAND_MOVE_SPEED_SQ = 0.0025;

    public static final String ROLE_ASSISTANT = "assistant";
    public static final String ROLE_TESTER = "tester";
    public static final String ROLE_MINER = "miner";
    public static final String ROLE_BUILDER = "builder";
    public static final String ROLE_GUARD = "guard";
    public static final String ROLE_CUSTOM = "custom";

    public static final String SKIN_ANTIGRAVITY = "antigravity";
    public static final String SKIN_KAIRA = "kaira";
    public static final String SKIN_ENGINEER = "engineer";
    public static final String SKIN_SENTINEL = "sentinel";
    public static final String SKIN_BUILDER = "builder";
    public static final String SKIN_SCOUT = "scout";

    public static final String AI_MODE_EXTERNAL = "external";
    public static final String AI_MODE_LOCAL = "local";
    public static final String AI_MODE_HYBRID = "hybrid";

    public static final Set<String> VALID_ROLES = Set.of(
            ROLE_ASSISTANT, ROLE_TESTER, ROLE_MINER, ROLE_BUILDER, ROLE_GUARD, ROLE_CUSTOM
    );
    public static final Set<String> VALID_SKINS = Set.of(
            SKIN_ANTIGRAVITY, SKIN_KAIRA, SKIN_ENGINEER, SKIN_SENTINEL, SKIN_BUILDER, SKIN_SCOUT
    );
    public static final Set<String> VALID_AI_MODES = Set.of(
            AI_MODE_EXTERNAL, AI_MODE_LOCAL, AI_MODE_HYBRID
    );

    /**
     * Immutable GoGoLoco state synced via {@code DATA_FBX_GOGOLOCO_JSON} and persisted on
     * {@link OalgoCompanionEntity}.
     */
    public record GoGoLocoState(float heightOffset, boolean poseLock, boolean autoStand) {
        public static final GoGoLocoState DEFAULT = new GoGoLocoState(
                DEFAULT_GOGOLOCO_HEIGHT_OFFSET,
                DEFAULT_GOGOLOCO_POSE_LOCK,
                DEFAULT_GOGOLOCO_AUTO_STAND
        );

        public GoGoLocoState {
            heightOffset = clampGoGoLocoHeightOffset(heightOffset);
        }

        public GoGoLocoState withHeightOffset(float nextHeightOffset) {
            return new GoGoLocoState(nextHeightOffset, poseLock, autoStand);
        }

        public GoGoLocoState withPoseLock(boolean nextPoseLock) {
            return new GoGoLocoState(heightOffset, nextPoseLock, autoStand);
        }

        public GoGoLocoState withAutoStand(boolean nextAutoStand) {
            return new GoGoLocoState(heightOffset, poseLock, nextAutoStand);
        }

        public JsonObject toJson() {
            JsonObject obj = new JsonObject();
            obj.addProperty("heightOffset", heightOffset);
            obj.addProperty("poseLock", poseLock);
            obj.addProperty("autoStand", autoStand);
            return obj;
        }

        public String toJsonString() {
            return toJson().toString();
        }

        public static GoGoLocoState fromJson(JsonObject obj) {
            if (obj == null || obj.isEmpty()) {
                return DEFAULT;
            }
            float h = DEFAULT_GOGOLOCO_HEIGHT_OFFSET;
            if (obj.has("heightOffset")) {
                h = (float) JsonUtil.getDouble(obj, "heightOffset", DEFAULT_GOGOLOCO_HEIGHT_OFFSET);
            } else if (obj.has("height_offset")) {
                h = (float) JsonUtil.getDouble(obj, "height_offset", DEFAULT_GOGOLOCO_HEIGHT_OFFSET);
            } else if (obj.has("height")) {
                h = (float) JsonUtil.getDouble(obj, "height", DEFAULT_GOGOLOCO_HEIGHT_OFFSET);
            }
            boolean lock = obj.has("poseLock")
                    ? JsonUtil.getBool(obj, "poseLock", DEFAULT_GOGOLOCO_POSE_LOCK)
                    : JsonUtil.getBool(obj, "pose_lock", DEFAULT_GOGOLOCO_POSE_LOCK);
            boolean autoStand = obj.has("autoStand")
                    ? JsonUtil.getBool(obj, "autoStand", DEFAULT_GOGOLOCO_AUTO_STAND)
                    : JsonUtil.getBool(obj, "auto_stand", DEFAULT_GOGOLOCO_AUTO_STAND);
            return new GoGoLocoState(h, lock, autoStand);
        }

        public static GoGoLocoState parse(String raw) {
            if (raw == null || raw.isBlank() || raw.length() > MAX_FBX_GOGOLOCO_JSON_CHARS * 2) {
                return DEFAULT;
            }
            try {
                JsonElement el = JsonParser.parseString(raw);
                if (!el.isJsonObject()) {
                    return DEFAULT;
                }
                return fromJson(el.getAsJsonObject());
            } catch (Throwable ignored) {
                return DEFAULT;
            }
        }
    }

    public static final CompanionProfile PRESET_ANTIGRAVITY = new CompanionProfile(
            "antigravity",
            "Antigravity",
            ROLE_ASSISTANT,
            SKIN_ANTIGRAVITY,
            false,
            "Calm, sharp, engineering-minded co-op partner who inspects systems, coordinates tasks, and explains findings concisely.",
            AI_MODE_HYBRID,
            true,
            true,
            "",
            ""
    );

    public static final CompanionProfile PRESET_KAIRA = new CompanionProfile(
            "kaira",
            "Kaira",
            ROLE_ASSISTANT,
            SKIN_KAIRA,
            true,
            "Resourceful, witty, loyal bilingual companion fluent in Italian and English who keeps adventures organized.",
            AI_MODE_HYBRID,
            true,
            true,
            "",
            ""
    );

    public static final CompanionProfile PRESET_ENGINEER = new CompanionProfile(
            "engineer",
            "Engineer",
            ROLE_TESTER,
            SKIN_ENGINEER,
            false,
            "Methodical QA engineer focused on block tests, automation throughput, mod audits, and server TPS stability.",
            AI_MODE_HYBRID,
            true,
            true,
            "",
            ""
    );

    public static final CompanionProfile PRESET_SENTINEL = new CompanionProfile(
            "sentinel",
            "Sentinel",
            ROLE_GUARD,
            SKIN_SENTINEL,
            false,
            "Vigilant protector who monitors hazards, defends the owner from hostile mobs, and reports threats immediately.",
            AI_MODE_LOCAL,
            true,
            true,
            "",
            ""
    );

    public static final CompanionProfile PRESET_BUILDER = new CompanionProfile(
            "builder",
            "Builder",
            ROLE_BUILDER,
            SKIN_BUILDER,
            false,
            "Detail-oriented architect who manages materials, places blocks cleanly, and constructs schematics step by step.",
            AI_MODE_HYBRID,
            true,
            true,
            "",
            ""
    );

    public static final CompanionProfile PRESET_SCOUT = new CompanionProfile(
            "scout",
            "Scout",
            ROLE_MINER,
            SKIN_SCOUT,
            true,
            "Nimble resource gatherer who mines ores safely, chops wood, avoids lava, and keeps inventory tidy.",
            AI_MODE_LOCAL,
            true,
            true,
            "",
            ""
    );

    private static final List<CompanionProfile> PRESET_LIST = List.of(
            PRESET_ANTIGRAVITY,
            PRESET_KAIRA,
            PRESET_ENGINEER,
            PRESET_SENTINEL,
            PRESET_BUILDER,
            PRESET_SCOUT
    );

    private static final Map<String, CompanionProfile> PRESETS_BY_KEY;

    static {
        Map<String, CompanionProfile> map = new LinkedHashMap<>();
        for (CompanionProfile preset : PRESET_LIST) {
            map.put(preset.id().toLowerCase(Locale.ROOT), preset);
            map.put(preset.name().toLowerCase(Locale.ROOT), preset);
        }
        PRESETS_BY_KEY = Collections.unmodifiableMap(map);
    }

    public CompanionProfile {
        id = sanitizeText(id, "custom-" + UUID.randomUUID().toString().substring(0, 8), 64);
        name = sanitizeText(name, "Companion", 32);
        role = normalizeRole(role);
        skinId = normalizeSkinId(skinId);
        personality = sanitizeText(personality, "Helpful Minecraft co-op companion.", 512);
        aiMode = normalizeAiMode(aiMode);
        ownerUuid = ownerUuid == null ? "" : ownerUuid.trim();
        ownerName = ownerName == null ? "" : sanitizeText(ownerName, "", 64);
        fbxModel = normalizeFbxModel(fbxModel);
        fbxPose = normalizeFbxPose(fbxPose);
        fbxMenuJson = normalizeFbxMenuJson(fbxMenuJson);
        fbxGoGoLocoJson = normalizeFbxGoGoLocoJson(fbxGoGoLocoJson);
    }

    /** Backward-compatible 11-argument constructor defaulting FBX &amp; GoGoLoco fields. */
    public CompanionProfile(
            String id,
            String name,
            String role,
            String skinId,
            boolean slim,
            String personality,
            String aiMode,
            boolean autoChat,
            boolean voiceEnabled,
            String ownerUuid,
            String ownerName
    ) {
        this(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, "", "", EMPTY_FBX_MENU_JSON, DEFAULT_FBX_GOGOLOCO_JSON);
    }

    /** Backward-compatible 14-argument constructor defaulting GoGoLoco JSON to defaults. */
    public CompanionProfile(
            String id,
            String name,
            String role,
            String skinId,
            boolean slim,
            String personality,
            String aiMode,
            boolean autoChat,
            boolean voiceEnabled,
            String ownerUuid,
            String ownerName,
            String fbxModel,
            String fbxPose,
            String fbxMenuJson
    ) {
        this(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, DEFAULT_FBX_GOGOLOCO_JSON);
    }

    public static List<CompanionProfile> presets() {
        return PRESET_LIST;
    }

    public static CompanionProfile defaultPreset() {
        return PRESET_ANTIGRAVITY;
    }

    /**
     * Looks up a built-in preset by id, name, skinId, or role (case-insensitive).
     */
    public static Optional<CompanionProfile> findPreset(String query) {
        if (query == null || query.isBlank()) {
            return Optional.empty();
        }
        String key = query.trim().toLowerCase(Locale.ROOT);
        CompanionProfile direct = PRESETS_BY_KEY.get(key);
        if (direct != null) {
            return Optional.of(direct);
        }
        for (CompanionProfile preset : PRESET_LIST) {
            if (preset.skinId().equalsIgnoreCase(key) || preset.role().equalsIgnoreCase(key)) {
                return Optional.of(preset);
            }
        }
        return Optional.empty();
    }

    public static String normalizeRole(String raw) {
        if (raw == null || raw.isBlank()) {
            return ROLE_ASSISTANT;
        }
        String lower = raw.trim().toLowerCase(Locale.ROOT);
        return VALID_ROLES.contains(lower) ? lower : ROLE_CUSTOM;
    }

    public static String normalizeSkinId(String raw) {
        if (raw == null || raw.isBlank()) {
            return SKIN_ANTIGRAVITY;
        }
        String lower = raw.trim().toLowerCase(Locale.ROOT);
        return VALID_SKINS.contains(lower) ? lower : SKIN_ANTIGRAVITY;
    }

    public static String normalizeAiMode(String raw) {
        if (raw == null || raw.isBlank()) {
            return AI_MODE_HYBRID;
        }
        String lower = raw.trim().toLowerCase(Locale.ROOT);
        return VALID_AI_MODES.contains(lower) ? lower : AI_MODE_HYBRID;
    }

    /**
     * Normalizes an optional FBX model key. Returns {@code ""} (inherit default), {@code "none"}
     * (explicitly disable FBX and use 64x64 PNG skin), or a sanitized single path segment.
     */
    public static String normalizeFbxModel(String raw) {
        if (raw == null) {
            return "";
        }
        String trimmed = raw.trim();
        if (trimmed.isEmpty()) {
            return "";
        }
        String lower = trimmed.toLowerCase(Locale.ROOT);
        if ("none".equals(lower) || "off".equals(lower) || "vanilla".equals(lower) || "png".equals(lower)
                || "default_png".equals(lower)) {
            return FBX_MODEL_NONE;
        }
        if ("default".equals(lower) || "auto".equals(lower) || "inherit".equals(lower)) {
            return "";
        }
        if (trimmed.contains("..") || trimmed.contains("/") || trimmed.contains("\\") || trimmed.indexOf('\0') >= 0) {
            return "";
        }
        return trimmed.length() > 64 ? trimmed.substring(0, 64) : trimmed;
    }

    public static boolean isFbxExplicitlyDisabled(String modelKey) {
        return FBX_MODEL_NONE.equalsIgnoreCase(normalizeFbxModel(modelKey));
    }

    /**
     * Normalizes an optional FBX pose name (e.g. {@code "sit"}, {@code "sit_cross"}, {@code "lay"}).
     * {@code "none"}/{@code "off"}/{@code "stand"}/{@code "reset"} map to {@code ""}.
     */
    public static String normalizeFbxPose(String raw) {
        if (raw == null) {
            return "";
        }
        String trimmed = raw.trim().toLowerCase(Locale.ROOT);
        if (trimmed.isEmpty() || "none".equals(trimmed) || "off".equals(trimmed)
                || "stand".equals(trimmed) || "standing".equals(trimmed)
                || "reset".equals(trimmed) || "clear".equals(trimmed)) {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < trimmed.length() && sb.length() < 32; i++) {
            char ch = trimmed.charAt(i);
            if ((ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9') || ch == '_' || ch == '-') {
                sb.append(ch);
            }
        }
        return sb.toString();
    }

    /**
     * Clamps GoGoLoco vertical height offset to {@code [-1.0, 1.5]} and rounds to 3 decimals
     * (snapping near-zero values to {@code 0.0f} to avoid {@code -0.0f} noise).
     */
    public static float clampGoGoLocoHeightOffset(float raw) {
        if (!Float.isFinite(raw)) {
            return DEFAULT_GOGOLOCO_HEIGHT_OFFSET;
        }
        float clamped = Math.max(MIN_GOGOLOCO_HEIGHT_OFFSET, Math.min(MAX_GOGOLOCO_HEIGHT_OFFSET, raw));
        float rounded = Math.round(clamped * 1000.0f) / 1000.0f;
        return Math.abs(rounded) < 0.0005f ? 0.0f : rounded;
    }

    /**
     * Canonicalizes a GoGoLoco state JSON string into
     * {@code {"heightOffset":<float>,"poseLock":<bool>,"autoStand":<bool>}}.
     */
    public static String normalizeFbxGoGoLocoJson(String raw) {
        return GoGoLocoState.parse(raw).toJsonString();
    }

    /**
     * Pure-Java predicate determining whether an active GoGoLoco pose should automatically stand up
     * when the companion begins walking or pathfinding (unless {@code poseLock} is ON or
     * {@code autoStand} is OFF).
     */
    public static boolean shouldAutoStandOnMove(
            String fbxPose,
            boolean autoStand,
            boolean poseLock,
            double horizontalSpeedSq,
            boolean hasActiveNavigationPath
    ) {
        if (!autoStand || poseLock) {
            return false;
        }
        String normPose = normalizeFbxPose(fbxPose);
        if (normPose.isEmpty()) {
            return false;
        }
        return hasActiveNavigationPath
                || (Double.isFinite(horizontalSpeedSq) && horizontalSpeedSq > AUTO_STAND_MOVE_SPEED_SQ);
    }

    /**
     * Canonicalizes a JSON object mapping FBX menu toggle/slider paths to finite float values.
     */
    public static String normalizeFbxMenuJson(String raw) {
        Map<String, Float> parsed = parseFbxMenuOverrides(raw);
        return serializeFbxMenuOverrides(parsed);
    }

    public static Map<String, Float> parseFbxMenuOverrides(String raw) {
        if (raw == null || raw.isBlank() || raw.length() > MAX_FBX_MENU_JSON_CHARS * 2) {
            return Collections.emptyMap();
        }
        try {
            JsonElement el = JsonParser.parseString(raw);
            if (!el.isJsonObject()) {
                return Collections.emptyMap();
            }
            return parseFbxMenuOverrides(el.getAsJsonObject());
        } catch (Throwable ignored) {
            return Collections.emptyMap();
        }
    }

    public static Map<String, Float> parseFbxMenuOverrides(JsonObject obj) {
        if (obj == null || obj.isEmpty()) {
            return Collections.emptyMap();
        }
        Map<String, Float> out = new LinkedHashMap<>();
        for (Map.Entry<String, JsonElement> entry : obj.entrySet()) {
            if (out.size() >= MAX_FBX_MENU_ENTRIES) {
                break;
            }
            String key = sanitizeMenuPath(entry.getKey());
            JsonElement valEl = entry.getValue();
            if (key.isEmpty() || valEl == null || !valEl.isJsonPrimitive()) {
                continue;
            }
            try {
                float v;
                if (valEl.getAsJsonPrimitive().isBoolean()) {
                    v = valEl.getAsBoolean() ? 1.0f : 0.0f;
                } else {
                    v = valEl.getAsFloat();
                }
                if (Float.isFinite(v)) {
                    out.put(key, Math.max(0.0f, Math.min(10.0f, v)));
                }
            } catch (Throwable ignored) {
            }
        }
        return out.isEmpty() ? Collections.emptyMap() : Collections.unmodifiableMap(out);
    }

    public static String serializeFbxMenuOverrides(Map<String, Float> overrides) {
        if (overrides == null || overrides.isEmpty()) {
            return EMPTY_FBX_MENU_JSON;
        }
        JsonObject o = new JsonObject();
        int count = 0;
        for (Map.Entry<String, Float> entry : overrides.entrySet()) {
            if (count >= MAX_FBX_MENU_ENTRIES) {
                break;
            }
            String key = sanitizeMenuPath(entry.getKey());
            Float val = entry.getValue();
            if (!key.isEmpty() && val != null && Float.isFinite(val)) {
                o.addProperty(key, Math.max(0.0f, Math.min(10.0f, val)));
                count++;
            }
        }
        String json = o.toString();
        return json.length() <= MAX_FBX_MENU_JSON_CHARS ? json : EMPTY_FBX_MENU_JSON;
    }

    public static String withFbxMenuOverride(String currentJson, String path, float value) {
        String key = sanitizeMenuPath(path);
        if (key.isEmpty() || !Float.isFinite(value)) {
            return normalizeFbxMenuJson(currentJson);
        }
        Map<String, Float> next = new LinkedHashMap<>(parseFbxMenuOverrides(currentJson));
        next.put(key, Math.max(0.0f, Math.min(10.0f, value)));
        return serializeFbxMenuOverrides(next);
    }

    /**
     * Atomically merges a batch of menu overrides onto {@code currentJson}.
     */
    public static String withFbxMenuOverridesBatch(String currentJson, Map<String, Float> overrides) {
        if (overrides == null || overrides.isEmpty()) {
            return normalizeFbxMenuJson(currentJson);
        }
        Map<String, Float> next = new LinkedHashMap<>(parseFbxMenuOverrides(currentJson));
        for (Map.Entry<String, Float> entry : overrides.entrySet()) {
            if (next.size() >= MAX_FBX_MENU_ENTRIES && !next.containsKey(entry.getKey())) {
                break;
            }
            String key = sanitizeMenuPath(entry.getKey());
            Float val = entry.getValue();
            if (!key.isEmpty() && val != null && Float.isFinite(val)) {
                next.put(key, Math.max(0.0f, Math.min(10.0f, val)));
            }
        }
        return serializeFbxMenuOverrides(next);
    }

    public static String sanitizeMenuPath(String raw) {
        if (raw == null) {
            return "";
        }
        String trimmed = raw.trim();
        if (trimmed.isEmpty() || trimmed.indexOf('\0') >= 0) {
            return "";
        }
        return trimmed.length() > 128 ? trimmed.substring(0, 128) : trimmed;
    }

    /**
     * Parses a user/command outfit value string ({@code on}/{@code true} -> 1.0,
     * {@code off}/{@code false} -> 0.0, or numeric float).
     */
    public static Optional<Float> parseOutfitValue(String raw) {
        if (raw == null || raw.isBlank()) {
            return Optional.empty();
        }
        String lower = raw.trim().toLowerCase(Locale.ROOT);
        if ("on".equals(lower) || "true".equals(lower) || "yes".equals(lower) || "enable".equals(lower)) {
            return Optional.of(1.0f);
        }
        if ("off".equals(lower) || "false".equals(lower) || "no".equals(lower) || "disable".equals(lower)) {
            return Optional.of(0.0f);
        }
        try {
            float parsed = Float.parseFloat(lower);
            if (!Float.isFinite(parsed)) {
                return Optional.empty();
            }
            return Optional.of(Math.max(0.0f, Math.min(10.0f, parsed)));
        } catch (NumberFormatException ignored) {
            return Optional.empty();
        }
    }

    public GoGoLocoState goGoLocoState() {
        return GoGoLocoState.parse(fbxGoGoLocoJson);
    }

    public CompanionProfile withOwner(UUID uuid, String name) {
        return withOwner(uuid != null ? uuid.toString() : "", name != null ? name : "");
    }

    public CompanionProfile withOwner(String newOwnerUuid, String newOwnerName) {
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                newOwnerUuid, newOwnerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson);
    }

    public CompanionProfile withName(String newName) {
        return new CompanionProfile(id, newName, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson);
    }

    public CompanionProfile withRole(String newRole) {
        return new CompanionProfile(id, name, newRole, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson);
    }

    public CompanionProfile withSkin(String newSkinId, boolean newSlim) {
        return new CompanionProfile(id, name, role, newSkinId, newSlim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson);
    }

    public CompanionProfile withPersonality(String newPersonality) {
        return new CompanionProfile(id, name, role, skinId, slim, newPersonality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson);
    }

    public CompanionProfile withAiMode(String newAiMode) {
        return new CompanionProfile(id, name, role, skinId, slim, personality, newAiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson);
    }

    public CompanionProfile withAutoChat(boolean enabled) {
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, enabled, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson);
    }

    public CompanionProfile withVoiceEnabled(boolean enabled) {
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, enabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson);
    }

    public CompanionProfile withFbxModel(String newFbxModel) {
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, newFbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson);
    }

    public CompanionProfile withFbxPose(String newFbxPose) {
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, newFbxPose, fbxMenuJson, fbxGoGoLocoJson);
    }

    public CompanionProfile withFbxMenuJson(String newFbxMenuJson) {
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, newFbxMenuJson, fbxGoGoLocoJson);
    }

    public CompanionProfile withFbxGoGoLocoJson(String newFbxGoGoLocoJson) {
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, newFbxGoGoLocoJson);
    }

    public CompanionProfile withGoGoLoco(GoGoLocoState state) {
        GoGoLocoState safe = state != null ? state : GoGoLocoState.DEFAULT;
        return withFbxGoGoLocoJson(safe.toJsonString());
    }

    public CompanionProfile withGoGoLoco(float heightOffset, boolean poseLock, boolean autoStand) {
        return withGoGoLoco(new GoGoLocoState(heightOffset, poseLock, autoStand));
    }

    public JsonObject toJson() {
        JsonObject obj = new JsonObject();
        obj.addProperty("id", id);
        obj.addProperty("name", name);
        obj.addProperty("role", role);
        obj.addProperty("skinId", skinId);
        obj.addProperty("slim", slim);
        obj.addProperty("personality", personality);
        obj.addProperty("aiMode", aiMode);
        obj.addProperty("autoChat", autoChat);
        obj.addProperty("voiceEnabled", voiceEnabled);
        obj.addProperty("ownerUuid", ownerUuid);
        obj.addProperty("ownerName", ownerName);
        obj.addProperty("fbxModel", fbxModel);
        obj.addProperty("fbxPose", fbxPose);
        obj.addProperty("fbxMenuJson", fbxMenuJson);
        obj.addProperty("fbxGoGoLocoJson", fbxGoGoLocoJson);
        obj.add("fbxGoGoLoco", goGoLocoState().toJson());
        return obj;
    }

    /**
     * Parses a profile from JSON. If {@code preset} or {@code id} matches a built-in preset,
     * its fields provide the defaults for any omitted keys.
     */
    public static CompanionProfile fromJson(JsonObject obj) {
        if (obj == null) {
            return defaultPreset();
        }
        String presetKey = JsonUtil.getString(obj, "preset", "");
        if (presetKey.isBlank()) {
            presetKey = JsonUtil.getString(obj, "id", "");
        }
        CompanionProfile base = findPreset(presetKey).orElse(defaultPreset());

        String id = JsonUtil.getString(obj, "id", base.id());
        String name = JsonUtil.getString(obj, "name", base.name());
        String role = JsonUtil.getString(obj, "role", base.role());
        String skinId = JsonUtil.getString(obj, "skinId", JsonUtil.getString(obj, "skin", base.skinId()));
        boolean slim = JsonUtil.getBool(obj, "slim", base.slim());
        String personality = JsonUtil.getString(obj, "personality", base.personality());
        String aiMode = JsonUtil.getString(obj, "aiMode", JsonUtil.getString(obj, "mode", base.aiMode()));
        boolean autoChat = JsonUtil.getBool(obj, "autoChat", base.autoChat());
        boolean voiceEnabled = JsonUtil.getBool(obj, "voiceEnabled", base.voiceEnabled());
        String ownerUuid = JsonUtil.getString(obj, "ownerUuid", base.ownerUuid());
        String ownerName = JsonUtil.getString(obj, "ownerName", base.ownerName());
        String fbxModel = JsonUtil.getString(obj, "fbxModel", base.fbxModel());
        String fbxPose = JsonUtil.getString(obj, "fbxPose", base.fbxPose());
        String fbxMenuJson = base.fbxMenuJson();
        if (obj.has("fbxMenuJson") && obj.get("fbxMenuJson").isJsonPrimitive()) {
            fbxMenuJson = JsonUtil.getString(obj, "fbxMenuJson", base.fbxMenuJson());
        } else if (obj.has("fbxMenu") && obj.get("fbxMenu").isJsonObject()) {
            fbxMenuJson = serializeFbxMenuOverrides(parseFbxMenuOverrides(obj.getAsJsonObject("fbxMenu")));
        }
        String fbxGoGoLocoJson = base.fbxGoGoLocoJson();
        if (obj.has("fbxGoGoLocoJson") && obj.get("fbxGoGoLocoJson").isJsonPrimitive()) {
            fbxGoGoLocoJson = JsonUtil.getString(obj, "fbxGoGoLocoJson", base.fbxGoGoLocoJson());
        } else if (obj.has("fbxGoGoLoco") && obj.get("fbxGoGoLoco").isJsonObject()) {
            fbxGoGoLocoJson = GoGoLocoState.fromJson(obj.getAsJsonObject("fbxGoGoLoco")).toJsonString();
        }

        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson);
    }

    private static String sanitizeText(String raw, String fallback, int maxLen) {
        if (raw == null) {
            return fallback;
        }
        String trimmed = raw.trim();
        if (trimmed.isEmpty()) {
            return fallback;
        }
        return trimmed.length() > maxLen ? trimmed.substring(0, maxLen) : trimmed;
    }

    public static Optional<UUID> parseOwnerUuid(String raw) {
        if (raw == null || raw.isBlank()) {
            return Optional.empty();
        }
        try {
            return Optional.of(UUID.fromString(raw.trim()));
        } catch (IllegalArgumentException e) {
            return Optional.empty();
        }
    }

    public Optional<UUID> ownerUuidParsed() {
        return parseOwnerUuid(ownerUuid);
    }

    public boolean isOwnedBy(UUID uuid) {
        if (uuid == null || ownerUuid.isEmpty()) {
            return false;
        }
        return Objects.equals(ownerUuid.toLowerCase(Locale.ROOT), uuid.toString().toLowerCase(Locale.ROOT));
    }
}
