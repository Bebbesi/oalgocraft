package com.oalgocraft.mind.companion.entity;

import com.google.gson.JsonObject;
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
        String ownerName
) {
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

    public CompanionProfile withOwner(UUID uuid, String name) {
        return withOwner(uuid != null ? uuid.toString() : "", name != null ? name : "");
    }

    public CompanionProfile withOwner(String newOwnerUuid, String newOwnerName) {
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                newOwnerUuid, newOwnerName);
    }

    public CompanionProfile withName(String newName) {
        return new CompanionProfile(id, newName, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName);
    }

    public CompanionProfile withRole(String newRole) {
        return new CompanionProfile(id, name, newRole, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName);
    }

    public CompanionProfile withSkin(String newSkinId, boolean newSlim) {
        return new CompanionProfile(id, name, role, newSkinId, newSlim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName);
    }

    public CompanionProfile withPersonality(String newPersonality) {
        return new CompanionProfile(id, name, role, skinId, slim, newPersonality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName);
    }

    public CompanionProfile withAiMode(String newAiMode) {
        return new CompanionProfile(id, name, role, skinId, slim, personality, newAiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName);
    }

    public CompanionProfile withAutoChat(boolean enabled) {
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, enabled, voiceEnabled,
                ownerUuid, ownerName);
    }

    public CompanionProfile withVoiceEnabled(boolean enabled) {
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, enabled,
                ownerUuid, ownerName);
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

        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName);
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
