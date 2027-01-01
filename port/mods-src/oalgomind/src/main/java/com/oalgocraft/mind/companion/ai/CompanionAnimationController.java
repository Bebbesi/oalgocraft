package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.companion.net.CompanionNetworking;
import java.text.Normalizer;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Deque;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ThreadLocalRandom;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Pure server-safe Realistic Animation, Social Interaction, and Transition Orchestrator for
 * {@link OalgoCompanionEntity}.
 *
 * <p>Strictly free of client rendering and optional external skins/firearms mod imports.
 * Mirrors all 16 FBXCraft v4 animation packs (192 clips across hugs, caresses, 6 dance families,
 * vanilla locomotion/work/melee/ranged/survival, social, emotional, relax, and fantasy poses),
 * resolves bilingual Italian/English fuzzy aliases, synchronizes structured {@code animationJson}
 * transitions onto {@link OalgoCompanionEntity}, orchestrates realistic proximity-aligned hugs,
 * caresses, and non-repeating dances, and fires autonomous micro-life animations without ever
 * overriding active tasks or manual animations.
 */
public final class CompanionAnimationController {

    public static final double HUG_DISTANCE_BLOCKS = 0.72;
    public static final double CARESS_DISTANCE_BLOCKS = 0.95;
    public static final double APPROACH_ARRIVAL_TOLERANCE = 0.24;
    public static final double APPROACH_STEP_IN_RADIUS = 1.85;
    public static final double APPROACH_TELEPORT_THRESHOLD = 18.0;
    public static final float MAX_TURN_STEP_DEG_PER_TICK = 18.0f;

    public static final float DEFAULT_SPEED = 1.0f;
    public static final float MIN_SPEED = 0.1f;
    public static final float MAX_SPEED = 3.0f;
    public static final float DEFAULT_BLEND_SEC = 0.30f;
    public static final float DEFAULT_RETURN_BLEND_SEC = 0.30f;
    public static final float AFFECTION_BLEND_SEC = 0.35f;
    public static final float MIN_BLEND_SEC = 0.05f;
    public static final float MAX_BLEND_SEC = 2.0f;

    public static final float DEFAULT_HUG_DURATION_SEC = 4.5f;
    public static final float DEFAULT_CARESS_DURATION_SEC = 4.0f;
    public static final float DEFAULT_DANCE_DURATION_SEC = 12.0f;
    public static final float MIN_DURATION_SEC = 0.25f;
    public static final float MAX_DURATION_SEC = 300.0f;
    public static final int APPROACH_TIMEOUT_TICKS = 120;
    public static final long AUTO_CLEAR_SETTLE_TICKS = 12L;

    public static final long MICRO_LIFE_IDLE_DELAY_MS = 24_000L;
    public static final long MICRO_LIFE_IDLE_COOLDOWN_MS = 26_000L;
    public static final long MICRO_LIFE_RAIN_COOLDOWN_MS = 24_000L;
    public static final long MICRO_LIFE_LOW_HP_COOLDOWN_MS = 18_000L;
    public static final long MICRO_LIFE_VICTORY_COOLDOWN_MS = 10_000L;
    public static final long MICRO_LIFE_GIFT_COOLDOWN_MS = 5_000L;
    public static final int MICRO_LIFE_CHECK_INTERVAL_TICKS = 10;
    private static final int RECENT_DANCE_HISTORY_SIZE = 8;

    public static final String LAYER_FULL_BODY = "FULL_BODY";
    public static final String LAYER_UPPER_BODY = "UPPER_BODY";
    public static final String LAYER_LOWER_BODY = "LOWER_BODY";
    public static final String LAYER_ARMS_ONLY = "ARMS_ONLY";
    public static final String LAYER_LEFT_ARM_ONLY = "LEFT_ARM_ONLY";
    public static final String LAYER_RIGHT_ARM_ONLY = "RIGHT_ARM_ONLY";
    public static final String LAYER_HEAD_ONLY = "HEAD_ONLY";
    public static final String LAYER_HANDS_ONLY = "HANDS_ONLY";
    public static final String LAYER_TAIL_EARS_ONLY = "TAIL_EARS_ONLY";

    public static final String ANIM_AUTO = "auto";

    public static final Set<String> VALID_LAYERS = Set.of(
            LAYER_FULL_BODY,
            LAYER_UPPER_BODY,
            LAYER_LOWER_BODY,
            LAYER_ARMS_ONLY,
            LAYER_LEFT_ARM_ONLY,
            LAYER_RIGHT_ARM_ONLY,
            LAYER_HEAD_ONLY,
            LAYER_HANDS_ONLY,
            LAYER_TAIL_EARS_ONLY
    );

    public static final Set<String> DANCE_CATEGORIES = Set.of(
            "dance_pop",
            "dance_cute",
            "dance_electronic",
            "dance_classical",
            "dance_hiphop",
            "dance_acrobatic"
    );

    private static final List<String> IDLE_VARIETY_CLIPS = List.of(
            "idle_curious_shift",
            "emote_yawn_stretch",
            "idle_playful_sway",
            "idle_look_around"
    );

    private static final double[] APPROACH_FALLBACK_ANGLES_DEG = {
            0.0, 35.0, -35.0, 70.0, -70.0, 110.0, -110.0, 150.0, -150.0, 180.0
    };

    // -------------------------------------------------------------------------
    // Immutable Data Records (100% Pure Java)
    // -------------------------------------------------------------------------

    /**
     * Metadata mirror of a single FBXCraft v4 skeletal animation clip.
     */
    public record AnimationEntry(
            String id,
            String displayName,
            String category,
            String subcategory,
            float defaultDurationSec,
            boolean defaultLoop,
            float defaultBlendSec,
            String defaultLayer,
            String expressionHint,
            List<String> aliases
    ) {
        public AnimationEntry {
            id = id == null ? "" : id.trim().toLowerCase(Locale.ROOT);
            displayName = displayName == null ? id : displayName.trim();
            category = category == null ? "" : category.trim().toLowerCase(Locale.ROOT);
            subcategory = subcategory == null ? "" : subcategory.trim().toLowerCase(Locale.ROOT);
            defaultDurationSec = Float.isFinite(defaultDurationSec) && defaultDurationSec > 0.0f
                    ? defaultDurationSec : 2.5f;
            defaultBlendSec = clampBlendSec(defaultBlendSec);
            defaultLayer = normalizeLayer(defaultLayer);
            expressionHint = expressionHint == null ? "" : expressionHint.trim();
            aliases = aliases == null ? List.of() : List.copyOf(aliases);
        }

        public boolean isDance() {
            return DANCE_CATEGORIES.contains(category) || id.startsWith("dance_");
        }

        public boolean isHug() {
            return "hug".equals(subcategory) || id.startsWith("hug_");
        }

        public boolean isCaress() {
            return "caress".equals(subcategory) || id.startsWith("caress_") || id.startsWith("headpat_");
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("id", id);
            o.addProperty("displayName", displayName);
            o.addProperty("category", category);
            if (!subcategory.isEmpty()) {
                o.addProperty("subcategory", subcategory);
            }
            o.addProperty("durationSec", defaultDurationSec);
            o.addProperty("loop", defaultLoop);
            o.addProperty("blendSec", defaultBlendSec);
            o.addProperty("layer", defaultLayer);
            if (!expressionHint.isEmpty()) {
                o.addProperty("expressionHint", expressionHint);
            }
            JsonArray arr = new JsonArray();
            for (String alias : aliases) {
                arr.add(alias);
            }
            o.add("aliases", arr);
            return o;
        }
    }

    /**
     * Structured synced animation state written into {@code OalgoCompanionEntity.setAnimationJson(...)}.
     */
    public record AnimationState(
            String animId,
            float speed,
            float blendSec,
            boolean loop,
            String layer,
            float durationSec,
            long startedAtTick,
            String expressionHint,
            String targetUuid,
            Float targetYaw,
            Float targetPitch
    ) {
        public static final AnimationState AUTO = new AnimationState(
                ANIM_AUTO, DEFAULT_SPEED, DEFAULT_RETURN_BLEND_SEC, true, LAYER_FULL_BODY,
                0.0f, 0L, "", "", null, null
        );

        public AnimationState {
            animId = normalizeAnimId(animId);
            speed = clampSpeed(speed);
            blendSec = clampBlendSec(blendSec);
            layer = normalizeLayer(layer);
            durationSec = (Float.isFinite(durationSec) && durationSec > 0.0f)
                    ? Math.min(MAX_DURATION_SEC, durationSec) : 0.0f;
            startedAtTick = Math.max(0L, startedAtTick);
            expressionHint = expressionHint == null ? "" : expressionHint.trim();
            targetUuid = targetUuid == null ? "" : targetUuid.trim();
            targetYaw = (targetYaw != null && Float.isFinite(targetYaw)) ? wrapDegrees(targetYaw) : null;
            targetPitch = (targetPitch != null && Float.isFinite(targetPitch))
                    ? Math.max(-85.0f, Math.min(85.0f, targetPitch)) : null;
        }

        public boolean isActive() {
            return !animId.isEmpty() && !ANIM_AUTO.equalsIgnoreCase(animId);
        }

        public boolean hasLookTarget() {
            return targetYaw != null || targetPitch != null;
        }

        public static AnimationState autoFade(long currentTick, float blendSec) {
            return new AnimationState(
                    ANIM_AUTO, DEFAULT_SPEED, clampBlendSec(blendSec), true, LAYER_FULL_BODY,
                    0.0f, Math.max(0L, currentTick), "", "", null, null
            );
        }

        public static AnimationState autoFade(long currentTick, String layer, float blendSec) {
            return new AnimationState(
                    ANIM_AUTO, DEFAULT_SPEED, clampBlendSec(blendSec), true, normalizeLayer(layer),
                    0.0f, Math.max(0L, currentTick), "", "", null, null
            );
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("animId", animId);
            o.addProperty("speed", round3(speed));
            o.addProperty("blendSec", round3(blendSec));
            o.addProperty("loop", loop);
            o.addProperty("layer", layer);
            o.addProperty("durationSec", round3(durationSec));
            o.addProperty("startedAtTick", startedAtTick);
            o.addProperty("expressionHint", expressionHint);
            o.addProperty("targetUuid", targetUuid);
            if (targetYaw != null) {
                o.addProperty("targetYaw", round3(targetYaw));
            }
            if (targetPitch != null) {
                o.addProperty("targetPitch", round3(targetPitch));
            }
            return o;
        }

        public String toJsonString() {
            return toJson().toString();
        }
    }

    /**
     * Pure-Java computed standing point and facing angles for realistic close social interactions
     * (hugs at 0.72 blocks, caresses/headpats at 0.95 blocks).
     */
    public record ProximityAlignment(
            double standX,
            double standY,
            double standZ,
            float bodyYawDeg,
            float headPitchDeg,
            double targetDistance
    ) {
    }

    /**
     * Pure-Java snapshot for deterministic evaluation of autonomous micro-life animation triggers.
     */
    public record MicroLifeSnapshot(
            UUID companionId,
            boolean autoEmotes,
            boolean hasActiveTask,
            boolean hasManualAnimation,
            boolean hasActiveAnimation,
            boolean inCombat,
            boolean combatVictoryJustOccurred,
            boolean giftReceivedNow,
            boolean ownerNearbyForHug,
            boolean isRainingAtCompanion,
            boolean isCalmIdle,
            boolean onGround,
            boolean inWater,
            float health,
            float maxHealth
    ) {
    }

    /**
     * Pure-Java autonomous micro-life animation decision.
     */
    public record MicroLifeTrigger(
            String reason,
            String animId,
            float durationSec,
            float blendSec,
            String layer,
            String expressionHint
    ) {
    }

    // -------------------------------------------------------------------------
    // Mutable Per-Companion Runtime State
    // -------------------------------------------------------------------------

    private enum SocialKind {
        HUG,
        CARESS
    }

    private enum SocialPhase {
        APPROACHING,
        PERFORMING
    }

    private static final class ActiveSocialInteraction {
        final SocialKind kind;
        final UUID targetUuid;
        final String targetName;
        final AnimationEntry clip;
        final double desiredDistance;
        final float durationSec;
        final boolean behindTarget;
        SocialPhase phase = SocialPhase.APPROACHING;
        int approachTicks = 0;
        long performingStartedTick = 0L;

        ActiveSocialInteraction(
                SocialKind kind,
                UUID targetUuid,
                String targetName,
                AnimationEntry clip,
                double desiredDistance,
                float durationSec,
                boolean behindTarget
        ) {
            this.kind = kind;
            this.targetUuid = targetUuid;
            this.targetName = targetName;
            this.clip = clip;
            this.desiredDistance = desiredDistance;
            this.durationSec = durationSec;
            this.behindTarget = behindTarget;
        }
    }

    private static final class RuntimeAnimState {
        AnimationState active = AnimationState.AUTO;
        boolean manual = false;
        long expiresAtTick = -1L;
        long expiresAtMs = 0L;
        long autoClearAtTick = -1L;
        boolean returnWarmSmile = false;
        ActiveSocialInteraction social = null;
        final Deque<String> recentDances = new ArrayDeque<>();
        final Deque<String> recentHugs = new ArrayDeque<>();
        final Deque<String> recentCaresses = new ArrayDeque<>();

        long lastTickedGameTime = Long.MIN_VALUE;
        int microLifeCheckCounter = 0;
        long calmIdleSinceMs = 0L;
        long lastIdleMicroMs = 0L;
        long lastRainMicroMs = 0L;
        long lastLowHpMicroMs = 0L;
        long lastVictoryMicroMs = 0L;
        long lastGiftMicroMs = 0L;
        long lastSeenGiftMs = 0L;
        boolean wasInCombat = false;
        int idleVarietyCycle = 0;
    }

    private static final Map<String, AnimationEntry> CATALOG;
    private static final Map<String, List<AnimationEntry>> BY_CATEGORY;
    private static final List<AnimationEntry> ALL_DANCES;
    private static final List<AnimationEntry> ALL_HUGS;
    private static final List<AnimationEntry> ALL_CARESSES;
    private static final Map<String, String> EXACT_ALIAS_INDEX;

    private static final ConcurrentHashMap<UUID, RuntimeAnimState> STATES = new ConcurrentHashMap<>();

    static {
        Map<String, AnimationEntry> cat = new LinkedHashMap<>();
        registerAll16Packs(cat);
        CATALOG = Collections.unmodifiableMap(cat);

        Map<String, List<AnimationEntry>> byCat = new LinkedHashMap<>();
        List<AnimationEntry> dances = new ArrayList<>();
        List<AnimationEntry> hugs = new ArrayList<>();
        List<AnimationEntry> caresses = new ArrayList<>();
        Map<String, String> aliasIdx = new LinkedHashMap<>();

        for (AnimationEntry e : CATALOG.values()) {
            byCat.computeIfAbsent(e.category(), k -> new ArrayList<>()).add(e);
            if (e.isDance()) {
                dances.add(e);
            }
            if (e.isHug()) {
                hugs.add(e);
            }
            if (e.isCaress()) {
                caresses.add(e);
            }
            aliasIdx.putIfAbsent(normalizeToken(e.id()), e.id());
            aliasIdx.putIfAbsent(normalizeToken(e.displayName()), e.id());
            for (String alias : e.aliases()) {
                String norm = normalizeToken(alias);
                if (!norm.isEmpty()) {
                    aliasIdx.putIfAbsent(norm, e.id());
                }
            }
        }

        Map<String, List<AnimationEntry>> frozenByCat = new LinkedHashMap<>();
        for (Map.Entry<String, List<AnimationEntry>> en : byCat.entrySet()) {
            frozenByCat.put(en.getKey(), Collections.unmodifiableList(en.getValue()));
        }
        BY_CATEGORY = Collections.unmodifiableMap(frozenByCat);
        ALL_DANCES = Collections.unmodifiableList(dances);
        ALL_HUGS = Collections.unmodifiableList(hugs);
        ALL_CARESSES = Collections.unmodifiableList(caresses);
        EXACT_ALIAS_INDEX = Collections.unmodifiableMap(aliasIdx);
    }

    private CompanionAnimationController() {
    }

    // -------------------------------------------------------------------------
    // Master Catalog Query & Bilingual Fuzzy Resolver (Pure Java)
    // -------------------------------------------------------------------------

    public static int catalogSize() {
        return CATALOG.size();
    }

    public static Map<String, AnimationEntry> allAnimations() {
        return CATALOG;
    }

    public static Map<String, Integer> categoryCounts() {
        Map<String, Integer> counts = new LinkedHashMap<>();
        for (Map.Entry<String, List<AnimationEntry>> e : BY_CATEGORY.entrySet()) {
            counts.put(e.getKey(), e.getValue().size());
        }
        return Collections.unmodifiableMap(counts);
    }

    public static Optional<AnimationEntry> getAnimation(String canonicalId) {
        if (canonicalId == null || canonicalId.isBlank()) {
            return Optional.empty();
        }
        return Optional.ofNullable(CATALOG.get(canonicalId.trim().toLowerCase(Locale.ROOT)));
    }

    /**
     * Resolves an animation clip from an exact ID or bilingual Italian/English alias or phrase.
     */
    public static Optional<AnimationEntry> resolveAnimation(String query) {
        return resolveFromPool(query, CATALOG.values());
    }

    /**
     * Resolves an animation clip constrained to a category/subcategory umbrella (e.g. {@code "hug"},
     * {@code "caress"}, {@code "dance"}, {@code "dance_cute"}, {@code "combat"}).
     */
    public static Optional<AnimationEntry> resolveAnimationInCategory(String query, String categoryOrSub) {
        List<AnimationEntry> pool = filterByCategory(categoryOrSub);
        if (pool.isEmpty()) {
            return Optional.empty();
        }
        if (query == null || query.isBlank()) {
            return Optional.of(pool.get(0));
        }
        return resolveFromPool(query, pool);
    }

    /**
     * Lists animations filtered by optional {@code category} and optional fuzzy bilingual {@code query}.
     */
    public static List<AnimationEntry> listAnimations(String category, String query) {
        List<AnimationEntry> base = filterByCategory(category);
        if (query == null || query.isBlank()) {
            return base;
        }
        String normQ = normalizeToken(query);
        if (normQ.isEmpty()) {
            return base;
        }
        List<ScoredEntry> scored = new ArrayList<>();
        for (AnimationEntry e : base) {
            int score = scoreMatch(e, normQ);
            if (score > 0) {
                scored.add(new ScoredEntry(e, score));
            }
        }
        scored.sort((a, b) -> {
            int cmp = Integer.compare(b.score, a.score);
            return cmp != 0 ? cmp : a.entry.id().compareTo(b.entry.id());
        });
        List<AnimationEntry> out = new ArrayList<>(scored.size());
        for (ScoredEntry s : scored) {
            out.add(s.entry);
        }
        return out;
    }

    /**
     * Builds the structured JSON response for {@code companion.list_animations}.
     */
    public static JsonObject listAnimationsJson(String category, String query) {
        String safeCat = category == null ? "" : category.trim().toLowerCase(Locale.ROOT);
        String safeQuery = query == null ? "" : query.trim();
        List<AnimationEntry> matched = listAnimations(safeCat, safeQuery);

        JsonObject o = JsonUtil.ok();
        o.addProperty("count", matched.size());
        o.addProperty("totalCatalogSize", CATALOG.size());
        o.addProperty("category", safeCat.isEmpty() ? "all" : safeCat);
        if (!safeQuery.isEmpty()) {
            o.addProperty("query", safeQuery);
        }

        JsonObject cats = new JsonObject();
        for (Map.Entry<String, Integer> e : categoryCounts().entrySet()) {
            cats.addProperty(e.getKey(), e.getValue());
        }
        cats.addProperty("hug", ALL_HUGS.size());
        cats.addProperty("caress", ALL_CARESSES.size());
        cats.addProperty("dance", ALL_DANCES.size());
        o.add("categories", cats);

        JsonArray arr = new JsonArray();
        for (AnimationEntry e : matched) {
            arr.add(e.toJson());
        }
        o.add("animations", arr);
        return o;
    }

    /**
     * Pure-Java dance picker across all 60 dance clips (6 dance families). Supports specific clip
     * queries, family queries ({@code "pop"}, {@code "cute"}, {@code "electronic"},
     * {@code "classical"}, {@code "hiphop"}, {@code "acrobatic"}), and non-repeating random variety!
     */
    public static AnimationEntry pickDance(UUID companionId, String style) {
        String norm = normalizeToken(style);
        Deque<String> history = companionId != null ? stateOf(companionId).recentDances : null;

        if (norm.isEmpty() || norm.equals("random") || norm.equals("any") || norm.equals("surprise")
                || norm.equals("casuale") || norm.equals("danza") || norm.equals("balla")
                || norm.equals("ballo") || norm.equals("dance") || norm.equals("party")) {
            return pickNonRepeating(ALL_DANCES, history);
        }

        String family = mapDanceFamilyQuery(norm);
        if (family != null) {
            List<AnimationEntry> pool = BY_CATEGORY.getOrDefault(family, ALL_DANCES);
            return pickNonRepeating(pool, history);
        }

        Optional<AnimationEntry> resolved = resolveFromPool(style, ALL_DANCES);
        if (resolved.isPresent()) {
            recordRecent(history, resolved.get().id());
            return resolved.get();
        }
        return pickNonRepeating(ALL_DANCES, history);
    }

    /**
     * Pure-Java hug clip picker supporting explicit styles, Italian/English aliases, or non-repeating
     * random selection when {@code style} is {@code "random"}. Defaults to {@code hug_warm} when blank.
     */
    public static AnimationEntry pickHug(UUID companionId, String style) {
        String norm = normalizeToken(style);
        Deque<String> history = companionId != null ? stateOf(companionId).recentHugs : null;
        if (norm.isEmpty() || norm.equals("default") || norm.equals("warm")
                || norm.equals("abbraccio") || norm.equals("abbracciami") || norm.equals("hug")) {
            AnimationEntry warm = CATALOG.get("hug_warm");
            recordRecent(history, warm.id());
            return warm;
        }
        if (norm.equals("random") || norm.equals("any") || norm.equals("casuale")) {
            return pickNonRepeating(ALL_HUGS, history);
        }
        Optional<AnimationEntry> resolved = resolveFromPool(style, ALL_HUGS);
        if (resolved.isPresent()) {
            recordRecent(history, resolved.get().id());
            return resolved.get();
        }
        AnimationEntry fallback = CATALOG.get("hug_warm");
        recordRecent(history, fallback.id());
        return fallback;
    }

    /**
     * Pure-Java caress clip picker supporting explicit styles, Italian/English aliases, or
     * non-repeating random selection when {@code style} is {@code "random"}. Defaults to
     * {@code caress_cheek} when blank.
     */
    public static AnimationEntry pickCaress(UUID companionId, String style) {
        String norm = normalizeToken(style);
        Deque<String> history = companionId != null ? stateOf(companionId).recentCaresses : null;
        if (norm.isEmpty() || norm.equals("default") || norm.equals("cheek")
                || norm.equals("carezza") || norm.equals("accarezza") || norm.equals("accarezzami")
                || norm.equals("caress")) {
            AnimationEntry cheek = CATALOG.get("caress_cheek");
            recordRecent(history, cheek.id());
            return cheek;
        }
        if (norm.equals("random") || norm.equals("any") || norm.equals("casuale")) {
            return pickNonRepeating(ALL_CARESSES, history);
        }
        Optional<AnimationEntry> resolved = resolveFromPool(style, ALL_CARESSES);
        if (resolved.isPresent()) {
            recordRecent(history, resolved.get().id());
            return resolved.get();
        }
        AnimationEntry fallback = CATALOG.get("caress_cheek");
        recordRecent(history, fallback.id());
        return fallback;
    }

    // -------------------------------------------------------------------------
    // Pure-Java Serialization, Expiry, Proximity Alignment & Micro-Life Math
    // -------------------------------------------------------------------------

    public static String serializeAnimationState(AnimationState state) {
        return (state != null ? state : AnimationState.AUTO).toJsonString();
    }

    public static AnimationState parseAnimationState(String json) {
        if (json == null || json.isBlank()) {
            return AnimationState.AUTO;
        }
        try {
            JsonElement el = JsonParser.parseString(json);
            if (!el.isJsonObject()) {
                return AnimationState.AUTO;
            }
            JsonObject o = el.getAsJsonObject();
            String animId = JsonUtil.getString(o, "animId", ANIM_AUTO);
            float speed = (float) JsonUtil.getDouble(o, "speed", DEFAULT_SPEED);
            float blendSec = (float) JsonUtil.getDouble(o, "blendSec", DEFAULT_BLEND_SEC);
            boolean loop = JsonUtil.getBool(o, "loop", true);
            String layer = JsonUtil.getString(o, "layer", LAYER_FULL_BODY);
            float durationSec = (float) JsonUtil.getDouble(o, "durationSec", 0.0);
            long startedAtTick = o.has("startedAtTick") && o.get("startedAtTick").isJsonPrimitive()
                    ? o.get("startedAtTick").getAsLong() : 0L;
            String expressionHint = JsonUtil.getString(o, "expressionHint", "");
            String targetUuid = JsonUtil.getString(o, "targetUuid", "");
            Float targetYaw = (o.has("targetYaw") && o.get("targetYaw").isJsonPrimitive()
                    && o.get("targetYaw").getAsJsonPrimitive().isNumber())
                    ? o.get("targetYaw").getAsFloat() : null;
            Float targetPitch = (o.has("targetPitch") && o.get("targetPitch").isJsonPrimitive()
                    && o.get("targetPitch").getAsJsonPrimitive().isNumber())
                    ? o.get("targetPitch").getAsFloat() : null;
            return new AnimationState(animId, speed, blendSec, loop, layer, durationSec,
                    startedAtTick, expressionHint, targetUuid, targetYaw, targetPitch);
        } catch (Throwable ignored) {
            return AnimationState.AUTO;
        }
    }

    /**
     * Pure-Java tick-based expiry check for timed animations.
     */
    public static boolean isExpiredAtTick(AnimationState state, long currentTick) {
        if (state == null || !state.isActive() || state.durationSec() <= 0.0f) {
            return false;
        }
        long durationTicks = Math.max(1L, Math.round(state.durationSec() * 20.0));
        return currentTick >= state.startedAtTick() + durationTicks;
    }

    /**
     * Evaluates timed animation expiry at {@code currentTick}, returning a smooth
     * {@code animId="auto", blendSec=0.30} transition state once expired.
     */
    public static AnimationState evaluateTransitionAtTick(AnimationState current, long currentTick) {
        if (current == null || !current.isActive()) {
            return AnimationState.AUTO;
        }
        if (isExpiredAtTick(current, currentTick)) {
            return AnimationState.autoFade(currentTick, current.layer(), DEFAULT_RETURN_BLEND_SEC);
        }
        return current;
    }

    /**
     * Pure-Java reconciler for persisted NBT {@code FbxAnimJson} reloaded after server restart or
     * chunk reload. Returns an {@code autoFade} state if the persisted timed/one-shot animation is
     * already expired or clock-rewound ({@code currentTick < startedAtTick}), or the rehydrated
     * {@link AnimationState} if it still has remaining duration or is an indefinite loop.
     */
    public static AnimationState reconcilePersistedState(AnimationState persisted, long currentTick) {
        if (persisted == null || !persisted.isActive()) {
            return AnimationState.AUTO;
        }
        boolean clockRewound = persisted.startedAtTick() > 0L && currentTick < persisted.startedAtTick();
        if (persisted.durationSec() > 0.0f) {
            if (clockRewound || isExpiredAtTick(persisted, currentTick)) {
                return AnimationState.autoFade(currentTick, persisted.layer(), DEFAULT_RETURN_BLEND_SEC);
            }
            return persisted;
        }
        if (!persisted.loop()) {
            Optional<AnimationEntry> entry = getAnimation(persisted.animId());
            float fallbackDur = entry.map(AnimationEntry::defaultDurationSec).orElse(3.0f);
            AnimationState bounded = new AnimationState(
                    persisted.animId(),
                    persisted.speed(),
                    persisted.blendSec(),
                    false,
                    persisted.layer(),
                    fallbackDur,
                    persisted.startedAtTick(),
                    persisted.expressionHint(),
                    persisted.targetUuid(),
                    persisted.targetYaw(),
                    persisted.targetPitch()
            );
            if (clockRewound || isExpiredAtTick(bounded, currentTick)) {
                return AnimationState.autoFade(currentTick, bounded.layer(), DEFAULT_RETURN_BLEND_SEC);
            }
            return bounded;
        }
        return persisted;
    }

    /**
     * Pure-Java proximity alignment computation placing the companion directly in front of
     * (or behind for {@code hug_from_behind}) the target at exact affectionate distance, with
     * smooth facing yaw and head pitch aimed at the target's eyes/shoulders.
     */
    public static ProximityAlignment computeAffectionAlignment(
            double targetX,
            double targetY,
            double targetZ,
            float targetYawDeg,
            double targetEyeHeight,
            double companionEyeHeight,
            double desiredDist,
            boolean behindTarget
    ) {
        double safeDist = (Double.isFinite(desiredDist) && desiredDist > 0.1)
                ? desiredDist : HUG_DISTANCE_BLOCKS;
        double yawRad = Math.toRadians(Float.isFinite(targetYawDeg) ? targetYawDeg : 0.0f);
        double fwdX = -Math.sin(yawRad);
        double fwdZ = Math.cos(yawRad);
        double sign = behindTarget ? -1.0 : 1.0;

        double standX = targetX + fwdX * safeDist * sign;
        double standY = targetY;
        double standZ = targetZ + fwdZ * safeDist * sign;

        double safeTargetEye = (Double.isFinite(targetEyeHeight) && targetEyeHeight > 0.1)
                ? targetEyeHeight : OalgoCompanionEntity.EYE_HEIGHT;
        double safeCompEye = (Double.isFinite(companionEyeHeight) && companionEyeHeight > 0.1)
                ? companionEyeHeight : OalgoCompanionEntity.EYE_HEIGHT;
        double aimY = targetY + safeTargetEye * 0.92;
        float[] angles = computeFacingAngles(standX, standY + safeCompEye, standZ, targetX, aimY, targetZ);

        return new ProximityAlignment(standX, standY, standZ, angles[0], angles[1], safeDist);
    }

    public static ProximityAlignment computeHugAlignment(
            double targetX,
            double targetY,
            double targetZ,
            float targetYawDeg,
            double targetEyeHeight,
            double companionEyeHeight,
            boolean fromBehind
    ) {
        return computeAffectionAlignment(targetX, targetY, targetZ, targetYawDeg,
                targetEyeHeight, companionEyeHeight, HUG_DISTANCE_BLOCKS, fromBehind);
    }

    public static ProximityAlignment computeCaressAlignment(
            double targetX,
            double targetY,
            double targetZ,
            float targetYawDeg,
            double targetEyeHeight,
            double companionEyeHeight
    ) {
        return computeAffectionAlignment(targetX, targetY, targetZ, targetYawDeg,
                targetEyeHeight, companionEyeHeight, CARESS_DISTANCE_BLOCKS, false);
    }

    /**
     * Computes Minecraft {@code [yawDeg, pitchDeg]} looking from {@code (fromX, fromEyeY, fromZ)}
     * toward {@code (toX, toAimY, toZ)}.
     */
    public static float[] computeFacingAngles(
            double fromX,
            double fromEyeY,
            double fromZ,
            double toX,
            double toAimY,
            double toZ
    ) {
        double dx = toX - fromX;
        double dy = toAimY - fromEyeY;
        double dz = toZ - fromZ;
        double horiz = Math.hypot(dx, dz);
        float yaw = horiz > 1e-6 ? (float) Math.toDegrees(Math.atan2(-dx, dz)) : 0.0f;
        float pitch = (float) Math.max(-60.0, Math.min(60.0,
                -Math.toDegrees(Math.atan2(dy, Math.max(1e-4, horiz)))));
        return new float[]{wrapDegrees(yaw), pitch};
    }

    /**
     * Smoothly steps an angle toward {@code targetDeg} by at most {@code maxStepDeg} degrees.
     */
    public static float stepAngleToward(float currentDeg, float targetDeg, float maxStepDeg) {
        float diff = wrapDegrees(targetDeg - currentDeg);
        float step = Math.max(0.5f, maxStepDeg);
        if (Math.abs(diff) <= step) {
            return wrapDegrees(targetDeg);
        }
        return wrapDegrees(currentDeg + Math.copySign(step, diff));
    }

    public static float wrapDegrees(float deg) {
        float v = deg % 360.0f;
        if (v >= 180.0f) {
            v -= 360.0f;
        }
        if (v < -180.0f) {
            v += 360.0f;
        }
        return v;
    }

    /**
     * Pure-Java evaluator for autonomous micro-life triggers (gift received, combat victory,
     * low HP stagger, rain shiver, calm idle variety). Strictly refuses to override active tasks,
     * active manual animations, or already-playing animations.
     */
    public static Optional<MicroLifeTrigger> evaluateMicroLife(MicroLifeSnapshot snapshot, long nowMs) {
        if (snapshot == null || snapshot.companionId() == null || !snapshot.autoEmotes()) {
            return Optional.empty();
        }
        if (snapshot.hasActiveTask() || snapshot.hasManualAnimation() || snapshot.hasActiveAnimation()) {
            return Optional.empty();
        }
        RuntimeAnimState state = stateOf(snapshot.companionId());
        synchronized (state) {
            // 1. Gift received -> warm wave or hug!
            if (snapshot.giftReceivedNow() && nowMs - state.lastGiftMicroMs >= MICRO_LIFE_GIFT_COOLDOWN_MS) {
                state.lastGiftMicroMs = nowMs;
                String clipId = snapshot.ownerNearbyForHug() ? "hug_warm" : "emote_wave_excited";
                String hint = snapshot.ownerNearbyForHug() ? "Heart Eyes" : "Happy";
                return Optional.of(new MicroLifeTrigger("gift_received", clipId, 3.0f, AFFECTION_BLEND_SEC,
                        LAYER_FULL_BODY, hint));
            }

            // 2. Combat victory -> victory salute!
            if (snapshot.combatVictoryJustOccurred() && !snapshot.inCombat()
                    && nowMs - state.lastVictoryMicroMs >= MICRO_LIFE_VICTORY_COOLDOWN_MS) {
                state.lastVictoryMicroMs = nowMs;
                return Optional.of(new MicroLifeTrigger("combat_victory", "combat_victory_salute",
                        2.8f, DEFAULT_BLEND_SEC, LAYER_FULL_BODY, "Happy"));
            }

            // 3. Low HP -> stagger!
            boolean lowHp = snapshot.maxHealth() > 0.0f
                    && (snapshot.health() / snapshot.maxHealth()) < CompanionAutoEmoteController.LOW_HEALTH_RATIO;
            if (lowHp && !snapshot.inCombat()
                    && nowMs - state.lastLowHpMicroMs >= MICRO_LIFE_LOW_HP_COOLDOWN_MS) {
                state.lastLowHpMicroMs = nowMs;
                return Optional.of(new MicroLifeTrigger("low_hp", "combat_low_hp_stagger",
                        2.6f, DEFAULT_BLEND_SEC, LAYER_FULL_BODY, "Sad"));
            }

            // 4. Outdoors in rain while calm -> shiver!
            if (snapshot.isRainingAtCompanion() && snapshot.isCalmIdle() && snapshot.onGround() && !snapshot.inWater()
                    && nowMs - state.lastRainMicroMs >= MICRO_LIFE_RAIN_COOLDOWN_MS) {
                state.lastRainMicroMs = nowMs;
                return Optional.of(new MicroLifeTrigger("rain", "surv_shiver_cold",
                        3.2f, AFFECTION_BLEND_SEC, LAYER_FULL_BODY, "Surprised"));
            }

            // 5. Calm idle variety -> rotate idle_curious_shift, emote_yawn_stretch, etc.
            if (snapshot.isCalmIdle() && snapshot.onGround() && !snapshot.inWater() && !snapshot.inCombat()) {
                if (state.calmIdleSinceMs == 0L) {
                    state.calmIdleSinceMs = nowMs;
                    return Optional.empty();
                }
                if (nowMs - state.calmIdleSinceMs >= MICRO_LIFE_IDLE_DELAY_MS
                        && nowMs - state.lastIdleMicroMs >= MICRO_LIFE_IDLE_COOLDOWN_MS) {
                    state.lastIdleMicroMs = nowMs;
                    String clipId = IDLE_VARIETY_CLIPS.get(Math.floorMod(state.idleVarietyCycle++, IDLE_VARIETY_CLIPS.size()));
                    AnimationEntry entry = CATALOG.get(clipId);
                    float dur = entry != null ? Math.min(3.8f, entry.defaultDurationSec()) : 3.2f;
                    String hint = entry != null ? entry.expressionHint() : "";
                    return Optional.of(new MicroLifeTrigger("idle_variety", clipId,
                            dur, AFFECTION_BLEND_SEC, LAYER_FULL_BODY, hint));
                }
            } else {
                state.calmIdleSinceMs = 0L;
            }
            return Optional.empty();
        }
    }

    /**
     * Pure-Java stateful tick helper for unit testing timed expiry in {@link #STATES} without a
     * live Minecraft server. Returns {@code true} if an active animation expired back to {@code auto}.
     */
    public static boolean tickRuntimeState(UUID companionId, long currentTick, long nowMs) {
        if (companionId == null) {
            return false;
        }
        RuntimeAnimState state = STATES.get(companionId);
        if (state == null) {
            return false;
        }
        synchronized (state) {
            if (!state.active.isActive()) {
                return false;
            }
            boolean expired = (state.expiresAtTick >= 0L)
                    ? (currentTick >= state.expiresAtTick)
                    : ((state.expiresAtMs > 0L && nowMs >= state.expiresAtMs)
                    || isExpiredAtTick(state.active, currentTick));
            if (expired) {
                state.active = AnimationState.autoFade(currentTick, state.active.layer(), DEFAULT_RETURN_BLEND_SEC);
                state.manual = false;
                state.expiresAtTick = -1L;
                state.expiresAtMs = 0L;
                state.social = null;
                return true;
            }
            return false;
        }
    }

    /**
     * Pure-Java helper for testing/seeding state directly into {@link #STATES}.
     */
    public static void recordRuntimeStateForTest(UUID companionId, AnimationState animState, boolean manual) {
        if (companionId == null) {
            return;
        }
        RuntimeAnimState st = stateOf(companionId);
        synchronized (st) {
            st.active = animState != null ? animState : AnimationState.AUTO;
            st.manual = manual && st.active.isActive();
            if (st.active.isActive() && st.active.durationSec() > 0.0f) {
                long durTicks = Math.max(1L, Math.round(st.active.durationSec() * 20.0));
                st.expiresAtTick = st.active.startedAtTick() + durTicks;
                st.expiresAtMs = 0L;
            } else {
                st.expiresAtTick = -1L;
                st.expiresAtMs = 0L;
            }
        }
    }

    // -------------------------------------------------------------------------
    // Live Server-Side Animation & Social Interaction Orchestrators
    // -------------------------------------------------------------------------

    /**
     * Plays any animation from the 192-clip catalog (exact ID or bilingual IT/EN fuzzy alias) on
     * {@code companion}, syncing structured {@code animationJson} and optional facial expression.
     * Passing {@code "auto"}/{@code "none"}/{@code "off"}/{@code "clear"}/{@code "stop"} smoothly
     * returns to automatic locomotion with {@code blendSec=0.30}.
     */
    public static JsonObject playAnimation(
            OalgoCompanionEntity companion,
            String animationQuery,
            Float speed,
            Float blendSec,
            Boolean loop,
            String layer,
            Float durationSec
    ) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        if (animationQuery == null || animationQuery.isBlank()) {
            return JsonUtil.err("MISSING_ANIMATION", "Missing animation ID or alias");
        }
        if (isClearAnimationToken(animationQuery)) {
            return stopAnimation(companion, blendSec);
        }

        Optional<AnimationEntry> found = resolveAnimation(animationQuery);
        if (found.isEmpty()) {
            JsonObject err = JsonUtil.err("ANIMATION_NOT_FOUND",
                    "No animation matching '" + animationQuery + "' in catalog (" + CATALOG.size() + " clips)");
            err.addProperty("catalogSize", CATALOG.size());
            return err;
        }

        AnimationEntry entry = found.get();
        float safeSpeed = clampSpeed(speed != null ? speed : DEFAULT_SPEED);
        float safeBlend = clampBlendSec(blendSec != null ? blendSec : entry.defaultBlendSec());
        boolean safeLoop = loop != null ? loop : entry.defaultLoop();
        String safeLayer = (layer != null && !layer.isBlank()) ? normalizeLayer(layer) : entry.defaultLayer();

        float safeDuration;
        if (durationSec != null && Float.isFinite(durationSec)) {
            safeDuration = durationSec > 0.0f ? clampDurationSec(durationSec) : 0.0f;
        } else {
            safeDuration = safeLoop ? 0.0f : entry.defaultDurationSec();
        }

        if (LAYER_FULL_BODY.equals(safeLayer) && !entry.category().equals("relax")) {
            standUpIfUnpinned(companion);
        }

        long nowTick = currentTick(companion);
        AnimationState animState = new AnimationState(
                entry.id(),
                safeSpeed,
                safeBlend,
                safeLoop,
                safeLayer,
                safeDuration,
                nowTick,
                entry.expressionHint(),
                "",
                null,
                null
        );

        applyStateToEntity(companion, animState, true, false, null);

        if (!entry.expressionHint().isEmpty()) {
            int exprDur = safeDuration > 0.0f ? Math.max(2, Math.round(safeDuration)) : 8;
            CompanionAutoEmoteController.triggerInteractionExpression(companion, entry.expressionHint(), exprDur);
        }

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", companion.getCompanionName());
        o.addProperty("uuid", companion.getStringUUID());
        o.addProperty("animId", entry.id());
        o.addProperty("displayName", entry.displayName());
        o.addProperty("category", entry.category());
        if (!entry.subcategory().isEmpty()) {
            o.addProperty("subcategory", entry.subcategory());
        }
        o.addProperty("speed", animState.speed());
        o.addProperty("blendSec", animState.blendSec());
        o.addProperty("loop", animState.loop());
        o.addProperty("layer", animState.layer());
        o.addProperty("durationSec", animState.durationSec());
        o.addProperty("expressionHint", animState.expressionHint());
        o.addProperty("animationJson", animState.toJsonString());
        o.add("animation", animState.toJson());
        o.addProperty("message", companion.getCompanionName() + " playing " + entry.id());
        return o;
    }

    /**
     * Smoothly fades {@code companion}'s active animation back to {@code auto} locomotion/idle.
     */
    public static JsonObject stopAnimation(OalgoCompanionEntity companion, Float blendSec) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        float safeBlend = clampBlendSec(blendSec != null ? blendSec : DEFAULT_RETURN_BLEND_SEC);
        long nowTick = currentTick(companion);
        RuntimeAnimState st = stateOf(companion.getUUID());
        String prevLayer;
        synchronized (st) {
            prevLayer = st.active.layer();
            st.active = AnimationState.autoFade(nowTick, prevLayer, safeBlend);
            st.manual = false;
            st.expiresAtTick = -1L;
            st.expiresAtMs = 0L;
            st.autoClearAtTick = nowTick + AUTO_CLEAR_SETTLE_TICKS;
            st.returnWarmSmile = false;
            st.social = null;
        }
        companion.setAnimationJson(AnimationState.autoFade(nowTick, prevLayer, safeBlend).toJsonString());
        CompanionAutoEmoteController.clearInteractionExpression(companion);
        restoreSocialStatusText(companion);
        CompanionNetworking.markRosterDirty();

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", companion.getCompanionName());
        o.addProperty("uuid", companion.getStringUUID());
        o.addProperty("animId", ANIM_AUTO);
        o.addProperty("blendSec", safeBlend);
        o.addProperty("stopped", true);
        o.addProperty("animationJson", companion.getAnimationJson());
        o.addProperty("message", companion.getCompanionName() + " returned to smooth auto animation");
        return o;
    }

    /**
     * Orchestrates a realistic, affectionate hug with {@code targetName} (or online owner if blank).
     */
    public static JsonObject performHug(
            OalgoCompanionEntity companion,
            String targetName,
            String style,
            Float durationSec
    ) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        LivingEntity target = resolveSocialTarget(companion, targetName);
        if (target == null) {
            return JsonUtil.err("TARGET_NOT_FOUND",
                    "No online player or target found for hug"
                            + (targetName != null && !targetName.isBlank() ? ": " + targetName : ""));
        }
        return performHug(companion, target, style, durationSec);
    }

    /**
     * Navigates/steps cleanly right in front of {@code target} at {@link #HUG_DISTANCE_BLOCKS}
     * (0.72 blocks), rotates body &amp; head smoothly toward their eyes/shoulders, triggers warm
     * expression ({@code Blush}/{@code Heart Eyes}/{@code Soft Smile}), plays the selected
     * {@code hug_*} clip with {@code blendSec=0.35}, and gently returns to warm {@code Smile} idle.
     */
    public static JsonObject performHug(
            OalgoCompanionEntity companion,
            LivingEntity target,
            String style,
            Float durationSec
    ) {
        return startSocialInteraction(companion, target, SocialKind.HUG, style, durationSec);
    }

    /**
     * Orchestrates a tender caress / headpat with {@code targetName} (or online owner if blank).
     */
    public static JsonObject performCaress(
            OalgoCompanionEntity companion,
            String targetName,
            String style,
            Float durationSec
    ) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        LivingEntity target = resolveSocialTarget(companion, targetName);
        if (target == null) {
            return JsonUtil.err("TARGET_NOT_FOUND",
                    "No online player or target found for caress"
                            + (targetName != null && !targetName.isBlank() ? ": " + targetName : ""));
        }
        return performCaress(companion, target, style, durationSec);
    }

    /**
     * Navigates/steps cleanly right in front of {@code target} at {@link #CARESS_DISTANCE_BLOCKS}
     * (0.95 blocks), rotates smoothly toward their face/eyes, triggers warm expression, plays the
     * selected {@code caress_*}/{@code headpat_*} clip with {@code blendSec=0.35}, and returns to
     * warm {@code Smile} idle afterward.
     */
    public static JsonObject performCaress(
            OalgoCompanionEntity companion,
            LivingEntity target,
            String style,
            Float durationSec
    ) {
        return startSocialInteraction(companion, target, SocialKind.CARESS, style, durationSec);
    }

    /**
     * Picks a matching dance from all 60 dance clips (by style/family/alias or non-repeating random
     * variety), triggers {@code Happy}/{@code Smile} expression, and smoothly blends in &amp; out!
     */
    public static JsonObject performDance(
            OalgoCompanionEntity companion,
            String style,
            Float durationSec
    ) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        AnimationEntry dance = pickDance(companion.getUUID(), style);
        float safeDuration = clampDurationSec(
                (durationSec != null && Float.isFinite(durationSec) && durationSec > 0.0f)
                        ? durationSec : DEFAULT_DANCE_DURATION_SEC);

        standUpIfUnpinned(companion);
        CompanionPathNavigator.stop(companion);

        long nowTick = currentTick(companion);
        String exprHint = dance.expressionHint().isEmpty() ? "Happy" : dance.expressionHint();
        AnimationState animState = new AnimationState(
                dance.id(),
                DEFAULT_SPEED,
                AFFECTION_BLEND_SEC,
                true,
                LAYER_FULL_BODY,
                safeDuration,
                nowTick,
                exprHint,
                "",
                null,
                null
        );

        applyStateToEntity(companion, animState, true, true, null);
        companion.setStatusText("Dancing (" + dance.displayName() + ")");
        CompanionAutoEmoteController.triggerInteractionExpression(
                companion, exprHint, Math.max(3, Math.round(safeDuration)));

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", companion.getCompanionName());
        o.addProperty("uuid", companion.getStringUUID());
        o.addProperty("animId", dance.id());
        o.addProperty("displayName", dance.displayName());
        o.addProperty("category", dance.category());
        o.addProperty("style", style == null ? "" : style.trim());
        o.addProperty("blendSec", animState.blendSec());
        o.addProperty("durationSec", safeDuration);
        o.addProperty("expressionHint", exprHint);
        o.addProperty("animationJson", animState.toJsonString());
        o.add("animation", animState.toJson());
        o.addProperty("message", companion.getCompanionName() + " dancing " + dance.displayName());
        return o;
    }

    /**
     * Non-manual action animation hook for combat/work/survival callers (melee combos, bow/gun
     * recoil, block placement). Respects active manual animations (hugs, caresses, dances, explicit
     * {@code playAnimation}) so autonomous action clips never stomp player-requested emotes.
     */
    public static boolean triggerActionAnimation(
            OalgoCompanionEntity companion,
            String animId,
            float speed,
            float blendSec,
            boolean loop,
            String layer,
            float durationSec
    ) {
        if (companion == null || companion.level().isClientSide() || !companion.isAlive()) {
            return false;
        }
        Optional<AnimationEntry> found = resolveAnimation(animId);
        if (found.isEmpty()) {
            return false;
        }
        RuntimeAnimState st = stateOf(companion.getUUID());
        synchronized (st) {
            if (st.manual || st.social != null) {
                return false;
            }
        }
        AnimationEntry entry = found.get();
        long nowTick = currentTick(companion);
        float safeDur = (Float.isFinite(durationSec) && durationSec > 0.0f)
                ? clampDurationSec(durationSec) : entry.defaultDurationSec();
        String safeLayer = (layer != null && !layer.isBlank()) ? normalizeLayer(layer) : entry.defaultLayer();
        AnimationState animState = new AnimationState(
                entry.id(),
                clampSpeed(speed > 0.0f ? speed : DEFAULT_SPEED),
                clampBlendSec(blendSec > 0.0f ? blendSec : entry.defaultBlendSec()),
                loop,
                safeLayer,
                safeDur,
                nowTick,
                entry.expressionHint(),
                "",
                null,
                null
        );
        applyStateToEntity(companion, animState, false, false, null);
        return true;
    }

    /**
     * Idempotent server-side per-tick orchestrator invoked from {@link CompanionGoals} and
     * {@link CompanionAutoEmoteController}. Safe to call more than once per server tick (deduped by
     * {@code level.getGameTime()}), zero unbounded world scans, {@code < 0.05 ms/tick}.
     */
    public static void tick(OalgoCompanionEntity companion) {
        if (companion == null || companion.level().isClientSide() || !companion.isAlive()) {
            return;
        }
        if (!(companion.level() instanceof ServerLevel level)) {
            return;
        }
        long nowTick = level.getGameTime();
        long nowMs = System.currentTimeMillis();
        UUID id = companion.getUUID();
        RuntimeAnimState st = stateOf(id);

        ActiveSocialInteraction activeSocial;
        boolean runMicroLifeCheck = false;
        boolean expiredNow = false;
        boolean clearSettledAutoNow = false;
        boolean warmSmileOnExpire = false;
        String expiredLayer = LAYER_FULL_BODY;

        synchronized (st) {
            if (st.lastTickedGameTime == nowTick) {
                return;
            }
            st.lastTickedGameTime = nowTick;
            activeSocial = st.social;

            if (activeSocial == null && st.active.isActive()) {
                boolean expired = (st.expiresAtTick >= 0L)
                        ? (nowTick >= st.expiresAtTick)
                        : ((st.expiresAtMs > 0L && nowMs >= st.expiresAtMs)
                        || isExpiredAtTick(st.active, nowTick));
                if (expired) {
                    expiredLayer = st.active.layer();
                    st.active = AnimationState.autoFade(nowTick, expiredLayer, DEFAULT_RETURN_BLEND_SEC);
                    st.manual = false;
                    st.expiresAtTick = -1L;
                    st.expiresAtMs = 0L;
                    st.autoClearAtTick = nowTick + AUTO_CLEAR_SETTLE_TICKS;
                    warmSmileOnExpire = st.returnWarmSmile;
                    st.returnWarmSmile = false;
                    expiredNow = true;
                }
            } else if (activeSocial == null && !st.active.isActive()
                    && st.autoClearAtTick >= 0L && nowTick >= st.autoClearAtTick) {
                st.autoClearAtTick = -1L;
                clearSettledAutoNow = true;
            } else if (activeSocial == null && !st.active.isActive()
                    && st.autoClearAtTick < 0L && companion.hasActiveAnimation()) {
                // Rehydrate or expire persisted NBT FbxAnimJson reloaded after server restart/chunk load.
                AnimationState persisted = parseAnimationState(companion.getAnimationJson());
                AnimationState reconciled = reconcilePersistedState(persisted, nowTick);
                if (!reconciled.isActive()) {
                    expiredLayer = persisted.layer();
                    st.active = AnimationState.autoFade(nowTick, expiredLayer, DEFAULT_RETURN_BLEND_SEC);
                    st.manual = false;
                    st.expiresAtTick = -1L;
                    st.expiresAtMs = 0L;
                    st.autoClearAtTick = nowTick + AUTO_CLEAR_SETTLE_TICKS;
                    st.returnWarmSmile = false;
                    expiredNow = true;
                } else {
                    st.active = reconciled;
                    st.manual = isPersistedManualAnimation(reconciled);
                    if (reconciled.durationSec() > 0.0f) {
                        long durTicks = Math.max(1L, Math.round(reconciled.durationSec() * 20.0));
                        st.expiresAtTick = reconciled.startedAtTick() + durTicks;
                    } else {
                        st.expiresAtTick = -1L;
                    }
                    st.expiresAtMs = 0L;
                    st.autoClearAtTick = -1L;
                }
            }

            if (++st.microLifeCheckCounter >= MICRO_LIFE_CHECK_INTERVAL_TICKS) {
                st.microLifeCheckCounter = 0;
                runMicroLifeCheck = true;
            }
        }

        if (activeSocial != null) {
            tickSocialInteraction(companion, level, st, activeSocial, nowTick, nowMs);
            return;
        }

        if (expiredNow) {
            companion.setAnimationJson(AnimationState.autoFade(nowTick, expiredLayer, DEFAULT_RETURN_BLEND_SEC).toJsonString());
            restoreSocialStatusText(companion);
            if (warmSmileOnExpire) {
                CompanionAutoEmoteController.notifyWarmReturn(companion);
            } else {
                CompanionAutoEmoteController.clearInteractionExpression(companion);
            }
            CompanionNetworking.markRosterDirty();
        } else if (clearSettledAutoNow) {
            companion.clearAnimation();
        }

        if (runMicroLifeCheck) {
            tickAutonomousMicroLife(companion, level, st, nowTick, nowMs);
        }
    }

    // -------------------------------------------------------------------------
    // Query & Lifecycle Helpers
    // -------------------------------------------------------------------------

    public static boolean hasActiveAnimation(UUID companionId) {
        if (companionId == null) {
            return false;
        }
        RuntimeAnimState st = STATES.get(companionId);
        if (st == null) {
            return false;
        }
        synchronized (st) {
            return st.active.isActive() || st.social != null;
        }
    }

    public static boolean hasActiveManualAnimation(UUID companionId) {
        if (companionId == null) {
            return false;
        }
        RuntimeAnimState st = STATES.get(companionId);
        if (st == null) {
            return false;
        }
        synchronized (st) {
            return (st.manual && st.active.isActive()) || st.social != null;
        }
    }

    public static boolean isSocialInteractionActive(UUID companionId) {
        if (companionId == null) {
            return false;
        }
        RuntimeAnimState st = STATES.get(companionId);
        if (st == null) {
            return false;
        }
        synchronized (st) {
            return st.social != null;
        }
    }

    public static AnimationState getActiveState(UUID companionId) {
        if (companionId == null) {
            return AnimationState.AUTO;
        }
        RuntimeAnimState st = STATES.get(companionId);
        if (st == null) {
            return AnimationState.AUTO;
        }
        synchronized (st) {
            return st.active;
        }
    }

    public static void clearState(UUID companionId) {
        if (companionId != null) {
            STATES.remove(companionId);
        }
    }

    public static void clearAllStates() {
        STATES.clear();
    }

    // -------------------------------------------------------------------------
    // Internal Social Interaction & Micro-Life Execution
    // -------------------------------------------------------------------------

    private static JsonObject startSocialInteraction(
            OalgoCompanionEntity companion,
            LivingEntity target,
            SocialKind kind,
            String style,
            Float durationSec
    ) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        if (target == null || !target.isAlive() || target == companion) {
            return JsonUtil.err("INVALID_TARGET", "Target entity is missing or not alive");
        }
        if (!(companion.level() instanceof ServerLevel compLevel)
                || !(target.level() instanceof ServerLevel targetLevel)) {
            return JsonUtil.err("SERVER_ONLY", "Social interaction requires server level");
        }

        AnimationEntry clip = kind == SocialKind.HUG
                ? pickHug(companion.getUUID(), style)
                : pickCaress(companion.getUUID(), style);
        double desiredDist = kind == SocialKind.HUG ? HUG_DISTANCE_BLOCKS : CARESS_DISTANCE_BLOCKS;
        float defaultDur = kind == SocialKind.HUG ? DEFAULT_HUG_DURATION_SEC : DEFAULT_CARESS_DURATION_SEC;
        float safeDur = clampDurationSec(
                (durationSec != null && Float.isFinite(durationSec) && durationSec > 0.0f)
                        ? durationSec : defaultDur);
        boolean behind = "hug_from_behind".equals(clip.id());

        standUpIfUnpinned(companion);

        // Cross-dimension or far away: safely teleport near target before gentle approach.
        boolean sameDim = compLevel.dimension().equals(targetLevel.dimension());
        double currentDist = sameDim ? companion.distanceTo(target) : Double.MAX_VALUE;
        if (!sameDim || currentDist > APPROACH_TELEPORT_THRESHOLD) {
            CompanionPathNavigator.teleportNear(companion, targetLevel, target.blockPosition());
            currentDist = companion.distanceTo(target);
        }

        ProximityAlignment align = computeSafeLiveAlignment(companion, target, desiredDist, behind);
        ActiveSocialInteraction interaction = new ActiveSocialInteraction(
                kind,
                target.getUUID(),
                target.getName().getString(),
                clip,
                desiredDist,
                safeDur,
                behind
        );

        long nowTick = currentTick(companion);
        long nowMs = System.currentTimeMillis();
        RuntimeAnimState st = stateOf(companion.getUUID());
        boolean immediatePerform = currentDist <= desiredDist + 0.55;

        if (immediatePerform) {
            beginSocialPerforming(companion, target, st, interaction, align, nowTick, nowMs);
        } else {
            synchronized (st) {
                st.social = interaction;
                st.manual = true;
            }
            companion.setStatusText("Approaching " + interaction.targetName);
            stepTowardAlignment(companion, align, target);
        }

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", companion.getCompanionName());
        o.addProperty("uuid", companion.getStringUUID());
        o.addProperty("kind", kind == SocialKind.HUG ? "hug" : "caress");
        o.addProperty("animId", clip.id());
        o.addProperty("displayName", clip.displayName());
        o.addProperty("targetUuid", target.getStringUUID());
        o.addProperty("targetName", interaction.targetName);
        o.addProperty("desiredDistance", desiredDist);
        o.addProperty("blendSec", AFFECTION_BLEND_SEC);
        o.addProperty("durationSec", safeDur);
        o.addProperty("phase", immediatePerform ? "performing" : "approaching");
        o.addProperty("expressionHint", clip.expressionHint().isEmpty() ? "Blush" : clip.expressionHint());
        o.addProperty("standX", round3(align.standX()));
        o.addProperty("standY", round3(align.standY()));
        o.addProperty("standZ", round3(align.standZ()));
        o.addProperty("animationJson", companion.getAnimationJson());
        o.addProperty("message", companion.getCompanionName()
                + (kind == SocialKind.HUG ? " hugging " : " caressing ")
                + interaction.targetName + " (" + clip.id() + ")");
        return o;
    }

    private static void tickSocialInteraction(
            OalgoCompanionEntity companion,
            ServerLevel level,
            RuntimeAnimState st,
            ActiveSocialInteraction social,
            long nowTick,
            long nowMs
    ) {
        LivingEntity target = findEntityByUuid(level, social.targetUuid);
        if (target == null || !target.isAlive()
                || !target.level().dimension().equals(level.dimension())) {
            finishSocialInteraction(companion, st, nowTick, false);
            return;
        }

        ProximityAlignment align = computeSafeLiveAlignment(companion, target, social.desiredDistance, social.behindTarget);

        if (social.phase == SocialPhase.APPROACHING) {
            social.approachTicks++;
            double distToSpot = Math.hypot(align.standX() - companion.getX(), align.standZ() - companion.getZ());
            double distToTarget = companion.distanceTo(target);
            boolean closeEnough = distToSpot <= APPROACH_ARRIVAL_TOLERANCE + 0.18
                    || (distToTarget <= social.desiredDistance + 0.35 && Math.abs(target.getY() - companion.getY()) <= 1.2);

            if (closeEnough || social.approachTicks >= APPROACH_TIMEOUT_TICKS) {
                if (distToTarget > social.desiredDistance + 2.5 && social.approachTicks >= APPROACH_TIMEOUT_TICKS) {
                    finishSocialInteraction(companion, st, nowTick, false);
                    return;
                }
                beginSocialPerforming(companion, target, st, social, align, nowTick, nowMs);
            } else {
                stepTowardAlignment(companion, align, target);
            }
            return;
        }

        // PERFORMING phase: gently hold distance & face target's eyes/shoulders every tick.
        smoothFaceTarget(companion, target);
        double distNow = Math.hypot(target.getX() - companion.getX(), target.getZ() - companion.getZ());
        if (distNow > social.desiredDistance + 0.45 && distNow < 3.5) {
            companion.getMoveControl().setWantedPosition(align.standX(), align.standY(), align.standZ(), 0.75);
        } else {
            companion.getNavigation().stop();
        }

        // Refresh synced look-target yaw/pitch every 4 ticks if target moved noticeably
        if ((nowTick - social.performingStartedTick) % 4L == 0L) {
            float[] lookAngles = computeFacingAngles(
                    companion.getX(), companion.getEyeY(), companion.getZ(),
                    target.getX(), target.getY() + target.getEyeHeight() * 0.92, target.getZ());
            float relYaw = wrapDegrees(lookAngles[0] - companion.getYRot());
            float pitch = lookAngles[1];
            AnimationState updated = null;
            synchronized (st) {
                if (st.active.isActive()) {
                    float prevYaw = st.active.targetYaw() != null ? st.active.targetYaw() : 0.0f;
                    float prevPitch = st.active.targetPitch() != null ? st.active.targetPitch() : 0.0f;
                    if (Math.abs(wrapDegrees(relYaw - prevYaw)) > 3.0f
                            || Math.abs(pitch - prevPitch) > 3.0f) {
                        updated = new AnimationState(
                                st.active.animId(),
                                st.active.speed(),
                                st.active.blendSec(),
                                st.active.loop(),
                                st.active.layer(),
                                st.active.durationSec(),
                                st.active.startedAtTick(),
                                st.active.expressionHint(),
                                st.active.targetUuid(),
                                relYaw,
                                pitch
                        );
                        st.active = updated;
                    }
                }
            }
            if (updated != null) {
                companion.setAnimationJson(updated.toJsonString());
            }
        }

        boolean expired;
        synchronized (st) {
            expired = (st.expiresAtTick >= 0L)
                    ? (nowTick >= st.expiresAtTick)
                    : (st.expiresAtMs > 0L && nowMs >= st.expiresAtMs);
        }
        if (expired) {
            finishSocialInteraction(companion, st, nowTick, true);
        }
    }

    private static void beginSocialPerforming(
            OalgoCompanionEntity companion,
            LivingEntity target,
            RuntimeAnimState st,
            ActiveSocialInteraction social,
            ProximityAlignment align,
            long nowTick,
            long nowMs
    ) {
        social.phase = SocialPhase.PERFORMING;
        social.performingStartedTick = nowTick;

        CompanionPathNavigator.stop(companion);
        // Gentle final step into exact affectionate distance if slightly off.
        double dx = align.standX() - companion.getX();
        double dz = align.standZ() - companion.getZ();
        double horizErr = Math.hypot(dx, dz);
        if (horizErr > 0.12 && horizErr < 1.25 && Math.abs(align.standY() - companion.getY()) <= 0.8) {
            companion.getMoveControl().setWantedPosition(align.standX(), align.standY(), align.standZ(), 0.85);
        }

        smoothFaceTarget(companion, target);

        String exprHint = !social.clip.expressionHint().isEmpty()
                ? social.clip.expressionHint()
                : (social.kind == SocialKind.HUG ? "Blush" : "Soft Smile");

        float[] lookAngles = computeFacingAngles(
                companion.getX(), companion.getEyeY(), companion.getZ(),
                target.getX(), target.getY() + target.getEyeHeight() * 0.92, target.getZ());
        float relYaw = wrapDegrees(lookAngles[0] - companion.getYRot());

        AnimationState animState = new AnimationState(
                social.clip.id(),
                DEFAULT_SPEED,
                AFFECTION_BLEND_SEC,
                true,
                LAYER_FULL_BODY,
                social.durationSec,
                nowTick,
                exprHint,
                target.getStringUUID(),
                relYaw,
                lookAngles[1]
        );

        long durTicks = Math.max(1L, Math.round(social.durationSec * 20.0));
        synchronized (st) {
            st.social = social;
            st.active = animState;
            st.manual = true;
            st.expiresAtTick = nowTick + durTicks;
            st.expiresAtMs = nowMs + Math.round(social.durationSec * 1000.0);
            st.autoClearAtTick = -1L;
            st.returnWarmSmile = true;
        }

        companion.setAnimationJson(animState.toJsonString());
        companion.setStatusText((social.kind == SocialKind.HUG ? "Hugging " : "Caressing ") + social.targetName);
        CompanionAutoEmoteController.triggerInteractionExpression(
                companion, exprHint, Math.max(3, Math.round(social.durationSec)));
        CompanionNetworking.markRosterDirty();
    }

    private static void finishSocialInteraction(
            OalgoCompanionEntity companion,
            RuntimeAnimState st,
            long nowTick,
            boolean warmReturn
    ) {
        synchronized (st) {
            st.social = null;
            st.active = AnimationState.autoFade(nowTick, LAYER_FULL_BODY, DEFAULT_RETURN_BLEND_SEC);
            st.manual = false;
            st.expiresAtTick = -1L;
            st.expiresAtMs = 0L;
            st.autoClearAtTick = nowTick + AUTO_CLEAR_SETTLE_TICKS;
            st.returnWarmSmile = false;
        }
        companion.setAnimationJson(AnimationState.autoFade(nowTick, LAYER_FULL_BODY, DEFAULT_RETURN_BLEND_SEC).toJsonString());
        restoreSocialStatusText(companion);
        if (warmReturn) {
            CompanionAutoEmoteController.notifyWarmReturn(companion);
        } else {
            CompanionAutoEmoteController.clearInteractionExpression(companion);
        }
        CompanionNetworking.markRosterDirty();
    }

    private static void tickAutonomousMicroLife(
            OalgoCompanionEntity companion,
            ServerLevel level,
            RuntimeAnimState st,
            long nowTick,
            long nowMs
    ) {
        if (!companion.isAutoEmotes()) {
            return;
        }
        boolean hasTask = CompanionTaskQueue.get(companion).hasActiveTask()
                && !CompanionTaskQueue.get(companion).isPaused();
        LivingEntity target = companion.getTarget();
        CompanionActionExecutor.BehaviorState behavior = CompanionActionExecutor.getBehavior(companion.getUUID());
        boolean guardingThreat = behavior != null
                && behavior.mode == CompanionActionExecutor.BehaviorMode.GUARD
                && CompanionAutoEmoteController.isGuardCombatStatus(companion.getStatusText());
        boolean inCombat = (target != null && target.isAlive()) || guardingThreat || companion.isAggressive();

        boolean combatVictoryNow = false;
        boolean giftReceivedNow = false;
        boolean hasManual;
        boolean hasActive;
        synchronized (st) {
            if (st.wasInCombat && !inCombat && companion.getHealth() >= companion.getMaxHealth() * 0.35f) {
                combatVictoryNow = true;
            }
            st.wasInCombat = inCombat;

            long giftTs = companion.getLastGiftTimeMs();
            if (giftTs > st.lastSeenGiftMs) {
                st.lastSeenGiftMs = giftTs;
                giftReceivedNow = true;
            }
            hasManual = st.manual || st.social != null;
            hasActive = st.active.isActive() || st.social != null;
        }

        if (hasTask || hasManual || hasActive) {
            return;
        }

        boolean navigating = companion.getNavigation() != null && !companion.getNavigation().isDone();
        boolean moving = companion.getDeltaMovement().horizontalDistanceSqr() > 0.0025;
        boolean calmIdle = !inCombat && !hasTask && !navigating && !moving
                && companion.getFbxPose().isEmpty();
        boolean raining = level.isRainingAt(companion.blockPosition());
        boolean ownerNearForHug = false;
        if (giftReceivedNow) {
            Optional<ServerPlayer> ownerOpt = companion.findOnlineOwner();
            if (ownerOpt.isPresent()) {
                ServerPlayer owner = ownerOpt.get();
                ownerNearForHug = owner.level().dimension().equals(level.dimension())
                        && companion.distanceToSqr(owner) <= 2.2 * 2.2;
            }
        }

        MicroLifeSnapshot snap = new MicroLifeSnapshot(
                companion.getUUID(),
                companion.isAutoEmotes(),
                hasTask,
                hasManual,
                hasActive,
                inCombat,
                combatVictoryNow,
                giftReceivedNow,
                ownerNearForHug,
                raining,
                calmIdle,
                companion.onGround(),
                companion.isInWater(),
                companion.getHealth(),
                companion.getMaxHealth()
        );

        Optional<MicroLifeTrigger> decision = evaluateMicroLife(snap, nowMs);
        if (decision.isEmpty()) {
            return;
        }
        MicroLifeTrigger trigger = decision.get();
        AnimationState animState = new AnimationState(
                trigger.animId(),
                DEFAULT_SPEED,
                trigger.blendSec(),
                false,
                trigger.layer(),
                trigger.durationSec(),
                nowTick,
                trigger.expressionHint(),
                "",
                null,
                null
        );
        applyStateToEntity(companion, animState, false, false, null);
        if ("combat_victory".equals(trigger.reason())) {
            CompanionAutoEmoteController.notifyCombatVictory(companion);
        }
    }

    private static void applyStateToEntity(
            OalgoCompanionEntity companion,
            AnimationState animState,
            boolean manual,
            boolean returnWarmSmile,
            ActiveSocialInteraction social
    ) {
        long nowMs = System.currentTimeMillis();
        RuntimeAnimState st = stateOf(companion.getUUID());
        synchronized (st) {
            st.active = animState;
            st.manual = manual && animState.isActive();
            st.social = social;
            st.autoClearAtTick = -1L;
            st.returnWarmSmile = returnWarmSmile;
            if (animState.isActive() && animState.durationSec() > 0.0f) {
                long durTicks = Math.max(1L, Math.round(animState.durationSec() * 20.0));
                st.expiresAtTick = animState.startedAtTick() + durTicks;
                st.expiresAtMs = nowMs + Math.round(animState.durationSec() * 1000.0);
            } else {
                st.expiresAtTick = -1L;
                st.expiresAtMs = 0L;
            }
        }
        companion.setAnimationJson(animState.toJsonString());
        CompanionNetworking.markRosterDirty();
    }

    private static ProximityAlignment computeSafeLiveAlignment(
            OalgoCompanionEntity companion,
            LivingEntity target,
            double desiredDist,
            boolean behindTarget
    ) {
        ProximityAlignment ideal = computeAffectionAlignment(
                target.getX(), target.getY(), target.getZ(),
                target.getYRot(), target.getEyeHeight(), companion.getEyeHeight(),
                desiredDist, behindTarget);

        if (!(companion.level() instanceof ServerLevel level)) {
            return ideal;
        }
        if (isPassableStandSpot(level, ideal.standX(), ideal.standY(), ideal.standZ())) {
            return ideal;
        }
        // Try angled offsets around target so walls never block a hug/caress!
        for (double deltaDeg : APPROACH_FALLBACK_ANGLES_DEG) {
            if (deltaDeg == 0.0) {
                continue;
            }
            ProximityAlignment alt = computeAffectionAlignment(
                    target.getX(), target.getY(), target.getZ(),
                    target.getYRot() + (float) deltaDeg,
                    target.getEyeHeight(), companion.getEyeHeight(),
                    desiredDist, behindTarget);
            if (isPassableStandSpot(level, alt.standX(), alt.standY(), alt.standZ())) {
                return alt;
            }
        }
        return ideal;
    }

    private static boolean isPassableStandSpot(ServerLevel level, double x, double y, double z) {
        BlockPos feet = BlockPos.containing(x, y, z);
        if (!level.isLoaded(feet)) {
            return false;
        }
        BlockState feetState = level.getBlockState(feet);
        BlockState headState = level.getBlockState(feet.above());
        if (!feetState.getFluidState().isEmpty() || !headState.getFluidState().isEmpty()) {
            return false;
        }
        return feetState.getCollisionShape(level, feet).isEmpty()
                && headState.getCollisionShape(level, feet.above()).isEmpty();
    }

    private static void stepTowardAlignment(
            OalgoCompanionEntity companion,
            ProximityAlignment align,
            LivingEntity target
    ) {
        double horizDist = Math.hypot(align.standX() - companion.getX(), align.standZ() - companion.getZ());
        if (horizDist <= APPROACH_STEP_IN_RADIUS) {
            companion.getNavigation().stop();
            companion.getMoveControl().setWantedPosition(align.standX(), align.standY(), align.standZ(), 1.05);
        } else {
            CompanionPathNavigator.moveTo(companion, align.standX(), align.standY(), align.standZ(), 1.25, 0.45);
        }
        smoothFaceTarget(companion, target);
    }

    private static void smoothFaceTarget(OalgoCompanionEntity companion, LivingEntity target) {
        double aimY = target.getY() + target.getEyeHeight() * 0.92;
        float[] angles = computeFacingAngles(
                companion.getX(), companion.getEyeY(), companion.getZ(),
                target.getX(), aimY, target.getZ());
        float nextYaw = stepAngleToward(companion.getYRot(), angles[0], MAX_TURN_STEP_DEG_PER_TICK);
        float nextPitch = stepAngleToward(companion.getXRot(), angles[1], 12.0f);
        companion.setYRot(nextYaw);
        companion.setYBodyRot(nextYaw);
        companion.setYHeadRot(nextYaw);
        companion.setXRot(nextPitch);
        companion.getLookControl().setLookAt(target.getX(), aimY, target.getZ(), 25.0F, 25.0F);
    }

    private static void standUpIfUnpinned(OalgoCompanionEntity companion) {
        if (!companion.getFbxPose().isEmpty() && !companion.isFbxPoseLock()) {
            companion.setFbxPose("");
        }
    }

    private static void restoreSocialStatusText(OalgoCompanionEntity companion) {
        String st = companion.getStatusText();
        if (st.startsWith("Hugging ") || st.startsWith("Caressing ")
                || st.startsWith("Dancing ") || st.startsWith("Approaching ")) {
            companion.setStatusText("Idle");
        }
    }

    private static LivingEntity resolveSocialTarget(OalgoCompanionEntity companion, String targetName) {
        if (!(companion.level() instanceof ServerLevel level)) {
            return null;
        }
        if (targetName != null && !targetName.isBlank()) {
            String trimmed = targetName.trim();
            // Try UUID first
            try {
                UUID u = UUID.fromString(trimmed);
                LivingEntity byUuid = findEntityByUuid(level, u);
                if (byUuid != null && byUuid != companion) {
                    return byUuid;
                }
            } catch (IllegalArgumentException ignored) {
            }
            // Try online player name (case-insensitive)
            for (ServerPlayer player : level.getServer().getPlayerList().getPlayers()) {
                if (player.getName().getString().equalsIgnoreCase(trimmed)) {
                    return player;
                }
            }
            return null;
        }
        Optional<ServerPlayer> owner = companion.findOnlineOwner();
        if (owner.isPresent()) {
            return owner.get();
        }
        // Fallback: nearest player in same level within 24 blocks
        ServerPlayer nearest = null;
        double bestDistSq = 24.0 * 24.0;
        for (ServerPlayer player : level.players()) {
            double dSq = companion.distanceToSqr(player);
            if (dSq < bestDistSq) {
                bestDistSq = dSq;
                nearest = player;
            }
        }
        return nearest;
    }

    private static LivingEntity findEntityByUuid(ServerLevel level, UUID uuid) {
        if (level == null || uuid == null) {
            return null;
        }
        ServerPlayer player = level.getServer().getPlayerList().getPlayer(uuid);
        if (player != null) {
            return player;
        }
        Entity e = level.getEntity(uuid);
        return e instanceof LivingEntity living ? living : null;
    }

    private static long currentTick(OalgoCompanionEntity companion) {
        if (companion != null && companion.level() != null) {
            return companion.level().getGameTime();
        }
        return 0L;
    }

    private static boolean isPersistedManualAnimation(AnimationState state) {
        if (state == null || !state.isActive()) {
            return false;
        }
        if (state.durationSec() <= 0.0f || !state.targetUuid().isEmpty()) {
            return true;
        }
        String id = state.animId();
        return id.startsWith("hug_") || id.startsWith("caress_") || id.startsWith("headpat_")
                || id.startsWith("dance_") || id.startsWith("pose_") || id.startsWith("emote_")
                || id.startsWith("cuddle_") || id.startsWith("kiss_") || id.startsWith("blow_kiss")
                || id.startsWith("heart_hands") || id.startsWith("hold_hands_") || id.startsWith("lean_on_")
                || id.startsWith("nuzzle_");
    }

    // -------------------------------------------------------------------------
    // Internal Normalization, Matching & Non-Repeating Variety Helpers
    // -------------------------------------------------------------------------

    public static String normalizeLayer(String rawLayer) {
        if (rawLayer == null || rawLayer.isBlank()) {
            return LAYER_FULL_BODY;
        }
        String norm = rawLayer.trim().toUpperCase(Locale.ROOT).replace('-', '_').replace(' ', '_');
        if (norm.equals("BASE") || norm.equals("FULL") || norm.equals("ALL") || norm.equals("BODY")) {
            return LAYER_FULL_BODY;
        }
        if (norm.equals("OVERLAY") || norm.equals("UPPER") || norm.equals("TORSO") || norm.equals("ACTION")) {
            return LAYER_UPPER_BODY;
        }
        if (norm.equals("LOWER") || norm.equals("LEGS")) {
            return LAYER_LOWER_BODY;
        }
        if (norm.equals("ARMS") || norm.equals("ARM")) {
            return LAYER_ARMS_ONLY;
        }
        if (norm.equals("LEFT_ARM") || norm.equals("LEFT")) {
            return LAYER_LEFT_ARM_ONLY;
        }
        if (norm.equals("RIGHT_ARM") || norm.equals("RIGHT")) {
            return LAYER_RIGHT_ARM_ONLY;
        }
        if (norm.equals("HEAD") || norm.equals("FACE")) {
            return LAYER_HEAD_ONLY;
        }
        if (norm.equals("HANDS") || norm.equals("HAND")) {
            return LAYER_HANDS_ONLY;
        }
        if (norm.equals("TAIL") || norm.equals("EARS") || norm.equals("TAIL_EARS")) {
            return LAYER_TAIL_EARS_ONLY;
        }
        return VALID_LAYERS.contains(norm) ? norm : LAYER_FULL_BODY;
    }

    public static boolean isClearAnimationToken(String raw) {
        if (raw == null || raw.isBlank()) {
            return true;
        }
        String low = normalizeToken(raw);
        return low.equals("auto") || low.equals("none") || low.equals("off")
                || low.equals("clear") || low.equals("stop") || low.equals("reset")
                || low.equals("ferma") || low.equals("basta");
    }

    private static String normalizeAnimId(String raw) {
        if (raw == null || raw.isBlank()) {
            return ANIM_AUTO;
        }
        String trimmed = raw.trim().toLowerCase(Locale.ROOT);
        if (trimmed.equals("none") || trimmed.equals("off") || trimmed.equals("clear")) {
            return ANIM_AUTO;
        }
        return trimmed;
    }

    public static float clampSpeed(float raw) {
        if (!Float.isFinite(raw) || raw <= 0.0f) {
            return DEFAULT_SPEED;
        }
        return Math.max(MIN_SPEED, Math.min(MAX_SPEED, raw));
    }

    public static float clampBlendSec(float raw) {
        if (!Float.isFinite(raw) || raw <= 0.0f) {
            return DEFAULT_BLEND_SEC;
        }
        return Math.max(MIN_BLEND_SEC, Math.min(MAX_BLEND_SEC, raw));
    }

    public static float clampDurationSec(float raw) {
        if (!Float.isFinite(raw) || raw <= 0.0f) {
            return 0.0f;
        }
        return Math.max(MIN_DURATION_SEC, Math.min(MAX_DURATION_SEC, raw));
    }

    private static float round3(float v) {
        return Math.round(v * 1000.0f) / 1000.0f;
    }

    private static double round3(double v) {
        return Math.round(v * 1000.0) / 1000.0;
    }

    private static List<AnimationEntry> filterByCategory(String rawCategory) {
        if (rawCategory == null || rawCategory.isBlank()) {
            return new ArrayList<>(CATALOG.values());
        }
        String norm = normalizeToken(rawCategory);
        if (norm.isEmpty() || norm.equals("all") || norm.equals("tutte") || norm.equals("tutti")) {
            return new ArrayList<>(CATALOG.values());
        }
        if (norm.equals("hug") || norm.equals("hugs") || norm.equals("abbraccio") || norm.equals("abbracci")) {
            return ALL_HUGS;
        }
        if (norm.equals("caress") || norm.equals("caresses") || norm.equals("carezza") || norm.equals("carezze")
                || norm.equals("headpat") || norm.equals("cuddle") || norm.equals("coccole")) {
            return ALL_CARESSES;
        }
        if (norm.equals("affection") || norm.equals("affetto")) {
            return BY_CATEGORY.getOrDefault("affection", List.of());
        }
        if (norm.equals("dance") || norm.equals("dances") || norm.equals("danza") || norm.equals("danze")
                || norm.equals("ballo") || norm.equals("balli")) {
            return ALL_DANCES;
        }
        String danceFamily = mapDanceFamilyQuery(norm);
        if (danceFamily != null) {
            return BY_CATEGORY.getOrDefault(danceFamily, List.of());
        }
        if (norm.equals("combat") || norm.equals("combattimento")) {
            List<AnimationEntry> both = new ArrayList<>();
            both.addAll(BY_CATEGORY.getOrDefault("combat_melee", List.of()));
            both.addAll(BY_CATEGORY.getOrDefault("combat_ranged", List.of()));
            return both;
        }
        if (norm.equals("melee") || norm.equals("mischia") || norm.equals("spada")) {
            return BY_CATEGORY.getOrDefault("combat_melee", List.of());
        }
        if (norm.equals("ranged") || norm.equals("gun") || norm.equals("bow") || norm.equals("sparo")) {
            return BY_CATEGORY.getOrDefault("combat_ranged", List.of());
        }
        if (norm.equals("idle") || norm.equals("movement") || norm.equals("movimento") || norm.equals("locomotion")) {
            return BY_CATEGORY.getOrDefault("locomotion", List.of());
        }
        if (norm.equals("work") || norm.equals("lavoro") || norm.equals("crafting") || norm.equals("mining")) {
            return BY_CATEGORY.getOrDefault("work", List.of());
        }
        if (norm.equals("survival") || norm.equals("surv") || norm.equals("sopravvivenza")) {
            return BY_CATEGORY.getOrDefault("survival", List.of());
        }
        if (norm.equals("social") || norm.equals("sociale")) {
            return BY_CATEGORY.getOrDefault("social", List.of());
        }
        if (norm.equals("emotional") || norm.equals("emotion") || norm.equals("emotions") || norm.equals("emozioni")) {
            return BY_CATEGORY.getOrDefault("emotional", List.of());
        }
        if (norm.equals("emote") || norm.equals("emotes")) {
            List<AnimationEntry> emotes = new ArrayList<>();
            emotes.addAll(BY_CATEGORY.getOrDefault("social", List.of()));
            emotes.addAll(BY_CATEGORY.getOrDefault("emotional", List.of()));
            return emotes;
        }
        if (norm.equals("relax") || norm.equals("riposo") || norm.equals("sit") || norm.equals("lay")) {
            return BY_CATEGORY.getOrDefault("relax", List.of());
        }
        if (norm.equals("fantasy") || norm.equals("magic") || norm.equals("magia")) {
            return BY_CATEGORY.getOrDefault("fantasy", List.of());
        }
        if (norm.equals("pose") || norm.equals("poses") || norm.equals("pose_relax") || norm.equals("relax_fantasy")) {
            List<AnimationEntry> poses = new ArrayList<>();
            poses.addAll(BY_CATEGORY.getOrDefault("relax", List.of()));
            poses.addAll(BY_CATEGORY.getOrDefault("fantasy", List.of()));
            return poses;
        }
        return BY_CATEGORY.getOrDefault(norm, List.of());
    }

    private static String mapDanceFamilyQuery(String norm) {
        if (norm == null || norm.isEmpty()) {
            return null;
        }
        if (norm.equals("dance_pop") || norm.equals("pop") || norm.equals("kpop") || norm.equals("disco") || norm.equals("idol")) {
            return "dance_pop";
        }
        if (norm.equals("dance_cute") || norm.equals("cute") || norm.equals("kawaii") || norm.equals("carina") || norm.equals("dolce")) {
            return "dance_cute";
        }
        if (norm.equals("dance_electronic") || norm.equals("electronic") || norm.equals("electro")
                || norm.equals("rave") || norm.equals("cyber") || norm.equals("elettronica")) {
            return "dance_electronic";
        }
        if (norm.equals("dance_classical") || norm.equals("classical") || norm.equals("classica")
                || norm.equals("ballet") || norm.equals("balletto") || norm.equals("ballroom")
                || norm.equals("elegante")) {
            return "dance_classical";
        }
        if (norm.equals("dance_hiphop") || norm.equals("hiphop") || norm.equals("hip_hop")
                || norm.equals("hip hop") || norm.equals("street") || norm.equals("break")) {
            return "dance_hiphop";
        }
        if (norm.equals("dance_acrobatic") || norm.equals("acrobatic") || norm.equals("acrobatica")
                || norm.equals("acro") || norm.equals("show")) {
            return "dance_acrobatic";
        }
        return null;
    }

    private record ScoredEntry(AnimationEntry entry, int score) {
    }

    private static Optional<AnimationEntry> resolveFromPool(String query, Iterable<AnimationEntry> pool) {
        if (query == null || query.isBlank()) {
            return Optional.empty();
        }
        String trimmedLow = query.trim().toLowerCase(Locale.ROOT);
        String normQ = normalizeToken(query);
        if (normQ.isEmpty()) {
            return Optional.empty();
        }

        // Fast exact match in full catalog if pool is the full catalog
        if (pool == CATALOG.values()) {
            AnimationEntry direct = CATALOG.get(trimmedLow);
            if (direct != null) {
                return Optional.of(direct);
            }
            String aliasHit = EXACT_ALIAS_INDEX.get(normQ);
            if (aliasHit != null) {
                return Optional.ofNullable(CATALOG.get(aliasHit));
            }
        }

        AnimationEntry best = null;
        int bestScore = 0;
        for (AnimationEntry e : pool) {
            int score = scoreMatch(e, normQ);
            if (score > bestScore) {
                bestScore = score;
                best = e;
            }
        }
        return Optional.ofNullable(best);
    }

    private static int scoreMatch(AnimationEntry e, String normQ) {
        String normId = normalizeToken(e.id());
        if (normId.equals(normQ)) {
            return 1000;
        }
        String compactId = normId.replace("_", "");
        String compactQ = normQ.replace("_", "").replace(" ", "");
        if (compactId.equals(compactQ)) {
            return 960;
        }
        String normDisplay = normalizeToken(e.displayName());
        if (normDisplay.equals(normQ)) {
            return 940;
        }
        for (String alias : e.aliases()) {
            String na = normalizeToken(alias);
            if (na.equals(normQ)) {
                return 920;
            }
            if (na.replace(" ", "").replace("_", "").equals(compactQ)) {
                return 900;
            }
        }

        int best = 0;
        if (normId.startsWith(normQ) || normDisplay.startsWith(normQ)) {
            best = Math.max(best, 760);
        } else if (normId.contains(normQ) || normDisplay.contains(normQ)) {
            best = Math.max(best, 640);
        }

        for (String alias : e.aliases()) {
            String na = normalizeToken(alias);
            if (na.isEmpty()) {
                continue;
            }
            if (na.startsWith(normQ)) {
                int lenBonus = Math.min(60, normQ.length() * 5);
                best = Math.max(best, 660 + lenBonus);
            } else if (normQ.startsWith(na)) {
                int lenBonus = Math.min(50, na.length() * 4);
                best = Math.max(best, 440 + lenBonus);
            } else if (na.contains(normQ)) {
                int lenBonus = Math.min(50, normQ.length() * 4);
                best = Math.max(best, 560 + lenBonus);
            } else if (normQ.contains(na)) {
                int lenBonus = Math.min(40, na.length() * 3);
                best = Math.max(best, 400 + lenBonus);
            }
        }

        // Token-overlap fuzzy score across id + displayName + aliases + category/subcategory
        String[] qTokens = normQ.split("[_\\s]+");
        if (qTokens.length > 0) {
            int meaningfulTokens = 0;
            int matchedTokens = 0;
            for (String qt : qTokens) {
                if (qt.length() < 2) {
                    continue;
                }
                meaningfulTokens++;
                if (tokenPresentInEntry(e, qt)) {
                    matchedTokens++;
                }
            }
            if (meaningfulTokens > 0 && matchedTokens > 0) {
                int tokenScore;
                if (matchedTokens == meaningfulTokens && meaningfulTokens >= 2) {
                    tokenScore = 820 + matchedTokens * 20;
                } else {
                    tokenScore = (matchedTokens * 480) / meaningfulTokens + matchedTokens * 25;
                }
                best = Math.max(best, tokenScore);
            }
        }
        return best;
    }

    private static boolean tokenPresentInEntry(AnimationEntry e, String token) {
        if (e.id().contains(token) || normalizeToken(e.displayName()).contains(token)
                || e.category().contains(token) || e.subcategory().contains(token)) {
            return true;
        }
        String stem = token.length() >= 5 ? token.substring(0, 5) : token;
        for (String alias : e.aliases()) {
            String na = normalizeToken(alias);
            if (na.contains(token)) {
                return true;
            }
            if (token.length() >= 5 && na.length() >= 5) {
                for (String aw : na.split(" ")) {
                    if (aw.length() >= 5 && (token.startsWith(aw) || aw.startsWith(stem))) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static AnimationEntry pickNonRepeating(List<AnimationEntry> pool, Deque<String> history) {
        if (pool.isEmpty()) {
            return CATALOG.get("dance_pop_bounce");
        }
        List<AnimationEntry> candidates = new ArrayList<>();
        if (history != null) {
            synchronized (history) {
                for (AnimationEntry e : pool) {
                    if (!history.contains(e.id())) {
                        candidates.add(e);
                    }
                }
            }
        }
        List<AnimationEntry> source = candidates.isEmpty() ? pool : candidates;
        AnimationEntry chosen = source.get(ThreadLocalRandom.current().nextInt(source.size()));
        recordRecent(history, chosen.id());
        return chosen;
    }

    private static void recordRecent(Deque<String> history, String animId) {
        if (history == null || animId == null || animId.isEmpty()) {
            return;
        }
        synchronized (history) {
            history.remove(animId);
            history.addLast(animId);
            while (history.size() > RECENT_DANCE_HISTORY_SIZE) {
                history.removeFirst();
            }
        }
    }

    private static String normalizeToken(String raw) {
        if (raw == null || raw.isBlank()) {
            return "";
        }
        String decomposed = Normalizer.normalize(raw.trim().toLowerCase(Locale.ROOT), Normalizer.Form.NFD);
        StringBuilder sb = new StringBuilder(decomposed.length());
        boolean lastSep = false;
        for (int i = 0; i < decomposed.length(); i++) {
            char c = decomposed.charAt(i);
            if (Character.getType(c) == Character.NON_SPACING_MARK) {
                continue;
            }
            if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) {
                sb.append(c);
                lastSep = false;
            } else if (c == '_' || c == '-' || Character.isWhitespace(c)) {
                if (!lastSep && !sb.isEmpty()) {
                    sb.append(' ');
                    lastSep = true;
                }
            }
        }
        return sb.toString().trim();
    }

    private static RuntimeAnimState stateOf(UUID companionId) {
        return STATES.computeIfAbsent(companionId, k -> new RuntimeAnimState());
    }

    // -------------------------------------------------------------------------
    // Complete 16-Pack Master Catalog Registration (192 Clips, Bilingual IT/EN)
    // -------------------------------------------------------------------------

    private static void add(
            Map<String, AnimationEntry> m,
            String id,
            String displayName,
            String category,
            String subcategory,
            float durationSec,
            boolean loop,
            float blendSec,
            String layer,
            String expressionHint,
            String... aliases
    ) {
        m.put(id, new AnimationEntry(id, displayName, category, subcategory,
                durationSec, loop, blendSec, layer, expressionHint, List.of(aliases)));
    }

    private static void registerAll16Packs(Map<String, AnimationEntry> m) {
        // Pack 1: AffectionHugPack (12)
        add(m, "hug_warm", "Warm Hug", "affection", "hug", 4.5f, true, 0.35f, LAYER_FULL_BODY, "Blush",
                "hug", "warm hug", "abbraccio", "abbracciami", "abbraccia", "abbraccio caldo", "abbraccio dolce", "dammi un abbraccio");
        add(m, "hug_tight", "Tight Hug", "affection", "hug", 4.5f, true, 0.35f, LAYER_FULL_BODY, "Heart Eyes",
                "tight hug", "squeeze hug", "big hug", "abbraccio stretto", "abbraccio forte", "stringimi");
        add(m, "hug_side", "Side Hug", "affection", "hug", 4.0f, true, 0.35f, LAYER_FULL_BODY, "Soft Smile",
                "side hug", "abbraccio laterale", "abbraccio di lato");
        add(m, "hug_jump_excited", "Excited Jump Hug", "affection", "hug", 3.5f, false, 0.30f, LAYER_FULL_BODY, "Happy",
                "jump hug", "excited hug", "glomp", "abbraccio felice", "abbraccio salto", "saltami addosso");
        add(m, "hug_shy", "Shy Hug", "affection", "hug", 4.2f, true, 0.35f, LAYER_FULL_BODY, "Blush",
                "shy hug", "timid hug", "abbraccio timido", "abbraccio tenero");
        add(m, "hug_from_behind", "Hug From Behind", "affection", "hug", 4.5f, true, 0.35f, LAYER_FULL_BODY, "Blush",
                "back hug", "hug behind", "abbraccio da dietro", "abbracciami da dietro");
        add(m, "hug_comfort", "Comfort Hug", "affection", "hug", 5.0f, true, 0.38f, LAYER_FULL_BODY, "Soft Smile",
                "comfort hug", "consoling hug", "abbraccio di conforto", "consolami", "abbraccio rassicurante");
        add(m, "hug_spin_joy", "Joyful Spin Hug", "affection", "hug", 4.0f, false, 0.32f, LAYER_FULL_BODY, "Happy",
                "spin hug", "twirl hug", "abbraccio giro", "abbraccio gioioso");
        add(m, "hug_cradle", "Cradle Hug", "affection", "hug", 4.8f, true, 0.38f, LAYER_FULL_BODY, "Soft Smile",
                "cradle hug", "gentle embrace", "abbraccio cullato", "cullami");
        add(m, "hug_welcome_open_arms", "Open Arms Welcome", "affection", "hug", 3.6f, true, 0.35f, LAYER_FULL_BODY, "Smile",
                "open arms", "welcome hug", "braccia aperte", "vieni qui", "benvenuto");
        add(m, "hug_goodbye_linger", "Lingering Goodbye Hug", "affection", "hug", 4.8f, true, 0.38f, LAYER_FULL_BODY, "Soft Smile",
                "goodbye hug", "farewell hug", "abbraccio saluto", "abbraccio arrivederci");
        add(m, "hug_group_wide", "Wide Group Hug", "affection", "hug", 4.4f, true, 0.35f, LAYER_FULL_BODY, "Happy",
                "group hug", "wide hug", "abbraccio di gruppo", "abbraccio grande");

        // Pack 2: AffectionCaressPack (12)
        add(m, "caress_cheek", "Cheek Caress", "affection", "caress", 4.0f, true, 0.35f, LAYER_FULL_BODY, "Blush",
                "caress", "cheek caress", "carezza", "accarezza", "accarezzami", "carezza guancia", "carezza viso");
        add(m, "caress_hair", "Hair Caress", "affection", "caress", 4.2f, true, 0.35f, LAYER_FULL_BODY, "Soft Smile",
                "hair caress", "stroke hair", "carezza capelli", "accarezza capelli");
        add(m, "headpat_give", "Give Headpat", "affection", "caress", 3.8f, true, 0.35f, LAYER_FULL_BODY, "Smile",
                "headpat", "pat", "pat pat", "give headpat", "pat head", "testina", "accarezza testa", "pacca testa");
        add(m, "headpat_receive", "Receive Headpat", "affection", "caress", 4.0f, true, 0.35f, LAYER_FULL_BODY, "Blush",
                "receive headpat", "get headpat", "fatti accarezzare", "accarezzami la testa", "headpat me");
        add(m, "nuzzle_affection", "Affectionate Nuzzle", "affection", "caress", 4.0f, true, 0.35f, LAYER_FULL_BODY, "Heart Eyes",
                "nuzzle", "snuggle face", "struscia", "musino", "fusa");
        add(m, "cuddle_sit", "Sitting Cuddle", "affection", "caress", 5.0f, true, 0.38f, LAYER_FULL_BODY, "Soft Smile",
                "cuddle", "snuggle", "coccola", "coccole", "coccolami", "coccole seduta");
        add(m, "cuddle_lay", "Lying Cuddle", "affection", "caress", 5.0f, true, 0.38f, LAYER_FULL_BODY, "Soft Smile",
                "lay cuddle", "cuddle lay", "coccole sdraiata", "sdraiati con me");
        add(m, "hold_hands_sway", "Hold Hands Sway", "affection", "caress", 4.5f, true, 0.35f, LAYER_FULL_BODY, "Smile",
                "hold hands", "hand holding", "mano nella mano", "tienimi la mano", "dammi la mano");
        add(m, "kiss_cheek", "Cheek Kiss", "affection", "caress", 3.2f, false, 0.32f, LAYER_FULL_BODY, "Heart Eyes",
                "kiss", "cheek kiss", "kiss cheek", "bacio", "bacino", "bacio guancia", "dammi un bacio");
        add(m, "blow_kiss", "Blow Kiss", "affection", "caress", 2.8f, false, 0.30f, LAYER_UPPER_BODY, "Heart Eyes",
                "blow kiss", "flying kiss", "manda un bacio", "bacio volante");
        add(m, "heart_hands", "Heart Hands", "affection", "caress", 3.5f, true, 0.32f, LAYER_UPPER_BODY, "Heart Eyes",
                "heart", "heart hands", "cuore", "cuoricino", "cuore con le mani");
        add(m, "lean_on_shoulder", "Lean On Shoulder", "affection", "caress", 4.6f, true, 0.38f, LAYER_FULL_BODY, "Soft Smile",
                "lean shoulder", "shoulder lean", "appoggiati spalla", "testa sulla spalla");

        // Pack 3: DancePopPack (10)
        add(m, "dance_pop_bounce", "Pop Bounce", "dance_pop", "dance", 4.0f, true, 0.32f, LAYER_FULL_BODY, "Happy",
                "dance", "danza", "balla", "ballo", "pop dance", "pop bounce", "ballo pop");
        add(m, "dance_kpop_sharp", "K-Pop Sharp", "dance_pop", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Smile",
                "kpop", "k-pop", "kpop dance", "ballo kpop");
        add(m, "dance_idol_twirl", "Idol Twirl", "dance_pop", "dance", 4.2f, true, 0.32f, LAYER_FULL_BODY, "Happy",
                "idol", "idol dance", "idol twirl", "piroetta idol");
        add(m, "dance_shuffle_step", "Shuffle Step", "dance_pop", "dance", 3.8f, true, 0.30f, LAYER_FULL_BODY, "Smile",
                "shuffle", "shuffle step", "passo shuffle");
        add(m, "dance_hip_sway", "Hip Sway", "dance_pop", "dance", 4.0f, true, 0.34f, LAYER_FULL_BODY, "Smile",
                "hip sway", "sway dance", "ondeggia fianchi");
        add(m, "dance_disco_point", "Disco Point", "dance_pop", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "disco", "disco dance", "saturday night", "ballo disco");
        add(m, "dance_party_groove", "Party Groove", "dance_pop", "dance", 4.0f, true, 0.32f, LAYER_FULL_BODY, "Happy",
                "party", "party dance", "festa", "ballo festa");
        add(m, "dance_club_vibe", "Club Vibe", "dance_pop", "dance", 4.0f, true, 0.32f, LAYER_FULL_BODY, "Smirk",
                "club", "club dance", "discoteca");
        add(m, "dance_star_chorus", "Star Chorus", "dance_pop", "dance", 4.2f, true, 0.32f, LAYER_FULL_BODY, "Happy",
                "star chorus", "pop star", "ritornello star");
        add(m, "dance_snap_groove", "Snap Groove", "dance_pop", "dance", 3.8f, true, 0.30f, LAYER_FULL_BODY, "Smile",
                "snap groove", "finger snap", "schiocca dita");

        // Pack 4: DanceCutePack (10)
        add(m, "dance_caramelldansen", "Caramelldansen", "dance_cute", "dance", 3.6f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "caramelldansen", "caramell", "caramel dance", "ballo anime");
        add(m, "dance_cat_paw", "Cat Paw Dance", "dance_cute", "dance", 3.8f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "cat paw dance", "neko dance", "ballo gattino", "zampette");
        add(m, "dance_bunny_hop", "Bunny Hop", "dance_cute", "dance", 3.6f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "bunny hop", "rabbit dance", "saltello coniglio", "coniglietto");
        add(m, "dance_happy_wiggle", "Happy Wiggle", "dance_cute", "dance", 3.5f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "wiggle", "happy wiggle", "scodinzola felice", "ballo felice");
        add(m, "dance_shy_sway", "Shy Sway", "dance_cute", "dance", 4.0f, true, 0.34f, LAYER_FULL_BODY, "Blush",
                "shy dance", "shy sway", "ballo timido");
        add(m, "dance_chika_groove", "Chika Groove", "dance_cute", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "chika", "chika dance", "ballo chika");
        add(m, "dance_twirl_cute", "Cute Twirl", "dance_cute", "dance", 3.8f, true, 0.32f, LAYER_FULL_BODY, "Smile",
                "cute twirl", "giravolta carina", "ballo carino");
        add(m, "dance_heart_beat", "Heart Beat Dance", "dance_cute", "dance", 3.8f, true, 0.32f, LAYER_FULL_BODY, "Heart Eyes",
                "heart beat", "heartbeat dance", "battito cuore");
        add(m, "dance_kawaii_bounce", "Kawaii Bounce", "dance_cute", "dance", 3.6f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "kawaii", "kawaii dance", "ballo kawaii");
        add(m, "dance_tail_wag_step", "Tail Wag Step", "dance_cute", "dance", 3.8f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "tail wag dance", "wag step", "scodinzolio");

        // Pack 5: DanceElectronicPack (10)
        add(m, "dance_rave_glow", "Rave Glow", "dance_electronic", "dance", 3.8f, true, 0.28f, LAYER_FULL_BODY, "Happy",
                "rave", "rave dance", "ballo rave");
        add(m, "dance_cyber_robot", "Cyber Robot", "dance_electronic", "dance", 4.0f, true, 0.25f, LAYER_FULL_BODY, "Smirk",
                "robot", "robot dance", "cyber robot", "ballo robot");
        add(m, "dance_electro_slide", "Electro Slide", "dance_electronic", "dance", 3.8f, true, 0.28f, LAYER_FULL_BODY, "Smile",
                "electro slide", "electric slide", "ballo electro");
        add(m, "dance_bass_drop", "Bass Drop", "dance_electronic", "dance", 3.6f, true, 0.26f, LAYER_FULL_BODY, "Happy",
                "bass drop", "dubstep", "drop");
        add(m, "dance_laser_wave", "Laser Wave", "dance_electronic", "dance", 4.0f, true, 0.28f, LAYER_FULL_BODY, "Smile",
                "laser wave", "cyber wave", "onda laser");
        add(m, "dance_neon_flow", "Neon Flow", "dance_electronic", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Smile",
                "neon flow", "neon dance", "flusso neon");
        add(m, "dance_moonwalk", "Moonwalk", "dance_electronic", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Smirk",
                "moonwalk", "camminata lunare");
        add(m, "dance_synth_pulse", "Synth Pulse", "dance_electronic", "dance", 3.8f, true, 0.28f, LAYER_FULL_BODY, "Smile",
                "synth", "synthwave", "synth pulse");
        add(m, "dance_shuffle_pro", "Shuffle Pro", "dance_electronic", "dance", 3.6f, true, 0.26f, LAYER_FULL_BODY, "Happy",
                "shuffle pro", "melbourne shuffle", "cutting shapes");
        add(m, "dance_glitch_step", "Glitch Step", "dance_electronic", "dance", 3.6f, true, 0.24f, LAYER_FULL_BODY, "Smirk",
                "glitch", "glitch dance", "passo glitch");

        // Pack 6: DanceClassicalPack (10)
        add(m, "dance_waltz_solo", "Solo Waltz", "dance_classical", "dance", 4.8f, true, 0.38f, LAYER_FULL_BODY, "Soft Smile",
                "waltz", "valzer", "ballo valzer");
        add(m, "dance_ballet_pirouette", "Ballet Pirouette", "dance_classical", "dance", 4.0f, true, 0.35f, LAYER_FULL_BODY, "Smile",
                "ballet", "pirouette", "balletto", "piroetta");
        add(m, "dance_ballet_arabesque", "Ballet Arabesque", "dance_classical", "dance", 4.5f, true, 0.38f, LAYER_FULL_BODY, "Soft Smile",
                "arabesque", "arabesco");
        add(m, "dance_tango_pose", "Tango Pose", "dance_classical", "dance", 4.4f, true, 0.34f, LAYER_FULL_BODY, "Smirk",
                "tango", "ballo tango");
        add(m, "dance_salsa_step", "Salsa Step", "dance_classical", "dance", 3.8f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "salsa", "latino", "ballo salsa");
        add(m, "dance_flamenco_clap", "Flamenco Clap", "dance_classical", "dance", 4.2f, true, 0.32f, LAYER_FULL_BODY, "Smirk",
                "flamenco", "ballo flamenco");
        add(m, "dance_ribbon_flow", "Ribbon Flow", "dance_classical", "dance", 4.6f, true, 0.38f, LAYER_FULL_BODY, "Soft Smile",
                "ribbon", "ribbon dance", "danza nastro");
        add(m, "dance_curtsy_spin", "Curtsy Spin", "dance_classical", "dance", 4.2f, true, 0.35f, LAYER_FULL_BODY, "Smile",
                "curtsy spin", "riverenza danza");
        add(m, "dance_minuet_grace", "Minuet Grace", "dance_classical", "dance", 4.8f, true, 0.38f, LAYER_FULL_BODY, "Soft Smile",
                "minuet", "minuetto", "danza classica");
        add(m, "dance_contemporary_flow", "Contemporary Flow", "dance_classical", "dance", 4.8f, true, 0.38f, LAYER_FULL_BODY, "Soft Smile",
                "contemporary", "modern dance", "danza contemporanea");

        // Pack 7: DanceHipHopPack (10)
        add(m, "dance_hiphop_bounce", "Hip-Hop Bounce", "dance_hiphop", "dance", 3.8f, true, 0.30f, LAYER_FULL_BODY, "Smirk",
                "hiphop", "hip hop", "hip-hop", "ballo hip hop");
        add(m, "dance_break_toprock", "Break Toprock", "dance_hiphop", "dance", 3.8f, true, 0.28f, LAYER_FULL_BODY, "Smirk",
                "toprock", "breakdance", "break dance");
        add(m, "dance_arm_wave", "Arm Wave", "dance_hiphop", "dance", 3.6f, true, 0.28f, LAYER_FULL_BODY, "Smile",
                "arm wave", "onda braccia");
        add(m, "dance_swagger_groove", "Swagger Groove", "dance_hiphop", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Smirk",
                "swagger", "street groove", "swag");
        add(m, "dance_dab_combo", "Dab Combo", "dance_hiphop", "dance", 3.2f, true, 0.26f, LAYER_FULL_BODY, "Happy",
                "dab", "dab combo", "fai dab");
        add(m, "dance_floss_smooth", "Smooth Floss", "dance_hiphop", "dance", 3.4f, true, 0.26f, LAYER_FULL_BODY, "Happy",
                "floss", "floss dance", "ballo floss");
        add(m, "dance_freestyle_flow", "Freestyle Flow", "dance_hiphop", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Smile",
                "freestyle", "street dance", "ballo libero");
        add(m, "dance_victory_boogie", "Victory Boogie", "dance_hiphop", "dance", 3.8f, true, 0.28f, LAYER_FULL_BODY, "Happy",
                "boogie", "victory dance", "ballo vittoria");
        add(m, "dance_locking_point", "Locking Point", "dance_hiphop", "dance", 3.8f, true, 0.26f, LAYER_FULL_BODY, "Smirk",
                "locking", "funk lock");
        add(m, "dance_popping_hit", "Popping Hit", "dance_hiphop", "dance", 3.6f, true, 0.24f, LAYER_FULL_BODY, "Smirk",
                "popping", "pop lock");

        // Pack 8: DanceAcrobaticPack (10)
        add(m, "dance_cartwheel_loop", "Cartwheel Loop", "dance_acrobatic", "dance", 3.6f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "cartwheel", "ruota", "fai la ruota");
        add(m, "dance_spin_flourish", "Spin Flourish", "dance_acrobatic", "dance", 3.6f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "spin flourish", "giravolta acrobatica");
        add(m, "dance_handstand_sway", "Handstand Sway", "dance_acrobatic", "dance", 4.2f, true, 0.34f, LAYER_FULL_BODY, "Happy",
                "handstand", "verticale", "fai la verticale");
        add(m, "dance_cheerleader", "Cheerleader", "dance_acrobatic", "dance", 3.8f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "cheerleader", "tifo", "fai il tifo");
        add(m, "dance_air_guitar", "Air Guitar", "dance_acrobatic", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "air guitar", "guitar", "chitarra", "suona chitarra");
        add(m, "dance_conductor_symphony", "Symphony Conductor", "dance_acrobatic", "dance", 4.4f, true, 0.32f, LAYER_FULL_BODY, "Smile",
                "conductor", "orchestra", "direttore orchestra");
        add(m, "dance_capoeira_ginga", "Capoeira Ginga", "dance_acrobatic", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Smirk",
                "capoeira", "ginga");
        add(m, "dance_backflip_joy", "Joyful Backflip", "dance_acrobatic", "dance", 2.8f, false, 0.25f, LAYER_FULL_BODY, "Happy",
                "backflip", "flip", "salto mortale", "capriola indietro");
        add(m, "dance_jump_star", "Star Jump", "dance_acrobatic", "dance", 2.6f, false, 0.26f, LAYER_FULL_BODY, "Happy",
                "star jump", "salto stella");
        add(m, "dance_shuffle_spin", "Shuffle Spin", "dance_acrobatic", "dance", 3.6f, true, 0.28f, LAYER_FULL_BODY, "Happy",
                "shuffle spin", "giro shuffle");

        // Pack 9: VanillaLocomotionPack (16)
        add(m, "idle_relaxed_breathe", "Relaxed Breathing Idle", "locomotion", "idle", 4.0f, true, 0.35f, LAYER_FULL_BODY, "",
                "idle", "breathe", "riposo", "ferma rilassata");
        add(m, "idle_curious_shift", "Curious Weight Shift", "locomotion", "idle", 3.4f, false, 0.35f, LAYER_FULL_BODY, "Smile",
                "curious", "curious idle", "curiosa");
        add(m, "idle_playful_sway", "Playful Sway", "locomotion", "idle", 3.6f, true, 0.35f, LAYER_FULL_BODY, "Smile",
                "playful sway", "scherzosa");
        add(m, "idle_alert_ready", "Alert Ready Stance", "locomotion", "idle", 3.5f, true, 0.30f, LAYER_FULL_BODY, "",
                "alert", "ready", "in guardia", "attenta");
        add(m, "idle_tired_slouch", "Tired Slouch", "locomotion", "idle", 4.0f, true, 0.35f, LAYER_FULL_BODY, "Sad",
                "tired", "slouch", "stanca");
        add(m, "idle_look_around", "Look Around", "locomotion", "idle", 3.6f, false, 0.35f, LAYER_FULL_BODY, "",
                "look around", "guardati intorno");
        add(m, "walk_natural", "Natural Walk", "locomotion", "move", 1.2f, true, 0.25f, LAYER_FULL_BODY, "",
                "walk", "cammina");
        add(m, "jog_brisk", "Brisk Jog", "locomotion", "move", 0.9f, true, 0.25f, LAYER_FULL_BODY, "",
                "jog", "corsetta");
        add(m, "sprint_lean", "Sprint Lean", "locomotion", "move", 0.7f, true, 0.22f, LAYER_FULL_BODY, "",
                "sprint", "run", "corri");
        add(m, "sneak_crouch_walk", "Sneak Crouch Walk", "locomotion", "move", 1.4f, true, 0.28f, LAYER_FULL_BODY, "",
                "sneak", "crouch", "accovacciati", "furtiva");
        add(m, "strafe_left", "Strafe Left", "locomotion", "move", 1.0f, true, 0.24f, LAYER_FULL_BODY, "",
                "strafe left", "passo sinistra");
        add(m, "strafe_right", "Strafe Right", "locomotion", "move", 1.0f, true, 0.24f, LAYER_FULL_BODY, "",
                "strafe right", "passo destra");
        add(m, "jump_air_land", "Jump & Land", "locomotion", "move", 1.2f, false, 0.20f, LAYER_FULL_BODY, "",
                "jump", "salta");
        add(m, "swim_freestyle_tread", "Freestyle Swim", "locomotion", "move", 1.6f, true, 0.30f, LAYER_FULL_BODY, "",
                "swim", "nuota");
        add(m, "climb_ladder", "Ladder Climb", "locomotion", "move", 1.4f, true, 0.25f, LAYER_FULL_BODY, "",
                "climb", "ladder", "arrampica", "scala");
        add(m, "elytra_glide_bank", "Elytra Glide", "locomotion", "move", 2.0f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "elytra", "glide", "fly", "vola", "plana");

        // Pack 10: VanillaWorkPack (14)
        add(m, "work_mine_pickaxe", "Pickaxe Mining", "work", "gather", 1.2f, true, 0.22f, LAYER_UPPER_BODY, "",
                "mine", "mining", "pickaxe", "scava", "mina", "piccone");
        add(m, "work_mine_overhead", "Overhead Mining", "work", "gather", 1.3f, true, 0.22f, LAYER_UPPER_BODY, "",
                "mine overhead", "scava sopra");
        add(m, "work_chop_axe", "Axe Chopping", "work", "gather", 1.2f, true, 0.22f, LAYER_UPPER_BODY, "",
                "chop", "axe", "taglialegna", "taglia albero", "ascia");
        add(m, "work_shovel_dig", "Shovel Digging", "work", "gather", 1.3f, true, 0.24f, LAYER_UPPER_BODY, "",
                "dig", "shovel", "pala", "scava terra");
        add(m, "work_hoe_till", "Hoe Tilling", "work", "farm", 1.3f, true, 0.24f, LAYER_UPPER_BODY, "",
                "till", "hoe", "zappa", "ara");
        add(m, "work_place_block", "Place Block", "work", "build", 0.7f, false, 0.18f, LAYER_UPPER_BODY, "",
                "build", "place", "place block", "costruisci", "piazza", "piazza blocco");
        add(m, "work_craft_tinker", "Craft & Tinker", "work", "craft", 2.2f, true, 0.28f, LAYER_UPPER_BODY, "Smile",
                "craft", "tinker", "crea", "artigianato");
        add(m, "work_chest_rummage", "Chest Rummage", "work", "storage", 2.0f, true, 0.28f, LAYER_UPPER_BODY, "",
                "chest", "rummage", "cassa", "cerca cassa");
        add(m, "work_furnace_tend", "Tend Furnace", "work", "craft", 2.2f, true, 0.28f, LAYER_UPPER_BODY, "",
                "furnace", "smelt", "fornace", "fondi");
        add(m, "work_brew_alchemy", "Alchemy Brewing", "work", "craft", 2.4f, true, 0.28f, LAYER_UPPER_BODY, "Smile",
                "brew", "alchemy", "alchimia", "pozioni");
        add(m, "work_enchant_float", "Enchant Float", "work", "craft", 2.8f, true, 0.32f, LAYER_FULL_BODY, "Smile",
                "enchant", "incanta", "incantesimo");
        add(m, "work_fish_cast_reel", "Fishing Cast & Reel", "work", "gather", 2.6f, true, 0.30f, LAYER_UPPER_BODY, "Smile",
                "fish", "fishing", "pesca");
        add(m, "work_farm_plant", "Farm Planting", "work", "farm", 1.8f, true, 0.26f, LAYER_FULL_BODY, "Smile",
                "farm", "plant", "semina", "pianta");
        add(m, "work_anvil_smith", "Anvil Smithing", "work", "craft", 1.6f, true, 0.24f, LAYER_UPPER_BODY, "",
                "anvil", "smith", "forge", "incudine", "forgia");

        // Pack 11: VanillaCombatMeleePack (12)
        add(m, "combat_sword_slash_1", "Sword Slash 1", "combat_melee", "melee", 0.55f, false, 0.14f, LAYER_UPPER_BODY, "Angry",
                "slash", "sword slash", "fendente", "colpo spada");
        add(m, "combat_sword_slash_2", "Sword Slash 2", "combat_melee", "melee", 0.55f, false, 0.14f, LAYER_UPPER_BODY, "Angry",
                "slash 2", "backhand slash", "fendente 2");
        add(m, "combat_sword_cleave_3", "Sword Cleave Combo", "combat_melee", "melee", 0.70f, false, 0.16f, LAYER_FULL_BODY, "Angry",
                "cleave", "combo finisher", "fendente potente");
        add(m, "combat_sword_lunge", "Sword Lunge", "combat_melee", "melee", 0.65f, false, 0.16f, LAYER_FULL_BODY, "Angry",
                "lunge", "thrust", "affondo");
        add(m, "combat_axe_slam", "Axe Heavy Slam", "combat_melee", "melee", 0.80f, false, 0.18f, LAYER_FULL_BODY, "Angry",
                "axe slam", "heavy slam", "schianto ascia");
        add(m, "combat_shield_block", "Shield Block", "combat_melee", "defense", 1.5f, true, 0.18f, LAYER_UPPER_BODY, "Angry",
                "shield", "block", "scudo", "para", "difesa");
        add(m, "combat_shield_bash", "Shield Bash", "combat_melee", "melee", 0.65f, false, 0.16f, LAYER_UPPER_BODY, "Angry",
                "shield bash", "colpo scudo");
        add(m, "combat_parry_deflect", "Parry Deflect", "combat_melee", "defense", 0.60f, false, 0.15f, LAYER_UPPER_BODY, "Smirk",
                "parry", "deflect", "parata");
        add(m, "combat_dodge_roll", "Dodge Roll", "combat_melee", "defense", 0.85f, false, 0.18f, LAYER_FULL_BODY, "",
                "dodge", "roll", "schiva", "capriola");
        add(m, "combat_hit_flinch", "Hit Flinch", "combat_melee", "reaction", 0.45f, false, 0.12f, LAYER_UPPER_BODY, "Surprised",
                "flinch", "hit", "colpita");
        add(m, "combat_low_hp_stagger", "Low HP Stagger", "combat_melee", "reaction", 2.6f, false, 0.30f, LAYER_FULL_BODY, "Sad",
                "stagger", "low hp", "ferita", "barcolla");
        add(m, "combat_victory_salute", "Victory Salute", "combat_melee", "reaction", 2.8f, false, 0.30f, LAYER_FULL_BODY, "Happy",
                "victory", "victory salute", "vittoria", "esulta");

        // Pack 12: VanillaCombatRangedPack (12)
        add(m, "combat_bow_draw", "Bow Draw", "combat_ranged", "bow", 0.85f, false, 0.18f, LAYER_UPPER_BODY, "",
                "bow draw", "tendi arco");
        add(m, "combat_bow_hold_aim", "Bow Aim Hold", "combat_ranged", "bow", 2.0f, true, 0.18f, LAYER_UPPER_BODY, "",
                "bow aim", "mira arco");
        add(m, "combat_bow_release", "Bow Release", "combat_ranged", "bow", 0.50f, false, 0.14f, LAYER_UPPER_BODY, "",
                "bow release", "shoot bow", "scocca freccia");
        add(m, "combat_crossbow_load", "Crossbow Load", "combat_ranged", "crossbow", 1.1f, false, 0.20f, LAYER_UPPER_BODY, "",
                "crossbow load", "carica balestra");
        add(m, "combat_crossbow_aim_fire", "Crossbow Aim & Fire", "combat_ranged", "crossbow", 0.80f, false, 0.16f, LAYER_UPPER_BODY, "",
                "crossbow", "crossbow fire", "spara balestra");
        add(m, "combat_pistol_ads", "Pistol ADS", "combat_ranged", "gun", 1.6f, true, 0.18f, LAYER_UPPER_BODY, "",
                "pistol", "pistol ads", "pistola", "mira pistola");
        add(m, "combat_pistol_recoil", "Pistol Recoil", "combat_ranged", "gun", 0.35f, false, 0.10f, LAYER_UPPER_BODY, "",
                "pistol fire", "pistol recoil", "spara pistola");
        add(m, "combat_rifle_ads", "Rifle ADS", "combat_ranged", "gun", 1.8f, true, 0.18f, LAYER_UPPER_BODY, "",
                "rifle", "rifle ads", "shoot", "fire", "gun", "spara", "fucile", "mira fucile");
        add(m, "combat_rifle_recoil", "Rifle Recoil", "combat_ranged", "gun", 0.40f, false, 0.10f, LAYER_UPPER_BODY, "",
                "rifle recoil", "rifle fire", "spara fucile");
        add(m, "combat_gun_reload", "Gun Reload", "combat_ranged", "gun", 1.6f, false, 0.20f, LAYER_UPPER_BODY, "",
                "reload", "gun reload", "ricarica");
        add(m, "combat_tactical_sprint", "Tactical Sprint", "combat_ranged", "gun", 0.80f, true, 0.22f, LAYER_FULL_BODY, "",
                "tactical sprint", "corsa tattica");
        add(m, "combat_trident_throw", "Trident Throw", "combat_ranged", "thrown", 0.85f, false, 0.18f, LAYER_UPPER_BODY, "Angry",
                "trident", "trident throw", "lancia tridente");

        // Pack 13: VanillaSurvivalPack (12)
        add(m, "surv_eat_crunch", "Eat Crunch", "survival", "survival", 1.6f, false, 0.25f, LAYER_UPPER_BODY, "Happy",
                "eat", "mangia");
        add(m, "surv_drink_potion", "Drink Potion", "survival", "survival", 1.6f, false, 0.25f, LAYER_UPPER_BODY, "",
                "drink", "potion", "bevi", "bevi pozione");
        add(m, "surv_sleep_breathe", "Sleep Breathing", "survival", "survival", 4.5f, true, 0.40f, LAYER_FULL_BODY, "Sleepy",
                "sleep", "dormi", "sonno");
        add(m, "surv_wake_stretch", "Wake Up Stretch", "survival", "survival", 3.0f, false, 0.35f, LAYER_FULL_BODY, "Smile",
                "wake", "wake stretch", "svegliati", "stiracchiati");
        add(m, "surv_heal_glow", "Healing Glow", "survival", "survival", 2.5f, false, 0.30f, LAYER_FULL_BODY, "Soft Smile",
                "heal", "cura", "guarigione");
        add(m, "surv_shiver_cold", "Cold Shiver", "survival", "survival", 3.2f, false, 0.35f, LAYER_FULL_BODY, "Surprised",
                "shiver", "cold", "trema", "freddo");
        add(m, "surv_wipe_sweat", "Wipe Sweat", "survival", "survival", 2.2f, false, 0.28f, LAYER_UPPER_BODY, "Soft Smile",
                "wipe sweat", "whew", "asciuga sudore", "fiuuu");
        add(m, "surv_read_book_map", "Read Book or Map", "survival", "survival", 4.0f, true, 0.32f, LAYER_UPPER_BODY, "",
                "read", "book", "map", "leggi", "libro", "mappa");
        add(m, "surv_drop_toss_item", "Drop Toss Item", "survival", "survival", 1.0f, false, 0.20f, LAYER_UPPER_BODY, "",
                "drop", "toss", "lancia oggetto");
        add(m, "surv_give_gift_offer", "Offer Gift", "survival", "survival", 2.8f, false, 0.30f, LAYER_UPPER_BODY, "Smile",
                "gift", "offer gift", "regalo", "offri regalo");
        add(m, "surv_equip_armor", "Equip Armor", "survival", "survival", 1.8f, false, 0.26f, LAYER_UPPER_BODY, "",
                "equip", "armor", "indossa armatura");
        add(m, "surv_pet_animal", "Pet Animal", "survival", "survival", 3.0f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "pet animal", "accarezza animale");

        // Pack 14: SocialEmotesPack (14)
        add(m, "emote_wave_friendly", "Friendly Wave", "social", "social", 2.6f, false, 0.28f, LAYER_UPPER_BODY, "Smile",
                "wave", "hello", "hi", "saluta", "ciao");
        add(m, "emote_wave_excited", "Excited Wave", "social", "social", 2.8f, false, 0.28f, LAYER_FULL_BODY, "Happy",
                "excited wave", "saluto entusiasta", "ehi");
        add(m, "emote_salute", "Salute", "social", "social", 2.4f, false, 0.26f, LAYER_UPPER_BODY, "Smile",
                "salute", "saluto militare", "agli ordini");
        add(m, "emote_bow_polite", "Polite Bow", "social", "social", 2.8f, false, 0.32f, LAYER_FULL_BODY, "Soft Smile",
                "bow", "polite bow", "inchino", "inchinati");
        add(m, "emote_curtsy", "Graceful Curtsy", "social", "social", 2.8f, false, 0.32f, LAYER_FULL_BODY, "Smile",
                "curtsy", "riverenza");
        add(m, "emote_beckon_come", "Beckon Come Here", "social", "social", 2.4f, false, 0.28f, LAYER_UPPER_BODY, "Smile",
                "beckon", "come here", "vieni", "chiama");
        add(m, "emote_point_forward", "Point Forward", "social", "social", 2.2f, false, 0.25f, LAYER_UPPER_BODY, "",
                "point", "point forward", "indica", "indica avanti");
        add(m, "emote_point_sky", "Point Sky", "social", "social", 2.6f, false, 0.28f, LAYER_FULL_BODY, "Happy",
                "point sky", "indica cielo", "guarda su");
        add(m, "emote_thumbs_up", "Thumbs Up", "social", "social", 2.2f, false, 0.26f, LAYER_UPPER_BODY, "Smile",
                "thumbs up", "ok", "pollice su", "perfetto");
        add(m, "emote_peace_sign", "Peace Sign", "social", "social", 2.6f, true, 0.28f, LAYER_UPPER_BODY, "Happy",
                "peace", "peace sign", "segno pace", "vittoria dita");
        add(m, "emote_clap_cheer", "Clap & Cheer", "social", "social", 3.0f, true, 0.28f, LAYER_FULL_BODY, "Happy",
                "clap", "cheer", "applause", "applaudi", "applauso", "brava");
        add(m, "emote_high_five", "High Five", "social", "social", 2.2f, false, 0.26f, LAYER_UPPER_BODY, "Happy",
                "high five", "batti cinque", "dammi il cinque");
        add(m, "emote_fist_bump", "Fist Bump", "social", "social", 2.2f, false, 0.26f, LAYER_UPPER_BODY, "Smirk",
                "fist bump", "pugno", "batti pugno");
        add(m, "emote_shrug_nod_facepalm", "Shrug / Facepalm", "social", "social", 2.4f, false, 0.28f, LAYER_UPPER_BODY, "Smirk",
                "shrug", "facepalm", "nod", "spallucce", "annuisci");

        // Pack 15: EmotionalEmotesPack (14)
        add(m, "emote_laugh_belly", "Belly Laugh", "emotional", "emotional", 3.2f, false, 0.30f, LAYER_FULL_BODY, "Happy",
                "laugh", "ridi", "risata");
        add(m, "emote_giggle_shy", "Shy Giggle", "emotional", "emotional", 2.8f, false, 0.30f, LAYER_UPPER_BODY, "Blush",
                "giggle", "ridacchia", "risatina");
        add(m, "emote_cry_sob", "Cry & Sob", "emotional", "emotional", 3.6f, true, 0.35f, LAYER_FULL_BODY, "Sad",
                "cry", "sob", "piangi", "triste");
        add(m, "emote_pout_crossed", "Crossed-Arms Pout", "emotional", "emotional", 3.5f, true, 0.32f, LAYER_FULL_BODY, "Sad",
                "pout", "broncio", "imbronciata", "braccia conserte");
        add(m, "emote_angry_stomp", "Angry Stomp", "emotional", "emotional", 2.6f, false, 0.26f, LAYER_FULL_BODY, "Angry",
                "angry", "stomp", "arrabbiata", "batti piede");
        add(m, "emote_scared_cower", "Scared Cower", "emotional", "emotional", 3.2f, true, 0.28f, LAYER_FULL_BODY, "Surprised",
                "scared", "cower", "spaventata", "paura");
        add(m, "emote_surprised_jump", "Surprised Jump", "emotional", "emotional", 2.0f, false, 0.22f, LAYER_FULL_BODY, "Surprised",
                "surprised", "shock", "sorpresa", "spavento");
        add(m, "emote_blush_cover_face", "Blush Cover Face", "emotional", "emotional", 3.2f, true, 0.32f, LAYER_UPPER_BODY, "Blush",
                "blush", "embarrassed", "arrossisci", "imbarazzata");
        add(m, "emote_proud_hips", "Proud Hands On Hips", "emotional", "emotional", 3.4f, true, 0.30f, LAYER_FULL_BODY, "Smirk",
                "proud", "hips", "fiera", "orgogliosa");
        add(m, "emote_dramatic_faint", "Dramatic Faint", "emotional", "emotional", 3.6f, false, 0.32f, LAYER_FULL_BODY, "Surprised",
                "faint", "svenimento", "svieni");
        add(m, "emote_yawn_stretch", "Yawn & Stretch", "emotional", "emotional", 3.4f, false, 0.35f, LAYER_FULL_BODY, "Sleepy",
                "yawn", "stretch", "sbadiglia", "sbadiglio", "stiracchia");
        add(m, "emote_thinking_chin", "Thinking Chin", "emotional", "emotional", 3.6f, true, 0.32f, LAYER_UPPER_BODY, "",
                "think", "thinking", "pensa", "pensierosa");
        add(m, "emote_eureka_idea", "Eureka Idea", "emotional", "emotional", 2.4f, false, 0.26f, LAYER_FULL_BODY, "Happy",
                "eureka", "idea", "ho un idea");
        add(m, "emote_bored_sigh", "Bored Sigh", "emotional", "emotional", 3.2f, false, 0.34f, LAYER_FULL_BODY, "Sad",
                "bored", "sigh", "annoiata", "sospira");

        // Pack 16: RelaxFantasyEmotesPack (14: 10 relax + 4 fantasy)
        add(m, "pose_sit_dangling", "Sit Dangling Legs", "relax", "pose", 4.5f, true, 0.40f, LAYER_FULL_BODY, "Soft Smile",
                "sit dangling", "dangling", "seduta gambe penzoloni");
        add(m, "pose_sit_crosslegged", "Sit Cross-Legged", "relax", "pose", 4.5f, true, 0.40f, LAYER_FULL_BODY, "Soft Smile",
                "sit", "crosslegged", "siediti", "seduta", "gambe incrociate");
        add(m, "pose_sit_knees_hug", "Sit Hugging Knees", "relax", "pose", 4.5f, true, 0.40f, LAYER_FULL_BODY, "Soft Smile",
                "knees hug", "seduta ginocchia");
        add(m, "pose_sit_side_grace", "Graceful Side Sit", "relax", "pose", 4.5f, true, 0.40f, LAYER_FULL_BODY, "Smile",
                "side sit", "seduta elegante");
        add(m, "pose_lay_stargaze", "Lay Stargazing", "relax", "pose", 5.0f, true, 0.42f, LAYER_FULL_BODY, "Soft Smile",
                "lay", "stargaze", "sdraiati", "guarda stelle");
        add(m, "pose_lay_stomach_kick", "Lay Stomach Kick", "relax", "pose", 4.2f, true, 0.40f, LAYER_FULL_BODY, "Happy",
                "lay stomach", "stomach kick", "pancia in giu");
        add(m, "pose_lean_wall", "Wall Lean", "relax", "pose", 4.5f, true, 0.38f, LAYER_FULL_BODY, "Smirk",
                "lean wall", "appoggiata muro");
        add(m, "pose_meditate_float", "Floating Meditation", "relax", "pose", 4.8f, true, 0.42f, LAYER_FULL_BODY, "Soft Smile",
                "meditate", "meditation", "levitate", "medita", "meditazione", "fluttua");
        add(m, "pose_yoga_tree", "Yoga Tree Pose", "relax", "pose", 4.6f, true, 0.40f, LAYER_FULL_BODY, "Soft Smile",
                "yoga", "tree pose", "posa yoga");
        add(m, "pose_cat_stretch", "Cat Stretch", "relax", "pose", 3.6f, false, 0.36f, LAYER_FULL_BODY, "Happy",
                "cat stretch", "stiramento gatto");
        add(m, "emote_cat_paw_nya", "Cat Paw Nya", "fantasy", "fantasy", 3.2f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "nya", "meow", "cat paw", "miao", "gattina");
        add(m, "emote_magic_cast_orb", "Magic Orb Cast", "fantasy", "fantasy", 3.4f, true, 0.32f, LAYER_FULL_BODY, "Smile",
                "magic", "cast", "spell", "magia", "incantesimo", "lancia magia");
        add(m, "emote_superhero_land", "Superhero Landing", "fantasy", "fantasy", 3.2f, false, 0.28f, LAYER_FULL_BODY, "Smirk",
                "superhero", "hero landing", "supereroe", "atterraggio eroico");
        add(m, "emote_photo_cute_cool", "Cute/Cool Photo Pose", "fantasy", "fantasy", 4.0f, true, 0.32f, LAYER_FULL_BODY, "Happy",
                "photo", "photo pose", "selfie", "posa foto", "posa carina");
    }
}
