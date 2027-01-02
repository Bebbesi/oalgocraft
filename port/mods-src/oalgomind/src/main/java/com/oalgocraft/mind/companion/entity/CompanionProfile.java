package com.oalgocraft.mind.companion.entity;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.JsonUtil;
import java.util.AbstractMap;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.WeakHashMap;
import net.minecraft.nbt.CompoundTag;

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
        String fbxGoGoLocoJson,
        boolean autoEmotes,
        boolean autoIdlePose,
        int idleDelaySec,
        Map<String, String> favoriteOutfits,
        VoiceProfile voiceProfile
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

    // Auto-emote, idle pose & favorite outfit persistence defaults/bounds
    public static final boolean DEFAULT_AUTO_EMOTES = true;
    public static final boolean DEFAULT_AUTO_IDLE_POSE = true;
    public static final int DEFAULT_IDLE_DELAY_SEC = 20;
    public static final int MIN_IDLE_DELAY_SEC = 5;
    public static final int MAX_IDLE_DELAY_SEC = 600;
    public static final int MAX_FAVORITE_OUTFITS = 16;
    public static final int MAX_FAVORITE_SLOT_CHARS = 32;
    public static final int MAX_FAVORITE_SNAPSHOT_CHARS = 8192;
    public static final int MAX_FAVORITE_OUTFITS_JSON_CHARS = 32768;
    public static final String EMPTY_FAVORITE_OUTFITS_JSON = "{}";
    public static final String DEFAULT_FAVORITE_SLOT = "default";

    // Per-companion VoiceProfile defaults & bounds
    public static final String DEFAULT_VOICE_ID = "";
    public static final String DEFAULT_VOICE_LANG = "it";
    public static final float DEFAULT_VOICE_SPEED = 1.0f;
    public static final float MIN_VOICE_SPEED = 0.5f;
    public static final float MAX_VOICE_SPEED = 2.0f;
    public static final float DEFAULT_VOICE_PITCH = 0.0f;
    public static final float MIN_VOICE_PITCH = -6.0f;
    public static final float MAX_VOICE_PITCH = 6.0f;
    public static final float DEFAULT_VOICE_VOLUME = 1.0f;
    public static final float MIN_VOICE_VOLUME = 0.1f;
    public static final float MAX_VOICE_VOLUME = 2.0f;
    public static final String DEFAULT_VOICE_STYLE = "natural";
    public static final boolean DEFAULT_BARGE_IN_ENABLED = true;
    public static final int MAX_VOICE_PROFILE_JSON_CHARS = 512;
    public static final String DEFAULT_VOICE_PROFILE_JSON =
            "{\"voiceId\":\"\",\"voiceLang\":\"it\",\"voiceSpeed\":1.0,\"voicePitch\":0.0,\"voiceVolume\":1.0,\"voiceStyle\":\"natural\",\"bargeInEnabled\":true}";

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
            if (this.equals(DEFAULT)) {
                return DEFAULT_FBX_GOGOLOCO_JSON;
            }
            StringBuilder sb = new StringBuilder(64);
            sb.append("{\"heightOffset\":").append(heightOffset)
                    .append(",\"poseLock\":").append(poseLock)
                    .append(",\"autoStand\":").append(autoStand)
                    .append('}');
            return sb.toString();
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
            if (DEFAULT_FBX_GOGOLOCO_JSON.equals(raw)) {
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

    /**
     * Immutable per-companion voice identity and prosody settings persisted on
     * {@link OalgoCompanionEntity} and synced via {@code DATA_VOICE_PROFILE_JSON}.
     */
    public record VoiceProfile(
            String voiceId,
            String voiceLang,
            float voiceSpeed,
            float voicePitch,
            float voiceVolume,
            String voiceStyle,
            boolean bargeInEnabled
    ) {
        public static final VoiceProfile DEFAULT = new VoiceProfile(
                DEFAULT_VOICE_ID,
                DEFAULT_VOICE_LANG,
                DEFAULT_VOICE_SPEED,
                DEFAULT_VOICE_PITCH,
                DEFAULT_VOICE_VOLUME,
                DEFAULT_VOICE_STYLE,
                DEFAULT_BARGE_IN_ENABLED
        );

        public VoiceProfile {
            voiceId = normalizeVoiceId(voiceId);
            voiceLang = normalizeVoiceLang(voiceLang);
            voiceSpeed = clampVoiceSpeed(voiceSpeed);
            voicePitch = clampVoicePitch(voicePitch);
            voiceVolume = clampVoiceVolume(voiceVolume);
            voiceStyle = normalizeVoiceStyle(voiceStyle);
        }

        public VoiceProfile withVoiceId(String next) {
            return new VoiceProfile(next, voiceLang, voiceSpeed, voicePitch, voiceVolume, voiceStyle, bargeInEnabled);
        }

        public VoiceProfile withVoiceLang(String next) {
            return new VoiceProfile(voiceId, next, voiceSpeed, voicePitch, voiceVolume, voiceStyle, bargeInEnabled);
        }

        public VoiceProfile withVoiceSpeed(float next) {
            return new VoiceProfile(voiceId, voiceLang, next, voicePitch, voiceVolume, voiceStyle, bargeInEnabled);
        }

        public VoiceProfile withVoicePitch(float next) {
            return new VoiceProfile(voiceId, voiceLang, voiceSpeed, next, voiceVolume, voiceStyle, bargeInEnabled);
        }

        public VoiceProfile withVoiceVolume(float next) {
            return new VoiceProfile(voiceId, voiceLang, voiceSpeed, voicePitch, next, voiceStyle, bargeInEnabled);
        }

        public VoiceProfile withVoiceStyle(String next) {
            return new VoiceProfile(voiceId, voiceLang, voiceSpeed, voicePitch, voiceVolume, next, bargeInEnabled);
        }

        public VoiceProfile withBargeInEnabled(boolean next) {
            return new VoiceProfile(voiceId, voiceLang, voiceSpeed, voicePitch, voiceVolume, voiceStyle, next);
        }

        public JsonObject toJson() {
            JsonObject obj = new JsonObject();
            obj.addProperty("voiceId", voiceId);
            obj.addProperty("voiceLang", voiceLang);
            obj.addProperty("voiceSpeed", voiceSpeed);
            obj.addProperty("voicePitch", voicePitch);
            obj.addProperty("voiceVolume", voiceVolume);
            obj.addProperty("voiceStyle", voiceStyle);
            obj.addProperty("bargeInEnabled", bargeInEnabled);
            return obj;
        }

        public String toJsonString() {
            if (this.equals(DEFAULT)) {
                return DEFAULT_VOICE_PROFILE_JSON;
            }
            if (isSimpleJsonAscii(voiceId) && isSimpleJsonAscii(voiceLang) && isSimpleJsonAscii(voiceStyle)) {
                StringBuilder sb = new StringBuilder(160);
                sb.append("{\"voiceId\":\"").append(voiceId)
                        .append("\",\"voiceLang\":\"").append(voiceLang)
                        .append("\",\"voiceSpeed\":").append(voiceSpeed)
                        .append(",\"voicePitch\":").append(voicePitch)
                        .append(",\"voiceVolume\":").append(voiceVolume)
                        .append(",\"voiceStyle\":\"").append(voiceStyle)
                        .append("\",\"bargeInEnabled\":").append(bargeInEnabled)
                        .append('}');
                return sb.toString();
            }
            return toJson().toString();
        }

        public static VoiceProfile fromJson(JsonObject obj) {
            return mergeFromJson(DEFAULT, obj);
        }

        public static VoiceProfile mergeFromJson(VoiceProfile base, JsonObject obj) {
            VoiceProfile safeBase = base != null ? base : DEFAULT;
            if (obj == null || obj.isEmpty()) {
                return safeBase;
            }
            String id = readStrAny(obj, safeBase.voiceId(), "voiceId", "voice_id", "id");
            String lang = readStrAny(obj, safeBase.voiceLang(), "voiceLang", "voice_lang", "lang");
            float speed = (float) readDblAny(obj, safeBase.voiceSpeed(), "voiceSpeed", "voice_speed", "speed");
            float pitch = (float) readDblAny(obj, safeBase.voicePitch(), "voicePitch", "voice_pitch", "pitch");
            float volume = (float) readDblAny(obj, safeBase.voiceVolume(), "voiceVolume", "voice_volume", "volume");
            String style = readStrAny(obj, safeBase.voiceStyle(), "voiceStyle", "voice_style", "style");
            boolean bargeIn = readBoolAny(obj, safeBase.bargeInEnabled(), "bargeInEnabled", "barge_in_enabled", "bargeIn", "barge_in");
            return new VoiceProfile(id, lang, speed, pitch, volume, style, bargeIn);
        }

        public static VoiceProfile parse(String raw) {
            if (raw == null || raw.isBlank() || raw.length() > MAX_VOICE_PROFILE_JSON_CHARS * 2) {
                return DEFAULT;
            }
            if (DEFAULT_VOICE_PROFILE_JSON.equals(raw)) {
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

        private static String readStrAny(JsonObject obj, String fallback, String... keys) {
            for (String key : keys) {
                if (obj.has(key) && !obj.get(key).isJsonNull() && obj.get(key).isJsonPrimitive()) {
                    return obj.get(key).getAsString();
                }
            }
            return fallback;
        }

        private static double readDblAny(JsonObject obj, double fallback, String... keys) {
            for (String key : keys) {
                if (obj.has(key) && !obj.get(key).isJsonNull() && obj.get(key).isJsonPrimitive()) {
                    try {
                        return obj.get(key).getAsDouble();
                    } catch (Throwable ignored) {
                    }
                }
            }
            return fallback;
        }

        private static boolean readBoolAny(JsonObject obj, boolean fallback, String... keys) {
            for (String key : keys) {
                if (obj.has(key) && !obj.get(key).isJsonNull() && obj.get(key).isJsonPrimitive()) {
                    try {
                        return obj.get(key).getAsBoolean();
                    } catch (Throwable ignored) {
                    }
                }
            }
            return fallback;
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

    private static final Optional<Float> OPT_FLOAT_ONE = Optional.of(1.0f);
    private static final Optional<Float> OPT_FLOAT_ZERO = Optional.of(0.0f);

    private static final Map<String, Optional<CompanionProfile>> PRESETS_BY_KEY;
    private static final Map<String, Optional<CompanionProfile>> PRESETS_BY_FALLBACK;

    private static final Map<CompanionProfile, CachedProfileDerived> DERIVED_CACHE =
            new WeakHashMap<>();

    private static final class CachedProfileDerived {
        volatile GoGoLocoState goGoLocoState;
        volatile String voiceProfileJson;
        volatile Map<String, Float> fbxMenuOverrides;
        volatile CompoundTag nbtTemplate;
        volatile String lastOutfitCombatStyle;
        volatile String cachedOutfitJson;
    }

    /**
     * Unmodifiable normalized favorite-outfits map carrying a lazy canonical JSON string so
     * repeated {@link #normalizeFavoriteOutfits(Map)} and {@link #serializeFavoriteOutfitsJson(Map)}
     * calls are O(1) with zero Gson re-parsing or re-serialization.
     */
    private static final class NormalizedOutfitsMap extends AbstractMap<String, String> {
        private final Map<String, String> delegate;
        private volatile String cachedJson;

        NormalizedOutfitsMap(LinkedHashMap<String, String> normalized) {
            this.delegate = Collections.unmodifiableMap(normalized);
        }

        String getOrSerializeJson() {
            String cached = this.cachedJson;
            if (cached != null) {
                return cached;
            }
            JsonObject obj = new JsonObject();
            for (Map.Entry<String, String> entry : delegate.entrySet()) {
                obj.addProperty(entry.getKey(), entry.getValue());
            }
            String json = obj.toString();
            String safe = json.length() <= MAX_FAVORITE_OUTFITS_JSON_CHARS ? json : EMPTY_FAVORITE_OUTFITS_JSON;
            this.cachedJson = safe;
            return safe;
        }

        @Override
        public Set<Entry<String, String>> entrySet() {
            return delegate.entrySet();
        }

        @Override
        public int size() {
            return delegate.size();
        }

        @Override
        public boolean isEmpty() {
            return delegate.isEmpty();
        }

        @Override
        public boolean containsKey(Object key) {
            return delegate.containsKey(key);
        }

        @Override
        public String get(Object key) {
            return delegate.get(key);
        }
    }

    /**
     * Dirty-flagged NBT and outfit-JSON serialization cache for a mutable holder of an immutable
     * {@link CompanionProfile} (e.g. {@link OalgoCompanionEntity}). Re-serializes NBT or outfit
     * JSON ONLY when the profile or combat style actually changed or {@link #markDirty()} was called.
     */
    public static final class NbtDirtyTracker {
        private CompanionProfile lastNbtProfile;
        private CompoundTag cachedNbt;
        private boolean nbtDirty = true;
        private int nbtSerializationCount = 0;

        private CompanionProfile lastOutfitProfile;
        private String lastOutfitCombatStyle;
        private String cachedOutfitJson;
        private boolean outfitDirty = true;
        private int outfitSerializationCount = 0;

        public synchronized void markDirty() {
            this.nbtDirty = true;
            this.outfitDirty = true;
        }

        public synchronized boolean isNbtDirty(CompanionProfile current) {
            CompanionProfile safe = current != null ? current : defaultPreset();
            return nbtDirty || cachedNbt == null
                    || (lastNbtProfile != safe && !safe.equals(lastNbtProfile));
        }

        public synchronized boolean isOutfitDirty(CompanionProfile current, String combatStyle) {
            CompanionProfile safe = current != null ? current : defaultPreset();
            String normStyle = OalgoCompanionEntity.normalizeCombatStyle(combatStyle);
            return outfitDirty || cachedOutfitJson == null
                    || (lastOutfitProfile != safe && !safe.equals(lastOutfitProfile))
                    || !normStyle.equals(lastOutfitCombatStyle);
        }

        /**
         * Returns the cached {@link CompoundTag} when unchanged; serializes fresh NBT only when dirty.
         * Callers must treat the returned tag as read-only (use {@link #getOrSerializeNbtCopy} if mutating).
         */
        public synchronized CompoundTag getOrSerializeNbt(CompanionProfile current) {
            CompanionProfile safe = current != null ? current : defaultPreset();
            if (!isNbtDirty(safe)) {
                return cachedNbt;
            }
            CompoundTag tag = safe.toNbt();
            this.lastNbtProfile = safe;
            this.cachedNbt = tag;
            this.nbtDirty = false;
            this.nbtSerializationCount++;
            return tag;
        }

        public synchronized CompoundTag getOrSerializeNbtCopy(CompanionProfile current) {
            return getOrSerializeNbt(current).copy();
        }

        /**
         * Returns the cached outfit JSON string when neither profile nor combat style changed;
         * re-serializes only when dirty.
         */
        public synchronized String getOrSerializeOutfitJson(CompanionProfile current, String combatStyle) {
            CompanionProfile safe = current != null ? current : defaultPreset();
            String normStyle = OalgoCompanionEntity.normalizeCombatStyle(combatStyle);
            if (!isOutfitDirty(safe, normStyle)) {
                return cachedOutfitJson;
            }
            String serialized = safe.serializeOutfitJsonCached(normStyle);
            this.lastOutfitProfile = safe;
            this.lastOutfitCombatStyle = normStyle;
            this.cachedOutfitJson = serialized;
            this.outfitDirty = false;
            this.outfitSerializationCount++;
            return serialized;
        }

        public synchronized int nbtSerializationCount() {
            return nbtSerializationCount;
        }

        public synchronized int outfitSerializationCount() {
            return outfitSerializationCount;
        }
    }

    static {
        Map<String, Optional<CompanionProfile>> map = new LinkedHashMap<>();
        Map<String, Optional<CompanionProfile>> fallback = new LinkedHashMap<>();
        for (CompanionProfile preset : PRESET_LIST) {
            Optional<CompanionProfile> opt = Optional.of(preset);
            map.put(preset.id().toLowerCase(Locale.ROOT), opt);
            map.put(preset.name().toLowerCase(Locale.ROOT), opt);
            fallback.putIfAbsent(preset.skinId().toLowerCase(Locale.ROOT), opt);
            fallback.putIfAbsent(preset.role().toLowerCase(Locale.ROOT), opt);
        }
        PRESETS_BY_KEY = Collections.unmodifiableMap(map);
        PRESETS_BY_FALLBACK = Collections.unmodifiableMap(fallback);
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
        idleDelaySec = clampIdleDelaySec(idleDelaySec);
        favoriteOutfits = normalizeFavoriteOutfits(favoriteOutfits);
        voiceProfile = voiceProfile != null ? voiceProfile : VoiceProfile.DEFAULT;
    }

    /** Backward-compatible 11-argument constructor defaulting FBX, GoGoLoco &amp; v3 fields. */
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
                ownerUuid, ownerName, "", "", EMPTY_FBX_MENU_JSON, DEFAULT_FBX_GOGOLOCO_JSON,
                DEFAULT_AUTO_EMOTES, DEFAULT_AUTO_IDLE_POSE, DEFAULT_IDLE_DELAY_SEC, Map.of(),
                VoiceProfile.DEFAULT);
    }

    /** Backward-compatible 14-argument constructor defaulting GoGoLoco, v3 &amp; VoiceProfile fields. */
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
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, DEFAULT_FBX_GOGOLOCO_JSON,
                DEFAULT_AUTO_EMOTES, DEFAULT_AUTO_IDLE_POSE, DEFAULT_IDLE_DELAY_SEC, Map.of(),
                VoiceProfile.DEFAULT);
    }

    /** Backward-compatible 15-argument constructor defaulting autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits &amp; VoiceProfile. */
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
            String fbxMenuJson,
            String fbxGoGoLocoJson
    ) {
        this(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                DEFAULT_AUTO_EMOTES, DEFAULT_AUTO_IDLE_POSE, DEFAULT_IDLE_DELAY_SEC, Map.of(),
                VoiceProfile.DEFAULT);
    }

    /** Backward-compatible 19-argument constructor defaulting VoiceProfile. */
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
            String fbxMenuJson,
            String fbxGoGoLocoJson,
            boolean autoEmotes,
            boolean autoIdlePose,
            int idleDelaySec,
            Map<String, String> favoriteOutfits
    ) {
        this(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, VoiceProfile.DEFAULT);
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
        Optional<CompanionProfile> fast = PRESETS_BY_KEY.get(query);
        if (fast != null) {
            return fast;
        }
        String key = query.trim().toLowerCase(Locale.ROOT);
        Optional<CompanionProfile> direct = PRESETS_BY_KEY.get(key);
        if (direct != null) {
            return direct;
        }
        Optional<CompanionProfile> fallback = PRESETS_BY_FALLBACK.get(key);
        return fallback != null ? fallback : Optional.empty();
    }

    public static String normalizeRole(String raw) {
        if (raw == null || raw.isBlank()) {
            return ROLE_ASSISTANT;
        }
        if (VALID_ROLES.contains(raw)) {
            return raw;
        }
        String lower = raw.trim().toLowerCase(Locale.ROOT);
        return VALID_ROLES.contains(lower) ? lower : ROLE_CUSTOM;
    }

    public static String normalizeSkinId(String raw) {
        if (raw == null || raw.isBlank()) {
            return SKIN_ANTIGRAVITY;
        }
        if (VALID_SKINS.contains(raw)) {
            return raw;
        }
        String lower = raw.trim().toLowerCase(Locale.ROOT);
        return VALID_SKINS.contains(lower) ? lower : SKIN_ANTIGRAVITY;
    }

    public static String normalizeAiMode(String raw) {
        if (raw == null || raw.isBlank()) {
            return AI_MODE_HYBRID;
        }
        if (VALID_AI_MODES.contains(raw)) {
            return raw;
        }
        String lower = raw.trim().toLowerCase(Locale.ROOT);
        return VALID_AI_MODES.contains(lower) ? lower : AI_MODE_HYBRID;
    }

    /**
     * Normalizes an optional FBX model key. Returns {@code ""} (inherit default), {@code "none"}
     * (explicitly disable FBX and use 64x64 PNG skin), or a sanitized single path segment.
     */
    public static String normalizeFbxModel(String raw) {
        if (raw == null || raw.isEmpty()) {
            return "";
        }
        int len = raw.length();
        boolean needsTrim = raw.charAt(0) <= ' ' || raw.charAt(len - 1) <= ' ';
        String trimmed = needsTrim ? raw.trim() : raw;
        if (trimmed.isEmpty()) {
            return "";
        }
        if (trimmed.equalsIgnoreCase("none") || trimmed.equalsIgnoreCase("off")
                || trimmed.equalsIgnoreCase("vanilla") || trimmed.equalsIgnoreCase("png")
                || trimmed.equalsIgnoreCase("default_png")) {
            return FBX_MODEL_NONE;
        }
        if (trimmed.equalsIgnoreCase("default") || trimmed.equalsIgnoreCase("auto")
                || trimmed.equalsIgnoreCase("inherit")) {
            return "";
        }
        if (trimmed.contains("..") || trimmed.indexOf('/') >= 0 || trimmed.indexOf('\\') >= 0
                || trimmed.indexOf('\0') >= 0) {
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
        if (raw == null || raw.isEmpty()) {
            return "";
        }
        int len = raw.length();
        if (len <= 32 && isCleanLowerSlug(raw, '_', '-')) {
            if ("none".equals(raw) || "off".equals(raw)
                    || "stand".equals(raw) || "standing".equals(raw)
                    || "reset".equals(raw) || "clear".equals(raw)) {
                return "";
            }
            return raw;
        }
        String trimmed = raw.trim().toLowerCase(Locale.ROOT);
        if (trimmed.isEmpty() || "none".equals(trimmed) || "off".equals(trimmed)
                || "stand".equals(trimmed) || "standing".equals(trimmed)
                || "reset".equals(trimmed) || "clear".equals(trimmed)) {
            return "";
        }
        if (trimmed.length() <= 32 && isCleanLowerSlug(trimmed, '_', '-')) {
            return trimmed;
        }
        StringBuilder sb = new StringBuilder(Math.min(32, trimmed.length()));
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
     * Clamps idle pose delay seconds to {@code [5, 300]}.
     */
    public static int clampIdleDelaySec(int raw) {
        return Math.max(MIN_IDLE_DELAY_SEC, Math.min(MAX_IDLE_DELAY_SEC, raw));
    }

    public static String normalizeVoiceId(String raw) {
        if (raw == null || raw.isEmpty()) {
            return DEFAULT_VOICE_ID;
        }
        int len = raw.length();
        boolean needsTrim = raw.charAt(0) <= ' ' || raw.charAt(len - 1) <= ' ';
        String trimmed = needsTrim ? raw.trim() : raw;
        if (trimmed.isEmpty() || "auto".equalsIgnoreCase(trimmed)
                || "default".equalsIgnoreCase(trimmed) || "none".equalsIgnoreCase(trimmed)) {
            return DEFAULT_VOICE_ID;
        }
        if (trimmed.length() <= 64 && isAllPrintableAsciiOrUnicode(trimmed)) {
            return trimmed;
        }
        StringBuilder sb = new StringBuilder(Math.min(64, trimmed.length()));
        for (int i = 0; i < trimmed.length() && sb.length() < 64; i++) {
            char ch = trimmed.charAt(i);
            if (ch >= 0x20 && ch != 0x7F) {
                sb.append(ch);
            }
        }
        return sb.toString().trim();
    }

    public static String normalizeVoiceLang(String raw) {
        if (raw == null || raw.isBlank()) {
            return DEFAULT_VOICE_LANG;
        }
        if (raw.length() <= 16 && isCleanLowerSlug(raw, '_', '-')) {
            return raw;
        }
        String trimmed = raw.trim().toLowerCase(Locale.ROOT);
        if (trimmed.length() <= 16 && isCleanLowerSlug(trimmed, '_', '-')) {
            return trimmed;
        }
        StringBuilder sb = new StringBuilder(Math.min(16, trimmed.length()));
        for (int i = 0; i < trimmed.length() && sb.length() < 16; i++) {
            char ch = trimmed.charAt(i);
            if ((ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9') || ch == '-' || ch == '_') {
                sb.append(ch);
            }
        }
        return sb.isEmpty() ? DEFAULT_VOICE_LANG : sb.toString();
    }

    public static float clampVoiceSpeed(float raw) {
        if (!Float.isFinite(raw)) {
            return DEFAULT_VOICE_SPEED;
        }
        float clamped = Math.max(MIN_VOICE_SPEED, Math.min(MAX_VOICE_SPEED, raw));
        return Math.round(clamped * 1000.0f) / 1000.0f;
    }

    public static float clampVoicePitch(float raw) {
        if (!Float.isFinite(raw)) {
            return DEFAULT_VOICE_PITCH;
        }
        float clamped = Math.max(MIN_VOICE_PITCH, Math.min(MAX_VOICE_PITCH, raw));
        float rounded = Math.round(clamped * 1000.0f) / 1000.0f;
        return Math.abs(rounded) < 0.0005f ? 0.0f : rounded;
    }

    public static float clampVoiceVolume(float raw) {
        if (!Float.isFinite(raw)) {
            return DEFAULT_VOICE_VOLUME;
        }
        float clamped = Math.max(MIN_VOICE_VOLUME, Math.min(MAX_VOICE_VOLUME, raw));
        return Math.round(clamped * 1000.0f) / 1000.0f;
    }

    public static String normalizeVoiceStyle(String raw) {
        if (raw == null || raw.isBlank()) {
            return DEFAULT_VOICE_STYLE;
        }
        if (raw.length() <= 32 && isCleanLowerSlug(raw, '_', '-')) {
            return raw;
        }
        String trimmed = raw.trim().toLowerCase(Locale.ROOT);
        if (trimmed.length() <= 32 && isCleanLowerSlug(trimmed, '_', '-')) {
            return trimmed;
        }
        StringBuilder sb = new StringBuilder(Math.min(32, trimmed.length()));
        for (int i = 0; i < trimmed.length() && sb.length() < 32; i++) {
            char ch = trimmed.charAt(i);
            if ((ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9') || ch == '-' || ch == '_') {
                sb.append(ch);
            }
        }
        return sb.isEmpty() ? DEFAULT_VOICE_STYLE : sb.toString();
    }

    /**
     * Normalizes a favorite outfit slot name to lowercase {@code [a-z0-9_-]} (max 32 chars).
     * Returns {@code ""} if blank or containing no valid characters.
     */
    public static String normalizeFavoriteSlot(String raw) {
        if (raw == null || raw.isBlank()) {
            return "";
        }
        int len = raw.length();
        if (len <= MAX_FAVORITE_SLOT_CHARS && isCleanLowerSlug(raw, '_', '-')
                && raw.charAt(len - 1) != '_' && raw.charAt(len - 1) != '-') {
            return raw;
        }
        String trimmed = raw.trim().toLowerCase(Locale.ROOT);
        StringBuilder sb = new StringBuilder(Math.min(MAX_FAVORITE_SLOT_CHARS, trimmed.length()));
        for (int i = 0; i < trimmed.length() && sb.length() < MAX_FAVORITE_SLOT_CHARS; i++) {
            char ch = trimmed.charAt(i);
            if ((ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9') || ch == '_' || ch == '-') {
                sb.append(ch);
            } else if (ch == ' ' && sb.length() > 0 && sb.charAt(sb.length() - 1) != '_') {
                sb.append('_');
            }
        }
        int end = sb.length();
        while (end > 0 && (sb.charAt(end - 1) == '_' || sb.charAt(end - 1) == '-')) {
            end--;
        }
        return end == sb.length() ? sb.toString() : sb.substring(0, end);
    }

    /**
     * Validates and canonicalizes a single favorite outfit snapshot JSON string.
     * Returns {@code ""} if invalid or exceeding {@link #MAX_FAVORITE_SNAPSHOT_CHARS}.
     */
    public static String normalizeFavoriteSnapshotJson(String raw) {
        if (raw == null || raw.isBlank() || raw.length() > MAX_FAVORITE_SNAPSHOT_CHARS * 2) {
            return "";
        }
        try {
            JsonElement el = JsonParser.parseString(raw);
            if (!el.isJsonObject()) {
                return "";
            }
            String compact = el.getAsJsonObject().toString();
            return compact.length() <= MAX_FAVORITE_SNAPSHOT_CHARS ? compact : "";
        } catch (Throwable ignored) {
            return "";
        }
    }

    /**
     * Builds the canonical favorite outfit snapshot JSON:
     * {@code {"fbxModel":"...","outfitSet":"...","fbxMenu":{...},"fbxPose":"...","heightOffset":0.0,"poseLock":false,"autoStand":true}}.
     */
    public static String buildFavoriteOutfitSnapshotJson(
            String fbxModel,
            String outfitSet,
            Map<String, Float> fbxMenu,
            String fbxPose,
            GoGoLocoState goGoLoco
    ) {
        GoGoLocoState safeGoGo = goGoLoco != null ? goGoLoco : GoGoLocoState.DEFAULT;
        JsonObject snap = new JsonObject();
        snap.addProperty("fbxModel", normalizeFbxModel(fbxModel));
        snap.addProperty("outfitSet", outfitSet != null ? sanitizeMenuPath(outfitSet) : "");
        JsonObject menuObj = new JsonObject();
        if (fbxMenu != null) {
            int count = 0;
            for (Map.Entry<String, Float> entry : fbxMenu.entrySet()) {
                if (count >= MAX_FBX_MENU_ENTRIES) {
                    break;
                }
                String k = sanitizeMenuPath(entry.getKey());
                Float v = entry.getValue();
                if (!k.isEmpty() && v != null && Float.isFinite(v)) {
                    menuObj.addProperty(k, Math.max(0.0f, Math.min(10.0f, v)));
                    count++;
                }
            }
        }
        snap.add("fbxMenu", menuObj);
        snap.addProperty("fbxPose", normalizeFbxPose(fbxPose));
        snap.addProperty("heightOffset", safeGoGo.heightOffset());
        snap.addProperty("poseLock", safeGoGo.poseLock());
        snap.addProperty("autoStand", safeGoGo.autoStand());
        return snap.toString();
    }

    public static Map<String, String> normalizeFavoriteOutfits(Map<String, String> raw) {
        if (raw == null || raw.isEmpty()) {
            return Collections.emptyMap();
        }
        if (raw instanceof NormalizedOutfitsMap) {
            return raw;
        }
        LinkedHashMap<String, String> out = new LinkedHashMap<>();
        for (Map.Entry<String, String> entry : raw.entrySet()) {
            if (out.size() >= MAX_FAVORITE_OUTFITS) {
                break;
            }
            String slot = normalizeFavoriteSlot(entry.getKey());
            String snap = normalizeFavoriteSnapshotJson(entry.getValue());
            if (!slot.isEmpty() && !snap.isEmpty()) {
                out.put(slot, snap);
            }
        }
        return out.isEmpty() ? Collections.emptyMap() : new NormalizedOutfitsMap(out);
    }

    public static Map<String, String> parseFavoriteOutfitsJson(String raw) {
        if (raw == null || raw.isBlank() || EMPTY_FAVORITE_OUTFITS_JSON.equals(raw)
                || raw.length() > MAX_FAVORITE_OUTFITS_JSON_CHARS * 2) {
            return Collections.emptyMap();
        }
        try {
            JsonElement el = JsonParser.parseString(raw);
            if (!el.isJsonObject()) {
                return Collections.emptyMap();
            }
            return parseFavoriteOutfitsJson(el.getAsJsonObject());
        } catch (Throwable ignored) {
            return Collections.emptyMap();
        }
    }

    public static Map<String, String> parseFavoriteOutfitsJson(JsonObject obj) {
        if (obj == null || obj.isEmpty()) {
            return Collections.emptyMap();
        }
        LinkedHashMap<String, String> out = new LinkedHashMap<>();
        for (Map.Entry<String, JsonElement> entry : obj.entrySet()) {
            if (out.size() >= MAX_FAVORITE_OUTFITS) {
                break;
            }
            String slot = normalizeFavoriteSlot(entry.getKey());
            JsonElement valEl = entry.getValue();
            if (slot.isEmpty() || valEl == null || valEl.isJsonNull()) {
                continue;
            }
            String rawSnap;
            if (valEl.isJsonObject()) {
                rawSnap = valEl.getAsJsonObject().toString();
            } else if (valEl.isJsonPrimitive() && valEl.getAsJsonPrimitive().isString()) {
                rawSnap = valEl.getAsString();
            } else {
                continue;
            }
            String normSnap = normalizeFavoriteSnapshotJson(rawSnap);
            if (!normSnap.isEmpty()) {
                out.put(slot, normSnap);
            }
        }
        return out.isEmpty() ? Collections.emptyMap() : new NormalizedOutfitsMap(out);
    }

    public static String serializeFavoriteOutfitsJson(Map<String, String> outfits) {
        if (outfits == null || outfits.isEmpty()) {
            return EMPTY_FAVORITE_OUTFITS_JSON;
        }
        if (outfits instanceof NormalizedOutfitsMap norm) {
            return norm.getOrSerializeJson();
        }
        Map<String, String> norm = normalizeFavoriteOutfits(outfits);
        if (norm.isEmpty()) {
            return EMPTY_FAVORITE_OUTFITS_JSON;
        }
        if (norm instanceof NormalizedOutfitsMap cached) {
            return cached.getOrSerializeJson();
        }
        JsonObject obj = new JsonObject();
        for (Map.Entry<String, String> entry : norm.entrySet()) {
            obj.addProperty(entry.getKey(), entry.getValue());
        }
        String json = obj.toString();
        return json.length() <= MAX_FAVORITE_OUTFITS_JSON_CHARS ? json : EMPTY_FAVORITE_OUTFITS_JSON;
    }

    /**
     * Canonicalizes a GoGoLoco state JSON string into
     * {@code {"heightOffset":<float>,"poseLock":<bool>,"autoStand":<bool>}}.
     */
    public static String normalizeFbxGoGoLocoJson(String raw) {
        if (raw == null || raw.isBlank() || DEFAULT_FBX_GOGOLOCO_JSON.equals(raw)) {
            return DEFAULT_FBX_GOGOLOCO_JSON;
        }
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
        if (raw == null || raw.isBlank() || EMPTY_FBX_MENU_JSON.equals(raw)) {
            return EMPTY_FBX_MENU_JSON;
        }
        Map<String, Float> parsed = parseFbxMenuOverrides(raw);
        return serializeFbxMenuOverrides(parsed);
    }

    public static Map<String, Float> parseFbxMenuOverrides(String raw) {
        if (raw == null || raw.isBlank() || EMPTY_FBX_MENU_JSON.equals(raw)
                || raw.length() > MAX_FBX_MENU_JSON_CHARS * 2) {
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
        if (raw == null || raw.isEmpty()) {
            return "";
        }
        int len = raw.length();
        boolean needsTrim = raw.charAt(0) <= ' ' || raw.charAt(len - 1) <= ' ';
        String trimmed = needsTrim ? raw.trim() : raw;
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
        String trimmed = raw.trim();
        if ("on".equalsIgnoreCase(trimmed) || "true".equalsIgnoreCase(trimmed)
                || "yes".equalsIgnoreCase(trimmed) || "enable".equalsIgnoreCase(trimmed)) {
            return OPT_FLOAT_ONE;
        }
        if ("off".equalsIgnoreCase(trimmed) || "false".equalsIgnoreCase(trimmed)
                || "no".equalsIgnoreCase(trimmed) || "disable".equalsIgnoreCase(trimmed)) {
            return OPT_FLOAT_ZERO;
        }
        try {
            float parsed = Float.parseFloat(trimmed);
            if (!Float.isFinite(parsed)) {
                return Optional.empty();
            }
            float clamped = Math.max(0.0f, Math.min(10.0f, parsed));
            if (clamped == 0.0f) {
                return OPT_FLOAT_ZERO;
            }
            if (clamped == 1.0f) {
                return OPT_FLOAT_ONE;
            }
            return Optional.of(clamped);
        } catch (NumberFormatException ignored) {
            return Optional.empty();
        }
    }

    private CachedProfileDerived derivedCache() {
        synchronized (DERIVED_CACHE) {
            return DERIVED_CACHE.computeIfAbsent(this, k -> new CachedProfileDerived());
        }
    }

    public GoGoLocoState goGoLocoState() {
        if (DEFAULT_FBX_GOGOLOCO_JSON.equals(fbxGoGoLocoJson)) {
            return GoGoLocoState.DEFAULT;
        }
        CachedProfileDerived d = derivedCache();
        GoGoLocoState cached = d.goGoLocoState;
        if (cached != null) {
            return cached;
        }
        GoGoLocoState parsed = GoGoLocoState.parse(fbxGoGoLocoJson);
        d.goGoLocoState = parsed;
        return parsed;
    }

    public Map<String, Float> fbxMenuOverrides() {
        if (EMPTY_FBX_MENU_JSON.equals(fbxMenuJson)) {
            return Collections.emptyMap();
        }
        CachedProfileDerived d = derivedCache();
        Map<String, Float> cached = d.fbxMenuOverrides;
        if (cached != null) {
            return cached;
        }
        Map<String, Float> parsed = parseFbxMenuOverrides(fbxMenuJson);
        d.fbxMenuOverrides = parsed;
        return parsed;
    }

    public String favoriteOutfitsJson() {
        return serializeFavoriteOutfitsJson(favoriteOutfits);
    }

    public String voiceProfileJson() {
        VoiceProfile vp = voiceProfile != null ? voiceProfile : VoiceProfile.DEFAULT;
        if (vp.equals(VoiceProfile.DEFAULT)) {
            return DEFAULT_VOICE_PROFILE_JSON;
        }
        CachedProfileDerived d = derivedCache();
        String cached = d.voiceProfileJson;
        if (cached != null) {
            return cached;
        }
        String json = vp.toJsonString();
        d.voiceProfileJson = json;
        return json;
    }

    /**
     * Returns the canonical serialized outfit JSON string for this profile and {@code combatStyle},
     * lazily cached on this immutable profile so unchanged companion ticks never re-serialize.
     */
    public String serializeOutfitJsonCached(String combatStyle) {
        String normStyle = OalgoCompanionEntity.normalizeCombatStyle(combatStyle);
        CachedProfileDerived d = derivedCache();
        String prevStyle = d.lastOutfitCombatStyle;
        String prevJson = d.cachedOutfitJson;
        if (prevJson != null && normStyle.equals(prevStyle)) {
            return prevJson;
        }
        JsonObject o = new JsonObject();
        o.addProperty("role", role);
        o.addProperty("skinId", skinId);
        o.addProperty("slim", slim);
        o.addProperty("personality", personality);
        o.addProperty("aiMode", aiMode);
        o.addProperty("autoChat", autoChat);
        o.addProperty("voiceEnabled", voiceEnabled);
        o.addProperty("fbxModel", fbxModel);
        o.addProperty("fbxPose", fbxPose);
        o.addProperty("fbxMenuJson", fbxMenuJson);
        o.addProperty("fbxGoGoLocoJson", fbxGoGoLocoJson);
        o.addProperty("autoEmotes", autoEmotes);
        o.addProperty("autoIdlePose", autoIdlePose);
        o.addProperty("idleDelaySec", idleDelaySec);
        o.addProperty("favoriteOutfitsJson", favoriteOutfitsJson());
        o.addProperty("voiceProfileJson", voiceProfileJson());
        o.addProperty("combatStyle", normStyle);
        String json = o.toString();
        d.lastOutfitCombatStyle = normStyle;
        d.cachedOutfitJson = json;
        return json;
    }

    /**
     * Serializes this immutable profile into a {@link CompoundTag} (pure NBT, zero registry bootstrap).
     */
    public CompoundTag toNbt() {
        CachedProfileDerived d = derivedCache();
        CompoundTag template = d.nbtTemplate;
        if (template != null) {
            return template.copy();
        }
        CompoundTag tag = new CompoundTag();
        tag.putString("ProfileId", id);
        tag.putString("CompanionName", name);
        tag.putString("Role", role);
        tag.putString("SkinId", skinId);
        tag.putBoolean("Slim", slim);
        tag.putString("Personality", personality);
        tag.putString("AiMode", aiMode);
        tag.putBoolean("AutoChat", autoChat);
        tag.putBoolean("VoiceEnabled", voiceEnabled);
        tag.putString("OwnerUuid", ownerUuid);
        tag.putString("OwnerName", ownerName);
        tag.putString("FbxModel", fbxModel);
        tag.putString("FbxPose", fbxPose);
        tag.putString("FbxMenuJson", fbxMenuJson);
        tag.putString("FbxGoGoLocoJson", fbxGoGoLocoJson);
        tag.putBoolean("AutoEmotes", autoEmotes);
        tag.putBoolean("AutoIdlePose", autoIdlePose);
        tag.putInt("IdleDelaySec", idleDelaySec);
        tag.putString("FavoriteOutfitsJson", favoriteOutfitsJson());
        tag.putString("VoiceProfileJson", voiceProfileJson());
        d.nbtTemplate = tag;
        return tag.copy();
    }

    /**
     * Restores a {@link CompanionProfile} from a {@link CompoundTag} produced by {@link #toNbt()}.
     */
    public static CompanionProfile fromNbt(CompoundTag tag) {
        if (tag == null || tag.isEmpty()) {
            return defaultPreset();
        }
        CompanionProfile def = defaultPreset();
        String profileId = tag.getStringOr("ProfileId", def.id());
        String name = tag.getStringOr("CompanionName", def.name());
        String role = tag.getStringOr("Role", ROLE_ASSISTANT);
        String skinId = tag.getStringOr("SkinId", SKIN_ANTIGRAVITY);
        boolean slim = tag.getBooleanOr("Slim", false);
        String personality = tag.getStringOr("Personality", def.personality());
        String aiMode = tag.getStringOr("AiMode", AI_MODE_HYBRID);
        boolean autoChat = tag.getBooleanOr("AutoChat", true);
        boolean voiceEnabled = tag.getBooleanOr("VoiceEnabled", true);
        String ownerUuid = tag.getStringOr("OwnerUuid", "");
        String ownerName = tag.getStringOr("OwnerName", "");
        String fbxModel = tag.getStringOr("FbxModel", "");
        String fbxPose = tag.getStringOr("FbxPose", "");
        String fbxMenuJson = tag.getStringOr("FbxMenuJson", EMPTY_FBX_MENU_JSON);
        String fbxGoGoLocoJson = tag.getStringOr("FbxGoGoLocoJson", DEFAULT_FBX_GOGOLOCO_JSON);
        boolean autoEmotes = tag.getBooleanOr("AutoEmotes", DEFAULT_AUTO_EMOTES);
        boolean autoIdlePose = tag.getBooleanOr("AutoIdlePose", DEFAULT_AUTO_IDLE_POSE);
        int idleDelaySec = tag.getIntOr("IdleDelaySec", DEFAULT_IDLE_DELAY_SEC);
        Map<String, String> favs = parseFavoriteOutfitsJson(
                tag.getStringOr("FavoriteOutfitsJson", EMPTY_FAVORITE_OUTFITS_JSON));
        VoiceProfile vp = VoiceProfile.parse(
                tag.getStringOr("VoiceProfileJson", DEFAULT_VOICE_PROFILE_JSON));
        return new CompanionProfile(
                profileId, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favs, vp);
    }

    public CompanionProfile withVoiceProfile(VoiceProfile nextVoiceProfile) {
        VoiceProfile safe = nextVoiceProfile != null ? nextVoiceProfile : VoiceProfile.DEFAULT;
        if (Objects.equals(this.voiceProfile, safe)) {
            return this;
        }
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, safe);
    }

    public CompanionProfile withOwner(UUID uuid, String name) {
        return withOwner(uuid != null ? uuid.toString() : "", name != null ? name : "");
    }

    public CompanionProfile withOwner(String newOwnerUuid, String newOwnerName) {
        String safeUuid = newOwnerUuid == null ? "" : newOwnerUuid.trim();
        String safeName = newOwnerName == null ? "" : sanitizeText(newOwnerName, "", 64);
        if (this.ownerUuid.equals(safeUuid) && this.ownerName.equals(safeName)) {
            return this;
        }
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                safeUuid, safeName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, voiceProfile);
    }

    public CompanionProfile withName(String newName) {
        String safe = sanitizeText(newName, "Companion", 32);
        if (this.name.equals(safe)) {
            return this;
        }
        return new CompanionProfile(id, safe, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, voiceProfile);
    }

    public CompanionProfile withRole(String newRole) {
        String norm = normalizeRole(newRole);
        if (this.role.equals(norm)) {
            return this;
        }
        return new CompanionProfile(id, name, norm, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, voiceProfile);
    }

    public CompanionProfile withSkin(String newSkinId, boolean newSlim) {
        String norm = normalizeSkinId(newSkinId);
        if (this.skinId.equals(norm) && this.slim == newSlim) {
            return this;
        }
        return new CompanionProfile(id, name, role, norm, newSlim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, voiceProfile);
    }

    public CompanionProfile withPersonality(String newPersonality) {
        String safe = sanitizeText(newPersonality, "Helpful Minecraft co-op companion.", 512);
        if (this.personality.equals(safe)) {
            return this;
        }
        return new CompanionProfile(id, name, role, skinId, slim, safe, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, voiceProfile);
    }

    public CompanionProfile withAiMode(String newAiMode) {
        String norm = normalizeAiMode(newAiMode);
        if (this.aiMode.equals(norm)) {
            return this;
        }
        return new CompanionProfile(id, name, role, skinId, slim, personality, norm, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, voiceProfile);
    }

    public CompanionProfile withAutoChat(boolean enabled) {
        if (this.autoChat == enabled) {
            return this;
        }
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, enabled, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, voiceProfile);
    }

    public CompanionProfile withVoiceEnabled(boolean enabled) {
        if (this.voiceEnabled == enabled) {
            return this;
        }
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, enabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, voiceProfile);
    }

    public CompanionProfile withFbxModel(String newFbxModel) {
        String norm = normalizeFbxModel(newFbxModel);
        if (this.fbxModel.equals(norm)) {
            return this;
        }
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, norm, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, voiceProfile);
    }

    public CompanionProfile withFbxPose(String newFbxPose) {
        String norm = normalizeFbxPose(newFbxPose);
        if (this.fbxPose.equals(norm)) {
            return this;
        }
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, norm, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, voiceProfile);
    }

    public CompanionProfile withFbxMenuJson(String newFbxMenuJson) {
        String norm = normalizeFbxMenuJson(newFbxMenuJson);
        if (this.fbxMenuJson.equals(norm)) {
            return this;
        }
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, norm, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, voiceProfile);
    }

    public CompanionProfile withFbxGoGoLocoJson(String newFbxGoGoLocoJson) {
        String norm = normalizeFbxGoGoLocoJson(newFbxGoGoLocoJson);
        if (this.fbxGoGoLocoJson.equals(norm)) {
            return this;
        }
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, norm,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, voiceProfile);
    }

    public CompanionProfile withGoGoLoco(GoGoLocoState state) {
        GoGoLocoState safe = state != null ? state : GoGoLocoState.DEFAULT;
        return withFbxGoGoLocoJson(safe.toJsonString());
    }

    public CompanionProfile withGoGoLoco(float heightOffset, boolean poseLock, boolean autoStand) {
        return withGoGoLoco(new GoGoLocoState(heightOffset, poseLock, autoStand));
    }

    public CompanionProfile withAutoEmotes(boolean enabled) {
        if (this.autoEmotes == enabled) {
            return this;
        }
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                enabled, autoIdlePose, idleDelaySec, favoriteOutfits, voiceProfile);
    }

    public CompanionProfile withAutoIdlePose(boolean enabled) {
        if (this.autoIdlePose == enabled) {
            return this;
        }
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, enabled, idleDelaySec, favoriteOutfits, voiceProfile);
    }

    public CompanionProfile withIdleDelaySec(int delaySec) {
        int clamped = clampIdleDelaySec(delaySec);
        if (this.idleDelaySec == clamped) {
            return this;
        }
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, clamped, favoriteOutfits, voiceProfile);
    }

    public CompanionProfile withFavoriteOutfits(Map<String, String> outfits) {
        Map<String, String> norm = normalizeFavoriteOutfits(outfits);
        if (this.favoriteOutfits.equals(norm)) {
            return this;
        }
        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, norm, voiceProfile);
    }

    public CompanionProfile withFavoriteOutfit(String slot, String snapshotJson) {
        String normSlot = normalizeFavoriteSlot(slot);
        String normSnap = normalizeFavoriteSnapshotJson(snapshotJson);
        if (normSlot.isEmpty() || normSnap.isEmpty()) {
            return this;
        }
        Map<String, String> next = new LinkedHashMap<>(favoriteOutfits);
        if (!next.containsKey(normSlot) && next.size() >= MAX_FAVORITE_OUTFITS) {
            return this;
        }
        next.put(normSlot, normSnap);
        return withFavoriteOutfits(next);
    }

    public CompanionProfile withoutFavoriteOutfit(String slot) {
        String normSlot = normalizeFavoriteSlot(slot);
        if (normSlot.isEmpty() || !favoriteOutfits.containsKey(normSlot)) {
            return this;
        }
        Map<String, String> next = new LinkedHashMap<>(favoriteOutfits);
        next.remove(normSlot);
        return withFavoriteOutfits(next);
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
        obj.addProperty("autoEmotes", autoEmotes);
        obj.addProperty("autoIdlePose", autoIdlePose);
        obj.addProperty("idleDelaySec", idleDelaySec);
        obj.addProperty("favoriteOutfitsJson", favoriteOutfitsJson());
        JsonObject favObj = new JsonObject();
        for (Map.Entry<String, String> entry : favoriteOutfits.entrySet()) {
            favObj.addProperty(entry.getKey(), entry.getValue());
        }
        obj.add("favoriteOutfits", favObj);
        VoiceProfile vp = voiceProfile != null ? voiceProfile : VoiceProfile.DEFAULT;
        obj.addProperty("voiceProfileJson", vp.toJsonString());
        obj.add("voiceProfile", vp.toJson());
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

        boolean autoEmotes = obj.has("autoEmotes")
                ? JsonUtil.getBool(obj, "autoEmotes", base.autoEmotes())
                : JsonUtil.getBool(obj, "auto_emotes", base.autoEmotes());
        boolean autoIdlePose = obj.has("autoIdlePose")
                ? JsonUtil.getBool(obj, "autoIdlePose", base.autoIdlePose())
                : JsonUtil.getBool(obj, "auto_idle_pose", base.autoIdlePose());
        int idleDelaySec = obj.has("idleDelaySec")
                ? JsonUtil.getInt(obj, "idleDelaySec", base.idleDelaySec())
                : JsonUtil.getInt(obj, "idle_delay_sec", base.idleDelaySec());

        Map<String, String> favoriteOutfits = base.favoriteOutfits();
        if (obj.has("favoriteOutfits") && obj.get("favoriteOutfits").isJsonObject()) {
            favoriteOutfits = parseFavoriteOutfitsJson(obj.getAsJsonObject("favoriteOutfits"));
        } else if (obj.has("favorite_outfits") && obj.get("favorite_outfits").isJsonObject()) {
            favoriteOutfits = parseFavoriteOutfitsJson(obj.getAsJsonObject("favorite_outfits"));
        } else if (obj.has("favoriteOutfitsJson") && obj.get("favoriteOutfitsJson").isJsonPrimitive()) {
            favoriteOutfits = parseFavoriteOutfitsJson(JsonUtil.getString(obj, "favoriteOutfitsJson", EMPTY_FAVORITE_OUTFITS_JSON));
        }

        VoiceProfile voiceProfile = base.voiceProfile();
        if (obj.has("voiceProfile") && obj.get("voiceProfile").isJsonObject()) {
            voiceProfile = VoiceProfile.mergeFromJson(voiceProfile, obj.getAsJsonObject("voiceProfile"));
        } else if (obj.has("voice_profile") && obj.get("voice_profile").isJsonObject()) {
            voiceProfile = VoiceProfile.mergeFromJson(voiceProfile, obj.getAsJsonObject("voice_profile"));
        } else if (obj.has("voiceProfileJson") && obj.get("voiceProfileJson").isJsonPrimitive()) {
            voiceProfile = VoiceProfile.parse(JsonUtil.getString(obj, "voiceProfileJson", DEFAULT_VOICE_PROFILE_JSON));
        }

        return new CompanionProfile(id, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, voiceProfile);
    }

    private static String sanitizeText(String raw, String fallback, int maxLen) {
        if (raw == null || raw.isEmpty()) {
            return fallback;
        }
        int len = raw.length();
        boolean needsTrim = raw.charAt(0) <= ' ' || raw.charAt(len - 1) <= ' ';
        String trimmed = needsTrim ? raw.trim() : raw;
        if (trimmed.isEmpty()) {
            return fallback;
        }
        return trimmed.length() > maxLen ? trimmed.substring(0, maxLen) : trimmed;
    }

    /**
     * Fast zero-substring UUID parser for canonical 36-char UUID strings, falling back to
     * {@link UUID#fromString(String)} for non-canonical valid inputs. Returns {@code null} if invalid.
     */
    public static UUID parseUuidFast(String raw) {
        if (raw == null || raw.isEmpty()) {
            return null;
        }
        int start = 0;
        int end = raw.length();
        while (start < end && raw.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && raw.charAt(end - 1) <= ' ') {
            end--;
        }
        int len = end - start;
        if (len == 0) {
            return null;
        }
        if (len == 36
                && raw.charAt(start + 8) == '-'
                && raw.charAt(start + 13) == '-'
                && raw.charAt(start + 18) == '-'
                && raw.charAt(start + 23) == '-') {
            long p1 = parseHexLong(raw, start, start + 8);
            long p2 = parseHexLong(raw, start + 9, start + 13);
            long p3 = parseHexLong(raw, start + 14, start + 18);
            long p4 = parseHexLong(raw, start + 19, start + 23);
            long p5 = parseHexLong(raw, start + 24, start + 36);
            if ((p1 | p2 | p3 | p4 | p5) >= 0L) {
                long msb = (p1 << 32) | (p2 << 16) | p3;
                long lsb = (p4 << 48) | p5;
                return new UUID(msb, lsb);
            }
            return null;
        }
        try {
            return UUID.fromString(start == 0 && end == raw.length() ? raw : raw.substring(start, end));
        } catch (IllegalArgumentException e) {
            return null;
        }
    }

    /**
     * Zero-allocation case-insensitive comparison between a raw UUID string and a {@link UUID}.
     */
    public static boolean uuidEqualsString(String raw, UUID uuid) {
        if (uuid == null || raw == null || raw.isEmpty()) {
            return false;
        }
        int start = 0;
        int end = raw.length();
        while (start < end && raw.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && raw.charAt(end - 1) <= ' ') {
            end--;
        }
        int len = end - start;
        if (len == 36
                && raw.charAt(start + 8) == '-'
                && raw.charAt(start + 13) == '-'
                && raw.charAt(start + 18) == '-'
                && raw.charAt(start + 23) == '-') {
            long p1 = parseHexLong(raw, start, start + 8);
            long p2 = parseHexLong(raw, start + 9, start + 13);
            long p3 = parseHexLong(raw, start + 14, start + 18);
            if ((p1 | p2 | p3) < 0L) {
                return false;
            }
            long msb = (p1 << 32) | (p2 << 16) | p3;
            if (msb != uuid.getMostSignificantBits()) {
                return false;
            }
            long p4 = parseHexLong(raw, start + 19, start + 23);
            long p5 = parseHexLong(raw, start + 24, start + 36);
            if ((p4 | p5) < 0L) {
                return false;
            }
            long lsb = (p4 << 48) | p5;
            return lsb == uuid.getLeastSignificantBits();
        }
        UUID parsed = parseUuidFast(raw);
        return uuid.equals(parsed);
    }

    private static long parseHexLong(String s, int start, int end) {
        long val = 0L;
        for (int i = start; i < end; i++) {
            char c = s.charAt(i);
            int d;
            if (c >= '0' && c <= '9') {
                d = c - '0';
            } else if (c >= 'a' && c <= 'f') {
                d = c - 'a' + 10;
            } else if (c >= 'A' && c <= 'F') {
                d = c - 'A' + 10;
            } else {
                return -1L;
            }
            val = (val << 4) | d;
        }
        return val;
    }

    private static boolean isCleanLowerSlug(String s, char extra1, char extra2) {
        int len = s.length();
        if (len == 0) {
            return false;
        }
        for (int i = 0; i < len; i++) {
            char ch = s.charAt(i);
            if (!((ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9') || ch == extra1 || ch == extra2)) {
                return false;
            }
        }
        return true;
    }

    private static boolean isAllPrintableAsciiOrUnicode(String s) {
        for (int i = 0; i < s.length(); i++) {
            char ch = s.charAt(i);
            if (ch < 0x20 || ch == 0x7F) {
                return false;
            }
        }
        return true;
    }

    private static boolean isSimpleJsonAscii(String s) {
        for (int i = 0; i < s.length(); i++) {
            char ch = s.charAt(i);
            if (ch < 0x20 || ch > 0x7E || ch == '"' || ch == '\\'
                    || ch == '<' || ch == '>' || ch == '&' || ch == '=' || ch == '\'') {
                return false;
            }
        }
        return true;
    }

    public static Optional<UUID> parseOwnerUuid(String raw) {
        return Optional.ofNullable(parseUuidFast(raw));
    }

    public Optional<UUID> ownerUuidParsed() {
        return parseOwnerUuid(ownerUuid);
    }

    public boolean isOwnedBy(UUID uuid) {
        return uuidEqualsString(ownerUuid, uuid);
    }
}
