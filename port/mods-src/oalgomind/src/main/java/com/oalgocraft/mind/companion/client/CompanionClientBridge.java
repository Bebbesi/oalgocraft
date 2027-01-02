package com.oalgocraft.mind.companion.client;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.net.CompanionPayloads;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.resources.Identifier;

/**
 * Client-only bridge holding synced companion roster/voice state and callback hooks wired by
 * {@code om-bridge} networking without introducing circular compile dependencies.
 */
public final class CompanionClientBridge {
    public static final String[] PRESET_IDS = {
            "antigravity", "kaira", "engineer", "sentinel", "builder", "scout"
    };
    public static final String[] AI_MODES = {
            "hybrid", "external", "local"
    };

    private static final Identifier TEX_ANTIGRAVITY =
            Identifier.fromNamespaceAndPath("oalgomind", "textures/entity/companion/antigravity.png");
    private static final Identifier TEX_KAIRA =
            Identifier.fromNamespaceAndPath("oalgomind", "textures/entity/companion/kaira.png");
    private static final Identifier TEX_ENGINEER =
            Identifier.fromNamespaceAndPath("oalgomind", "textures/entity/companion/engineer.png");
    private static final Identifier TEX_SENTINEL =
            Identifier.fromNamespaceAndPath("oalgomind", "textures/entity/companion/sentinel.png");
    private static final Identifier TEX_BUILDER =
            Identifier.fromNamespaceAndPath("oalgomind", "textures/entity/companion/builder.png");
    private static final Identifier TEX_SCOUT =
            Identifier.fromNamespaceAndPath("oalgomind", "textures/entity/companion/scout.png");

    private static final RosterSnapshot EMPTY_SNAPSHOT = new RosterSnapshot(List.of(), Map.of());

    private static final AtomicReference<CompanionClientHooks> HOOKS = new AtomicReference<>();
    private static final AtomicReference<RosterSnapshot> ROSTER_SNAPSHOT = new AtomicReference<>(EMPTY_SNAPSHOT);
    private static final AtomicReference<VoiceStatus> VOICE_STATUS = new AtomicReference<>(VoiceStatus.DEFAULT);
    private static final AtomicReference<String> LAST_FEEDBACK = new AtomicReference<>("");
    private static final AtomicBoolean HUD_VISIBLE = new AtomicBoolean(true);
    private static final AtomicBoolean PTT_ACTIVE = new AtomicBoolean(false);
    private static final AtomicLong LAST_SYNC_MS = new AtomicLong(0L);
    private static final ConcurrentHashMap<String, String> SYNCED_CATALOG_JSON_BY_MODEL =
            new ConcurrentHashMap<>();

    private record RosterSnapshot(
            List<CompanionRosterEntry> entries,
            Map<String, CompanionRosterEntry> byKeyLower
    ) {
    }

    private CompanionClientBridge() {
    }

    /** Callback contract plugged in by {@code om-bridge} on the client side. */
    public interface CompanionClientHooks {
        void sendAction(JsonObject action);

        void publishLocalEvent(String topic, JsonObject payload);

        default void requestRosterRefresh() {
        }

        default void sendFbxCatalogSync(String modelKey, String catalogJson) {
        }
    }

    /** Immutable client-side snapshot of one active AI companion synced from the server. */
    public record CompanionRosterEntry(
            String uuid,
            String name,
            String role,
            String skinId,
            boolean slim,
            String aiMode,
            String statusText,
            String activeTask,
            float health,
            float maxHealth,
            int foodLevel,
            double distance,
            double x,
            double y,
            double z,
            float yaw,
            float pitch,
            String dimension,
            boolean speaking,
            boolean voiceHearing,
            String lastMessage,
            String ownerName,
            String fbxModel,
            String fbxPose,
            String fbxMenuJson,
            String fbxGoGoLocoJson,
            String voiceProfileJson
    ) {
        /** Backward-compatible 22-argument constructor. */
        public CompanionRosterEntry(
                String uuid,
                String name,
                String role,
                String skinId,
                boolean slim,
                String aiMode,
                String statusText,
                String activeTask,
                float health,
                float maxHealth,
                int foodLevel,
                double distance,
                double x,
                double y,
                double z,
                float yaw,
                float pitch,
                String dimension,
                boolean speaking,
                boolean voiceHearing,
                String lastMessage,
                String ownerName
        ) {
            this(uuid, name, role, skinId, slim, aiMode, statusText, activeTask,
                    health, maxHealth, foodLevel, distance, x, y, z, yaw, pitch, dimension,
                    speaking, voiceHearing, lastMessage, ownerName, "", "", "{}",
                    CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON, CompanionProfile.DEFAULT_VOICE_PROFILE_JSON);
        }

        /** Backward-compatible 25-argument constructor. */
        public CompanionRosterEntry(
                String uuid,
                String name,
                String role,
                String skinId,
                boolean slim,
                String aiMode,
                String statusText,
                String activeTask,
                float health,
                float maxHealth,
                int foodLevel,
                double distance,
                double x,
                double y,
                double z,
                float yaw,
                float pitch,
                String dimension,
                boolean speaking,
                boolean voiceHearing,
                String lastMessage,
                String ownerName,
                String fbxModel,
                String fbxPose,
                String fbxMenuJson
        ) {
            this(uuid, name, role, skinId, slim, aiMode, statusText, activeTask,
                    health, maxHealth, foodLevel, distance, x, y, z, yaw, pitch, dimension,
                    speaking, voiceHearing, lastMessage, ownerName, fbxModel, fbxPose, fbxMenuJson,
                    CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON, CompanionProfile.DEFAULT_VOICE_PROFILE_JSON);
        }

        /** Backward-compatible 26-argument constructor. */
        public CompanionRosterEntry(
                String uuid,
                String name,
                String role,
                String skinId,
                boolean slim,
                String aiMode,
                String statusText,
                String activeTask,
                float health,
                float maxHealth,
                int foodLevel,
                double distance,
                double x,
                double y,
                double z,
                float yaw,
                float pitch,
                String dimension,
                boolean speaking,
                boolean voiceHearing,
                String lastMessage,
                String ownerName,
                String fbxModel,
                String fbxPose,
                String fbxMenuJson,
                String fbxGoGoLocoJson
        ) {
            this(uuid, name, role, skinId, slim, aiMode, statusText, activeTask,
                    health, maxHealth, foodLevel, distance, x, y, z, yaw, pitch, dimension,
                    speaking, voiceHearing, lastMessage, ownerName, fbxModel, fbxPose, fbxMenuJson,
                    fbxGoGoLocoJson, CompanionProfile.DEFAULT_VOICE_PROFILE_JSON);
        }

        public CompanionProfile.GoGoLocoState goGoLocoState() {
            return CompanionProfile.GoGoLocoState.parse(fbxGoGoLocoJson);
        }

        public CompanionProfile.VoiceProfile voiceProfile() {
            return CompanionProfile.VoiceProfile.parse(voiceProfileJson);
        }

        public static CompanionRosterEntry fromJson(JsonObject o) {
            if (o == null) {
                return null;
            }
            String uuid = str(o, "uuid", "");
            String name = str(o, "name", "Companion");
            String role = str(o, "role", "assistant");
            String skinId = normalizeSkinId(str(o, "skinId", str(o, "skin", "antigravity")));
            boolean slim = bool(o, "slim", isDefaultSlim(skinId));
            String aiMode = normalizeAiMode(str(o, "aiMode", "hybrid"));
            String statusText = str(o, "statusText", str(o, "status", "idle"));
            String activeTask = str(o, "activeTask", str(o, "task", ""));
            float health = (float) dbl(o, "health", dbl(o, "hp", 20.0));
            float maxHealth = Math.max(1.0f, (float) dbl(o, "maxHealth", dbl(o, "maxHp", 20.0)));
            int foodLevel = Math.max(0, Math.min(20, integer(o, "foodLevel", integer(o, "food", 20))));
            double distance = dbl(o, "distance", -1.0);
            double x = dbl(o, "x", 0.0);
            double y = dbl(o, "y", 0.0);
            double z = dbl(o, "z", 0.0);
            if (o.has("pos") && o.get("pos").isJsonObject()) {
                JsonObject pos = o.getAsJsonObject("pos");
                x = dbl(pos, "x", x);
                y = dbl(pos, "y", y);
                z = dbl(pos, "z", z);
            }
            float yaw = (float) dbl(o, "yaw", 0.0);
            float pitch = (float) dbl(o, "pitch", 0.0);
            String dimension = str(o, "dimension", "");
            boolean speaking = bool(o, "speaking", false);
            boolean voiceHearing = bool(o, "voiceHearing", bool(o, "hearing", false));
            String lastMessage = str(o, "lastMessage", "");
            String ownerName = str(o, "ownerName", str(o, "owner", ""));
            String fbxModel = str(o, "fbxModel", "");
            String fbxPose = str(o, "fbxPose", "");
            String fbxMenuJson = str(o, "fbxMenuJson", "{}");
            String fbxGoGoLocoJson = CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON;
            if (o.has("fbxGoGoLocoJson") && o.get("fbxGoGoLocoJson").isJsonPrimitive()) {
                fbxGoGoLocoJson = CompanionProfile.normalizeFbxGoGoLocoJson(str(o, "fbxGoGoLocoJson", fbxGoGoLocoJson));
            } else if (o.has("fbxGoGoLoco") && o.get("fbxGoGoLoco").isJsonObject()) {
                fbxGoGoLocoJson = CompanionProfile.GoGoLocoState.fromJson(o.getAsJsonObject("fbxGoGoLoco")).toJsonString();
            }
            String voiceProfileJson = CompanionProfile.DEFAULT_VOICE_PROFILE_JSON;
            if (o.has("voiceProfileJson") && o.get("voiceProfileJson").isJsonPrimitive()) {
                voiceProfileJson = CompanionProfile.VoiceProfile.parse(
                        str(o, "voiceProfileJson", voiceProfileJson)).toJsonString();
            } else if (o.has("voiceProfile") && o.get("voiceProfile").isJsonObject()) {
                voiceProfileJson = CompanionProfile.VoiceProfile.fromJson(
                        o.getAsJsonObject("voiceProfile")).toJsonString();
            }
            return new CompanionRosterEntry(
                    uuid, name, role, skinId, slim, aiMode, statusText, activeTask,
                    health, maxHealth, foodLevel, distance, x, y, z, yaw, pitch, dimension,
                    speaking, voiceHearing, lastMessage, ownerName, fbxModel, fbxPose, fbxMenuJson,
                    fbxGoGoLocoJson, voiceProfileJson
            );
        }
    }

    /** Immutable client-side summary of companion voice state. */
    public record VoiceStatus(
            boolean available,
            boolean hearingEnabled,
            boolean mutedByMe,
            boolean anyoneSpeaking,
            String activeSpeaker,
            String lastHeardSnippet
    ) {
        public static final VoiceStatus DEFAULT = new VoiceStatus(false, true, false, false, "", "");

        public static VoiceStatus fromJson(JsonObject o) {
            if (o == null) {
                return DEFAULT;
            }
            boolean available = bool(o, "available", bool(o, "svcAvailable", bool(o, "voicechatAvailable", false)));
            boolean hearingEnabled = bool(o, "hearingEnabled", bool(o, "listening", true));
            boolean mutedByMe = bool(o, "mutedByMe", bool(o, "muted", false));
            boolean anyoneSpeaking = bool(o, "anyoneSpeaking", bool(o, "speaking", false));
            String activeSpeaker = str(o, "activeSpeaker", "");
            String lastHeard = str(o, "lastHeardSnippet", str(o, "lastHeard", ""));
            return new VoiceStatus(available, hearingEnabled, mutedByMe, anyoneSpeaking, activeSpeaker, lastHeard);
        }
    }

    public static void setHooks(CompanionClientHooks hooks) {
        HOOKS.set(hooks);
    }

    public static void clearHooks() {
        HOOKS.set(null);
    }

    public static CompanionClientHooks hooks() {
        return HOOKS.get();
    }

    public static List<CompanionRosterEntry> getRoster() {
        return ROSTER_SNAPSHOT.get().entries();
    }

    public static Optional<CompanionRosterEntry> findByNameOrUuid(String query) {
        if (query == null || query.isEmpty()) {
            return Optional.empty();
        }
        String needle = hasEdgeWhitespace(query) ? query.trim() : query;
        if (needle.isEmpty()) {
            return Optional.empty();
        }
        RosterSnapshot snap = ROSTER_SNAPSHOT.get();
        List<CompanionRosterEntry> entries = snap.entries();
        int n = entries.size();
        if (n == 0) {
            return Optional.empty();
        }
        if (n <= 4) {
            for (int i = 0; i < n; i++) {
                CompanionRosterEntry entry = entries.get(i);
                if (entry.uuid().equalsIgnoreCase(needle) || entry.name().equalsIgnoreCase(needle)) {
                    return Optional.of(entry);
                }
            }
            return Optional.empty();
        }
        CompanionRosterEntry hit = snap.byKeyLower().get(needle.toLowerCase(Locale.ROOT));
        return Optional.ofNullable(hit);
    }

    public static VoiceStatus getVoiceStatus() {
        return VOICE_STATUS.get();
    }

    public static long lastSyncMs() {
        return LAST_SYNC_MS.get();
    }

    public static void updateRoster(List<CompanionRosterEntry> entries) {
        RosterSnapshot current = ROSTER_SNAPSHOT.get();
        if (entries == null || entries.isEmpty()) {
            if (!current.entries().isEmpty()) {
                ROSTER_SNAPSHOT.set(EMPTY_SNAPSHOT);
            }
        } else {
            List<CompanionRosterEntry> copy = List.copyOf(entries);
            if (!copy.equals(current.entries())) {
                Map<String, CompanionRosterEntry> index = Map.of();
                if (copy.size() > 4) {
                    Map<String, CompanionRosterEntry> map = new HashMap<>(copy.size() * 4);
                    for (int i = 0, n = copy.size(); i < n; i++) {
                        CompanionRosterEntry e = copy.get(i);
                        if (!e.uuid().isEmpty()) {
                            map.putIfAbsent(e.uuid().toLowerCase(Locale.ROOT), e);
                        }
                        if (!e.name().isEmpty()) {
                            map.putIfAbsent(e.name().toLowerCase(Locale.ROOT), e);
                        }
                    }
                    index = Map.copyOf(map);
                }
                ROSTER_SNAPSHOT.set(new RosterSnapshot(copy, index));
            }
        }
        LAST_SYNC_MS.set(System.currentTimeMillis());
    }

    public static void setVoiceStatus(VoiceStatus status) {
        VoiceStatus next = status != null ? status : VoiceStatus.DEFAULT;
        if (!next.equals(VOICE_STATUS.get())) {
            VOICE_STATUS.set(next);
        }
        LAST_SYNC_MS.set(System.currentTimeMillis());
    }

    /**
     * Parses raw JSON payloads received from {@code CompanionRosterS2CPayload}.
     * Tolerates either a JSON array or an object wrapping {@code companions}/{@code roster}.
     */
    public static void updateFromJson(String rosterJson, String voiceStatusJson) {
        if (rosterJson != null && !rosterJson.isBlank()) {
            try {
                JsonElement root = JsonParser.parseString(rosterJson);
                JsonArray arr = null;
                if (root.isJsonArray()) {
                    arr = root.getAsJsonArray();
                } else if (root.isJsonObject()) {
                    JsonObject obj = root.getAsJsonObject();
                    if (obj.has("companions") && obj.get("companions").isJsonArray()) {
                        arr = obj.getAsJsonArray("companions");
                    } else if (obj.has("roster") && obj.get("roster").isJsonArray()) {
                        arr = obj.getAsJsonArray("roster");
                    }
                }
                List<CompanionRosterEntry> parsed = new ArrayList<>();
                if (arr != null) {
                    for (JsonElement el : arr) {
                        if (el != null && el.isJsonObject()) {
                            CompanionRosterEntry entry = CompanionRosterEntry.fromJson(el.getAsJsonObject());
                            if (entry != null) {
                                parsed.add(entry);
                            }
                        }
                    }
                }
                updateRoster(parsed);
                for (CompanionRosterEntry entry : parsed) {
                    if (entry != null && entry.fbxModel() != null && !entry.fbxModel().isBlank()) {
                        ensureFbxCatalogSynced(entry.fbxModel());
                    }
                }
            } catch (Throwable ignored) {
                // Ignore malformed sync packets safely on client
            }
        }
        if (voiceStatusJson != null && !voiceStatusJson.isBlank()) {
            try {
                JsonElement root = JsonParser.parseString(voiceStatusJson);
                if (root.isJsonObject()) {
                    setVoiceStatus(VoiceStatus.fromJson(root.getAsJsonObject()));
                }
            } catch (Throwable ignored) {
            }
        }
    }

    public static void sendAction(JsonObject action) {
        if (action == null) {
            return;
        }
        CompanionClientHooks h = HOOKS.get();
        if (h != null) {
            h.sendAction(action);
        } else {
            setLastFeedback("Bridge offline");
        }
    }

    public static void publishLocalEvent(String topic, JsonObject payload) {
        CompanionClientHooks h = HOOKS.get();
        if (h != null) {
            h.publishLocalEvent(topic, payload != null ? payload : new JsonObject());
        }
    }

    public static void requestRosterRefresh() {
        CompanionClientHooks h = HOOKS.get();
        if (h != null) {
            h.requestRosterRefresh();
        }
    }

    /**
     * Sends a compact, sanitized C2S catalog summary ({@code <= 32 KiB}) for {@code modelKey} once
     * per client session so dedicated servers without local {@code config/fbxskins/<model>/} files
     * still know every Outfit Set, toggle, slider, expression, and exclusive group.
     */
    public static boolean ensureFbxCatalogSynced(String modelKey) {
        String norm = CompanionProfile.normalizeFbxModel(modelKey);
        if (norm.isEmpty() || CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(norm)) {
            return false;
        }
        String cacheKey = norm.toLowerCase(Locale.ROOT);
        if (SYNCED_CATALOG_JSON_BY_MODEL.containsKey(cacheKey)) {
            return false;
        }
        CompanionClientHooks h = HOOKS.get();
        if (h == null) {
            return false;
        }
        FbxModelCatalogReader.ModelCatalog catalog = FbxModelCatalogReader.loadCatalog(norm);
        if (catalog.isEmpty()) {
            String rawMenuArray = FbxCompanionBridge.getMenuCatalogJson(norm);
            if (rawMenuArray != null && !rawMenuArray.isBlank() && !"[]".equals(rawMenuArray.trim())) {
                catalog = FbxModelCatalogReader.parseCatalog(norm, "{\"menu\":" + rawMenuArray + "}", null);
            }
        }
        if (catalog.isEmpty()) {
            if (SYNCED_CATALOG_JSON_BY_MODEL.size() < 128) {
                SYNCED_CATALOG_JSON_BY_MODEL.put(cacheKey, "");
            }
            return false;
        }
        String compact = FbxModelCatalogReader.buildCompactSyncJson(catalog);
        if (compact.isEmpty()
                || compact.getBytes(java.nio.charset.StandardCharsets.UTF_8).length
                        > CompanionPayloads.MAX_CATALOG_JSON_BYTES) {
            return false;
        }
        if (SYNCED_CATALOG_JSON_BY_MODEL.size() >= 128) {
            SYNCED_CATALOG_JSON_BY_MODEL.clear();
        }
        SYNCED_CATALOG_JSON_BY_MODEL.put(cacheKey, compact);
        h.sendFbxCatalogSync(norm, compact);
        return true;
    }

    public static boolean isHudVisible() {
        return HUD_VISIBLE.get();
    }

    public static void setHudVisible(boolean visible) {
        HUD_VISIBLE.set(visible);
    }

    public static boolean toggleHudVisible() {
        while (true) {
            boolean cur = HUD_VISIBLE.get();
            if (HUD_VISIBLE.compareAndSet(cur, !cur)) {
                return !cur;
            }
        }
    }

    public static boolean isPttActive() {
        return PTT_ACTIVE.get();
    }

    public static void setPttActive(boolean active) {
        PTT_ACTIVE.set(active);
    }

    public static String getLastFeedback() {
        return LAST_FEEDBACK.get();
    }

    public static void setLastFeedback(String feedback) {
        LAST_FEEDBACK.set(feedback != null ? feedback : "");
    }

    public static void reset() {
        ROSTER_SNAPSHOT.set(EMPTY_SNAPSHOT);
        VOICE_STATUS.set(VoiceStatus.DEFAULT);
        LAST_FEEDBACK.set("");
        PTT_ACTIVE.set(false);
        LAST_SYNC_MS.set(0L);
        SYNCED_CATALOG_JSON_BY_MODEL.clear();
        CompanionHudOverlay.resetCache();
        FbxCompanionBridge.clearClientCaches();
    }

    public static void sendSimpleAction(String actionName, String targetName) {
        JsonObject o = new JsonObject();
        o.addProperty("action", actionName);
        if (targetName != null && !targetName.isBlank()) {
            o.addProperty("name", targetName.trim());
        }
        sendAction(o);
    }

    public static void sendSummon(String preset, String customName, String skinId, String aiMode) {
        sendSummon(preset, customName, skinId, aiMode, "");
    }

    public static void sendSummon(
            String preset,
            String customName,
            String skinId,
            String aiMode,
            String fbxModel
    ) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.spawn");
        o.addProperty("preset", normalizeSkinId(preset));
        if (customName != null && !customName.isBlank()) {
            o.addProperty("name", customName.trim());
        }
        String normSkin = normalizeSkinId(skinId);
        o.addProperty("skinId", normSkin);
        o.addProperty("slim", isDefaultSlim(normSkin));
        o.addProperty("aiMode", normalizeAiMode(aiMode));
        if (fbxModel != null && !fbxModel.isBlank()) {
            o.addProperty("fbxModel", fbxModel.trim());
            ensureFbxCatalogSynced(fbxModel);
        }
        sendAction(o);
    }

    public static void sendSetAvatar(String targetName, String modelKey) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.set_avatar");
        if (targetName != null && !targetName.isBlank()) {
            o.addProperty("name", targetName.trim());
        }
        o.addProperty("model", modelKey != null ? modelKey.trim() : "none");
        if (modelKey != null && !modelKey.isBlank()) {
            ensureFbxCatalogSynced(modelKey);
        }
        sendAction(o);
    }

    public static void sendSetOutfit(String targetName, String togglePath, float value) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.set_outfit");
        if (targetName != null && !targetName.isBlank()) {
            o.addProperty("name", targetName.trim());
        }
        o.addProperty("path", togglePath != null ? togglePath.trim() : "");
        o.addProperty("value", value);
        sendAction(o);
    }

    public static void sendApplyOutfitSet(String targetName, String presetPath) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.apply_outfit_set");
        if (targetName != null && !targetName.isBlank()) {
            o.addProperty("name", targetName.trim());
        }
        o.addProperty("preset", presetPath != null ? presetPath.trim() : "");
        sendAction(o);
    }

    public static void sendResetOutfit(String targetName) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.reset_outfit");
        if (targetName != null && !targetName.isBlank()) {
            o.addProperty("name", targetName.trim());
        }
        sendAction(o);
    }

    public static void sendSetPose(String targetName, String poseName) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.set_pose");
        if (targetName != null && !targetName.isBlank()) {
            o.addProperty("name", targetName.trim());
        }
        o.addProperty("pose", poseName != null ? poseName.trim() : "none");
        sendAction(o);
    }

    public static void sendPlayAnimation(String targetName, String animId) {
        sendPlayAnimation(targetName, animId, null, null);
    }

    public static void sendPlayAnimation(String targetName, String animId, Float speed, Boolean loop) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.play_animation");
        if (targetName != null && !targetName.isBlank()) {
            o.addProperty("name", targetName.trim());
        }
        String clip = (animId == null || animId.isBlank()) ? "auto" : animId.trim();
        o.addProperty("animation", clip);
        if (speed != null && Float.isFinite(speed)) {
            o.addProperty("speed", speed);
        }
        if (loop != null) {
            o.addProperty("loop", loop);
        }
        sendAction(o);
    }

    public static void sendStopAnimation(String targetName) {
        sendPlayAnimation(targetName, "auto", null, null);
    }

    public static void sendDance(String targetName, String style) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.dance");
        if (targetName != null && !targetName.isBlank()) {
            o.addProperty("name", targetName.trim());
        }
        if (style != null && !style.isBlank()) {
            o.addProperty("style", style.trim());
        }
        sendAction(o);
    }

    public static void sendHug(String targetName, String style) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.hug");
        if (targetName != null && !targetName.isBlank()) {
            o.addProperty("name", targetName.trim());
        }
        if (style != null && !style.isBlank()) {
            o.addProperty("style", style.trim());
        }
        sendAction(o);
    }

    public static void sendCaress(String targetName, String style) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.caress");
        if (targetName != null && !targetName.isBlank()) {
            o.addProperty("name", targetName.trim());
        }
        if (style != null && !style.isBlank()) {
            o.addProperty("style", style.trim());
        }
        sendAction(o);
    }

    public static void sendSetGoGoLoco(
            String targetName,
            String poseName,
            float heightOffset,
            boolean poseLock,
            boolean autoStand
    ) {
        float clampedHeight = CompanionProfile.clampGoGoLocoHeightOffset(heightOffset);
        String safePose = (poseName == null || poseName.isBlank()) ? "none" : poseName.trim();
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.set_gogoloco");
        if (targetName != null && !targetName.isBlank()) {
            o.addProperty("name", targetName.trim());
        }
        o.addProperty("pose", safePose);
        o.addProperty("heightOffset", clampedHeight);
        o.addProperty("height_offset", clampedHeight);
        o.addProperty("poseLock", poseLock);
        o.addProperty("pose_lock", poseLock);
        o.addProperty("autoStand", autoStand);
        o.addProperty("auto_stand", autoStand);
        sendAction(o);
    }

    /**
     * Parses a canonical GoGoLoco callback JSON string emitted by FBXCraft's companion radial wheel
     * ({@code {"pose":...,"heightOffset":...,"poseLock":...,"autoStand":...}}) and forwards it to
     * {@link #sendSetGoGoLoco(String, String, float, boolean, boolean)}.
     */
    public static void sendSetGoGoLocoFromJson(
            String targetName,
            String goGoLocoJson,
            boolean fallbackAutoStand
    ) {
        String pose = "none";
        float heightOffset = CompanionProfile.DEFAULT_GOGOLOCO_HEIGHT_OFFSET;
        boolean poseLock = CompanionProfile.DEFAULT_GOGOLOCO_POSE_LOCK;
        boolean autoStand = fallbackAutoStand;

        if (goGoLocoJson != null && !goGoLocoJson.isBlank()) {
            try {
                JsonElement root = JsonParser.parseString(goGoLocoJson);
                if (root.isJsonObject()) {
                    JsonObject o = root.getAsJsonObject();
                    String rawPose = str(o, "pose", "");
                    String normPose = CompanionProfile.normalizeFbxPose(rawPose);
                    pose = normPose.isEmpty() ? "none" : normPose;
                    heightOffset = (float) dbl(o, "heightOffset", dbl(o, "height_offset", heightOffset));
                    poseLock = bool(o, "poseLock", bool(o, "pose_lock", poseLock));
                    if (o.has("autoStand") || o.has("auto_stand")) {
                        autoStand = bool(o, "autoStand", bool(o, "auto_stand", fallbackAutoStand));
                    }
                }
            } catch (Throwable ignored) {
                // Fall back to safe defaults on malformed callback JSON.
            }
        }
        sendSetGoGoLoco(targetName, pose, heightOffset, poseLock, autoStand);
    }

    public static void sendDismiss(String targetNameOrAll) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.dismiss");
        o.addProperty("name", (targetNameOrAll == null || targetNameOrAll.isBlank()) ? "all" : targetNameOrAll.trim());
        sendAction(o);
    }

    public static void sendMode(String targetName, String aiMode) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.mode");
        if (targetName != null && !targetName.isBlank()) {
            o.addProperty("name", targetName.trim());
        }
        o.addProperty("aiMode", normalizeAiMode(aiMode));
        sendAction(o);
    }

    public static void sendOrder(String targetName, String text) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.order");
        if (targetName != null && !targetName.isBlank()) {
            o.addProperty("name", targetName.trim());
        }
        o.addProperty("text", text != null ? text.trim() : "");
        sendAction(o);
    }

    public static void sendVoiceListen(boolean enabled) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.voice_config");
        o.addProperty("hearingEnabled", enabled);
        sendAction(o);
    }

    public static void sendMuteMe(boolean muted) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.voice_config");
        o.addProperty("mutedByMe", muted);
        sendAction(o);
    }

    public static void sendVoiceTest(String targetName) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.voice_test");
        if (targetName != null && !targetName.isBlank()) {
            o.addProperty("name", targetName.trim());
        }
        o.addProperty("emotion", "neutral");
        o.addProperty("interrupt", true);
        sendAction(o);
    }

    public static void sendVoiceBargeIn(String targetName, boolean enabled) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.voice_profile");
        if (targetName != null && !targetName.isBlank()) {
            o.addProperty("name", targetName.trim());
        }
        o.addProperty("bargeInEnabled", enabled);
        o.addProperty("barge_in_enabled", enabled);
        sendAction(o);
    }

    public static void sendVoiceStop(String targetName) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "companion.voice_stop");
        if (targetName != null && !targetName.isBlank()) {
            o.addProperty("name", targetName.trim());
        }
        sendAction(o);
    }

    public static void sendInspectCrosshair() {
        JsonObject o = new JsonObject();
        o.addProperty("action", "debug.inspect_crosshair");
        sendAction(o);
    }

    public static void sendAreaLagAudit(int radius) {
        JsonObject o = new JsonObject();
        o.addProperty("action", "debug.inspect_area");
        o.addProperty("radius", Math.max(4, Math.min(64, radius)));
        sendAction(o);
    }

    public static String normalizeSkinId(String raw) {
        if (raw == null || raw.isEmpty()) {
            return "antigravity";
        }
        switch (raw) {
            case "antigravity", "kaira", "engineer", "sentinel", "builder", "scout":
                return raw;
            default:
                break;
        }
        String clean = raw.trim().toLowerCase(Locale.ROOT);
        return switch (clean) {
            case "antigravity", "kaira", "engineer", "sentinel", "builder", "scout" -> clean;
            default -> "antigravity";
        };
    }

    public static String normalizeAiMode(String raw) {
        if (raw == null || raw.isEmpty()) {
            return "hybrid";
        }
        switch (raw) {
            case "external", "local", "hybrid":
                return raw;
            default:
                break;
        }
        String clean = raw.trim().toLowerCase(Locale.ROOT);
        return switch (clean) {
            case "external", "local", "hybrid" -> clean;
            default -> "hybrid";
        };
    }

    public static String nextAiMode(String current) {
        String norm = normalizeAiMode(current);
        return switch (norm) {
            case "hybrid" -> "external";
            case "external" -> "local";
            default -> "hybrid";
        };
    }

    public static boolean isDefaultSlim(String skinId) {
        String norm = normalizeSkinId(skinId);
        return "kaira".equals(norm) || "scout".equals(norm);
    }

    public static Identifier skinTexture(String skinId) {
        return switch (normalizeSkinId(skinId)) {
            case "kaira" -> TEX_KAIRA;
            case "engineer" -> TEX_ENGINEER;
            case "sentinel" -> TEX_SENTINEL;
            case "builder" -> TEX_BUILDER;
            case "scout" -> TEX_SCOUT;
            default -> TEX_ANTIGRAVITY;
        };
    }

    private static boolean hasEdgeWhitespace(String s) {
        int len = s.length();
        return len > 0 && (s.charAt(0) <= ' ' || s.charAt(len - 1) <= ' ');
    }

    public static String defaultDisplayName(String presetId) {
        return switch (normalizeSkinId(presetId)) {
            case "antigravity" -> "Antigravity";
            case "kaira" -> "Kaira";
            case "engineer" -> "Engineer";
            case "sentinel" -> "Sentinel";
            case "builder" -> "Builder";
            case "scout" -> "Scout";
            default -> "Antigravity";
        };
    }

    public static int presetAccentColor(String skinId) {
        return switch (normalizeSkinId(skinId)) {
            case "antigravity" -> 0xFF00E5FF;
            case "kaira" -> 0xFFFF2E88;
            case "engineer" -> 0xFFD99B26;
            case "sentinel" -> 0xFF1CE58C;
            case "builder" -> 0xFFFACC15;
            case "scout" -> 0xFF2DD4BF;
            default -> 0xFF00E5FF;
        };
    }

    private static String str(JsonObject o, String key, String fallback) {
        JsonElement el = o.get(key);
        if (el == null || el.isJsonNull()) {
            return fallback;
        }
        try {
            return el.getAsString();
        } catch (Throwable ignored) {
            return fallback;
        }
    }

    private static boolean bool(JsonObject o, String key, boolean fallback) {
        JsonElement el = o.get(key);
        if (el == null || el.isJsonNull()) {
            return fallback;
        }
        try {
            return el.getAsBoolean();
        } catch (Throwable ignored) {
            return fallback;
        }
    }

    private static int integer(JsonObject o, String key, int fallback) {
        JsonElement el = o.get(key);
        if (el == null || el.isJsonNull()) {
            return fallback;
        }
        try {
            return el.getAsInt();
        } catch (Throwable ignored) {
            return fallback;
        }
    }

    private static double dbl(JsonObject o, String key, double fallback) {
        JsonElement el = o.get(key);
        if (el == null || el.isJsonNull()) {
            return fallback;
        }
        try {
            return el.getAsDouble();
        } catch (Throwable ignored) {
            return fallback;
        }
    }
}
