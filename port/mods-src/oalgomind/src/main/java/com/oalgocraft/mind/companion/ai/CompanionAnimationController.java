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
import java.util.Arrays;
import java.util.Collections;
import java.util.Deque;
import java.util.HashMap;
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
 * Pure server-safe Realistic Animation, Social Interaction, Contextual Auto-Choreography, and
 * Transition Orchestrator for {@link OalgoCompanionEntity}.
 *
 * <p>Strictly free of client rendering and optional external skins/firearms mod imports.
 * Mirrors all 16 FBXCraft v5 animation packs (192 clips across hugs, caresses, 6 dance families,
 * vanilla locomotion/work/melee/ranged/survival, social, emotional, relax, and fantasy poses) with
 * 100% clip ID, category, expression hint, and bilingual Italian/English alias parity.
 * Synchronizes structured {@code animationJson} transitions onto {@link OalgoCompanionEntity},
 * computes transition-aware blend times via {@link #recommendedBlendSec(String, String)},
 * orchestrates realistic proximity-aligned hugs/caresses/dances, owner-return approach greetings,
 * milestone celebrations, and autonomous micro-life animations under a strict non-override guard
 * that never interrupts active user goals, Java tasks, manual animations, or GoGoLoco poses.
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

    // Wave 4 Contextual Auto-Choreography constants
    public static final double APPROACH_GREETING_MAX_DISTANCE = 6.0;
    public static final double APPROACH_GREETING_CLOSE_DISTANCE = 2.5;
    public static final long APPROACH_GREETING_AWAY_MS = 90_000L;
    public static final long APPROACH_GREETING_LONG_AWAY_MS = 300_000L;
    public static final long APPROACH_GREETING_COOLDOWN_MS = 90_000L;
    public static final float APPROACH_GREETING_DURATION_SEC = 2.6f;
    public static final float APPROACH_GREETING_RETURN_BLEND_SEC = 0.35f;

    public static final float CELEBRATION_DURATION_SEC = 2.5f;
    public static final long CELEBRATION_COOLDOWN_MS = 6_000L;

    public static final float BLEND_FLINCH_SEC = 0.10f;
    public static final float BLEND_COMBAT_COMBO_SEC = 0.12f;
    public static final float BLEND_COMBAT_ENTER_SEC = 0.14f;
    public static final float BLEND_COMBAT_EXIT_SEC = 0.16f;
    public static final float BLEND_AFFECTION_MIN_SEC = 0.35f;
    public static final float BLEND_AFFECTION_MAX_SEC = 0.45f;
    public static final float BLEND_IDLE_SHIFT_MIN_SEC = 0.50f;
    public static final float BLEND_IDLE_SHIFT_MAX_SEC = 0.65f;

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
            StringBuilder sb = JSON_STRING_BUILDER.get();
            sb.setLength(0);
            sb.append("{\"animId\":");
            appendJsonString(sb, animId);
            sb.append(",\"speed\":").append(round3(speed));
            sb.append(",\"blendSec\":").append(round3(blendSec));
            sb.append(",\"loop\":").append(loop);
            sb.append(",\"layer\":");
            appendJsonString(sb, layer);
            sb.append(",\"durationSec\":").append(round3(durationSec));
            sb.append(",\"startedAtTick\":").append(startedAtTick);
            sb.append(",\"expressionHint\":");
            appendJsonString(sb, expressionHint);
            sb.append(",\"targetUuid\":");
            appendJsonString(sb, targetUuid);
            if (targetYaw != null) {
                sb.append(",\"targetYaw\":").append(round3(targetYaw.floatValue()));
            }
            if (targetPitch != null) {
                sb.append(",\"targetPitch\":").append(round3(targetPitch.floatValue()));
            }
            sb.append('}');
            String out = sb.toString();
            if (sb.capacity() > 2048) {
                JSON_STRING_BUILDER.set(new StringBuilder(256));
            }
            return out;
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

    /**
     * Pure-Java snapshot for deterministic evaluation of owner-return approach greetings.
     */
    public record ApproachGreetingSnapshot(
            UUID companionId,
            boolean autoEmotes,
            boolean hasActiveUserGoal,
            boolean hasActiveTask,
            boolean hasManualAnimation,
            boolean hasActiveAnimation,
            boolean hasGoGoLocoPose,
            boolean inCombat,
            boolean ownerOnlineInSameDim,
            double ownerDistanceBlocks,
            boolean onGround,
            boolean inWater
    ) {
    }

    /**
     * Pure-Java contextual auto-choreography decision (approach greetings &amp; milestone celebrations).
     */
    public record ChoreographyDecision(
            String kind,
            String animId,
            float durationSec,
            float blendSec,
            float returnBlendSec,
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
        float returnBlendSec = DEFAULT_RETURN_BLEND_SEC;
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

        // Wave 4 Contextual Auto-Choreography state
        long ownerAwaySinceMs = 0L;
        long lastApproachGreetingMs = 0L;
        long lastCelebrationMs = 0L;
        boolean userGoalActive = false;
    }

    private enum BlendClass {
        AUTO,
        FLINCH_RECOIL,
        COMBAT_ACTIVE,
        AFFECTION_GENTLE,
        AFFECTION,
        DANCE_GRACEFUL,
        DANCE,
        IDLE_SHIFT,
        WORK,
        LOCOMOTION_MOVE,
        EMOTE
    }

    /**
     * Pre-indexed catalog record eliminating all per-query Normalizer, regex, lowercase, split,
     * and JsonObject serialization allocations on hot animation lookup &amp; blend paths.
     */
    private static final class IndexedEntry {
        final AnimationEntry entry;
        final Optional<AnimationEntry> optional;
        final String id;
        final String normId;
        final String normDisplay;
        final String[] normAliases;
        final String[] compactAliases;
        final int[] aliasLens;
        final long[] aliasCharMasks;
        final long idDisplayMask;
        final long idDisplayBigramLo;
        final long idDisplayBigramHi;
        final long aliasesCharMaskUnion;
        final long aliasesBigramLo;
        final long aliasesBigramHi;
        final int minAliasLen;
        final int maxAliasLen;
        final String searchableBlob;
        final long searchableCharMask;
        final long blobBigramLo;
        final long blobBigramHi;
        final int[] longAliasPrefix5;
        final long prefix5Bloom;
        final BlendClass blendClass;
        final boolean deepRest;
        final boolean posePrefix;
        final JsonObject cachedJson;

        IndexedEntry(AnimationEntry entry) {
            this.entry = entry;
            this.optional = Optional.of(entry);
            this.id = entry.id();
            this.normId = normalizeToken(entry.id());
            this.normDisplay = normalizeToken(entry.displayName());
            this.idDisplayMask = charBitmask(this.normId) | charBitmask(this.normDisplay);
            long[] idDispBloom = new long[2];
            accumulateBigrams(this.normId, idDispBloom);
            accumulateBigrams(this.normDisplay, idDispBloom);
            this.idDisplayBigramLo = idDispBloom[0];
            this.idDisplayBigramHi = idDispBloom[1];

            List<String> rawAliases = entry.aliases();
            List<String> normList = new ArrayList<>(rawAliases.size());
            int minLen = Integer.MAX_VALUE;
            int maxLen = 0;
            long unionMask = 0L;
            StringBuilder blob = new StringBuilder(256);
            blob.append(this.id).append('\0')
                    .append(this.normDisplay).append('\0')
                    .append(entry.category()).append('\0')
                    .append(entry.subcategory());

            long[] blobBloom = new long[2];
            accumulateBigrams(this.id, blobBloom);
            accumulateBigrams(this.normDisplay, blobBloom);
            accumulateBigrams(entry.category(), blobBloom);
            accumulateBigrams(entry.subcategory(), blobBloom);
            long[] aliasBloom = new long[2];

            int[] tmpPrefixes = new int[32];
            int prefixCount = 0;

            for (String alias : rawAliases) {
                String na = normalizeToken(alias);
                if (na.isEmpty()) {
                    continue;
                }
                normList.add(na);
                int len = na.length();
                if (len < minLen) {
                    minLen = len;
                }
                if (len > maxLen) {
                    maxLen = len;
                }
                blob.append('\0').append(na);
                accumulateBigrams(na, aliasBloom);
                accumulateBigrams(na, blobBloom);

                // Extract unique 5-char word prefixes for O(1) stem matching in tokenPresentInEntry
                if (len >= 5) {
                    int pos = 0;
                    while (pos < len) {
                        int sp = na.indexOf(' ', pos);
                        int end = sp < 0 ? len : sp;
                        if (end - pos >= 5) {
                            int p5 = packPrefix5(na, pos);
                            if (p5 >= 0) {
                                if (prefixCount == tmpPrefixes.length) {
                                    tmpPrefixes = Arrays.copyOf(tmpPrefixes, tmpPrefixes.length * 2);
                                }
                                tmpPrefixes[prefixCount++] = p5;
                            }
                        }
                        if (sp < 0) {
                            break;
                        }
                        pos = sp + 1;
                    }
                }
            }

            int n = normList.size();
            this.normAliases = normList.toArray(new String[n]);
            this.compactAliases = new String[n];
            this.aliasLens = new int[n];
            this.aliasCharMasks = new long[n];
            for (int i = 0; i < n; i++) {
                String na = this.normAliases[i];
                this.compactAliases[i] = stripSpaces(na);
                this.aliasLens[i] = na.length();
                long m = charBitmask(na);
                this.aliasCharMasks[i] = m;
                unionMask |= m;
            }
            this.aliasesCharMaskUnion = unionMask;
            this.aliasesBigramLo = aliasBloom[0];
            this.aliasesBigramHi = aliasBloom[1];
            this.minAliasLen = minLen;
            this.maxAliasLen = maxLen;
            this.searchableBlob = blob.toString();
            this.searchableCharMask = charBitmask(this.searchableBlob);
            this.blobBigramLo = blobBloom[0];
            this.blobBigramHi = blobBloom[1];

            if (prefixCount == 0) {
                this.longAliasPrefix5 = new int[0];
                this.prefix5Bloom = 0L;
            } else {
                Arrays.sort(tmpPrefixes, 0, prefixCount);
                int unique = 1;
                for (int i = 1; i < prefixCount; i++) {
                    if (tmpPrefixes[i] != tmpPrefixes[unique - 1]) {
                        tmpPrefixes[unique++] = tmpPrefixes[i];
                    }
                }
                this.longAliasPrefix5 = Arrays.copyOf(tmpPrefixes, unique);
                long bloom = 0L;
                for (int i = 0; i < unique; i++) {
                    bloom |= prefix5BloomBits(this.longAliasPrefix5[i]);
                }
                this.prefix5Bloom = bloom;
            }

            this.blendClass = computeBlendClassForEntry(entry);
            this.deepRest = isDeepRestClip(this.id);
            this.posePrefix = this.id.startsWith("pose_");
            this.cachedJson = entry.toJson();
        }

        boolean hasLongAliasPrefix5(int prefix5) {
            int[] arr = this.longAliasPrefix5;
            int n = arr.length;
            if (n <= 8) {
                for (int i = 0; i < n; i++) {
                    if (arr[i] == prefix5) {
                        return true;
                    }
                }
                return false;
            }
            return Arrays.binarySearch(arr, prefix5) >= 0;
        }
    }

    /**
     * Zero-allocation open-addressed lookup table supporting both raw {@code char[]} normalized
     * queries and space-stripped compact queries directly from {@link QueryScratch}.
     */
    private static final class CharArrayLookupTable<V> {
        private final String[] keys;
        private final Object[] values;
        private final int mask;

        CharArrayLookupTable(Map<String, V> source) {
            int cap = 16;
            int minCap = Math.max(16, source.size() * 2 + 1);
            while (cap < minCap) {
                cap <<= 1;
            }
            this.keys = new String[cap];
            this.values = new Object[cap];
            this.mask = cap - 1;
            for (Map.Entry<String, V> e : source.entrySet()) {
                String k = e.getKey();
                int idx = smearHash(k.hashCode()) & mask;
                while (keys[idx] != null) {
                    idx = (idx + 1) & mask;
                }
                keys[idx] = k;
                values[idx] = e.getValue();
            }
        }

        @SuppressWarnings("unchecked")
        V getChars(char[] buf, int len) {
            int h = 0;
            for (int i = 0; i < len; i++) {
                h = 31 * h + buf[i];
            }
            int idx = smearHash(h) & mask;
            while (true) {
                String k = keys[idx];
                if (k == null) {
                    return null;
                }
                if (equalsChars(k, buf, len)) {
                    return (V) values[idx];
                }
                idx = (idx + 1) & mask;
            }
        }

        @SuppressWarnings("unchecked")
        V getCompactChars(char[] buf, int len, int compactLen) {
            int h = 0;
            for (int i = 0; i < len; i++) {
                char c = buf[i];
                if (c != ' ') {
                    h = 31 * h + c;
                }
            }
            int idx = smearHash(h) & mask;
            while (true) {
                String k = keys[idx];
                if (k == null) {
                    return null;
                }
                if (k.length() == compactLen && equalsCompact(k, buf, len)) {
                    return (V) values[idx];
                }
                idx = (idx + 1) & mask;
            }
        }

        @SuppressWarnings("unchecked")
        V getTrimmedLowerAscii(String raw) {
            int start = 0;
            int end = raw.length();
            while (start < end && raw.charAt(start) <= ' ') {
                start++;
            }
            while (end > start && raw.charAt(end - 1) <= ' ') {
                end--;
            }
            int len = end - start;
            if (len <= 0) {
                return null;
            }
            int h = 0;
            for (int i = start; i < end; i++) {
                char c = raw.charAt(i);
                if (c >= 128) {
                    return null;
                }
                if (c >= 'A' && c <= 'Z') {
                    c = (char) (c + 32);
                }
                h = 31 * h + c;
            }
            int idx = smearHash(h) & mask;
            while (true) {
                String k = keys[idx];
                if (k == null) {
                    return null;
                }
                if (k.length() == len && equalsLowerSliceAscii(k, raw, start, len)) {
                    return (V) values[idx];
                }
                idx = (idx + 1) & mask;
            }
        }

        private static int smearHash(int h) {
            h ^= (h >>> 16);
            return h * 0x7FEB352D;
        }
    }

    /**
     * Thread-local reusable normalization and token-span scratch eliminating all per-query
     * regex, {@code String.split}, and temporary list/array allocations in fuzzy fallback.
     */
    private static final class QueryScratch {
        char[] normBuf = new char[128];
        int normLen = 0;
        int compactLen = 0;
        long qMask = 0L;
        long qBigramLo = 0L;
        long qBigramHi = 0L;
        int[] tokStart = new int[32];
        int[] tokLen = new int[32];
        long[] tokMask = new long[32];
        long[] tokBigramLo = new long[32];
        long[] tokBigramHi = new long[32];
        int[] tokPrefix5 = new int[32];
        long[] tokPrefix5Bloom = new long[32];
        int meaningfulCount = 0;
        int[] scoredIdx = new int[256];
        int[] scoredVal = new int[256];

        void ensureNormCap(int needed) {
            if (normBuf.length < needed) {
                normBuf = new char[Math.max(needed, normBuf.length * 2)];
            }
        }

        void ensureTokenCap(int needed) {
            if (tokStart.length < needed) {
                int next = Math.max(needed, tokStart.length * 2);
                tokStart = Arrays.copyOf(tokStart, next);
                tokLen = Arrays.copyOf(tokLen, next);
                tokMask = Arrays.copyOf(tokMask, next);
                tokBigramLo = Arrays.copyOf(tokBigramLo, next);
                tokBigramHi = Arrays.copyOf(tokBigramHi, next);
                tokPrefix5 = Arrays.copyOf(tokPrefix5, next);
                tokPrefix5Bloom = Arrays.copyOf(tokPrefix5Bloom, next);
            }
        }

        void ensureScoredCap(int needed) {
            if (scoredIdx.length < needed) {
                int next = Math.max(needed, scoredIdx.length * 2);
                scoredIdx = new int[next];
                scoredVal = new int[next];
            }
        }

        int normalizeInto(String raw) {
            int rawLen = raw.length();
            ensureNormCap(rawLen);
            int out = 0;
            boolean lastSep = false;
            boolean nonAscii = false;
            for (int i = 0; i < rawLen; i++) {
                char c = raw.charAt(i);
                if (c >= 128) {
                    nonAscii = true;
                    break;
                }
                if (c >= 'A' && c <= 'Z') {
                    normBuf[out++] = (char) (c + 32);
                    lastSep = false;
                } else if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) {
                    normBuf[out++] = c;
                    lastSep = false;
                } else if (c == '_' || c == '-' || c == ' ' || (c >= '\t' && c <= '\r')
                        || Character.isWhitespace(c)) {
                    if (!lastSep && out > 0) {
                        normBuf[out++] = ' ';
                        lastSep = true;
                    }
                }
            }
            if (nonAscii) {
                String decomposed = Normalizer.normalize(
                        raw.trim().toLowerCase(Locale.ROOT), Normalizer.Form.NFD);
                int dLen = decomposed.length();
                ensureNormCap(dLen);
                out = 0;
                lastSep = false;
                for (int i = 0; i < dLen; i++) {
                    char c = decomposed.charAt(i);
                    if (Character.getType(c) == Character.NON_SPACING_MARK) {
                        continue;
                    }
                    if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) {
                        normBuf[out++] = c;
                        lastSep = false;
                    } else if (c == '_' || c == '-' || Character.isWhitespace(c)) {
                        if (!lastSep && out > 0) {
                            normBuf[out++] = ' ';
                            lastSep = true;
                        }
                    }
                }
            }
            while (out > 0 && normBuf[out - 1] == ' ') {
                out--;
            }
            this.normLen = out;
            return out;
        }

        void prepareTokensAndMasks() {
            int len = this.normLen;
            char[] buf = this.normBuf;
            long mask = 0L;
            long qBLo = 0L;
            long qBHi = 0L;
            for (int i = 0; i + 1 < len; i++) {
                int bit = bigramBitIndex(buf[i], buf[i + 1]);
                if (bit < 64) {
                    qBLo |= (1L << bit);
                } else {
                    qBHi |= (1L << (bit - 64));
                }
            }
            int compact = 0;
            int tokCount = 0;
            int pos = 0;
            while (pos < len) {
                int start = pos;
                long tMask = 0L;
                long tBLo = 0L;
                long tBHi = 0L;
                char prevC = 0;
                while (pos < len) {
                    char c = buf[pos];
                    if (c == ' ') {
                        mask |= (1L << 36);
                        break;
                    }
                    if (pos > start) {
                        int bit = bigramBitIndex(prevC, c);
                        if (bit < 64) {
                            tBLo |= (1L << bit);
                        } else {
                            tBHi |= (1L << (bit - 64));
                        }
                    }
                    prevC = c;
                    long cBit = charBit(c);
                    tMask |= cBit;
                    mask |= cBit;
                    compact++;
                    pos++;
                }
                int tLen = pos - start;
                if (tLen >= 2) {
                    ensureTokenCap(tokCount + 1);
                    tokStart[tokCount] = start;
                    tokLen[tokCount] = tLen;
                    tokMask[tokCount] = tMask;
                    tokBigramLo[tokCount] = tBLo;
                    tokBigramHi[tokCount] = tBHi;
                    if (tLen >= 5) {
                        int p5 = packPrefix5(buf, start);
                        tokPrefix5[tokCount] = p5;
                        tokPrefix5Bloom[tokCount] = p5 >= 0 ? prefix5BloomBits(p5) : 0L;
                    } else {
                        tokPrefix5[tokCount] = -1;
                        tokPrefix5Bloom[tokCount] = 0L;
                    }
                    tokCount++;
                }
                while (pos < len && buf[pos] == ' ') {
                    mask |= (1L << 36);
                    pos++;
                }
            }
            this.qMask = mask;
            this.qBigramLo = qBLo;
            this.qBigramHi = qBHi;
            this.compactLen = compact;
            this.meaningfulCount = tokCount;
        }
    }

    private static final ThreadLocal<QueryScratch> QUERY_SCRATCH =
            ThreadLocal.withInitial(QueryScratch::new);
    private static final ThreadLocal<StringBuilder> JSON_STRING_BUILDER =
            ThreadLocal.withInitial(() -> new StringBuilder(256));

    private static final Map<String, AnimationEntry> CATALOG;
    private static final List<AnimationEntry> ALL_ENTRIES_LIST;
    private static final IndexedEntry[] ALL_INDEXED;
    private static final Map<String, IndexedEntry> INDEXED_BY_ID;
    private static final Map<String, List<AnimationEntry>> BY_CATEGORY;
    private static final Map<String, Integer> CATEGORY_COUNTS;
    private static final List<AnimationEntry> ALL_DANCES;
    private static final List<AnimationEntry> ALL_HUGS;
    private static final List<AnimationEntry> ALL_CARESSES;
    private static final IndexedEntry[] ALL_DANCES_INDEXED;
    private static final IndexedEntry[] ALL_HUGS_INDEXED;
    private static final IndexedEntry[] ALL_CARESSES_INDEXED;
    private static final Map<String, String> EXACT_ALIAS_INDEX;
    private static final Map<String, String> SHORTHAND_DEFAULTS;
    private static final Map<String, Optional<AnimationEntry>> FAST_RAW_INDEX;
    private static final Map<String, IndexedEntry> BLEND_RAW_INDEX;
    private static final CharArrayLookupTable<Optional<AnimationEntry>> EXACT_ID_TABLE;
    private static final CharArrayLookupTable<Optional<AnimationEntry>> EXACT_NORM_TABLE;
    private static final CharArrayLookupTable<Optional<AnimationEntry>> COMPACT_ALIAS_TABLE;
    private static final Map<String, List<AnimationEntry>> CATEGORY_FILTER_INDEX;
    private static final Map<String, IndexedEntry[]> INDEXED_CATEGORY_INDEX;
    private static final Map<String, String> DANCE_FAMILY_INDEX;

    private static volatile int catalogVersion = 1;
    private static volatile int cachedJsonVersion = -1;
    private static volatile JsonObject cachedCategoriesJson;
    private static volatile JsonObject cachedAllAnimationsJson;
    private static final ConcurrentHashMap<String, JsonObject> CACHED_CATEGORY_JSON = new ConcurrentHashMap<>();
    private static final int MAX_CACHED_CATEGORY_JSON_ENTRIES = 64;

    private static final ConcurrentHashMap<UUID, RuntimeAnimState> STATES = new ConcurrentHashMap<>();

    static {
        Map<String, AnimationEntry> cat = new LinkedHashMap<>();
        registerAll16Packs(cat);
        CATALOG = Collections.unmodifiableMap(cat);
        ALL_ENTRIES_LIST = List.copyOf(CATALOG.values());

        Map<String, List<AnimationEntry>> byCat = new LinkedHashMap<>();
        List<AnimationEntry> dances = new ArrayList<>();
        List<AnimationEntry> hugs = new ArrayList<>();
        List<AnimationEntry> caresses = new ArrayList<>();
        Map<String, String> aliasIdx = new LinkedHashMap<>();
        IndexedEntry[] allIdx = new IndexedEntry[CATALOG.size()];
        Map<String, IndexedEntry> byIdIdx = new HashMap<>(CATALOG.size() * 2);
        List<IndexedEntry> dancesIdx = new ArrayList<>();
        List<IndexedEntry> hugsIdx = new ArrayList<>();
        List<IndexedEntry> caressesIdx = new ArrayList<>();
        Map<String, List<IndexedEntry>> byCatIdx = new LinkedHashMap<>();

        int entryPos = 0;
        for (AnimationEntry e : CATALOG.values()) {
            IndexedEntry ie = new IndexedEntry(e);
            allIdx[entryPos++] = ie;
            byIdIdx.put(e.id(), ie);

            byCat.computeIfAbsent(e.category(), k -> new ArrayList<>()).add(e);
            byCatIdx.computeIfAbsent(e.category(), k -> new ArrayList<>()).add(ie);
            if (e.isDance()) {
                dances.add(e);
                dancesIdx.add(ie);
            }
            if (e.isHug()) {
                hugs.add(e);
                hugsIdx.add(ie);
            }
            if (e.isCaress()) {
                caresses.add(e);
                caressesIdx.add(ie);
            }
            aliasIdx.putIfAbsent(ie.normId, e.id());
            aliasIdx.putIfAbsent(ie.normDisplay, e.id());
            for (String na : ie.normAliases) {
                aliasIdx.putIfAbsent(na, e.id());
            }
        }

        Map<String, List<AnimationEntry>> frozenByCat = new LinkedHashMap<>();
        Map<String, Integer> counts = new LinkedHashMap<>();
        for (Map.Entry<String, List<AnimationEntry>> en : byCat.entrySet()) {
            List<AnimationEntry> frozen = List.copyOf(en.getValue());
            frozenByCat.put(en.getKey(), frozen);
            counts.put(en.getKey(), frozen.size());
        }
        ALL_INDEXED = allIdx;
        INDEXED_BY_ID = Collections.unmodifiableMap(byIdIdx);
        BY_CATEGORY = Collections.unmodifiableMap(frozenByCat);
        CATEGORY_COUNTS = Collections.unmodifiableMap(counts);
        ALL_DANCES = List.copyOf(dances);
        ALL_HUGS = List.copyOf(hugs);
        ALL_CARESSES = List.copyOf(caresses);
        ALL_DANCES_INDEXED = dancesIdx.toArray(new IndexedEntry[0]);
        ALL_HUGS_INDEXED = hugsIdx.toArray(new IndexedEntry[0]);
        ALL_CARESSES_INDEXED = caressesIdx.toArray(new IndexedEntry[0]);
        EXACT_ALIAS_INDEX = Collections.unmodifiableMap(aliasIdx);
        SHORTHAND_DEFAULTS = createShorthandDefaults();

        // Build exact O(1) lookup tables preserving strict CATALOG -> SHORTHAND -> EXACT_ALIAS precedence
        Map<String, Optional<AnimationEntry>> idMap = new LinkedHashMap<>(CATALOG.size() * 2);
        Map<String, Optional<AnimationEntry>> normMap = new LinkedHashMap<>(EXACT_ALIAS_INDEX.size() * 2);
        Map<String, Optional<AnimationEntry>> fastRaw = new HashMap<>(EXACT_ALIAS_INDEX.size() * 3);
        Map<String, IndexedEntry> blendRaw = new HashMap<>(EXACT_ALIAS_INDEX.size() * 3);
        Map<String, Optional<AnimationEntry>> compactMap = new LinkedHashMap<>(EXACT_ALIAS_INDEX.size() * 2);

        for (IndexedEntry ie : ALL_INDEXED) {
            idMap.put(ie.id, ie.optional);
            fastRaw.put(ie.id, ie.optional);
            blendRaw.put(ie.id, ie);
        }
        for (Map.Entry<String, String> sh : SHORTHAND_DEFAULTS.entrySet()) {
            IndexedEntry ie = INDEXED_BY_ID.get(sh.getValue());
            if (ie != null) {
                normMap.putIfAbsent(sh.getKey(), ie.optional);
                fastRaw.putIfAbsent(sh.getKey(), ie.optional);
                blendRaw.putIfAbsent(sh.getKey(), ie);
                String underscored = sh.getKey().replace(' ', '_');
                fastRaw.putIfAbsent(underscored, ie.optional);
                blendRaw.putIfAbsent(underscored, ie);
            }
        }
        for (Map.Entry<String, String> al : EXACT_ALIAS_INDEX.entrySet()) {
            IndexedEntry ie = INDEXED_BY_ID.get(al.getValue());
            if (ie != null) {
                normMap.putIfAbsent(al.getKey(), ie.optional);
                fastRaw.putIfAbsent(al.getKey(), ie.optional);
                blendRaw.putIfAbsent(al.getKey(), ie);
            }
        }
        // Also pre-index raw lowercase trimmed aliases when they resolve identically via exact precedence
        for (IndexedEntry ie : ALL_INDEXED) {
            for (String rawAlias : ie.entry.aliases()) {
                String rawLow = rawAlias.trim().toLowerCase(Locale.ROOT);
                if (!rawLow.isEmpty() && !fastRaw.containsKey(rawLow)) {
                    String norm = normalizeToken(rawLow);
                    Optional<AnimationEntry> expected = normMap.get(norm);
                    if (expected != null) {
                        fastRaw.put(rawLow, expected);
                        IndexedEntry expIdx = INDEXED_BY_ID.get(expected.get().id());
                        if (expIdx != null) {
                            blendRaw.putIfAbsent(rawLow, expIdx);
                        }
                    }
                }
            }
            for (String compact : ie.compactAliases) {
                if (!compact.isEmpty()) {
                    compactMap.putIfAbsent(compact, ie.optional);
                }
            }
        }

        FAST_RAW_INDEX = Collections.unmodifiableMap(fastRaw);
        BLEND_RAW_INDEX = Collections.unmodifiableMap(blendRaw);
        EXACT_ID_TABLE = new CharArrayLookupTable<>(idMap);
        EXACT_NORM_TABLE = new CharArrayLookupTable<>(normMap);
        COMPACT_ALIAS_TABLE = new CharArrayLookupTable<>(compactMap);

        DANCE_FAMILY_INDEX = buildDanceFamilyIndex();
        CATEGORY_FILTER_INDEX = buildCategoryFilterIndex();
        INDEXED_CATEGORY_INDEX = buildIndexedCategoryIndex(byCatIdx);
        ensureJsonCachesUpToDate();
    }

    private static Map<String, String> buildDanceFamilyIndex() {
        Map<String, String> m = new HashMap<>(64);
        for (String k : List.of("dance pop", "pop", "kpop", "disco", "idol", "pop dance", "danza pop")) {
            m.put(k, "dance_pop");
        }
        for (String k : List.of("dance cute", "cute", "kawaii", "carina", "dolce", "cute dance", "danza carina")) {
            m.put(k, "dance_cute");
        }
        for (String k : List.of("dance electronic", "electronic", "electro", "edm", "rave", "cyber",
                "elettronica", "electronic dance", "danza elettronica")) {
            m.put(k, "dance_electronic");
        }
        for (String k : List.of("dance classical", "classical", "classica", "ballet", "balletto", "ballroom",
                "elegante", "classical dance", "danza classica")) {
            m.put(k, "dance_classical");
        }
        for (String k : List.of("dance hiphop", "hiphop", "hip hop", "street", "break",
                "hip hop dance", "danza hip hop")) {
            m.put(k, "dance_hiphop");
        }
        for (String k : List.of("dance acrobatic", "acrobatic", "acrobatica", "acro", "show",
                "acrobatic dance", "danza acrobatica")) {
            m.put(k, "dance_acrobatic");
        }
        return Map.copyOf(m);
    }

    private static Map<String, List<AnimationEntry>> buildCategoryFilterIndex() {
        Map<String, List<AnimationEntry>> m = new HashMap<>(128);
        for (Map.Entry<String, List<AnimationEntry>> en : BY_CATEGORY.entrySet()) {
            m.put(en.getKey(), en.getValue());
            m.put(normalizeToken(en.getKey()), en.getValue());
        }
        for (String k : List.of("", "all", "tutte", "tutti")) {
            m.put(k, ALL_ENTRIES_LIST);
        }
        for (String k : List.of("hug", "hugs", "abbraccio", "abbracci")) {
            m.put(k, ALL_HUGS);
        }
        for (String k : List.of("caress", "caresses", "carezza", "carezze", "headpat", "cuddle", "coccole")) {
            m.put(k, ALL_CARESSES);
        }
        List<AnimationEntry> affection = BY_CATEGORY.getOrDefault("affection", List.of());
        m.put("affection", affection);
        m.put("affetto", affection);

        for (String k : List.of("dance", "dances", "danza", "danze", "ballo", "balli")) {
            m.put(k, ALL_DANCES);
        }
        for (Map.Entry<String, String> df : DANCE_FAMILY_INDEX.entrySet()) {
            m.put(df.getKey(), BY_CATEGORY.getOrDefault(df.getValue(), List.of()));
        }

        List<AnimationEntry> combatAll = new ArrayList<>();
        combatAll.addAll(BY_CATEGORY.getOrDefault("combat_melee", List.of()));
        combatAll.addAll(BY_CATEGORY.getOrDefault("combat_ranged", List.of()));
        List<AnimationEntry> frozenCombat = List.copyOf(combatAll);
        m.put("combat", frozenCombat);
        m.put("combattimento", frozenCombat);

        List<AnimationEntry> melee = BY_CATEGORY.getOrDefault("combat_melee", List.of());
        for (String k : List.of("melee", "mischia", "spada", "sword", "combattimento mischia")) {
            m.put(k, melee);
        }
        List<AnimationEntry> ranged = BY_CATEGORY.getOrDefault("combat_ranged", List.of());
        for (String k : List.of("ranged", "gun", "bow", "sparo", "distanza", "combattimento distanza")) {
            m.put(k, ranged);
        }
        List<AnimationEntry> loco = BY_CATEGORY.getOrDefault("locomotion", List.of());
        for (String k : List.of("idle", "movement", "movimento", "locomotion", "move", "walk")) {
            m.put(k, loco);
        }
        List<AnimationEntry> work = BY_CATEGORY.getOrDefault("work", List.of());
        for (String k : List.of("work", "lavoro", "crafting", "mining", "mine", "craft", "build")) {
            m.put(k, work);
        }
        List<AnimationEntry> surv = BY_CATEGORY.getOrDefault("survival", List.of());
        for (String k : List.of("survival", "surv", "sopravvivenza", "eat", "drink")) {
            m.put(k, surv);
        }
        List<AnimationEntry> social = BY_CATEGORY.getOrDefault("social", List.of());
        m.put("social", social);
        m.put("sociale", social);

        List<AnimationEntry> emotional = BY_CATEGORY.getOrDefault("emotional", List.of());
        for (String k : List.of("emotional", "emotion", "emotions", "emozioni", "emozionale", "mood")) {
            m.put(k, emotional);
        }
        List<AnimationEntry> emotes = new ArrayList<>();
        emotes.addAll(social);
        emotes.addAll(emotional);
        List<AnimationEntry> frozenEmotes = List.copyOf(emotes);
        m.put("emote", frozenEmotes);
        m.put("emotes", frozenEmotes);

        List<AnimationEntry> relax = BY_CATEGORY.getOrDefault("relax", List.of());
        for (String k : List.of("relax", "riposo", "sit", "lay")) {
            m.put(k, relax);
        }
        List<AnimationEntry> fantasy = BY_CATEGORY.getOrDefault("fantasy", List.of());
        for (String k : List.of("fantasy", "magic", "magia")) {
            m.put(k, fantasy);
        }
        List<AnimationEntry> poses = new ArrayList<>();
        poses.addAll(relax);
        poses.addAll(fantasy);
        List<AnimationEntry> frozenPoses = List.copyOf(poses);
        for (String k : List.of("pose", "poses", "pose relax", "relax fantasy")) {
            m.put(k, frozenPoses);
        }
        return Map.copyOf(m);
    }

    private static Map<String, IndexedEntry[]> buildIndexedCategoryIndex(
            Map<String, List<IndexedEntry>> byCatIdx
    ) {
        Map<String, IndexedEntry[]> m = new HashMap<>(128);
        for (Map.Entry<String, List<AnimationEntry>> en : CATEGORY_FILTER_INDEX.entrySet()) {
            List<AnimationEntry> entries = en.getValue();
            if (entries == ALL_ENTRIES_LIST) {
                m.put(en.getKey(), ALL_INDEXED);
            } else if (entries == ALL_DANCES) {
                m.put(en.getKey(), ALL_DANCES_INDEXED);
            } else if (entries == ALL_HUGS) {
                m.put(en.getKey(), ALL_HUGS_INDEXED);
            } else if (entries == ALL_CARESSES) {
                m.put(en.getKey(), ALL_CARESSES_INDEXED);
            } else {
                IndexedEntry[] arr = new IndexedEntry[entries.size()];
                for (int i = 0; i < entries.size(); i++) {
                    arr[i] = INDEXED_BY_ID.get(entries.get(i).id());
                }
                m.put(en.getKey(), arr);
            }
        }
        return Map.copyOf(m);
    }

    private static void ensureJsonCachesUpToDate() {
        int ver = catalogVersion;
        if (cachedJsonVersion == ver && cachedAllAnimationsJson != null && cachedCategoriesJson != null) {
            return;
        }
        synchronized (CACHED_CATEGORY_JSON) {
            if (cachedJsonVersion == ver && cachedAllAnimationsJson != null && cachedCategoriesJson != null) {
                return;
            }
            JsonObject cats = new JsonObject();
            for (Map.Entry<String, Integer> e : CATEGORY_COUNTS.entrySet()) {
                cats.addProperty(e.getKey(), e.getValue());
            }
            cats.addProperty("hug", ALL_HUGS.size());
            cats.addProperty("caress", ALL_CARESSES.size());
            cats.addProperty("dance", ALL_DANCES.size());

            JsonObject allJson = buildListAnimationsJsonObject("all", "", ALL_INDEXED, cats);
            CACHED_CATEGORY_JSON.clear();
            CACHED_CATEGORY_JSON.put("all", allJson);
            for (String key : List.of("hug", "caress", "dance", "combat", "emote", "pose")) {
                IndexedEntry[] pool = INDEXED_CATEGORY_INDEX.get(key);
                if (pool != null) {
                    CACHED_CATEGORY_JSON.put(key, buildListAnimationsJsonObject(key, "", pool, cats));
                }
            }
            for (String catKey : BY_CATEGORY.keySet()) {
                IndexedEntry[] pool = INDEXED_CATEGORY_INDEX.get(catKey);
                if (pool != null) {
                    CACHED_CATEGORY_JSON.put(catKey, buildListAnimationsJsonObject(catKey, "", pool, cats));
                }
            }
            cachedCategoriesJson = cats;
            cachedAllAnimationsJson = allJson;
            cachedJsonVersion = ver;
        }
    }

    private static JsonObject buildListAnimationsJsonObject(
            String categoryLabel,
            String safeQuery,
            IndexedEntry[] matched,
            JsonObject cats
    ) {
        JsonObject o = JsonUtil.ok();
        o.addProperty("count", matched.length);
        o.addProperty("totalCatalogSize", CATALOG.size());
        o.addProperty("category", categoryLabel);
        if (!safeQuery.isEmpty()) {
            o.addProperty("query", safeQuery);
        }
        o.add("categories", cats);
        JsonArray arr = new JsonArray(matched.length);
        for (int i = 0; i < matched.length; i++) {
            arr.add(matched[i].cachedJson);
        }
        o.add("animations", arr);
        return o;
    }

    private static Map<String, String> createShorthandDefaults() {
        Map<String, String> m = new LinkedHashMap<>();
        // Affection IT/EN (mirrored 1:1 from FBXCraft v5 AnimRegistry)
        m.put("hug", "hug_warm");
        m.put("abbraccio", "hug_warm");
        m.put("abbracciami", "hug_warm");
        m.put("abbraccia", "hug_warm");
        m.put("caress", "caress_cheek");
        m.put("carezza", "caress_cheek");
        m.put("accarezza", "caress_cheek");
        m.put("accarezzami", "caress_cheek");
        m.put("headpat", "headpat_give");
        m.put("cuddle", "cuddle_sit");
        m.put("coccola", "cuddle_sit");
        m.put("coccolami", "cuddle_sit");
        m.put("kiss", "kiss_cheek");
        m.put("bacio", "kiss_cheek");
        // Dance IT/EN
        m.put("dance", "dance_pop_bounce");
        m.put("danza", "dance_pop_bounce");
        m.put("balla", "dance_pop_bounce");
        m.put("ballo", "dance_pop_bounce");
        m.put("dance pop", "dance_pop_bounce");
        m.put("dance cute", "dance_caramelldansen");
        m.put("dance electronic", "dance_rave_glow");
        m.put("dance classical", "dance_waltz_solo");
        m.put("dance hiphop", "dance_hiphop_bounce");
        m.put("dance acrobatic", "dance_spin_flourish");
        // Work & Combat IT/EN
        m.put("mine", "work_mine_pickaxe");
        m.put("scava", "work_mine_pickaxe");
        m.put("mina", "work_mine_pickaxe");
        m.put("build", "work_place_block");
        m.put("costruisci", "work_place_block");
        m.put("chop", "work_chop_axe");
        m.put("taglia", "work_chop_axe");
        m.put("craft", "work_craft_tinker");
        m.put("shoot", "combat_rifle_ads");
        m.put("spara", "combat_rifle_ads");
        m.put("bow", "combat_bow_draw");
        m.put("arco", "combat_bow_draw");
        m.put("slash", "combat_sword_slash_1");
        m.put("attacca", "combat_sword_slash_1");
        m.put("block", "combat_shield_block");
        m.put("para", "combat_shield_block");
        m.put("reload", "combat_gun_reload");
        m.put("ricarica", "combat_gun_reload");
        // Social / Emotional / Relax / Survival IT/EN
        m.put("wave", "emote_wave_friendly");
        m.put("saluta", "emote_wave_friendly");
        m.put("ciao", "emote_wave_friendly");
        m.put("sit", "pose_sit_dangling");
        m.put("siediti", "pose_sit_dangling");
        m.put("lay", "pose_lay_stargaze");
        m.put("sdraiati", "pose_lay_stargaze");
        m.put("sleep", "surv_sleep_breathe");
        m.put("dormi", "surv_sleep_breathe");
        m.put("eat", "surv_eat_crunch");
        m.put("mangia", "surv_eat_crunch");
        m.put("drink", "surv_drink_potion");
        m.put("bevi", "surv_drink_potion");
        m.put("laugh", "emote_laugh_belly");
        m.put("ridi", "emote_laugh_belly");
        m.put("cry", "emote_cry_sob");
        m.put("piangi", "emote_cry_sob");
        m.put("idle", "idle_relaxed_breathe");
        return Collections.unmodifiableMap(m);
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
        return CATEGORY_COUNTS;
    }

    public static Optional<AnimationEntry> getAnimation(String canonicalId) {
        if (canonicalId == null || canonicalId.isEmpty()) {
            return Optional.empty();
        }
        IndexedEntry fast = INDEXED_BY_ID.get(canonicalId);
        if (fast != null) {
            return fast.optional;
        }
        Optional<AnimationEntry> ciHit = EXACT_ID_TABLE.getTrimmedLowerAscii(canonicalId);
        if (ciHit != null) {
            return ciHit;
        }
        String trimmed = canonicalId.trim();
        if (trimmed.isEmpty()) {
            return Optional.empty();
        }
        IndexedEntry ie = INDEXED_BY_ID.get(trimmed.toLowerCase(Locale.ROOT));
        return ie != null ? ie.optional : Optional.empty();
    }

    /**
     * Resolves an animation clip from an exact ID or bilingual Italian/English alias or phrase.
     * Pre-indexed O(1) exact/shorthand/alias lookup with zero-allocation fuzzy fallback.
     */
    public static Optional<AnimationEntry> resolveAnimation(String query) {
        if (query == null || query.isEmpty()) {
            return Optional.empty();
        }
        // O(1) fast exact hit on raw canonical ID, shorthand, or alias (0 bytes allocated)
        Optional<AnimationEntry> fast = FAST_RAW_INDEX.get(query);
        if (fast != null) {
            return fast;
        }
        return resolveFullCatalogSlow(query);
    }

    /**
     * Resolves an animation clip constrained to a category/subcategory umbrella (e.g. {@code "hug"},
     * {@code "caress"}, {@code "dance"}, {@code "dance_cute"}, {@code "combat"}).
     */
    public static Optional<AnimationEntry> resolveAnimationInCategory(String query, String categoryOrSub) {
        IndexedEntry[] pool = filterIndexedByCategory(categoryOrSub);
        if (pool.length == 0) {
            return Optional.empty();
        }
        if (query == null || query.isBlank()) {
            return pool[0].optional;
        }
        return resolveFromIndexedPool(query, pool, pool == ALL_INDEXED);
    }

    /**
     * Lists animations filtered by optional {@code category} and optional fuzzy bilingual {@code query}.
     */
    public static List<AnimationEntry> listAnimations(String category, String query) {
        if (query == null || query.isEmpty()) {
            return filterByCategory(category);
        }
        IndexedEntry[] base = filterIndexedByCategory(category);
        if (base.length == 0) {
            return List.of();
        }
        QueryScratch qs = QUERY_SCRATCH.get();
        if (qs.normalizeInto(query) == 0) {
            return filterByCategory(category);
        }
        qs.prepareTokensAndMasks();
        int matchCount = scoreAndSortPool(base, qs);
        if (matchCount == 0) {
            return List.of();
        }
        List<AnimationEntry> out = new ArrayList<>(matchCount);
        int[] indices = qs.scoredIdx;
        for (int i = 0; i < matchCount; i++) {
            out.add(base[indices[i]].entry);
        }
        return out;
    }

    /**
     * Builds the structured JSON response for {@code companion.list_animations}.
     * Pre-cached for full-catalog and category-only queries (rebuilt only if catalog changes).
     */
    public static JsonObject listAnimationsJson(String category, String query) {
        boolean catEmpty = (category == null || category.isEmpty());
        boolean queryEmpty = (query == null || query.isEmpty());
        ensureJsonCachesUpToDate();
        if (catEmpty && queryEmpty) {
            return cachedAllAnimationsJson;
        }

        String safeCat = catEmpty ? "" : category.trim().toLowerCase(Locale.ROOT);
        String safeQuery = queryEmpty ? "" : query.trim();

        if (safeQuery.isEmpty()) {
            if (safeCat.isEmpty() || "all".equals(safeCat)) {
                return cachedAllAnimationsJson;
            }
            JsonObject cached = CACHED_CATEGORY_JSON.get(safeCat);
            if (cached != null) {
                return cached;
            }
            IndexedEntry[] matched = filterIndexedByCategory(safeCat);
            JsonObject built = buildListAnimationsJsonObject(safeCat, "", matched, cachedCategoriesJson);
            if (CACHED_CATEGORY_JSON.size() < MAX_CACHED_CATEGORY_JSON_ENTRIES) {
                CACHED_CATEGORY_JSON.putIfAbsent(safeCat, built);
            }
            return built;
        }

        IndexedEntry[] base = filterIndexedByCategory(safeCat);
        String catLabel = safeCat.isEmpty() ? "all" : safeCat;
        QueryScratch qs = QUERY_SCRATCH.get();
        if (qs.normalizeInto(safeQuery) == 0) {
            return buildListAnimationsJsonObject(catLabel, safeQuery, base, cachedCategoriesJson);
        }
        qs.prepareTokensAndMasks();
        int matchCount = scoreAndSortPool(base, qs);

        JsonObject o = JsonUtil.ok();
        o.addProperty("count", matchCount);
        o.addProperty("totalCatalogSize", CATALOG.size());
        o.addProperty("category", catLabel);
        o.addProperty("query", safeQuery);
        o.add("categories", cachedCategoriesJson);
        JsonArray arr = new JsonArray(matchCount);
        int[] indices = qs.scoredIdx;
        for (int i = 0; i < matchCount; i++) {
            arr.add(base[indices[i]].cachedJson);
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

        Optional<AnimationEntry> resolved = resolveFromIndexedPool(style, ALL_DANCES_INDEXED, false);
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
        Optional<AnimationEntry> resolved = resolveFromIndexedPool(style, ALL_HUGS_INDEXED, false);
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
        Optional<AnimationEntry> resolved = resolveFromIndexedPool(style, ALL_CARESSES_INDEXED, false);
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
        if (json == null || json.isEmpty()) {
            return AnimationState.AUTO;
        }
        AnimationState fast = tryParseAnimationStateFast(json);
        if (fast != null) {
            return fast;
        }
        return parseAnimationStateWithGson(json);
    }

    private static AnimationState parseAnimationStateWithGson(String json) {
        if (json.isBlank()) {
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
     * Zero-AST fast parser for flat {@link AnimationState} JSON objects. Returns {@code null}
     * to fall back to Gson whenever escape sequences, nested objects/arrays, or unusual syntax occur.
     */
    private static AnimationState tryParseAnimationStateFast(String json) {
        int len = json.length();
        int i = skipWs(json, 0, len);
        if (i >= len) {
            return AnimationState.AUTO;
        }
        if (json.charAt(i) != '{') {
            return null;
        }
        i = skipWs(json, i + 1, len);

        String animId = ANIM_AUTO;
        float speed = DEFAULT_SPEED;
        float blendSec = DEFAULT_BLEND_SEC;
        boolean loop = true;
        String layer = LAYER_FULL_BODY;
        float durationSec = 0.0f;
        long startedAtTick = 0L;
        String expressionHint = "";
        String targetUuid = "";
        Float targetYaw = null;
        Float targetPitch = null;

        if (i < len && json.charAt(i) == '}') {
            i = skipWs(json, i + 1, len);
            return i == len ? AnimationState.AUTO : null;
        }

        while (i < len) {
            if (json.charAt(i) != '"') {
                return null;
            }
            int keyStart = i + 1;
            int keyEnd = findPlainStringEnd(json, keyStart, len);
            if (keyEnd < 0) {
                return null;
            }
            i = skipWs(json, keyEnd + 1, len);
            if (i >= len || json.charAt(i) != ':') {
                return null;
            }
            i = skipWs(json, i + 1, len);
            if (i >= len) {
                return null;
            }

            char vc = json.charAt(i);
            int keyLen = keyEnd - keyStart;
            if (vc == '"') {
                int valStart = i + 1;
                int valEnd = findPlainStringEnd(json, valStart, len);
                if (valEnd < 0) {
                    return null;
                }
                i = valEnd + 1;
                if (keyLen == 6 && json.regionMatches(keyStart, "animId", 0, 6)) {
                    animId = matchKnownAnimIdSlice(json, valStart, valEnd);
                } else if (keyLen == 5 && json.regionMatches(keyStart, "layer", 0, 5)) {
                    layer = matchKnownLayerSlice(json, valStart, valEnd);
                } else if (keyLen == 14 && json.regionMatches(keyStart, "expressionHint", 0, 14)) {
                    expressionHint = valStart == valEnd ? "" : json.substring(valStart, valEnd);
                } else if (keyLen == 10 && json.regionMatches(keyStart, "targetUuid", 0, 10)) {
                    targetUuid = valStart == valEnd ? "" : json.substring(valStart, valEnd);
                } else if (keyLen == 5 || keyLen == 8 || keyLen == 11 || keyLen == 13 || keyLen == 4
                        || keyLen == 9) {
                    // Numeric/bool field supplied as string -> fall back to Gson for exact coercions
                    return null;
                }
            } else if (vc == '{' || vc == '[') {
                return null;
            } else {
                int valStart = i;
                while (i < len) {
                    char c = json.charAt(i);
                    if (c == ',' || c == '}' || c <= ' ') {
                        break;
                    }
                    i++;
                }
                int valEnd = i;
                int valLen = valEnd - valStart;
                if (valLen <= 0) {
                    return null;
                }
                boolean isNull = valLen == 4 && json.regionMatches(valStart, "null", 0, 4);
                if (!isNull) {
                    if (keyLen == 4 && json.regionMatches(keyStart, "loop", 0, 4)) {
                        if (valLen == 4 && json.regionMatches(valStart, "true", 0, 4)) {
                            loop = true;
                        } else if (valLen == 5 && json.regionMatches(valStart, "false", 0, 5)) {
                            loop = false;
                        } else {
                            return null;
                        }
                    } else if (keyLen == 5 && json.regionMatches(keyStart, "speed", 0, 5)) {
                        speed = (float) parseFastDouble(json, valStart, valEnd);
                        if (!Float.isFinite(speed)) return null;
                    } else if (keyLen == 8 && json.regionMatches(keyStart, "blendSec", 0, 8)) {
                        blendSec = (float) parseFastDouble(json, valStart, valEnd);
                        if (!Float.isFinite(blendSec)) return null;
                    } else if (keyLen == 11 && json.regionMatches(keyStart, "durationSec", 0, 11)) {
                        durationSec = (float) parseFastDouble(json, valStart, valEnd);
                        if (!Float.isFinite(durationSec)) return null;
                    } else if (keyLen == 13 && json.regionMatches(keyStart, "startedAtTick", 0, 13)) {
                        long parsedTick = parseFastLong(json, valStart, valEnd);
                        if (parsedTick == Long.MIN_VALUE) return null;
                        startedAtTick = parsedTick;
                    } else if (keyLen == 9 && json.regionMatches(keyStart, "targetYaw", 0, 9)) {
                        double d = parseFastDouble(json, valStart, valEnd);
                        if (!Double.isFinite(d)) return null;
                        targetYaw = (float) d;
                    } else if (keyLen == 11 && json.regionMatches(keyStart, "targetPitch", 0, 11)) {
                        double d = parseFastDouble(json, valStart, valEnd);
                        if (!Double.isFinite(d)) return null;
                        targetPitch = (float) d;
                    }
                }
            }

            i = skipWs(json, i, len);
            if (i >= len) {
                return null;
            }
            char sep = json.charAt(i);
            if (sep == ',') {
                i = skipWs(json, i + 1, len);
            } else if (sep == '}') {
                i = skipWs(json, i + 1, len);
                if (i != len) {
                    return null;
                }
                return new AnimationState(animId, speed, blendSec, loop, layer, durationSec,
                        startedAtTick, expressionHint, targetUuid, targetYaw, targetPitch);
            } else {
                return null;
            }
        }
        return null;
    }

    private static String matchKnownAnimIdSlice(String s, int start, int end) {
        int len = end - start;
        if (len == 4 && s.regionMatches(start, ANIM_AUTO, 0, 4)) {
            return ANIM_AUTO;
        }
        return s.substring(start, end);
    }

    private static String matchKnownLayerSlice(String s, int start, int end) {
        int len = end - start;
        if (len == 9 && s.regionMatches(start, LAYER_FULL_BODY, 0, 9)) return LAYER_FULL_BODY;
        if (len == 10 && s.regionMatches(start, LAYER_UPPER_BODY, 0, 10)) return LAYER_UPPER_BODY;
        if (len == 10 && s.regionMatches(start, LAYER_LOWER_BODY, 0, 10)) return LAYER_LOWER_BODY;
        if (len == 9 && s.regionMatches(start, LAYER_ARMS_ONLY, 0, 9)) return LAYER_ARMS_ONLY;
        if (len == 9 && s.regionMatches(start, LAYER_HEAD_ONLY, 0, 9)) return LAYER_HEAD_ONLY;
        if (len == 10 && s.regionMatches(start, LAYER_HANDS_ONLY, 0, 10)) return LAYER_HANDS_ONLY;
        if (len == 13 && s.regionMatches(start, LAYER_LEFT_ARM_ONLY, 0, 13)) return LAYER_LEFT_ARM_ONLY;
        if (len == 14 && s.regionMatches(start, LAYER_RIGHT_ARM_ONLY, 0, 14)) return LAYER_RIGHT_ARM_ONLY;
        if (len == 14 && s.regionMatches(start, LAYER_TAIL_EARS_ONLY, 0, 14)) return LAYER_TAIL_EARS_ONLY;
        return s.substring(start, end);
    }

    private static int skipWs(String s, int idx, int len) {
        while (idx < len && s.charAt(idx) <= ' ') {
            idx++;
        }
        return idx;
    }

    private static int findPlainStringEnd(String s, int start, int len) {
        for (int i = start; i < len; i++) {
            char c = s.charAt(i);
            if (c == '"') {
                return i;
            }
            if (c == '\\' || c < 0x20) {
                return -1;
            }
        }
        return -1;
    }

    private static long parseFastLong(String s, int start, int end) {
        if (start >= end) {
            return Long.MIN_VALUE;
        }
        boolean neg = false;
        int i = start;
        if (s.charAt(i) == '-') {
            neg = true;
            i++;
            if (i >= end) {
                return Long.MIN_VALUE;
            }
        }
        if (end - i > 18) {
            return Long.MIN_VALUE;
        }
        long val = 0L;
        for (; i < end; i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') {
                return Long.MIN_VALUE;
            }
            val = val * 10L + (c - '0');
        }
        return neg ? -val : val;
    }

    private static double parseFastDouble(String s, int start, int end) {
        if (start >= end) {
            return Double.NaN;
        }
        int i = start;
        boolean neg = false;
        char first = s.charAt(i);
        if (first == '-') {
            neg = true;
            i++;
            if (i >= end) {
                return Double.NaN;
            }
        }
        long intPart = 0L;
        int digits = 0;
        while (i < end) {
            char c = s.charAt(i);
            if (c >= '0' && c <= '9') {
                if (digits >= 15) {
                    return Double.NaN;
                }
                intPart = intPart * 10L + (c - '0');
                digits++;
                i++;
            } else {
                break;
            }
        }
        if (digits == 0) {
            return Double.NaN;
        }
        if (i == end) {
            return neg ? -intPart : intPart;
        }
        if (s.charAt(i) != '.') {
            return Double.NaN;
        }
        i++;
        long fracPart = 0L;
        double scale = 1.0;
        int fracDigits = 0;
        while (i < end) {
            char c = s.charAt(i);
            if (c >= '0' && c <= '9') {
                if (fracDigits >= 9) {
                    return Double.NaN;
                }
                fracPart = fracPart * 10L + (c - '0');
                scale *= 10.0;
                fracDigits++;
                i++;
            } else {
                return Double.NaN;
            }
        }
        if (fracDigits == 0) {
            return Double.NaN;
        }
        double res = intPart + (fracPart / scale);
        return neg ? -res : res;
    }

    private static void appendJsonString(StringBuilder sb, String s) {
        sb.append('"');
        for (int i = 0, n = s.length(); i < n; i++) {
            char c = s.charAt(i);
            switch (c) {
                case '"' -> sb.append("\\\"");
                case '\\' -> sb.append("\\\\");
                case '\b' -> sb.append("\\b");
                case '\f' -> sb.append("\\f");
                case '\n' -> sb.append("\\n");
                case '\r' -> sb.append("\\r");
                case '\t' -> sb.append("\\t");
                default -> {
                    if (c < 0x20) {
                        sb.append("\\u00");
                        sb.append(Character.forDigit((c >>> 4) & 0xF, 16));
                        sb.append(Character.forDigit(c & 0xF, 16));
                    } else {
                        sb.append(c);
                    }
                }
            }
        }
        sb.append('"');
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
        double dx = targetX - standX;
        double dy = aimY - (standY + safeCompEye);
        double dz = targetZ - standZ;
        double horiz = Math.hypot(dx, dz);
        float yaw = horiz > 1e-6 ? wrapDegrees((float) Math.toDegrees(Math.atan2(-dx, dz))) : 0.0f;
        float pitch = (float) Math.max(-60.0, Math.min(60.0,
                -Math.toDegrees(Math.atan2(dy, Math.max(1e-4, horiz)))));

        return new ProximityAlignment(standX, standY, standZ, yaw, pitch, safeDist);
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

    // -------------------------------------------------------------------------
    // Wave 4 Smart Transition Blend Matrix & Contextual Auto-Choreography
    // -------------------------------------------------------------------------

    /**
     * Smart transition blend matrix computing the natural crossfade duration (in seconds) between
     * {@code prevClipId} and {@code nextClipId}:
     * <ul>
     *   <li>Fast {@code 0.10–0.16s} for combat actions, parries, recoil, and hit flinches.</li>
     *   <li>Smooth {@code 0.35–0.45s} for hugs, caresses, cuddles, and all 6 dance families.</li>
     *   <li>Gentle {@code 0.50–0.65s} for calm idle shifts, breathing settles, and relax poses.</li>
     * </ul>
     */
    public static float recommendedBlendSec(String prevClipId, String nextClipId) {
        IndexedEntry prevEntry = lookupIndexedForBlend(prevClipId);
        IndexedEntry nextEntry = lookupIndexedForBlend(nextClipId);

        BlendClass prev;
        String prevNorm;
        boolean prevDeepRest;
        boolean prevPosePrefix;
        if (prevEntry != null) {
            prev = prevEntry.blendClass;
            prevNorm = prevEntry.id;
            prevDeepRest = prevEntry.deepRest;
            prevPosePrefix = prevEntry.posePrefix;
        } else {
            prevNorm = canonicalizeForBlendSlow(prevClipId);
            prev = classifyForBlendSlow(prevNorm);
            prevDeepRest = isDeepRestClip(prevNorm);
            prevPosePrefix = prevNorm.startsWith("pose_");
        }

        BlendClass next;
        String nextNorm;
        boolean nextDeepRest;
        boolean nextPosePrefix;
        if (nextEntry != null) {
            next = nextEntry.blendClass;
            nextNorm = nextEntry.id;
            nextDeepRest = nextEntry.deepRest;
            nextPosePrefix = nextEntry.posePrefix;
        } else {
            nextNorm = canonicalizeForBlendSlow(nextClipId);
            next = classifyForBlendSlow(nextNorm);
            nextDeepRest = isDeepRestClip(nextNorm);
            nextPosePrefix = nextNorm.startsWith("pose_");
        }

        // 1. Urgent flinch / recoil always snaps immediately (0.10–0.14s)
        if (next == BlendClass.FLINCH_RECOIL) {
            return BLEND_FLINCH_SEC; // 0.10s
        }
        if (prev == BlendClass.FLINCH_RECOIL) {
            return next == BlendClass.COMBAT_ACTIVE ? BLEND_COMBAT_COMBO_SEC : BLEND_COMBAT_ENTER_SEC; // 0.12s / 0.14s
        }

        // 2. Active combat combos, attacks, blocks, aiming (0.12–0.16s)
        if (next == BlendClass.COMBAT_ACTIVE) {
            return prev == BlendClass.COMBAT_ACTIVE ? BLEND_COMBAT_COMBO_SEC : BLEND_COMBAT_ENTER_SEC; // 0.12s / 0.14s
        }
        if (prev == BlendClass.COMBAT_ACTIVE
                && next != BlendClass.AFFECTION && next != BlendClass.AFFECTION_GENTLE
                && next != BlendClass.DANCE && next != BlendClass.DANCE_GRACEFUL) {
            return BLEND_COMBAT_EXIT_SEC; // 0.16s
        }

        // 3. Hugs & caresses: warm expressive crossfades (0.36–0.45s)
        if (next == BlendClass.AFFECTION_GENTLE) {
            return 0.45f;
        }
        if ((prev == BlendClass.AFFECTION || prev == BlendClass.AFFECTION_GENTLE)
                && (next == BlendClass.AFFECTION || next == BlendClass.AFFECTION_GENTLE)) {
            return 0.42f;
        }
        if (next == BlendClass.AFFECTION) {
            return 0.38f;
        }
        if (prev == BlendClass.AFFECTION_GENTLE) {
            return 0.42f;
        }
        if (prev == BlendClass.AFFECTION) {
            return 0.36f;
        }

        // 4. Dances across all 6 families (0.35–0.42s)
        if (next == BlendClass.DANCE_GRACEFUL) {
            return 0.42f;
        }
        if ((prev == BlendClass.DANCE || prev == BlendClass.DANCE_GRACEFUL)
                && (next == BlendClass.DANCE || next == BlendClass.DANCE_GRACEFUL)) {
            return 0.40f;
        }
        if (next == BlendClass.DANCE) {
            return 0.36f;
        }
        if (prev == BlendClass.DANCE_GRACEFUL) {
            return 0.40f;
        }
        if (prev == BlendClass.DANCE) {
            return 0.35f;
        }

        // 5. Calm idle shifts & restful relax poses (0.50–0.65s)
        if ((prev == BlendClass.IDLE_SHIFT || prev == BlendClass.AUTO)
                && (next == BlendClass.IDLE_SHIFT || next == BlendClass.AUTO)) {
            if (prevDeepRest || nextDeepRest) {
                return 0.65f;
            }
            if (prevPosePrefix || nextPosePrefix) {
                return 0.60f;
            }
            if (prev == BlendClass.IDLE_SHIFT && next == BlendClass.IDLE_SHIFT) {
                return 0.58f;
            }
            if (prev == BlendClass.IDLE_SHIFT || next == BlendClass.IDLE_SHIFT) {
                return 0.55f;
            }
            return 0.50f;
        }
        if (prev == BlendClass.LOCOMOTION_MOVE && next == BlendClass.IDLE_SHIFT) {
            return 0.50f;
        }

        // 6. Work, locomotion movement, and general emotes
        if (next == BlendClass.WORK || prev == BlendClass.WORK) {
            return 0.22f;
        }
        if (next == BlendClass.LOCOMOTION_MOVE) {
            return 0.24f;
        }
        if (next == BlendClass.EMOTE) {
            AnimationEntry entry = nextEntry != null ? nextEntry.entry : CATALOG.get(nextNorm);
            return entry != null ? clampBlendSec(entry.defaultBlendSec()) : DEFAULT_BLEND_SEC;
        }
        return DEFAULT_BLEND_SEC;
    }

    private static IndexedEntry lookupIndexedForBlend(String rawClipId) {
        if (rawClipId == null || rawClipId.isEmpty() || ANIM_AUTO.equals(rawClipId)) {
            return null;
        }
        return BLEND_RAW_INDEX.get(rawClipId);
    }

    private static String canonicalizeForBlendSlow(String rawClipId) {
        if (rawClipId == null || rawClipId.isEmpty() || ANIM_AUTO.equals(rawClipId)) {
            return ANIM_AUTO;
        }
        if (rawClipId.isBlank()) {
            return ANIM_AUTO;
        }
        String trimmed = rawClipId.trim().toLowerCase(Locale.ROOT);
        if (trimmed.equals(ANIM_AUTO) || trimmed.equals("none") || trimmed.equals("off") || trimmed.equals("clear")) {
            return ANIM_AUTO;
        }
        if (INDEXED_BY_ID.containsKey(trimmed)) {
            return trimmed;
        }
        String norm = normalizeToken(trimmed);
        String shorthand = SHORTHAND_DEFAULTS.get(norm);
        if (shorthand != null) {
            return shorthand;
        }
        String aliasHit = EXACT_ALIAS_INDEX.get(norm);
        if (aliasHit != null) {
            return aliasHit;
        }
        return trimmed;
    }

    private static BlendClass computeBlendClassForEntry(AnimationEntry entry) {
        String clipId = entry.id();
        if (clipId.equals("combat_hit_flinch") || clipId.equals("combat_pistol_recoil")
                || clipId.equals("combat_rifle_recoil") || clipId.equals("emote_surprised_jump")
                || clipId.contains("flinch") || clipId.contains("recoil")) {
            return BlendClass.FLINCH_RECOIL;
        }
        String cat = entry.category();
        if ("combat_melee".equals(cat) || "combat_ranged".equals(cat)) {
            return BlendClass.COMBAT_ACTIVE;
        }
        if ("affection".equals(cat)) {
            return isGentleAffectionClip(clipId) ? BlendClass.AFFECTION_GENTLE : BlendClass.AFFECTION;
        }
        if ("dance_classical".equals(cat)) {
            return BlendClass.DANCE_GRACEFUL;
        }
        if (entry.isDance()) {
            return BlendClass.DANCE;
        }
        if ("relax".equals(cat) || "idle".equals(entry.subcategory())
                || clipId.equals("pose_meditate_float")
                || clipId.equals("surv_sleep_breathe")
                || clipId.equals("emote_yawn_stretch")
                || clipId.equals("emote_bored_sigh")) {
            return BlendClass.IDLE_SHIFT;
        }
        if ("work".equals(cat)) {
            return BlendClass.WORK;
        }
        if ("locomotion".equals(cat)) {
            return BlendClass.LOCOMOTION_MOVE;
        }
        return BlendClass.EMOTE;
    }

    private static BlendClass classifyForBlendSlow(String clipId) {
        if (clipId == null || clipId.isEmpty() || ANIM_AUTO.equals(clipId)) {
            return BlendClass.AUTO;
        }
        IndexedEntry ie = INDEXED_BY_ID.get(clipId);
        if (ie != null) {
            return ie.blendClass;
        }
        if (clipId.equals("combat_hit_flinch") || clipId.equals("combat_pistol_recoil")
                || clipId.equals("combat_rifle_recoil") || clipId.equals("emote_surprised_jump")
                || clipId.contains("flinch") || clipId.contains("recoil")) {
            return BlendClass.FLINCH_RECOIL;
        }
        // Heuristic fallback for custom/unlisted clip names
        if (clipId.startsWith("combat_")) {
            return BlendClass.COMBAT_ACTIVE;
        }
        if (clipId.startsWith("hug_") || clipId.startsWith("caress_") || clipId.startsWith("headpat_")
                || clipId.startsWith("cuddle_") || clipId.startsWith("kiss_") || clipId.startsWith("nuzzle_")) {
            return isGentleAffectionClip(clipId) ? BlendClass.AFFECTION_GENTLE : BlendClass.AFFECTION;
        }
        if (clipId.startsWith("dance_")) {
            return BlendClass.DANCE;
        }
        if (clipId.startsWith("idle_") || clipId.startsWith("pose_")) {
            return BlendClass.IDLE_SHIFT;
        }
        if (clipId.startsWith("work_")) {
            return BlendClass.WORK;
        }
        if (clipId.startsWith("walk_") || clipId.startsWith("jog_") || clipId.startsWith("sprint_")
                || clipId.startsWith("sneak_") || clipId.startsWith("strafe_") || clipId.startsWith("jump_")
                || clipId.startsWith("swim_") || clipId.startsWith("climb_") || clipId.startsWith("elytra_")) {
            return BlendClass.LOCOMOTION_MOVE;
        }
        return BlendClass.EMOTE;
    }

    private static boolean isGentleAffectionClip(String clipId) {
        return clipId.equals("hug_cradle") || clipId.equals("hug_comfort")
                || clipId.equals("hug_goodbye_linger") || clipId.equals("cuddle_sit")
                || clipId.equals("cuddle_lay") || clipId.equals("lean_on_shoulder");
    }

    private static boolean isDeepRestClip(String clipId) {
        return clipId.equals("surv_sleep_breathe") || clipId.startsWith("pose_lay_")
                || clipId.equals("pose_meditate_float");
    }

    /**
     * Strict pure-Java non-override guard shared by approach greetings and ambient auto-choreography.
     * Refuses to fire whenever auto-emotes are disabled or an active user goal, active Java task,
     * manual animation, active animation, GoGoLoco pose, or combat state is present.
     */
    public static boolean canRunAutoChoreography(
            boolean autoEmotes,
            boolean hasActiveUserGoal,
            boolean hasActiveTask,
            boolean hasManualAnimation,
            boolean hasActiveAnimation,
            boolean hasGoGoLocoPose,
            boolean inCombat
    ) {
        return autoEmotes
                && !hasActiveUserGoal
                && !hasActiveTask
                && !hasManualAnimation
                && !hasActiveAnimation
                && !hasGoGoLocoPose
                && !inCombat;
    }

    /**
     * Strict live-entity non-override guard for contextual auto-choreography.
     */
    public static boolean canRunAutoChoreography(OalgoCompanionEntity companion) {
        if (companion == null || companion.level().isClientSide() || !companion.isAlive()) {
            return false;
        }
        if (!companion.isAutoEmotes()) {
            return false;
        }
        if (hasGoGoLocoPose(companion) || hasActiveTask(companion) || hasActiveUserGoal(companion)) {
            return false;
        }
        if (isInCombat(companion)) {
            return false;
        }
        UUID id = companion.getUUID();
        RuntimeAnimState st = STATES.get(id);
        if (st != null) {
            synchronized (st) {
                if (st.manual || st.social != null || st.active.isActive()) {
                    return false;
                }
            }
        }
        return !companion.hasActiveAnimation();
    }

    /**
     * Marks whether an external/brain user goal is currently active on {@code companionId} so
     * contextual auto-choreography never interrupts sustained multi-step user goals.
     */
    public static void setUserGoalActive(UUID companionId, boolean active) {
        if (companionId == null) {
            return;
        }
        RuntimeAnimState st = stateOf(companionId);
        synchronized (st) {
            st.userGoalActive = active;
        }
    }

    public static boolean hasActiveUserGoal(UUID companionId) {
        if (companionId == null) {
            return false;
        }
        RuntimeAnimState st = STATES.get(companionId);
        if (st == null) {
            return false;
        }
        synchronized (st) {
            return st.userGoalActive;
        }
    }

    public static boolean hasActiveUserGoal(OalgoCompanionEntity companion) {
        if (companion == null) {
            return false;
        }
        if (hasActiveUserGoal(companion.getUUID()) || hasActiveTask(companion)) {
            return true;
        }
        CompanionActionExecutor.BehaviorState behavior = CompanionActionExecutor.getBehavior(companion.getUUID());
        if (behavior != null) {
            if (behavior.mode == CompanionActionExecutor.BehaviorMode.PATROL) {
                return true;
            }
            if (behavior.mode == CompanionActionExecutor.BehaviorMode.GUARD
                    && CompanionAutoEmoteController.isGuardCombatStatus(companion.getStatusText())) {
                return true;
            }
        }
        String status = companion.getStatusText();
        return status.startsWith("Attacking ")
                || status.startsWith("Shooting ")
                || status.startsWith("Defending")
                || status.startsWith("Blocking ")
                || status.startsWith("Swimming to safety");
    }

    public static boolean hasGoGoLocoPose(OalgoCompanionEntity companion) {
        return companion != null && !companion.getFbxPose().isEmpty();
    }

    private static boolean hasActiveTask(OalgoCompanionEntity companion) {
        if (companion == null) {
            return false;
        }
        CompanionTaskQueue q = CompanionTaskQueue.get(companion);
        if (q.hasActiveTask() && !q.isPaused()) {
            return true;
        }
        String syncedTask = companion.getActiveTask();
        return syncedTask != null && !syncedTask.isBlank() && !syncedTask.endsWith("(paused)");
    }

    private static boolean isInCombat(OalgoCompanionEntity companion) {
        if (companion == null) {
            return false;
        }
        LivingEntity target = companion.getTarget();
        CompanionActionExecutor.BehaviorState behavior = CompanionActionExecutor.getBehavior(companion.getUUID());
        boolean guardingThreat = behavior != null
                && behavior.mode == CompanionActionExecutor.BehaviorMode.GUARD
                && CompanionAutoEmoteController.isGuardCombatStatus(companion.getStatusText());
        return (target != null && target.isAlive()) || guardingThreat || companion.isAggressive();
    }

    /**
     * Pure-Java evaluator for owner-return approach greetings: tracks when the owner leaves outside
     * {@link #APPROACH_GREETING_MAX_DISTANCE} (6 blocks, offline, or another dimension), and when
     * the owner returns within 6 blocks after strictly {@code > 90s} away (with no active user
     * goal, Java task, manual/active animation, GoGoLoco pose, or combat), triggers a brief warm
     * {@code emote_wave_friendly} ({@code Happy}) or {@code hug_welcome_open_arms} ({@code Blush})
     * greeting followed by a smooth {@code blendSec=0.35s} fade back to {@code auto}.
     */
    public static Optional<ChoreographyDecision> evaluateApproachGreeting(
            ApproachGreetingSnapshot snapshot,
            long nowMs
    ) {
        if (snapshot == null || snapshot.companionId() == null) {
            return Optional.empty();
        }
        RuntimeAnimState st = stateOf(snapshot.companionId());
        synchronized (st) {
            boolean ownerWithinRange = snapshot.ownerOnlineInSameDim()
                    && Double.isFinite(snapshot.ownerDistanceBlocks())
                    && snapshot.ownerDistanceBlocks() >= 0.0
                    && snapshot.ownerDistanceBlocks() <= APPROACH_GREETING_MAX_DISTANCE;

            if (!ownerWithinRange) {
                if (st.ownerAwaySinceMs == 0L) {
                    st.ownerAwaySinceMs = nowMs;
                }
                return Optional.empty();
            }

            long awayDurationMs = (st.ownerAwaySinceMs > 0L && nowMs > st.ownerAwaySinceMs)
                    ? (nowMs - st.ownerAwaySinceMs) : 0L;
            st.ownerAwaySinceMs = 0L;

            if (awayDurationMs <= APPROACH_GREETING_AWAY_MS) {
                return Optional.empty();
            }
            if (st.lastApproachGreetingMs > 0L
                    && nowMs - st.lastApproachGreetingMs < APPROACH_GREETING_COOLDOWN_MS) {
                return Optional.empty();
            }
            if (!canRunAutoChoreography(
                    snapshot.autoEmotes(),
                    snapshot.hasActiveUserGoal(),
                    snapshot.hasActiveTask(),
                    snapshot.hasManualAnimation(),
                    snapshot.hasActiveAnimation(),
                    snapshot.hasGoGoLocoPose(),
                    snapshot.inCombat())
                    || !snapshot.onGround()
                    || snapshot.inWater()) {
                return Optional.empty();
            }

            boolean openArms = snapshot.ownerDistanceBlocks() <= APPROACH_GREETING_CLOSE_DISTANCE
                    || awayDurationMs >= APPROACH_GREETING_LONG_AWAY_MS;
            String clipId = openArms ? "hug_welcome_open_arms" : "emote_wave_friendly";
            String exprHint = openArms ? "Blush" : "Happy";
            String layer = openArms ? LAYER_FULL_BODY : LAYER_UPPER_BODY;
            float blendIn = recommendedBlendSec(st.active.animId(), clipId);
            st.lastApproachGreetingMs = nowMs;

            return Optional.of(new ChoreographyDecision(
                    "approach_greeting",
                    clipId,
                    APPROACH_GREETING_DURATION_SEC,
                    blendIn,
                    APPROACH_GREETING_RETURN_BLEND_SEC,
                    layer,
                    exprHint
            ));
        }
    }

    /**
     * Pure-Java milestone celebration clip resolver mapping milestone kinds ({@code "build"},
     * {@code "schematic"}, {@code "combat"}, {@code "victory"}, {@code "dance"}, {@code "quest"},
     * {@code "milestone"}, {@code "jump"}, {@code "discovery"}, {@code "craft"}) to canonical
     * 192-clip catalog IDs for a crisp {@value #CELEBRATION_DURATION_SEC}s flourish.
     */
    public static ChoreographyDecision resolveCelebration(String kind, String prevClipId) {
        String norm = normalizeToken(kind);
        String clipId;
        String exprHint = "Happy";
        if (norm.contains("combat") || norm.contains("boss") || norm.contains("battle")
                || norm.contains("raid") || norm.contains("fight") || norm.contains("guard")
                || norm.contains("kill") || norm.equals("victory")) {
            clipId = "combat_victory_salute";
        } else if (norm.contains("boogie") || norm.contains("dance") || norm.contains("quest")
                || norm.contains("milestone") || norm.contains("age") || norm.contains("achievement")
                || norm.contains("party") || norm.contains("major") || norm.contains("level")) {
            clipId = "dance_victory_boogie";
        } else if (norm.contains("jump") || norm.contains("star") || norm.contains("acro")
                || norm.contains("parkour") || norm.contains("flip")) {
            clipId = "dance_jump_star";
        } else if (norm.contains("discover") || norm.contains("idea") || norm.contains("eureka")
                || norm.contains("research") || norm.contains("recipe") || norm.contains("mine")
                || norm.contains("gather") || norm.contains("harvest")) {
            clipId = "emote_eureka_idea";
            exprHint = "Smile";
        } else {
            // Build / schematic / craft / default warm celebratory cheer flourish
            clipId = "emote_clap_cheer";
        }
        AnimationEntry entry = CATALOG.get(clipId);
        String layer = entry != null ? entry.defaultLayer() : LAYER_FULL_BODY;
        float blendIn = recommendedBlendSec(prevClipId, clipId);
        float returnBlend = clipId.startsWith("dance_")
                ? recommendedBlendSec(clipId, ANIM_AUTO)
                : DEFAULT_RETURN_BLEND_SEC;
        return new ChoreographyDecision(
                norm.isEmpty() ? "celebration" : norm,
                clipId,
                CELEBRATION_DURATION_SEC,
                blendIn,
                returnBlend,
                layer,
                exprHint
        );
    }

    /**
     * Pure-Java guarded celebration evaluator enforcing the strict non-override guard and
     * cooldown before selecting a {@value #CELEBRATION_DURATION_SEC}s celebration flourish.
     */
    public static Optional<ChoreographyDecision> evaluateCelebration(
            UUID companionId,
            String kind,
            boolean autoEmotes,
            boolean hasActiveUserGoal,
            boolean hasActiveTask,
            boolean hasManualAnimation,
            boolean hasGoGoLocoPose,
            boolean inCombat,
            long nowMs
    ) {
        if (companionId == null) {
            return Optional.empty();
        }
        if (!autoEmotes || hasActiveUserGoal || hasActiveTask || hasManualAnimation
                || hasGoGoLocoPose || inCombat) {
            return Optional.empty();
        }
        RuntimeAnimState st = stateOf(companionId);
        synchronized (st) {
            if (st.manual || st.social != null) {
                return Optional.empty();
            }
            if (st.lastCelebrationMs > 0L && nowMs - st.lastCelebrationMs < CELEBRATION_COOLDOWN_MS) {
                return Optional.empty();
            }
            ChoreographyDecision decision = resolveCelebration(kind, st.active.animId());
            st.lastCelebrationMs = nowMs;
            return Optional.of(decision);
        }
    }

    /**
     * Triggers a brief ({@value #CELEBRATION_DURATION_SEC}s) celebratory flourish on
     * {@code companion} for milestone completions (e.g. {@code "build"}, {@code "schematic"},
     * {@code "combat"}, {@code "quest"}, {@code "dance"}, {@code "discovery"}).
     *
     * <p>Strictly enforces the non-override guard: NEVER interrupts an active user goal, active
     * Java task, manual animation/social interaction, active GoGoLoco pose, or active combat.
     *
     * @return {@code true} if the celebration flourish started, {@code false} if skipped or guarded
     */
    public static boolean triggerCelebration(OalgoCompanionEntity companion, String kind) {
        if (companion == null || companion.level().isClientSide() || !companion.isAlive()) {
            return false;
        }
        if (!companion.isAutoEmotes()) {
            return false;
        }
        UUID id = companion.getUUID();
        boolean hasTask = hasActiveTask(companion);
        boolean hasUserGoal = hasActiveUserGoal(companion);
        boolean hasPose = hasGoGoLocoPose(companion);
        boolean inCombat = isInCombat(companion);
        boolean hasManual = hasActiveManualAnimation(id);
        if (!hasManual && companion.hasActiveAnimation()) {
            AnimationState persisted = parseAnimationState(companion.getAnimationJson());
            hasManual = isPersistedManualAnimation(persisted);
        }

        long nowMs = System.currentTimeMillis();
        Optional<ChoreographyDecision> maybeDecision = evaluateCelebration(
                id, kind, companion.isAutoEmotes(), hasUserGoal, hasTask, hasManual, hasPose, inCombat, nowMs);
        if (maybeDecision.isEmpty()) {
            return false;
        }

        ChoreographyDecision decision = maybeDecision.get();
        long nowTick = currentTick(companion);
        AnimationState animState = new AnimationState(
                decision.animId(),
                DEFAULT_SPEED,
                decision.blendSec(),
                false,
                decision.layer(),
                decision.durationSec(),
                nowTick,
                decision.expressionHint(),
                "",
                null,
                null
        );
        applyStateToEntity(companion, animState, false, true, null, decision.returnBlendSec());

        if (!decision.expressionHint().isEmpty()) {
            CompanionAutoEmoteController.triggerInteractionExpression(
                    companion, decision.expressionHint(), Math.max(2, Math.round(decision.durationSec())));
        }
        if ("combat_victory_salute".equals(decision.animId())) {
            CompanionAutoEmoteController.notifyCombatVictory(companion);
        }
        return true;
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
            if (state.userGoalActive) {
                return Optional.empty();
            }
            // 1. Gift received -> warm wave or hug!
            if (snapshot.giftReceivedNow() && nowMs - state.lastGiftMicroMs >= MICRO_LIFE_GIFT_COOLDOWN_MS) {
                state.lastGiftMicroMs = nowMs;
                String clipId = snapshot.ownerNearbyForHug() ? "hug_warm" : "emote_wave_excited";
                String hint = snapshot.ownerNearbyForHug() ? "Heart Eyes" : "Happy";
                return Optional.of(new MicroLifeTrigger("gift_received", clipId, 3.0f,
                        recommendedBlendSec(ANIM_AUTO, clipId), LAYER_FULL_BODY, hint));
            }

            // 2. Combat victory -> victory salute!
            if (snapshot.combatVictoryJustOccurred() && !snapshot.inCombat()
                    && nowMs - state.lastVictoryMicroMs >= MICRO_LIFE_VICTORY_COOLDOWN_MS) {
                state.lastVictoryMicroMs = nowMs;
                return Optional.of(new MicroLifeTrigger("combat_victory", "combat_victory_salute",
                        2.8f, recommendedBlendSec("combat_sword_slash_1", "combat_victory_salute"),
                        LAYER_FULL_BODY, "Happy"));
            }

            // 3. Low HP -> stagger!
            boolean lowHp = snapshot.maxHealth() > 0.0f
                    && (snapshot.health() / snapshot.maxHealth()) < CompanionAutoEmoteController.LOW_HEALTH_RATIO;
            if (lowHp && !snapshot.inCombat()
                    && nowMs - state.lastLowHpMicroMs >= MICRO_LIFE_LOW_HP_COOLDOWN_MS) {
                state.lastLowHpMicroMs = nowMs;
                return Optional.of(new MicroLifeTrigger("low_hp", "combat_low_hp_stagger",
                        2.6f, recommendedBlendSec(ANIM_AUTO, "combat_low_hp_stagger"),
                        LAYER_FULL_BODY, "Sad"));
            }

            // 4. Outdoors in rain while calm -> shiver!
            if (snapshot.isRainingAtCompanion() && snapshot.isCalmIdle() && snapshot.onGround() && !snapshot.inWater()
                    && nowMs - state.lastRainMicroMs >= MICRO_LIFE_RAIN_COOLDOWN_MS) {
                state.lastRainMicroMs = nowMs;
                return Optional.of(new MicroLifeTrigger("rain", "surv_shiver_cold",
                        3.2f, recommendedBlendSec(ANIM_AUTO, "surv_shiver_cold"),
                        LAYER_FULL_BODY, "Sad"));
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
                            dur, recommendedBlendSec(ANIM_AUTO, clipId), LAYER_FULL_BODY, hint));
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
                float returnBlend = clampBlendSec(state.returnBlendSec);
                state.active = AnimationState.autoFade(currentTick, state.active.layer(), returnBlend);
                state.manual = false;
                state.expiresAtTick = -1L;
                state.expiresAtMs = 0L;
                state.returnBlendSec = DEFAULT_RETURN_BLEND_SEC;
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
        recordRuntimeStateForTest(companionId, animState, manual, DEFAULT_RETURN_BLEND_SEC);
    }

    /**
     * Pure-Java helper for testing/seeding state with a custom smooth return blend duration.
     */
    public static void recordRuntimeStateForTest(
            UUID companionId,
            AnimationState animState,
            boolean manual,
            float returnBlendSec
    ) {
        if (companionId == null) {
            return;
        }
        RuntimeAnimState st = stateOf(companionId);
        synchronized (st) {
            st.active = animState != null ? animState : AnimationState.AUTO;
            st.manual = manual && st.active.isActive();
            st.returnBlendSec = clampBlendSec(returnBlendSec);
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
        String prevClipId = getActiveState(companion.getUUID()).animId();
        float safeSpeed = clampSpeed(speed != null ? speed : DEFAULT_SPEED);
        float safeBlend = clampBlendSec(blendSec != null ? blendSec : recommendedBlendSec(prevClipId, entry.id()));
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

        applyStateToEntity(companion, animState, true, false, null, recommendedBlendSec(entry.id(), ANIM_AUTO));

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
        long nowTick = currentTick(companion);
        RuntimeAnimState st = stateOf(companion.getUUID());
        String prevLayer;
        float safeBlend;
        synchronized (st) {
            prevLayer = st.active.layer();
            safeBlend = clampBlendSec(blendSec != null ? blendSec : recommendedBlendSec(st.active.animId(), ANIM_AUTO));
            st.active = AnimationState.autoFade(nowTick, prevLayer, safeBlend);
            st.manual = false;
            st.expiresAtTick = -1L;
            st.expiresAtMs = 0L;
            st.autoClearAtTick = nowTick + AUTO_CLEAR_SETTLE_TICKS;
            st.returnBlendSec = DEFAULT_RETURN_BLEND_SEC;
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
        String prevClipId = getActiveState(companion.getUUID()).animId();
        float danceBlendIn = recommendedBlendSec(prevClipId, dance.id());
        float danceBlendOut = recommendedBlendSec(dance.id(), ANIM_AUTO);
        String exprHint = dance.expressionHint().isEmpty() ? "Happy" : dance.expressionHint();
        AnimationState animState = new AnimationState(
                dance.id(),
                DEFAULT_SPEED,
                danceBlendIn,
                true,
                LAYER_FULL_BODY,
                safeDuration,
                nowTick,
                exprHint,
                "",
                null,
                null
        );

        applyStateToEntity(companion, animState, true, true, null, danceBlendOut);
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
        String prevClipId;
        synchronized (st) {
            if (st.manual || st.social != null) {
                return false;
            }
            prevClipId = st.active.animId();
        }
        AnimationEntry entry = found.get();
        long nowTick = currentTick(companion);
        float safeDur = (Float.isFinite(durationSec) && durationSec > 0.0f)
                ? clampDurationSec(durationSec) : entry.defaultDurationSec();
        String safeLayer = (layer != null && !layer.isBlank()) ? normalizeLayer(layer) : entry.defaultLayer();
        float resolvedBlend = (Float.isFinite(blendSec) && blendSec > 0.0f)
                ? clampBlendSec(blendSec) : recommendedBlendSec(prevClipId, entry.id());
        AnimationState animState = new AnimationState(
                entry.id(),
                clampSpeed(speed > 0.0f ? speed : DEFAULT_SPEED),
                resolvedBlend,
                loop,
                safeLayer,
                safeDur,
                nowTick,
                entry.expressionHint(),
                "",
                null,
                null
        );
        applyStateToEntity(companion, animState, false, false, null, recommendedBlendSec(entry.id(), ANIM_AUTO));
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
        float expiredReturnBlend = DEFAULT_RETURN_BLEND_SEC;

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
                    expiredReturnBlend = clampBlendSec(st.returnBlendSec);
                    st.active = AnimationState.autoFade(nowTick, expiredLayer, expiredReturnBlend);
                    st.manual = false;
                    st.expiresAtTick = -1L;
                    st.expiresAtMs = 0L;
                    st.autoClearAtTick = nowTick + AUTO_CLEAR_SETTLE_TICKS;
                    st.returnBlendSec = DEFAULT_RETURN_BLEND_SEC;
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
                    expiredReturnBlend = DEFAULT_RETURN_BLEND_SEC;
                    st.active = AnimationState.autoFade(nowTick, expiredLayer, expiredReturnBlend);
                    st.manual = false;
                    st.expiresAtTick = -1L;
                    st.expiresAtMs = 0L;
                    st.autoClearAtTick = nowTick + AUTO_CLEAR_SETTLE_TICKS;
                    st.returnBlendSec = DEFAULT_RETURN_BLEND_SEC;
                    st.returnWarmSmile = false;
                    expiredNow = true;
                } else {
                    st.active = reconciled;
                    st.manual = isPersistedManualAnimation(reconciled);
                    st.returnBlendSec = DEFAULT_RETURN_BLEND_SEC;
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
            companion.setAnimationJson(AnimationState.autoFade(nowTick, expiredLayer, expiredReturnBlend).toJsonString());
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
            boolean greeted = tickApproachGreeting(companion, level, st, nowTick, nowMs);
            if (!greeted) {
                tickAutonomousMicroLife(companion, level, st, nowTick, nowMs);
            }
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

        float reportedBlendSec = immediatePerform
                ? getActiveState(companion.getUUID()).blendSec()
                : recommendedBlendSec(getActiveState(companion.getUUID()).animId(), clip.id());

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", companion.getCompanionName());
        o.addProperty("uuid", companion.getStringUUID());
        o.addProperty("kind", kind == SocialKind.HUG ? "hug" : "caress");
        o.addProperty("animId", clip.id());
        o.addProperty("displayName", clip.displayName());
        o.addProperty("targetUuid", target.getStringUUID());
        o.addProperty("targetName", interaction.targetName);
        o.addProperty("desiredDistance", desiredDist);
        o.addProperty("blendSec", reportedBlendSec);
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

        String prevClipId;
        synchronized (st) {
            prevClipId = st.active.animId();
        }
        float socialBlendIn = recommendedBlendSec(prevClipId, social.clip.id());
        float socialBlendOut = recommendedBlendSec(social.clip.id(), ANIM_AUTO);

        AnimationState animState = new AnimationState(
                social.clip.id(),
                DEFAULT_SPEED,
                socialBlendIn,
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
            st.returnBlendSec = socialBlendOut;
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
        float exitBlend;
        synchronized (st) {
            exitBlend = recommendedBlendSec(st.active.animId(), ANIM_AUTO);
            st.social = null;
            st.active = AnimationState.autoFade(nowTick, LAYER_FULL_BODY, exitBlend);
            st.manual = false;
            st.expiresAtTick = -1L;
            st.expiresAtMs = 0L;
            st.autoClearAtTick = nowTick + AUTO_CLEAR_SETTLE_TICKS;
            st.returnBlendSec = DEFAULT_RETURN_BLEND_SEC;
            st.returnWarmSmile = false;
        }
        companion.setAnimationJson(AnimationState.autoFade(nowTick, LAYER_FULL_BODY, exitBlend).toJsonString());
        restoreSocialStatusText(companion);
        if (warmReturn) {
            CompanionAutoEmoteController.notifyWarmReturn(companion);
        } else {
            CompanionAutoEmoteController.clearInteractionExpression(companion);
        }
        CompanionNetworking.markRosterDirty();
    }

    private static boolean tickApproachGreeting(
            OalgoCompanionEntity companion,
            ServerLevel level,
            RuntimeAnimState st,
            long nowTick,
            long nowMs
    ) {
        Optional<ServerPlayer> ownerOpt = companion.findOnlineOwner();
        boolean ownerSameDim = false;
        double ownerDist = Double.POSITIVE_INFINITY;
        ServerPlayer ownerPlayer = null;
        if (ownerOpt.isPresent()) {
            ServerPlayer owner = ownerOpt.get();
            if (owner.level().dimension().equals(level.dimension())) {
                ownerSameDim = true;
                ownerDist = companion.distanceTo(owner);
                ownerPlayer = owner;
            }
        }

        boolean hasTask = hasActiveTask(companion);
        boolean hasUserGoal = hasActiveUserGoal(companion);
        boolean hasPose = hasGoGoLocoPose(companion);
        boolean inCombat = isInCombat(companion);
        boolean hasManual;
        boolean hasActive;
        synchronized (st) {
            hasManual = st.manual || st.social != null;
            hasActive = st.active.isActive() || st.social != null;
        }
        if (!hasActive && companion.hasActiveAnimation()) {
            hasActive = true;
            AnimationState persisted = parseAnimationState(companion.getAnimationJson());
            if (isPersistedManualAnimation(persisted)) {
                hasManual = true;
            }
        }

        ApproachGreetingSnapshot snap = new ApproachGreetingSnapshot(
                companion.getUUID(),
                companion.isAutoEmotes(),
                hasUserGoal,
                hasTask,
                hasManual,
                hasActive,
                hasPose,
                inCombat,
                ownerSameDim,
                ownerDist,
                companion.onGround(),
                companion.isInWater()
        );
        Optional<ChoreographyDecision> maybeDecision = evaluateApproachGreeting(snap, nowMs);
        if (maybeDecision.isEmpty()) {
            return false;
        }

        ChoreographyDecision decision = maybeDecision.get();
        if (ownerPlayer != null) {
            double aimY = ownerPlayer.getY() + ownerPlayer.getEyeHeight() * 0.92;
            companion.getLookControl().setLookAt(ownerPlayer.getX(), aimY, ownerPlayer.getZ(), 25.0F, 25.0F);
        }

        AnimationState animState = new AnimationState(
                decision.animId(),
                DEFAULT_SPEED,
                decision.blendSec(),
                false,
                decision.layer(),
                decision.durationSec(),
                nowTick,
                decision.expressionHint(),
                ownerPlayer != null ? ownerPlayer.getStringUUID() : "",
                null,
                null
        );
        applyStateToEntity(companion, animState, false, true, null, decision.returnBlendSec());

        if (!decision.expressionHint().isEmpty()) {
            CompanionAutoEmoteController.triggerInteractionExpression(
                    companion, decision.expressionHint(), Math.max(2, Math.round(decision.durationSec())));
        }
        return true;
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
        boolean hasTask = hasActiveTask(companion);
        boolean hasUserGoal = hasActiveUserGoal(companion);
        boolean hasPose = hasGoGoLocoPose(companion);
        boolean inCombat = isInCombat(companion);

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
            hasActive = st.active.isActive() || st.social != null || companion.hasActiveAnimation();
        }

        if (hasTask || hasUserGoal || hasManual || hasActive || hasPose) {
            return;
        }

        boolean navigating = companion.getNavigation() != null && !companion.getNavigation().isDone();
        boolean moving = companion.getDeltaMovement().horizontalDistanceSqr() > 0.0025;
        boolean calmIdle = !inCombat && !hasTask && !hasUserGoal && !navigating && !moving && !hasPose;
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
        applyStateToEntity(companion, animState, false, false, null, recommendedBlendSec(trigger.animId(), ANIM_AUTO));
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
        applyStateToEntity(companion, animState, manual, returnWarmSmile, social, DEFAULT_RETURN_BLEND_SEC);
    }

    private static void applyStateToEntity(
            OalgoCompanionEntity companion,
            AnimationState animState,
            boolean manual,
            boolean returnWarmSmile,
            ActiveSocialInteraction social,
            float returnBlendSec
    ) {
        long nowMs = System.currentTimeMillis();
        RuntimeAnimState st = stateOf(companion.getUUID());
        synchronized (st) {
            st.active = animState;
            st.manual = manual && animState.isActive();
            st.social = social;
            st.autoClearAtTick = -1L;
            st.returnBlendSec = clampBlendSec(returnBlendSec);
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
        if (rawLayer == null || rawLayer.isEmpty()) {
            return LAYER_FULL_BODY;
        }
        if (VALID_LAYERS.contains(rawLayer)) {
            return rawLayer;
        }
        if (rawLayer.isBlank()) {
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
        if (raw == null || raw.isEmpty()) {
            return ANIM_AUTO;
        }
        if (ANIM_AUTO.equals(raw)) {
            return ANIM_AUTO;
        }
        int len = raw.length();
        boolean fastClean = raw.charAt(0) > ' ' && raw.charAt(len - 1) > ' ';
        if (fastClean) {
            for (int i = 0; i < len; i++) {
                char c = raw.charAt(i);
                if ((c >= 'A' && c <= 'Z') || c >= 128) {
                    fastClean = false;
                    break;
                }
            }
            if (fastClean) {
                if (raw.equals("none") || raw.equals("off") || raw.equals("clear")) {
                    return ANIM_AUTO;
                }
                return raw;
            }
        }
        if (raw.isBlank()) {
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
        if (rawCategory == null || rawCategory.isEmpty()) {
            return ALL_ENTRIES_LIST;
        }
        List<AnimationEntry> direct = CATEGORY_FILTER_INDEX.get(rawCategory);
        if (direct != null) {
            return direct;
        }
        String norm = normalizeToken(rawCategory);
        if (norm.isEmpty()) {
            return ALL_ENTRIES_LIST;
        }
        List<AnimationEntry> found = CATEGORY_FILTER_INDEX.get(norm);
        if (found != null) {
            return found;
        }
        return BY_CATEGORY.getOrDefault(norm.replace(' ', '_'), List.of());
    }

    private static IndexedEntry[] filterIndexedByCategory(String rawCategory) {
        if (rawCategory == null || rawCategory.isEmpty()) {
            return ALL_INDEXED;
        }
        IndexedEntry[] direct = INDEXED_CATEGORY_INDEX.get(rawCategory);
        if (direct != null) {
            return direct;
        }
        String norm = normalizeToken(rawCategory);
        if (norm.isEmpty()) {
            return ALL_INDEXED;
        }
        IndexedEntry[] found = INDEXED_CATEGORY_INDEX.get(norm);
        if (found != null) {
            return found;
        }
        IndexedEntry[] underscored = INDEXED_CATEGORY_INDEX.get(norm.replace(' ', '_'));
        return underscored != null ? underscored : EMPTY_INDEXED_ARRAY;
    }

    private static final IndexedEntry[] EMPTY_INDEXED_ARRAY = new IndexedEntry[0];

    private static String mapDanceFamilyQuery(String norm) {
        if (norm == null || norm.isEmpty()) {
            return null;
        }
        return DANCE_FAMILY_INDEX.get(norm);
    }

    private static Optional<AnimationEntry> resolveFullCatalogSlow(String query) {
        // 1. Case-insensitive/trimmed canonical ID check (zero-alloc for ASCII)
        Optional<AnimationEntry> idHit = EXACT_ID_TABLE.getTrimmedLowerAscii(query);
        if (idHit != null) {
            return idHit;
        }
        // 2. Normalize directly into thread-local char[] (zero-alloc for ASCII)
        QueryScratch qs = QUERY_SCRATCH.get();
        int normLen = qs.normalizeInto(query);
        if (normLen == 0) {
            return Optional.empty();
        }
        // 3. Exact shorthand & normalized alias lookup directly on char[] (zero-alloc)
        Optional<AnimationEntry> normHit = EXACT_NORM_TABLE.getChars(qs.normBuf, normLen);
        if (normHit != null) {
            return normHit;
        }
        qs.prepareTokensAndMasks();

        // 4. Compact-alias exact match (score 900) cannot be beaten when meaningfulCount < 5
        if (qs.meaningfulCount < 5) {
            Optional<AnimationEntry> compactHit =
                    COMPACT_ALIAS_TABLE.getCompactChars(qs.normBuf, normLen, qs.compactLen);
            if (compactHit != null) {
                return compactHit;
            }
        }

        // 5. Zero-allocation pre-indexed fuzzy fallback across all 192 entries
        IndexedEntry best = null;
        int bestScore = 0;
        boolean checkCompactInLoop = qs.meaningfulCount >= 5;
        IndexedEntry[] all = ALL_INDEXED;
        for (int i = 0, n = all.length; i < n; i++) {
            IndexedEntry ie = all[i];
            int score = scoreMatchIndexed(ie, qs, true, checkCompactInLoop);
            if (score > bestScore) {
                bestScore = score;
                best = ie;
            }
        }
        return best != null ? best.optional : Optional.empty();
    }

    private static Optional<AnimationEntry> resolveFromIndexedPool(
            String query,
            IndexedEntry[] pool,
            boolean isFullCatalog
    ) {
        if (query == null || query.isEmpty() || pool.length == 0) {
            return Optional.empty();
        }
        if (isFullCatalog) {
            return resolveAnimation(query);
        }
        QueryScratch qs = QUERY_SCRATCH.get();
        int normLen = qs.normalizeInto(query);
        if (normLen == 0) {
            return Optional.empty();
        }
        qs.prepareTokensAndMasks();

        IndexedEntry best = null;
        int bestScore = 0;
        for (int i = 0, n = pool.length; i < n; i++) {
            IndexedEntry ie = pool[i];
            int score = scoreMatchIndexed(ie, qs, false, true);
            if (score > bestScore) {
                bestScore = score;
                best = ie;
            }
        }
        return best != null ? best.optional : Optional.empty();
    }

    private static int scoreAndSortPool(IndexedEntry[] base, QueryScratch qs) {
        int n = base.length;
        qs.ensureScoredCap(n);
        int[] idxs = qs.scoredIdx;
        int[] vals = qs.scoredVal;
        int count = 0;
        for (int i = 0; i < n; i++) {
            int score = scoreMatchIndexed(base[i], qs, false, true);
            if (score > 0) {
                idxs[count] = i;
                vals[count] = score;
                count++;
            }
        }
        // Insertion sort (count <= 192, typically < 25; zero object allocations)
        for (int i = 1; i < count; i++) {
            int keyIdx = idxs[i];
            int keyScore = vals[i];
            String keyId = base[keyIdx].id;
            int j = i - 1;
            while (j >= 0) {
                int cmp = Integer.compare(vals[j], keyScore);
                if (cmp > 0 || (cmp == 0 && base[idxs[j]].id.compareTo(keyId) <= 0)) {
                    break;
                }
                idxs[j + 1] = idxs[j];
                vals[j + 1] = vals[j];
                j--;
            }
            idxs[j + 1] = keyIdx;
            vals[j + 1] = keyScore;
        }
        return count;
    }

    private static int scoreMatchIndexed(
            IndexedEntry ie,
            QueryScratch qs,
            boolean skipExactNorm,
            boolean checkCompactAliases
    ) {
        char[] qBuf = qs.normBuf;
        int qLen = qs.normLen;
        int compactLen = qs.compactLen;
        long qMask = qs.qMask;

        if (!skipExactNorm) {
            if (equalsChars(ie.normId, qBuf, qLen)) {
                return 1000;
            }
            if (ie.normId.length() == compactLen && equalsCompact(ie.normId, qBuf, qLen)) {
                return 960;
            }
            if (equalsChars(ie.normDisplay, qBuf, qLen)) {
                return 940;
            }
            String[] aliases = ie.normAliases;
            String[] compacts = ie.compactAliases;
            for (int i = 0, n = aliases.length; i < n; i++) {
                if (equalsChars(aliases[i], qBuf, qLen)) {
                    return 920;
                }
                if (compacts[i].length() == compactLen && equalsCompact(compacts[i], qBuf, qLen)) {
                    return 900;
                }
            }
        } else if (checkCompactAliases) {
            String[] compacts = ie.compactAliases;
            for (int i = 0, n = compacts.length; i < n; i++) {
                if (compacts[i].length() == compactLen && equalsCompact(compacts[i], qBuf, qLen)) {
                    return 900;
                }
            }
        }

        int best = 0;
        long qBLo = qs.qBigramLo;
        long qBHi = qs.qBigramHi;
        if ((ie.idDisplayMask & qMask) == qMask
                && (ie.idDisplayBigramLo & qBLo) == qBLo
                && (ie.idDisplayBigramHi & qBHi) == qBHi) {
            if (startsWithChars(ie.normId, qBuf, qLen) || startsWithChars(ie.normDisplay, qBuf, qLen)) {
                best = 760;
            } else if (containsChars(ie.normId, qBuf, qLen) || containsChars(ie.normDisplay, qBuf, qLen)) {
                best = 640;
            }
        }

        boolean canAliasContainQ = qLen < ie.maxAliasLen
                && (ie.aliasesCharMaskUnion & qMask) == qMask
                && (ie.aliasesBigramLo & qBLo) == qBLo
                && (ie.aliasesBigramHi & qBHi) == qBHi;
        boolean canQContainAlias = qLen > ie.minAliasLen;
        if (canAliasContainQ || canQContainAlias) {
            String[] aliases = ie.normAliases;
            int[] aLens = ie.aliasLens;
            long[] aMasks = ie.aliasCharMasks;
            for (int i = 0, n = aLens.length; i < n; i++) {
                int aLen = aLens[i];
                if (aLen > qLen) {
                    if (canAliasContainQ && (aMasks[i] & qMask) == qMask) {
                        String na = aliases[i];
                        if (startsWithChars(na, qBuf, qLen)) {
                            int sc = 660 + Math.min(60, qLen * 5);
                            if (sc > best) {
                                best = sc;
                            }
                        } else if (containsChars(na, qBuf, qLen)) {
                            int sc = 560 + Math.min(50, qLen * 4);
                            if (sc > best) {
                                best = sc;
                            }
                        }
                    }
                } else if (aLen < qLen) {
                    if (canQContainAlias && (qMask & aMasks[i]) == aMasks[i]) {
                        String na = aliases[i];
                        if (charsStartsWithString(qBuf, qLen, na)) {
                            int sc = 440 + Math.min(50, aLen * 4);
                            if (sc > best) {
                                best = sc;
                            }
                        } else if (charsContainsString(qBuf, qLen, na)) {
                            int sc = 400 + Math.min(40, aLen * 3);
                            if (sc > best) {
                                best = sc;
                            }
                        }
                    }
                }
            }
        }

        // Token-overlap fuzzy score across id + displayName + aliases + category/subcategory
        int meaningfulTokens = qs.meaningfulCount;
        if (meaningfulTokens > 0) {
            int matchedTokens = 0;
            long blobMask = ie.searchableCharMask;
            long bBLo = ie.blobBigramLo;
            long bBHi = ie.blobBigramHi;
            String blob = ie.searchableBlob;
            long p5Bloom = ie.prefix5Bloom;
            for (int t = 0; t < meaningfulTokens; t++) {
                long tMask = qs.tokMask[t];
                long tBLo = qs.tokBigramLo[t];
                long tBHi = qs.tokBigramHi[t];
                int tLen = qs.tokLen[t];
                boolean hit = ((blobMask & tMask) == tMask)
                        && ((bBLo & tBLo) == tBLo)
                        && ((bBHi & tBHi) == tBHi)
                        && containsCharsRange(blob, qBuf, qs.tokStart[t], tLen);
                if (!hit && tLen >= 5) {
                    long bloom = qs.tokPrefix5Bloom[t];
                    if (bloom != 0L && (p5Bloom & bloom) == bloom) {
                        hit = ie.hasLongAliasPrefix5(qs.tokPrefix5[t]);
                    }
                }
                if (hit) {
                    matchedTokens++;
                }
            }
            if (matchedTokens > 0) {
                int tokenScore;
                if (matchedTokens == meaningfulTokens && meaningfulTokens >= 2) {
                    tokenScore = 820 + matchedTokens * 20;
                } else {
                    tokenScore = (matchedTokens * 480) / meaningfulTokens + matchedTokens * 25;
                }
                if (tokenScore > best) {
                    best = tokenScore;
                }
            }
        }
        return best;
    }

    private static int bigramBitIndex(char c0, char c1) {
        return (((c0 * 31) ^ (c1 * 131)) & 127);
    }

    private static void accumulateBigrams(String s, long[] bloom2) {
        int n = s.length();
        for (int i = 0; i + 1 < n; i++) {
            int bit = bigramBitIndex(s.charAt(i), s.charAt(i + 1));
            if (bit < 64) {
                bloom2[0] |= (1L << bit);
            } else {
                bloom2[1] |= (1L << (bit - 64));
            }
        }
    }

    private static long charBit(char c) {
        if (c >= 'a' && c <= 'z') {
            return 1L << (c - 'a');
        }
        if (c >= '0' && c <= '9') {
            return 1L << (26 + (c - '0'));
        }
        if (c == ' ') {
            return 1L << 36;
        }
        return 0L;
    }

    private static long charBitmask(String s) {
        long m = 0L;
        for (int i = 0, n = s.length(); i < n; i++) {
            m |= charBit(s.charAt(i));
        }
        return m;
    }

    private static int packPrefix5(String s, int offset) {
        int acc = 0;
        for (int i = 0; i < 5; i++) {
            int code = alnumCode(s.charAt(offset + i));
            if (code < 0) {
                return -1;
            }
            acc = (acc << 6) | code;
        }
        return acc;
    }

    private static int packPrefix5(char[] buf, int offset) {
        int acc = 0;
        for (int i = 0; i < 5; i++) {
            int code = alnumCode(buf[offset + i]);
            if (code < 0) {
                return -1;
            }
            acc = (acc << 6) | code;
        }
        return acc;
    }

    private static int alnumCode(char c) {
        if (c >= 'a' && c <= 'z') {
            return c - 'a';
        }
        if (c >= '0' && c <= '9') {
            return 26 + (c - '0');
        }
        return -1;
    }

    private static long prefix5BloomBits(int p5) {
        int h1 = p5 * 0x9E3779B9;
        int h2 = Integer.rotateLeft(p5 ^ (p5 >>> 13), 11) * 0x85EBCA6B;
        return (1L << (h1 & 63)) | (1L << (h2 & 63));
    }

    private static String stripSpaces(String s) {
        int firstSpace = s.indexOf(' ');
        if (firstSpace < 0) {
            return s;
        }
        int len = s.length();
        char[] out = new char[len];
        int p = 0;
        for (int i = 0; i < len; i++) {
            char c = s.charAt(i);
            if (c != ' ') {
                out[p++] = c;
            }
        }
        return new String(out, 0, p);
    }

    private static boolean equalsChars(String s, char[] buf, int len) {
        if (s.length() != len) {
            return false;
        }
        for (int i = 0; i < len; i++) {
            if (s.charAt(i) != buf[i]) {
                return false;
            }
        }
        return true;
    }

    private static boolean equalsCompact(String compactKey, char[] buf, int len) {
        int kIdx = 0;
        int kLen = compactKey.length();
        for (int i = 0; i < len; i++) {
            char c = buf[i];
            if (c == ' ') {
                continue;
            }
            if (kIdx >= kLen || compactKey.charAt(kIdx) != c) {
                return false;
            }
            kIdx++;
        }
        return kIdx == kLen;
    }

    private static boolean equalsLowerSliceAscii(String lowerKey, String raw, int start, int len) {
        for (int i = 0; i < len; i++) {
            char c = raw.charAt(start + i);
            if (c >= 'A' && c <= 'Z') {
                c = (char) (c + 32);
            }
            if (lowerKey.charAt(i) != c) {
                return false;
            }
        }
        return true;
    }

    private static boolean startsWithChars(String s, char[] buf, int len) {
        if (s.length() < len) {
            return false;
        }
        for (int i = 0; i < len; i++) {
            if (s.charAt(i) != buf[i]) {
                return false;
            }
        }
        return true;
    }

    private static boolean containsChars(String s, char[] buf, int len) {
        return containsCharsRange(s, buf, 0, len);
    }

    private static boolean containsCharsRange(String haystack, char[] needle, int nStart, int nLen) {
        if (nLen == 0) {
            return true;
        }
        int hLen = haystack.length();
        int limit = hLen - nLen;
        if (limit < 0) {
            return false;
        }
        char first = needle[nStart];
        int pos = haystack.indexOf(first, 0);
        while (pos >= 0 && pos <= limit) {
            int j = 1;
            while (j < nLen && haystack.charAt(pos + j) == needle[nStart + j]) {
                j++;
            }
            if (j == nLen) {
                return true;
            }
            pos = haystack.indexOf(first, pos + 1);
        }
        return false;
    }

    private static boolean charsStartsWithString(char[] buf, int len, String prefix) {
        int pLen = prefix.length();
        if (len < pLen) {
            return false;
        }
        for (int i = 0; i < pLen; i++) {
            if (buf[i] != prefix.charAt(i)) {
                return false;
            }
        }
        return true;
    }

    private static boolean charsContainsString(char[] buf, int len, String needle) {
        int nLen = needle.length();
        if (nLen == 0) {
            return true;
        }
        int limit = len - nLen;
        if (limit < 0) {
            return false;
        }
        char first = needle.charAt(0);
        for (int i = 0; i <= limit; i++) {
            if (buf[i] == first) {
                int j = 1;
                while (j < nLen && buf[i + j] == needle.charAt(j)) {
                    j++;
                }
                if (j == nLen) {
                    return true;
                }
            }
        }
        return false;
    }

    private static AnimationEntry pickNonRepeating(List<AnimationEntry> pool, Deque<String> history) {
        if (pool.isEmpty()) {
            return CATALOG.get("dance_pop_bounce");
        }
        if (history == null) {
            return pool.get(ThreadLocalRandom.current().nextInt(pool.size()));
        }
        List<AnimationEntry> candidates = null;
        synchronized (history) {
            if (!history.isEmpty()) {
                candidates = new ArrayList<>(pool.size());
                for (int i = 0, n = pool.size(); i < n; i++) {
                    AnimationEntry e = pool.get(i);
                    if (!history.contains(e.id())) {
                        candidates.add(e);
                    }
                }
            }
        }
        List<AnimationEntry> source = (candidates == null || candidates.isEmpty()) ? pool : candidates;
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
        if (raw == null || raw.isEmpty()) {
            return "";
        }
        int len = raw.length();
        // Zero-allocation check if raw is already canonical ASCII normalized
        boolean alreadyNormalized = true;
        boolean hasNonAscii = false;
        boolean lastWasSpace = true;
        for (int i = 0; i < len; i++) {
            char c = raw.charAt(i);
            if (c >= 128) {
                hasNonAscii = true;
                alreadyNormalized = false;
                break;
            }
            if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) {
                lastWasSpace = false;
            } else if (c == ' ' && !lastWasSpace && i + 1 < len) {
                lastWasSpace = true;
            } else {
                alreadyNormalized = false;
            }
        }
        if (alreadyNormalized) {
            return lastWasSpace ? "" : raw;
        }
        if (!hasNonAscii) {
            char[] out = new char[len];
            int p = 0;
            boolean lastSep = false;
            for (int i = 0; i < len; i++) {
                char c = raw.charAt(i);
                if (c >= 'A' && c <= 'Z') {
                    out[p++] = (char) (c + 32);
                    lastSep = false;
                } else if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) {
                    out[p++] = c;
                    lastSep = false;
                } else if (c == '_' || c == '-' || c == ' ' || (c >= '\t' && c <= '\r')
                        || Character.isWhitespace(c)) {
                    if (!lastSep && p > 0) {
                        out[p++] = ' ';
                        lastSep = true;
                    }
                }
            }
            while (p > 0 && out[p - 1] == ' ') {
                p--;
            }
            return p == 0 ? "" : new String(out, 0, p);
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
                "abbraccio", "abbracciami", "abbraccia", "abbraccio caldo", "abbraccio affettuoso",
                "abbraccio dolce", "dammi un abbraccio", "hug", "warm hug", "hug me", "affectionate hug",
                "sweet hug", "embrace");
        add(m, "hug_tight", "Tight Squeeze Hug", "affection", "hug", 4.5f, true, 0.35f, LAYER_FULL_BODY, "Heart Eyes",
                "abbraccio forte", "abbracciami forte", "stringimi", "stringimi forte", "stritolami",
                "abbraccio stretto", "stretta", "tight hug", "squeeze hug", "bear hug", "big squeeze",
                "hold me tight", "hug tight");
        add(m, "hug_side", "Side Hug", "affection", "hug", 4.0f, true, 0.35f, LAYER_FULL_BODY, "Smile",
                "abbraccio laterale", "abbraccio di lato", "abbraccio al fianco", "abbraccio amichevole",
                "stai vicino", "side hug", "one arm hug", "shoulder hug", "buddy hug", "friendly hug", "half hug");
        add(m, "hug_jump_excited", "Excited Jump Hug", "affection", "hug", 3.5f, false, 0.30f, LAYER_FULL_BODY, "Happy",
                "abbraccio salto", "salto abbraccio", "abbraccio felice", "abbraccio entusiasta",
                "salta in braccio", "evviva abbraccio", "abbraccio euforico", "jump hug", "excited hug", "glomp",
                "leap hug", "happy jump hug", "running hug", "pounce hug", "saltami addosso");
        add(m, "hug_shy", "Shy Hesitant Hug", "affection", "hug", 4.2f, true, 0.35f, LAYER_FULL_BODY, "Blush",
                "abbraccio timido", "abbraccio imbarazzato", "abbraccio dolce timido", "abbraccio tenero",
                "abbraccio pudico", "shy hug", "bashful hug", "timid hug", "cute shy hug", "nervous hug",
                "blush hug");
        add(m, "hug_from_behind", "Back Hug (From Behind)", "affection", "hug", 4.5f, true, 0.35f, LAYER_FULL_BODY, "Heart Eyes",
                "abbraccio da dietro", "abbraccio alle spalle", "abbraccio a sorpresa", "alle spalle",
                "abbraccio alla vita", "hug from behind", "back hug", "behind hug", "surprise back hug",
                "waist hug", "sneak hug", "hug behind", "abbracciami da dietro");
        add(m, "hug_comfort", "Comforting Soothing Hug", "affection", "hug", 5.0f, true, 0.38f, LAYER_FULL_BODY, "Soft Smile",
                "abbraccio di conforto", "abbraccio consolatorio", "consolami", "conforto", "va tutto bene",
                "abbraccio protettivo", "abbraccio rassicurante", "comfort hug", "comforting hug", "soothing hug",
                "reassuring hug", "consoling hug", "pat back hug", "protective hug");
        add(m, "hug_spin_joy", "Joyful Spinning Hug", "affection", "hug", 4.0f, false, 0.32f, LAYER_FULL_BODY, "Happy",
                "abbraccio girotondo", "abbraccio rotante", "abbraccio gioioso", "giravolta abbraccio",
                "abbraccio con giro", "abbraccio ballando", "spin hug", "twirl hug", "joyful spin hug",
                "swing hug", "happy spin hug", "dizzy hug", "lift spin hug", "abbraccio giro");
        add(m, "hug_cradle", "Gentle Cradle Hold", "affection", "hug", 4.8f, true, 0.38f, LAYER_FULL_BODY, "Soft Smile",
                "culla", "abbraccio culla", "tieni in braccio", "cullami", "abbraccio dolcissimo",
                "tienimi in braccio", "cradle hug", "cradle hold", "gentle cradle", "hold close", "rocking hug",
                "lullaby hug", "tender hold", "gentle embrace", "abbraccio cullato");
        add(m, "hug_welcome_open_arms", "Welcome Open Arms", "affection", "hug", 3.6f, true, 0.35f, LAYER_FULL_BODY, "Happy",
                "braccia aperte", "vieni ad abbracciarmi", "abbraccio benvenuto", "bentornato", "bentornata",
                "vieni qui abbraccio", "aspettando abbraccio", "open arms", "welcome hug", "come here hug",
                "waiting for hug", "arms wide open", "want a hug", "hug invite", "benvenuto");
        add(m, "hug_goodbye_linger", "Lingering Goodbye Hug", "affection", "hug", 4.8f, true, 0.38f, LAYER_FULL_BODY, "Sad",
                "abbraccio di addio", "abbraccio arrivederci", "non andare", "abbraccio lungo",
                "abbraccio malinconico", "ciao abbraccio", "arrivederci abbraccio", "goodbye hug", "farewell hug",
                "lingering hug", "long goodbye hug", "dont go hug", "reluctant hug", "miss you hug",
                "abbraccio saluto");
        add(m, "hug_group_wide", "Wide Group Hug", "affection", "hug", 4.4f, true, 0.35f, LAYER_FULL_BODY, "Happy",
                "abbraccio di gruppo", "abbraccio tutti", "abbraccio collettivo", "tutti insieme",
                "grande abbraccio", "abbraccione", "group hug", "big hug", "everyone hug", "wide hug",
                "huddle hug", "family hug", "friends hug", "abbraccio grande");

        // Pack 2: AffectionCaressPack (12)
        add(m, "caress_cheek", "Cheek Caress", "affection", "caress", 4.0f, true, 0.35f, LAYER_FULL_BODY, "Blush",
                "carezza", "accarezza", "accarezzami", "carezza guancia", "accarezza la guancia", "carezza viso",
                "caress", "cheek caress", "caress cheek", "stroke cheek", "touch cheek", "gentle caress",
                "tender caress");
        add(m, "caress_hair", "Hair Caress", "affection", "caress", 4.2f, true, 0.35f, LAYER_FULL_BODY, "Smile",
                "carezza capelli", "accarezza i capelli", "accarezza capelli", "pettinare", "carezza testa",
                "caress hair", "stroke hair", "brush hair", "play with hair", "hair stroke", "gentle hair",
                "hair caress");
        add(m, "headpat_give", "Give Headpat", "affection", "caress", 3.8f, true, 0.35f, LAYER_FULL_BODY, "Happy",
                "headpat", "pat pat", "patpat", "pacca sulla testa", "accarezza la testa", "carezza in testa",
                "give headpat", "pat head", "pet head", "good girl", "good boy", "brava", "pat", "testina",
                "accarezza testa", "pacca testa");
        add(m, "headpat_receive", "Receive Headpat", "affection", "caress", 4.0f, true, 0.35f, LAYER_FULL_BODY, "Blush",
                "ricevi carezza", "fammi le coccole", "accarezzami la testa", "ricevi headpat", "fammi pat pat",
                "receive headpat", "get headpat", "being petted", "pet me", "pat me", "happy headpat",
                "fatti accarezzare", "headpat me");
        add(m, "nuzzle_affection", "Affectionate Nuzzle", "affection", "caress", 4.0f, true, 0.35f, LAYER_FULL_BODY, "Heart Eyes",
                "struscia", "strusciati", "strofina", "fusa", "musino", "nuzzle", "nuzzle affection",
                "affectionate nuzzle", "rub cheek", "snuggle", "cat nuzzle", "purr", "snuggle face");
        add(m, "cuddle_sit", "Seated Cuddle", "affection", "caress", 5.0f, true, 0.38f, LAYER_FULL_BODY, "Blush",
                "coccola", "coccolami", "coccole", "coccole seduta", "stare vicini", "cuddle", "cuddle sit",
                "seated cuddle", "sit cuddle", "snuggle sit", "cozy cuddle");
        add(m, "cuddle_lay", "Lying Cuddle", "affection", "caress", 5.0f, true, 0.38f, LAYER_FULL_BODY, "Smile",
                "coccole sdraiata", "sdraiati vicina", "abbraccio a letto", "dormiamo insieme", "coccole a letto",
                "cuddle lay", "lying cuddle", "lay cuddle", "spooning", "bed cuddle", "cozy lay",
                "sdraiati con me");
        add(m, "hold_hands_sway", "Hold Hands Sway", "affection", "caress", 4.5f, true, 0.35f, LAYER_FULL_BODY, "Happy",
                "tieni la mano", "mano nella mano", "dammi la mano", "dondola insieme", "hold hands",
                "hold hands sway", "holding hands", "hand in hand", "sweet sway", "romantic sway", "hand holding",
                "tienimi la mano");
        add(m, "kiss_cheek", "Cheek Kiss", "affection", "caress", 3.2f, false, 0.32f, LAYER_FULL_BODY, "Heart Eyes",
                "bacio", "bacio sulla guancia", "bacino", "dammi un bacio", "baciami", "kiss", "kiss cheek",
                "cheek kiss", "peck on cheek", "sweet kiss", "gentle kiss", "bacio guancia");
        add(m, "blow_kiss", "Blow Kiss", "affection", "caress", 2.8f, false, 0.30f, LAYER_UPPER_BODY, "Heart Eyes",
                "bacio volante", "manda un bacio", "soffia un bacio", "bacio da lontano", "blow kiss",
                "blowing kiss", "air kiss", "kiss blow", "flying kiss", "muah");
        add(m, "heart_hands", "Heart Hands", "affection", "caress", 3.5f, true, 0.32f, LAYER_UPPER_BODY, "Heart Eyes",
                "cuore", "cuoricino", "mani a cuore", "ti amo", "ti voglio bene", "heart hands", "hand heart",
                "heart shape", "finger heart", "love hands", "make a heart", "heart", "cuore con le mani");
        add(m, "lean_on_shoulder", "Lean on Shoulder", "affection", "caress", 4.6f, true, 0.38f, LAYER_FULL_BODY, "Blush",
                "appoggia la testa", "appoggiati sulla spalla", "testa sulla spalla", "riposa sulla spalla",
                "lean on shoulder", "rest on shoulder", "head on shoulder", "shoulder lean", "cozy lean",
                "rest head", "lean shoulder", "appoggiati spalla");

        // Pack 3: DancePopPack (10)
        add(m, "dance_pop_bounce", "Pop Bounce", "dance_pop", "dance", 4.0f, true, 0.32f, LAYER_FULL_BODY, "Happy",
                "balla", "ballo", "danza", "danza pop", "ballo pop", "balla pop", "pop bounce", "pop dance",
                "rimbalzo pop", "dance pop", "groove pop", "dance");
        add(m, "dance_kpop_sharp", "K-Pop Sharp", "dance_pop", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Smirk",
                "kpop", "k-pop", "kpop sharp", "danza kpop", "ballo kpop", "balla kpop", "coreografia kpop",
                "kpop dance", "idol sharp", "sharp dance", "pop coreano");
        add(m, "dance_idol_twirl", "Idol Twirl", "dance_pop", "dance", 4.2f, true, 0.32f, LAYER_FULL_BODY, "Heart Eyes",
                "idol twirl", "idol", "piroetta idol", "giravolta idol", "ballo idol", "danza idol", "twirl dance",
                "gira ballando", "ballo stella", "jpop idol", "stage twirl", "piroetta pop", "idol dance");
        add(m, "dance_shuffle_step", "Shuffle Step", "dance_pop", "dance", 3.8f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "shuffle", "shuffle step", "passo shuffle", "ballo shuffle", "danza shuffle", "running man",
                "t-step", "passi veloci", "footwork pop", "footwork", "cutting shapes");
        add(m, "dance_hip_sway", "Hip Sway", "dance_pop", "dance", 4.0f, true, 0.34f, LAYER_FULL_BODY, "Smile",
                "hip sway", "ondeggia", "ondeggia i fianchi", "fianchi", "ballo fianchi", "danza fianchi",
                "sway dance", "body sway", "pop sway", "ballo morbido", "latino pop", "salsa pop",
                "ondeggia fianchi");
        add(m, "dance_disco_point", "Disco Point", "dance_pop", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "disco", "disco point", "ballo disco", "danza disco", "febbre del sabato", "saturday night",
                "punta in alto", "disco dance", "anni 70", "funky disco", "retro pop");
        add(m, "dance_party_groove", "Party Groove", "dance_pop", "dance", 4.0f, true, 0.32f, LAYER_FULL_BODY, "Happy",
                "party", "party groove", "festa", "ballo festa", "danza festa", "festeggia", "ballo allegro",
                "party dance", "celebra", "raise the roof", "groove festa");
        add(m, "dance_club_vibe", "Club Vibe", "dance_pop", "dance", 4.0f, true, 0.32f, LAYER_FULL_BODY, "Smirk",
                "club", "club vibe", "discoteca", "ballo discoteca", "danza club", "club dance", "vibe", "vibra",
                "ritmo club", "nightclub", "deep groove", "ballo club");
        add(m, "dance_star_chorus", "Star Chorus", "dance_pop", "dance", 4.2f, true, 0.32f, LAYER_FULL_BODY, "Heart Eyes",
                "star chorus", "ritornello", "ballo star", "danza star", "popstar", "pop star", "concerto",
                "palco", "superstar", "star dance", "chorus dance", "esibizione", "ritornello star");
        add(m, "dance_snap_groove", "Snap Groove", "dance_pop", "dance", 3.8f, true, 0.30f, LAYER_FULL_BODY, "Smirk",
                "snap", "snap groove", "schiocca", "schiocca le dita", "schiocco", "ballo snap", "danza snap",
                "finger snap", "groove cool", "swag groove", "ritmo schiocco", "schiocca dita");

        // Pack 4: DanceCutePack (10)
        add(m, "dance_caramelldansen", "Caramelldansen", "dance_cute", "dance", 3.6f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "caramelldansen", "caramell", "caramel dance", "caramell dansen", "ooh ooh ooaa", "ballo caramell",
                "danza caramell", "orecchie da coniglio", "ballo carino", "danza carina", "cute dance",
                "anime dance", "ballo anime", "danza anime");
        add(m, "dance_cat_paw", "Cat Paw Dance", "dance_cute", "dance", 3.8f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "cat paw dance", "neko dance", "neko paw dance", "nya dance", "kitty dance", "cat dance",
                "danza del gatto", "ballo del gatto", "ballo zampette", "danza zampette", "ballo gattino",
                "danza gattina", "ballo miao");
        add(m, "dance_bunny_hop", "Bunny Hop Dance", "dance_cute", "dance", 3.6f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "bunny hop", "bunny dance", "rabbit hop", "rabbit dance", "usagi dance", "hop dance",
                "saltello coniglio", "ballo coniglio", "danza coniglio", "ballo coniglietto", "saltella carino",
                "salta carino", "coniglietto");
        add(m, "dance_happy_wiggle", "Happy Wiggle", "dance_cute", "dance", 3.5f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "happy wiggle", "wiggle dance", "joy wiggle", "cheerful wiggle", "cute wiggle", "sculetta",
                "sculettamento", "ballo felice", "danza felice", "wiggle felice", "muoviti felice", "ballo wiggle",
                "wiggle");
        add(m, "dance_shy_sway", "Shy Sway", "dance_cute", "dance", 4.0f, true, 0.34f, LAYER_FULL_BODY, "Blush",
                "shy sway", "shy dance", "blush dance", "cute sway", "bashful dance", "timid dance",
                "ballo timido", "danza timida", "dondolo timido", "dondolio dolce", "ballo imbarazzato",
                "danza dolce timida");
        add(m, "dance_chika_groove", "Chika Groove", "dance_cute", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Smile",
                "chika groove", "chika dance", "chika", "fujiwara", "anime ending", "cute groove", "kawaii groove",
                "ballo chika", "danza chika", "ballo idol carino", "groove carino", "idol cute");
        add(m, "dance_twirl_cute", "Cute Twirl", "dance_cute", "dance", 3.8f, true, 0.32f, LAYER_FULL_BODY, "Smile",
                "twirl cute", "cute twirl", "cute spin", "spin cute", "dress twirl", "piroetta carina",
                "giravolta carina", "gira carino", "ballo giravolta", "giravolta dolce", "ballo piroetta carina");
        add(m, "dance_heart_beat", "Heart Beat Dance", "dance_cute", "dance", 3.8f, true, 0.32f, LAYER_FULL_BODY, "Heart Eyes",
                "heart beat", "heartbeat dance", "heart dance", "love dance", "doki doki", "dokidoki",
                "kyun dance", "battito del cuore", "danza del cuore", "ballo cuore", "ballo cuoricino",
                "danza cuoricino", "ballo amore", "danza amore", "battito cuore");
        add(m, "dance_kawaii_bounce", "Kawaii Bounce", "dance_cute", "dance", 3.6f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "kawaii bounce", "kawaii dance", "kawaii", "cute bounce", "moe dance", "pop kawaii",
                "rimbalzo kawaii", "ballo kawaii", "danza kawaii", "rimbalza carino", "ballo super carino",
                "ballo dolce", "danza dolce");
        add(m, "dance_tail_wag_step", "Tail Wag Step", "dance_cute", "dance", 3.8f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "tail wag step", "tail wag dance", "tail dance", "kitsune step", "fox dance", "puppy step",
                "danza scodinzola", "ballo coda", "danza coda", "scodinzolio", "scodinzola felice", "passi felici",
                "ballo scodinzolante", "wag step");

        // Pack 5: DanceElectronicPack (10)
        add(m, "dance_rave_glow", "Rave Glowstick", "dance_electronic", "dance", 3.8f, true, 0.28f, LAYER_FULL_BODY, "Happy",
                "rave", "rave glow", "glowstick", "glowsticks", "danza rave", "ballo rave", "balla rave",
                "electronic dance", "danza elettronica", "ballo elettronico", "edm", "festival", "wotagei",
                "luce rave", "rave dance");
        add(m, "dance_cyber_robot", "Cyber Robot", "dance_electronic", "dance", 4.0f, true, 0.25f, LAYER_FULL_BODY, "Smirk",
                "robot", "cyber robot", "robot dance", "ballo del robot", "danza robot", "balla come un robot",
                "meccanico", "cyborg", "automa", "robotico", "android dance", "isolazioni robot", "ballo robot");
        add(m, "dance_electro_slide", "Electro Slide", "dance_electronic", "dance", 3.8f, true, 0.28f, LAYER_FULL_BODY, "Smile",
                "electro", "electro slide", "tecktonik", "electro dance", "danza electro", "scivolata electro",
                "ballo electro", "club electro", "electric slide", "electrostep", "scivola electro");
        add(m, "dance_bass_drop", "Bass Drop", "dance_electronic", "dance", 3.6f, true, 0.26f, LAYER_FULL_BODY, "Happy",
                "bass drop", "dubstep", "headbang", "bassi", "esplosione bassi", "ballo dubstep", "danza dubstep",
                "salto bassi", "drop elettronico", "drop bassi", "heavy bass", "trap drop", "hardstyle");
        add(m, "dance_laser_wave", "Laser Wave", "dance_electronic", "dance", 4.0f, true, 0.28f, LAYER_FULL_BODY, "Smirk",
                "laser wave", "laser", "onda laser", "wave elettronico", "danza laser", "onda di luce",
                "raggio laser", "light wave", "beam wave", "ballo laser", "scan laser", "cyber wave");
        add(m, "dance_neon_flow", "Neon Flow", "dance_electronic", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Smile",
                "neon flow", "neon", "flusso neon", "liquid dance", "gloving", "orbit flow", "danza neon",
                "ballo neon", "onde neon", "luce neon", "fluido elettronico", "trance flow", "neon dance");
        add(m, "dance_moonwalk", "Moonwalk", "dance_electronic", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Smirk",
                "moonwalk", "moon walk", "passo lunare", "camminata lunare", "scivolata indietro", "backslide",
                "balla moonwalk", "fai il moonwalk", "michael", "glide indietro", "scivola indietro");
        add(m, "dance_synth_pulse", "Synth Pulse", "dance_electronic", "dance", 3.8f, true, 0.28f, LAYER_FULL_BODY, "Happy",
                "synth pulse", "synthwave", "retrowave", "synth", "impulso synth", "danza synthwave",
                "ballo synth", "anni 80", "vaporwave", "cyberpunk dance", "danza cyberpunk", "arpeggio");
        add(m, "dance_shuffle_pro", "Shuffle Pro", "dance_electronic", "dance", 3.6f, true, 0.26f, LAYER_FULL_BODY, "Happy",
                "shuffle pro", "melbourne shuffle", "cutting shapes pro", "running man pro", "t step pro",
                "shuffle veloce", "shuffle avanzato", "ballo shuffle pro", "piedi veloci", "hard shuffle",
                "electro shuffle");
        add(m, "dance_glitch_step", "Glitch Step", "dance_electronic", "dance", 3.6f, true, 0.24f, LAYER_FULL_BODY, "Surprised",
                "glitch step", "glitch", "glitch hop", "passo glitch", "danza glitch", "ballo glitch", "bug dance",
                "scatti", "cyber glitch", "datamosh", "stutter step", "ballo a scatti", "glitch dance");

        // Pack 6: DanceClassicalPack (10)
        add(m, "dance_waltz_solo", "Viennese Solo Waltz", "dance_classical", "dance", 4.8f, true, 0.38f, LAYER_FULL_BODY, "Smile",
                "valzer", "valzer solista", "valzer classico", "valzer viennese", "ballo da sala",
                "danza classica", "waltz", "solo waltz", "viennese waltz", "ballroom waltz", "ballroom",
                "ballo valzer");
        add(m, "dance_ballet_pirouette", "Ballet Pirouette", "dance_classical", "dance", 4.0f, true, 0.35f, LAYER_FULL_BODY, "Happy",
                "pirouette", "piroetta", "balletto", "ballet", "ballet pirouette", "ballet spin",
                "giro di balletto", "ballerina", "punta", "danza classica piroetta");
        add(m, "dance_ballet_arabesque", "Ballet Arabesque", "dance_classical", "dance", 4.5f, true, 0.38f, LAYER_FULL_BODY, "Smile",
                "arabesque", "arabesco", "ballet arabesque", "posa balletto", "danza classica arabesco", "cigno",
                "swan", "adagio", "equilibrio balletto");
        add(m, "dance_tango_pose", "Argentine Tango", "dance_classical", "dance", 4.4f, true, 0.34f, LAYER_FULL_BODY, "Smirk",
                "tango", "tango argentino", "posa tango", "tango pose", "tango dip", "corte", "ballo tango",
                "passione", "ballroom tango");
        add(m, "dance_salsa_step", "Cuban Salsa Step", "dance_classical", "dance", 3.8f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "salsa", "passo di salsa", "salsa cubana", "salsa step", "ballo latino", "latin dance", "latino",
                "caraibico", "ritmo latino", "mambo", "ballo salsa");
        add(m, "dance_flamenco_clap", "Flamenco Palmas & Zapateado", "dance_classical", "dance", 4.2f, true, 0.32f, LAYER_FULL_BODY, "Smirk",
                "flamenco", "flamenco clap", "applauso flamenco", "batti le mani flamenco", "danza spagnola",
                "spanish dance", "palmas", "zapateado", "andalusa", "ole", "ballo flamenco");
        add(m, "dance_ribbon_flow", "Silk Ribbon Flow", "dance_classical", "dance", 4.6f, true, 0.38f, LAYER_FULL_BODY, "Happy",
                "ribbon", "ribbon flow", "danza del nastro", "nastro", "ginnastica ritmica", "rhythmic gymnastics",
                "danza fluida", "flow dance", "seta", "silk ribbon", "ribbon dance", "danza nastro");
        add(m, "dance_curtsy_spin", "Royal Curtsy & Spin", "dance_classical", "dance", 4.2f, true, 0.35f, LAYER_FULL_BODY, "Blush",
                "curtsy spin", "inchino e giravolta", "danza inchino", "riverenza e giro", "ballo inchino",
                "principessa", "princess dance", "danza reale", "ballo principesco", "ballgown spin",
                "valzer principessa", "riverenza danza");
        add(m, "dance_minuet_grace", "Baroque Court Minuet", "dance_classical", "dance", 4.8f, true, 0.38f, LAYER_FULL_BODY, "Smile",
                "minuet", "minuetto", "minuet grace", "minuetto di corte", "danza barocca", "baroque dance",
                "danza di corte", "court dance", "elegante", "aristocratica", "rinascimentale");
        add(m, "dance_contemporary_flow", "Contemporary Flow", "dance_classical", "dance", 4.8f, true, 0.38f, LAYER_FULL_BODY, "Blush",
                "contemporary", "contemporary flow", "danza contemporanea", "contemporanea", "danza moderna",
                "modern dance", "lyrical", "danza lirica", "espressiva", "expressive dance", "flusso");

        // Pack 7: DanceHipHopPack (10)
        add(m, "dance_hiphop_bounce", "Hip-Hop Bounce", "dance_hiphop", "dance", 3.8f, true, 0.30f, LAYER_FULL_BODY, "Smirk",
                "hip hop", "hiphop", "hiphop bounce", "hip hop bounce", "bounce", "street dance", "groove hip hop",
                "ballo hip hop", "danza hip hop", "balla hip hop", "ballo street", "danza street",
                "rimbalzo hip hop");
        add(m, "dance_break_toprock", "Breakdance Toprock", "dance_hiphop", "dance", 3.8f, true, 0.28f, LAYER_FULL_BODY, "Happy",
                "toprock", "top rock", "breakdance", "break dance", "bboy", "bgirl", "indian step",
                "ballo breakdance", "danza breakdance", "balla breakdance", "passo break", "breakdance toprock",
                "street break");
        add(m, "dance_arm_wave", "Liquid Arm Wave", "dance_hiphop", "dance", 3.6f, true, 0.28f, LAYER_FULL_BODY, "Smirk",
                "arm wave", "body wave", "liquid wave", "wave dance", "street wave", "onda", "onda braccia",
                "onda corpo", "ballo onda", "danza onda", "braccia a onda", "fai l'onda", "onda hip hop");
        add(m, "dance_swagger_groove", "Swagger Groove", "dance_hiphop", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Smirk",
                "swagger", "swagger groove", "milly rock", "cool dance", "stile", "ballo stiloso",
                "groove stiloso", "danza swagger", "ballo figo", "danza cool", "passo stiloso",
                "camminata swagger", "street groove", "swag");
        add(m, "dance_dab_combo", "Dab Combo", "dance_hiphop", "dance", 3.2f, true, 0.26f, LAYER_FULL_BODY, "Smirk",
                "dab", "dab combo", "double dab", "super dab", "street dab", "fai il dab", "fai dab", "dabbare",
                "ballo dab", "danza dab", "combo dab");
        add(m, "dance_floss_smooth", "Smooth Floss", "dance_hiphop", "dance", 3.4f, true, 0.26f, LAYER_FULL_BODY, "Happy",
                "floss", "floss dance", "smooth floss", "flossing", "viral dance", "ballo floss", "danza floss",
                "floss fluido", "fai il floss", "ballo del filo", "ballo virale", "danza virale");
        add(m, "dance_freestyle_flow", "Freestyle Flow", "dance_hiphop", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "freestyle flow", "street freestyle", "street flow", "cypher", "freestyle hip hop",
                "ballo freestyle", "danza freestyle", "ballo libero", "balla libero", "improvvisazione",
                "flow hip hop");
        add(m, "dance_victory_boogie", "Victory Boogie", "dance_hiphop", "dance", 3.8f, true, 0.28f, LAYER_FULL_BODY, "Happy",
                "victory boogie", "victory dance", "boogie", "victory hiphop", "celebration dance",
                "ballo vittoria", "danza vittoria", "ballo della vittoria", "boogie vittoria", "vittoria boogie",
                "danza vittoria hip hop");
        add(m, "dance_locking_point", "Locking Point", "dance_hiphop", "dance", 3.8f, true, 0.26f, LAYER_FULL_BODY, "Smirk",
                "locking", "locking point", "campbellocking", "funk locking", "funky point", "street funk",
                "ballo locking", "danza locking", "ballo funk", "danza funk", "punta locking", "funk lock");
        add(m, "dance_popping_hit", "Popping Hit", "dance_hiphop", "dance", 3.6f, true, 0.24f, LAYER_FULL_BODY, "Smirk",
                "popping", "popping hit", "pop and lock", "boogaloo", "robot pop", "ballo popping",
                "danza popping", "popping street", "scatti hip hop", "colpi popping", "ballo scatti", "pop lock");

        // Pack 8: DanceAcrobaticPack (10)
        add(m, "dance_cartwheel_loop", "Cartwheel Loop", "dance_acrobatic", "dance", 3.6f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "ruota", "ruota acrobatica", "fai la ruota", "capriola laterale", "acrobazia ruota", "cartwheel",
                "cartwheel loop", "gymnastic cartwheel", "acrobatic cartwheel", "danza ruota");
        add(m, "dance_spin_flourish", "Spin Flourish", "dance_acrobatic", "dance", 3.6f, true, 0.30f, LAYER_FULL_BODY, "Smile",
                "piroetta show", "giro elegante", "giravolta show", "giravolta elegante", "spin", "spin flourish",
                "show spin", "pirouette flourish", "twirl flourish", "danza acrobatica", "giravolta acrobatica");
        add(m, "dance_handstand_sway", "Handstand Sway", "dance_acrobatic", "dance", 4.2f, true, 0.34f, LAYER_FULL_BODY, "Smirk",
                "verticale", "fai la verticale", "verticale sulle mani", "equilibrio sulle mani", "handstand",
                "handstand sway", "inverted balance", "acrobatic handstand", "hand balance");
        add(m, "dance_cheerleader", "Cheerleader Routine", "dance_acrobatic", "dance", 3.8f, true, 0.30f, LAYER_FULL_BODY, "Happy",
                "cheerleader", "pom pon", "pompon", "tifo", "tifosa", "tifa per me", "forza squadra",
                "danza cheerleader", "cheer dance", "pom pom", "pep rally", "cheerleading", "fai il tifo");
        add(m, "dance_air_guitar", "Air Guitar Solo", "dance_acrobatic", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Smirk",
                "chitarra", "chitarra elettrica", "suona la chitarra", "rock", "rockstar", "assolo rock",
                "air guitar", "guitar solo", "rock out", "shred guitar", "metal solo", "guitar", "suona chitarra");
        add(m, "dance_conductor_symphony", "Symphony Conductor", "dance_acrobatic", "dance", 4.4f, true, 0.32f, LAYER_FULL_BODY, "Happy",
                "direttore", "direttore d orchestra", "dirigi orchestra", "sinfonia", "maestro", "bacchetta",
                "orchestra", "conductor", "symphony", "maestro conductor", "orchestra conduct", "baton",
                "direttore orchestra");
        add(m, "dance_capoeira_ginga", "Capoeira Ginga", "dance_acrobatic", "dance", 4.0f, true, 0.30f, LAYER_FULL_BODY, "Smirk",
                "capoeira", "ginga", "danza brasiliana", "lotta danza", "arti marziali danza", "capoeira ginga",
                "brazilian dance", "martial dance", "meia lua", "esquiva");
        add(m, "dance_backflip_joy", "Joyful Backflip", "dance_acrobatic", "dance", 2.8f, false, 0.25f, LAYER_FULL_BODY, "Happy",
                "salto mortale", "salto indietro", "capriola in aria", "acrobazia salto", "backflip",
                "backflip joy", "joyful flip", "somersault", "acrobatic flip", "flip celebration", "flip",
                "capriola indietro");
        add(m, "dance_jump_star", "Star Jump Dance", "dance_acrobatic", "dance", 2.6f, false, 0.26f, LAYER_FULL_BODY, "Happy",
                "salto stella", "salta a stella", "salto di gioia", "stella acrobatica", "salti", "jump star",
                "star jump", "jumping jack dance", "straddle jump", "cheer jump", "toe touch jump");
        add(m, "dance_shuffle_spin", "Shuffle Spin", "dance_acrobatic", "dance", 3.6f, true, 0.28f, LAYER_FULL_BODY, "Smirk",
                "shuffle spin", "giro shuffle", "shuffle giravolta", "ballo veloce", "giravolta veloce",
                "spin shuffle", "footwork spin", "running man spin", "pivot spin", "shuffle 360");

        // Pack 9: VanillaLocomotionPack (16)
        add(m, "idle_relaxed_breathe", "Relaxed Breathing Idle", "locomotion", "idle", 4.0f, true, 0.35f, LAYER_FULL_BODY, "Soft Smile",
                "idle", "ferma", "riposo", "respiro", "respiro rilassato", "relaxed idle", "breathe", "breathing",
                "standing", "in piedi", "calma", "ferma rilassata");
        add(m, "idle_curious_shift", "Curious Weight Shift", "locomotion", "idle", 3.4f, false, 0.35f, LAYER_FULL_BODY, "Curious",
                "curiosa", "curioso", "idle curiosa", "curious", "curious idle", "weight shift", "sposta peso",
                "incuriosita", "tilt head", "testa inclinata");
        add(m, "idle_playful_sway", "Playful Sway Idle", "locomotion", "idle", 3.6f, true, 0.35f, LAYER_FULL_BODY, "Happy",
                "giocosa", "allegra", "playful", "playful sway", "dondola", "dondolio", "sway", "felice ferma",
                "happy idle", "vivace", "sbarazzina", "scherzosa");
        add(m, "idle_alert_ready", "Alert Ready Stance", "locomotion", "idle", 3.5f, true, 0.30f, LAYER_FULL_BODY, "Focused",
                "attenta", "allerta", "pronta", "alert", "ready", "ready stance", "guardia", "vigile",
                "combat idle", "in guardia", "tensione");
        add(m, "idle_tired_slouch", "Tired Slouch Idle", "locomotion", "idle", 4.0f, true, 0.35f, LAYER_FULL_BODY, "Tired",
                "stanca", "stanco", "tired", "slouch", "esausta", "affaticata", "spossata", "sleepy idle",
                "stanca morta", "fatigue", "fiacca");
        add(m, "idle_look_around", "Look Around Idle", "locomotion", "idle", 3.6f, false, 0.35f, LAYER_FULL_BODY, "Curious",
                "guardati intorno", "guarda intorno", "osserva", "look around", "esplora", "cerca", "scanning",
                "curious look", "guarda", "perlustra");
        add(m, "walk_natural", "Natural Walk", "locomotion", "move", 1.2f, true, 0.25f, LAYER_FULL_BODY, "Soft Smile",
                "cammina", "camminata", "walk", "walking", "passeggia", "passeggiata", "passo", "natural walk",
                "andatura");
        add(m, "jog_brisk", "Brisk Jog", "locomotion", "move", 0.9f, true, 0.25f, LAYER_FULL_BODY, "Happy",
                "corsetta", "corricchia", "jog", "jogging", "brisk jog", "trotto", "corsa leggera", "run light",
                "corsetta veloce");
        add(m, "sprint_lean", "Full Sprint Lean", "locomotion", "move", 0.7f, true, 0.22f, LAYER_FULL_BODY, "Determined",
                "corri", "scatta", "scatto", "sprint", "corsa", "run", "running", "corri veloce", "dash",
                "fast run", "corsa veloce");
        add(m, "sneak_crouch_walk", "Stealth Crouch Walk", "locomotion", "move", 1.4f, true, 0.28f, LAYER_FULL_BODY, "Focused",
                "furtivo", "furtiva", "accovacciati", "accovacciata", "sneak", "crouch", "crouch walk", "stealth",
                "sgattaiola", "piano", "silenziosa", "chinata");
        add(m, "strafe_left", "Tactical Strafe Left", "locomotion", "move", 1.0f, true, 0.24f, LAYER_FULL_BODY, "Focused",
                "strafe sinistra", "spostati a sinistra", "passo laterale sinistra", "strafe left",
                "sidestep left", "schiva sinistra", "sinistra", "laterale sinistra", "passo sinistra");
        add(m, "strafe_right", "Tactical Strafe Right", "locomotion", "move", 1.0f, true, 0.24f, LAYER_FULL_BODY, "Focused",
                "strafe destra", "spostati a destra", "passo laterale destra", "strafe right", "sidestep right",
                "schiva destra", "destra", "laterale destra", "passo destra");
        add(m, "jump_air_land", "Dynamic Jump, Hang & Landing", "locomotion", "move", 1.2f, false, 0.20f, LAYER_FULL_BODY, "Excited",
                "salta", "salto", "jump", "leap", "hop", "atterraggio", "jump land", "balzo", "salta in alto",
                "salto atletico");
        add(m, "swim_freestyle_tread", "Freestyle Swim & Water Kick", "locomotion", "move", 1.6f, true, 0.30f, LAYER_FULL_BODY, "Focused",
                "nuota", "nuoto", "swim", "swimming", "stile libero", "freestyle", "nuotata", "acqua",
                "tread water", "nuota veloce");
        add(m, "climb_ladder", "Ladder Climbing", "locomotion", "move", 1.4f, true, 0.25f, LAYER_FULL_BODY, "Focused",
                "arrampica", "arrampicati", "scala", "sali scala", "climb", "climb ladder", "ladder", "scalata",
                "climbing", "sali");
        add(m, "elytra_glide_bank", "Elytra Glide & Wing Bank", "locomotion", "move", 2.0f, true, 0.30f, LAYER_FULL_BODY, "Excited",
                "vola", "volo", "plana", "planata", "elitra", "elytra", "glide", "elytra glide", "fly", "soar",
                "ali", "planare", "volo libero");

        // Pack 10: VanillaWorkPack (14)
        add(m, "work_mine_pickaxe", "Pickaxe Mining", "work", "gather", 1.2f, true, 0.22f, LAYER_UPPER_BODY, "Smirk",
                "mine", "mining", "pickaxe", "mine pickaxe", "mine rock", "mine ore", "scava", "scavare", "mina",
                "minare", "piccone", "picconare", "scava pietra");
        add(m, "work_mine_overhead", "Overhead Ceiling Mining", "work", "gather", 1.3f, true, 0.22f, LAYER_UPPER_BODY, "Angry",
                "mine overhead", "overhead mining", "mine up", "mine ceiling", "pickaxe overhead", "scava sopra",
                "scava in alto", "piccone alto", "mina soffitto", "scava soffitto");
        add(m, "work_chop_axe", "Lumberjack Axe Chop", "work", "gather", 1.2f, true, 0.22f, LAYER_UPPER_BODY, "Angry",
                "chop", "chop wood", "chop tree", "axe", "lumberjack", "woodcutting", "fell tree", "taglia",
                "taglia legna", "taglia albero", "ascia", "boscaiolo", "abbatti albero", "taglialegna");
        add(m, "work_shovel_dig", "Shovel Scoop & Toss", "work", "gather", 1.3f, true, 0.24f, LAYER_UPPER_BODY, "Smile",
                "shovel", "dig", "digging", "scoop", "dig dirt", "dig sand", "pala", "spala", "spalare",
                "scava terra", "scava sabbia", "scavare con pala");
        add(m, "work_hoe_till", "Hoe Soil Tilling", "work", "farm", 1.3f, true, 0.24f, LAYER_UPPER_BODY, "Smile",
                "hoe", "till", "tilling", "farm till", "plow", "till soil", "zappa", "zappare", "ara", "arare",
                "coltiva terra", "prepara terreno");
        add(m, "work_place_block", "Precision Block Placement", "work", "build", 0.7f, false, 0.18f, LAYER_UPPER_BODY, "Smile",
                "place", "place block", "build", "building", "construct", "stack block", "piazza", "piazza blocco",
                "costruisci", "costruire", "posiziona", "costruzione");
        add(m, "work_craft_tinker", "Workbench Crafting", "work", "craft", 2.2f, true, 0.28f, LAYER_UPPER_BODY, "Smile",
                "craft", "crafting", "tinker", "tinkering", "workbench", "crafting table", "assemble",
                "artigianato", "crea", "fabbrica", "banco da lavoro", "lavora al banco", "assembla");
        add(m, "work_chest_rummage", "Chest Rummage", "work", "storage", 2.0f, true, 0.28f, LAYER_UPPER_BODY, "Surprised",
                "chest", "rummage", "loot", "search chest", "open chest", "check chest", "baule", "cassa", "fruga",
                "cerca nel baule", "apri baule", "rovista", "cerca cassa");
        add(m, "work_furnace_tend", "Furnace Tending", "work", "craft", 2.2f, true, 0.28f, LAYER_UPPER_BODY, "Smile",
                "furnace", "smelt", "smelting", "stoke", "tend furnace", "cook", "fornace", "forno", "cuoci",
                "fondi", "attizza fuoco", "controlla fornace", "scalda mani");
        add(m, "work_brew_alchemy", "Alchemy Brewing", "work", "craft", 2.4f, true, 0.28f, LAYER_UPPER_BODY, "Smirk",
                "brew", "brewing", "alchemy", "brew potion", "brewing stand", "mix potion", "alambicco",
                "alchimia", "prepara pozione", "distilla", "distillare", "pozioni");
        add(m, "work_enchant_float", "Arcane Enchanting Float", "work", "craft", 2.8f, true, 0.32f, LAYER_FULL_BODY, "Happy",
                "enchant", "enchanting", "enchantment", "arcane", "magic table", "float enchant", "incanta",
                "incantamento", "incantare", "tavolo incantamenti", "magia incantamento", "fluttua incanta");
        add(m, "work_fish_cast_reel", "Fishing Cast & Reel", "work", "gather", 2.6f, true, 0.30f, LAYER_UPPER_BODY, "Happy",
                "fish", "fishing", "cast", "reel", "fishing rod", "catch fish", "pesca", "pescare",
                "canna da pesca", "lancia lenza", "abbocca", "riavvolgi");
        add(m, "work_farm_plant", "Farm Seed Planting", "work", "farm", 1.8f, true, 0.26f, LAYER_FULL_BODY, "Happy",
                "plant", "planting", "seeds", "sow", "farm", "farming", "garden", "plant crops", "pianta",
                "piantare", "semina", "seminare", "semi", "coltiva", "coltivare", "orto");
        add(m, "work_anvil_smith", "Blacksmith Anvil Forging", "work", "craft", 1.6f, true, 0.24f, LAYER_UPPER_BODY, "Smirk",
                "anvil", "smith", "blacksmith", "forge", "forging", "hammer", "repair anvil", "incudine", "fabbro",
                "forgia", "forgiare", "martella", "martellare", "ripara incudine");

        // Pack 11: VanillaCombatMeleePack (12)
        add(m, "combat_sword_slash_1", "Sword Slash I (Forehand)", "combat_melee", "melee", 0.55f, false, 0.14f, LAYER_UPPER_BODY, "Angry",
                "slash", "sword slash", "sword slash 1", "forehand slash", "attack", "melee", "fendente",
                "fendente 1", "taglio spada", "colpo spada", "attacca", "attacco spada");
        add(m, "combat_sword_slash_2", "Sword Slash II (Backhand)", "combat_melee", "melee", 0.55f, false, 0.14f, LAYER_UPPER_BODY, "Angry",
                "sword slash 2", "backhand slash", "reverse slash", "combo 2", "fendente 2", "rovescio",
                "taglio rovescio", "colpo rovescio", "slash 2");
        add(m, "combat_sword_cleave_3", "Sword Cleave III (Heavy Finisher)", "combat_melee", "melee", 0.70f, false, 0.16f, LAYER_FULL_BODY, "Angry",
                "sword cleave", "sword cleave 3", "heavy cleave", "heavy slash", "combo 3", "finisher",
                "fendente pesante", "fendente 3", "colpo finale", "spaccata spada", "cleave", "combo finisher",
                "fendente potente");
        add(m, "combat_sword_lunge", "Sword Lunge (Piercing Thrust)", "combat_melee", "melee", 0.65f, false, 0.16f, LAYER_FULL_BODY, "Smirk",
                "sword lunge", "lunge", "thrust", "pierce", "stab", "stoccata", "affondo", "affondo spada",
                "colpo affondo", "infilza");
        add(m, "combat_axe_slam", "Heavy Axe Slam", "combat_melee", "melee", 0.80f, false, 0.18f, LAYER_FULL_BODY, "Angry",
                "axe slam", "heavy slam", "smash", "crush", "overhead slam", "martellata", "colpo ascia",
                "schianto ascia", "ascia pesante", "spacca terra");
        add(m, "combat_shield_block", "Shield Block (Guard)", "combat_melee", "defense", 1.5f, true, 0.18f, LAYER_UPPER_BODY, "Angry",
                "shield block", "block", "guard", "defend", "raise shield", "para", "parata", "scudo",
                "alza scudo", "difesa", "difenditi", "blocca", "shield");
        add(m, "combat_shield_bash", "Shield Bash (Ram)", "combat_melee", "melee", 0.65f, false, 0.16f, LAYER_UPPER_BODY, "Angry",
                "shield bash", "bash", "shield slam", "shield ram", "spinta scudo", "colpo scudo", "carica scudo",
                "sfonda scudo");
        add(m, "combat_parry_deflect", "Parry & Deflect", "combat_melee", "defense", 0.60f, false, 0.15f, LAYER_UPPER_BODY, "Smirk",
                "parry", "deflect", "parry deflect", "riposte", "counter", "devia", "deviazione", "parata spada",
                "contrattacco", "respingi");
        add(m, "combat_dodge_roll", "Combat Dodge Roll", "combat_melee", "defense", 0.85f, false, 0.18f, LAYER_FULL_BODY, "Surprised",
                "dodge", "dodge roll", "roll", "evade", "tumble", "schiva", "schivata", "capriola", "rotola",
                "rotolata", "evita");
        add(m, "combat_hit_flinch", "Hit Flinch (Recoil)", "combat_melee", "reaction", 0.45f, false, 0.12f, LAYER_UPPER_BODY, "Surprised",
                "hit", "flinch", "hit flinch", "hurt", "damage", "hit recoil", "knockback", "colpita", "danno",
                "sussulto", "indietreggia", "colpo subito");
        add(m, "combat_low_hp_stagger", "Low HP Stagger", "combat_melee", "reaction", 2.6f, false, 0.30f, LAYER_FULL_BODY, "Sad",
                "low hp", "stagger", "wounded", "exhausted", "hurt idle", "critical hp", "barcolla", "barcollante",
                "ferita", "ferita grave", "vita bassa");
        add(m, "combat_victory_salute", "Victory Salute", "combat_melee", "reaction", 2.8f, false, 0.30f, LAYER_FULL_BODY, "Happy",
                "victory", "victory salute", "sword salute", "combat victory", "triumph", "vittoria",
                "saluto vittoria", "saluto spada", "esultanza", "trionfo", "celebrazione");

        // Pack 12: VanillaCombatRangedPack (12)
        add(m, "combat_bow_draw", "Bow Draw", "combat_ranged", "bow", 0.85f, false, 0.18f, LAYER_UPPER_BODY, "Angry",
                "bow", "arco", "bow draw", "draw bow", "tira arco", "tendi arco", "carica arco", "nock arrow",
                "incocca freccia", "archery draw", "tiro con l'arco");
        add(m, "combat_bow_hold_aim", "Bow Hold Aim", "combat_ranged", "bow", 2.0f, true, 0.18f, LAYER_UPPER_BODY, "Angry",
                "bow aim", "bow hold", "mira arco", "tieni arco", "archery aim", "full draw", "arco teso",
                "mira con arco", "hold bow");
        add(m, "combat_bow_release", "Bow Release", "combat_ranged", "bow", 0.50f, false, 0.14f, LAYER_UPPER_BODY, "Smirk",
                "bow release", "bow shoot", "scocca", "scocca freccia", "lascia freccia", "fire bow", "spara arco",
                "freccia", "arrow release", "loose arrow", "shoot bow");
        add(m, "combat_crossbow_load", "Crossbow Load", "combat_ranged", "crossbow", 1.1f, false, 0.20f, LAYER_UPPER_BODY, "Angry",
                "crossbow load", "load crossbow", "carica balestra", "balestra", "ricarica balestra",
                "crank crossbow", "tendi balestra", "crossbow");
        add(m, "combat_crossbow_aim_fire", "Crossbow Aim & Fire", "combat_ranged", "crossbow", 0.80f, false, 0.16f, LAYER_UPPER_BODY, "Smirk",
                "crossbow fire", "crossbow aim", "spara balestra", "mira balestra", "fire crossbow", "bolt shot",
                "dardo balestra", "colpo balestra");
        add(m, "combat_pistol_ads", "Pistol ADS", "combat_ranged", "gun", 1.6f, true, 0.18f, LAYER_UPPER_BODY, "Smirk",
                "pistol", "pistola", "pistol ads", "mira pistola", "aim pistol", "handgun", "sidearm",
                "pistol stance", "tacz pistol", "impugna pistola");
        add(m, "combat_pistol_recoil", "Pistol Recoil", "combat_ranged", "gun", 0.35f, false, 0.10f, LAYER_UPPER_BODY, "Angry",
                "pistol recoil", "pistol shoot", "spara pistola", "rinculo pistola", "fire pistol",
                "colpo pistola", "handgun shot", "tacz pistol fire", "pistol fire");
        add(m, "combat_rifle_ads", "Rifle ADS", "combat_ranged", "gun", 1.8f, true, 0.18f, LAYER_UPPER_BODY, "Angry",
                "shoot", "spara", "rifle", "fucile", "rifle ads", "mira fucile", "aim rifle", "ads", "mira", "aim",
                "tacz", "gun aim", "cheek weld", "fuoco", "fire", "fucile mira", "gun");
        add(m, "combat_rifle_recoil", "Rifle Recoil", "combat_ranged", "gun", 0.40f, false, 0.10f, LAYER_UPPER_BODY, "Angry",
                "rifle recoil", "rifle fire", "spara fucile", "rinculo fucile", "rinculo", "recoil", "gunfire",
                "tacz rifle fire", "raffica", "burst fire", "muzzle kick");
        add(m, "combat_gun_reload", "Tactical Gun Reload", "combat_ranged", "gun", 1.6f, false, 0.20f, LAYER_UPPER_BODY, "Smirk",
                "reload", "ricarica", "gun reload", "ricarica arma", "ricarica fucile", "tactical reload",
                "cambio caricatore", "mag swap", "tacz reload", "ricarica pistola");
        add(m, "combat_tactical_sprint", "Tactical Sprint", "combat_ranged", "gun", 0.80f, true, 0.22f, LAYER_FULL_BODY, "Smirk",
                "tactical sprint", "scatto tattico", "corsa tattica", "tac sprint", "combat sprint", "run gun",
                "corri armato", "assault sprint", "rush");
        add(m, "combat_trident_throw", "Trident Throw", "combat_ranged", "thrown", 0.85f, false, 0.18f, LAYER_UPPER_BODY, "Angry",
                "trident", "tridente", "trident throw", "throw trident", "lancia tridente", "lancio tridente",
                "spear throw", "javelin", "giavellotto", "lancia lancia");

        // Pack 13: VanillaSurvivalPack (12)
        add(m, "surv_eat_crunch", "Eat & Crunch", "survival", "survival", 1.6f, false, 0.25f, LAYER_UPPER_BODY, "Happy",
                "eat", "eating", "crunch", "munch", "snack", "food", "bite", "eat food", "mangia", "mangiare",
                "sgranocchia", "spuntino", "cibo", "morso", "gnam");
        add(m, "surv_drink_potion", "Drink Potion", "survival", "survival", 1.6f, false, 0.25f, LAYER_UPPER_BODY, "Soft Smile",
                "drink", "drinking", "potion", "sip", "gulp", "bottle", "elixir", "drink potion", "bevi", "bere",
                "pozione", "sorso", "bevi pozione", "fiala", "elisir");
        add(m, "surv_sleep_breathe", "Sleep & Breathe", "survival", "survival", 4.5f, true, 0.40f, LAYER_FULL_BODY, "Sleepy",
                "sleep", "sleeping", "nap", "slumber", "rest", "bedtime", "sleep breathe", "doze", "dormi",
                "dormire", "sonno", "pisolino", "riposa", "nanna");
        add(m, "surv_wake_stretch", "Wake Up Stretch", "survival", "survival", 3.0f, false, 0.35f, LAYER_FULL_BODY, "Happy",
                "wake", "wake up", "wake stretch", "morning stretch", "big stretch", "stretch", "morning wake",
                "stretch awake", "svegliati", "sveglia", "stiracchiati", "stiracchiamento", "buongiorno",
                "stirarsi");
        add(m, "surv_heal_glow", "Heal & Regeneration Glow", "survival", "survival", 2.5f, false, 0.30f, LAYER_FULL_BODY, "Soft Smile",
                "heal", "healing", "regen", "regeneration", "heal glow", "recover", "restore", "blessing", "cure",
                "cura", "curati", "guarigione", "rigenerazione", "guarisci", "luce curativa");
        add(m, "surv_shiver_cold", "Shiver in the Cold", "survival", "survival", 3.2f, false, 0.35f, LAYER_FULL_BODY, "Sad",
                "shiver", "cold", "freezing", "chilly", "tremble", "rain cold", "shiver cold", "brividi", "freddo",
                "trema", "tremare", "ho freddo", "infreddolita", "pioggia");
        add(m, "surv_wipe_sweat", "Wipe Forehead Sweat", "survival", "survival", 2.2f, false, 0.28f, LAYER_UPPER_BODY, "Soft Smile",
                "wipe sweat", "sweat", "phew", "tired wipe", "hot", "forehead wipe", "asciuga sudore", "sudore",
                "uff", "caldo", "fatica", "che fatica", "asciugati", "whew", "fiuuu");
        add(m, "surv_read_book_map", "Read Book or Map", "survival", "survival", 4.0f, true, 0.32f, LAYER_UPPER_BODY, "Soft Smile",
                "read", "read book", "read map", "book", "map", "study", "check map", "codex", "guide", "leggi",
                "leggere", "libro", "mappa", "studia", "guarda mappa", "codice");
        add(m, "surv_drop_toss_item", "Drop / Toss Item", "survival", "survival", 1.0f, false, 0.20f, LAYER_UPPER_BODY, "Smile",
                "drop", "toss", "throw item", "drop item", "discard", "pass item", "lancia", "butta", "getta",
                "lascia cadere", "passa oggetto", "tira", "lancia oggetto");
        add(m, "surv_give_gift_offer", "Offer Gift", "survival", "survival", 2.8f, false, 0.30f, LAYER_UPPER_BODY, "Blush",
                "give", "gift", "offer", "present", "give gift", "for you", "share", "hand over", "regalo",
                "regala", "offri", "tieni", "per te", "dono", "consegna", "offer gift", "offri regalo");
        add(m, "surv_equip_armor", "Equip Armor & Gear Check", "survival", "survival", 1.8f, false, 0.26f, LAYER_UPPER_BODY, "Smirk",
                "equip", "equip armor", "armor", "gear up", "put on armor", "suit up", "dress", "wear armor",
                "indossa armatura", "armatura", "equipaggia", "vestiti", "metti armatura");
        add(m, "surv_pet_animal", "Pet Animal", "survival", "survival", 3.0f, true, 0.30f, LAYER_FULL_BODY, "Heart Eyes",
                "pet", "pet animal", "pet dog", "pet cat", "pet wolf", "pet fox", "stroke animal", "cuddle pet",
                "accarezza animale", "accarezza cane", "accarezza gatto", "accarezza lupo", "coccola animale",
                "cucciolo");

        // Pack 14: SocialEmotesPack (14)
        add(m, "emote_wave_friendly", "Friendly Wave", "social", "social", 2.6f, false, 0.28f, LAYER_UPPER_BODY, "Smile",
                "ciao", "saluta", "saluto", "saluta con la mano", "ciao ciao", "salutare", "saluto amichevole",
                "wave", "friendly wave", "hello", "hi", "greet", "greeting", "wave hand");
        add(m, "emote_wave_excited", "Excited Wave", "social", "social", 2.8f, false, 0.28f, LAYER_FULL_BODY, "Happy",
                "ciao felice", "saluto entusiasta", "saluta felice", "eccomi", "ehi", "saluta forte",
                "ciao a tutti", "excited wave", "big wave", "double wave", "hey there", "over here", "jump wave",
                "enthusiastic wave");
        add(m, "emote_salute", "Crisp Salute", "social", "social", 2.4f, false, 0.26f, LAYER_UPPER_BODY, "Focused",
                "saluto militare", "signorsi", "agli ordini", "presente", "attenti", "onore", "salute",
                "military salute", "yes sir", "at attention", "aye aye", "reporting", "respect");
        add(m, "emote_bow_polite", "Polite Bow", "social", "social", 2.8f, false, 0.32f, LAYER_FULL_BODY, "Smile",
                "inchino", "inchinati", "inchino educato", "grazie", "prego", "ossequio", "ringrazia",
                "take a bow", "polite bow", "respectful bow", "thank you bow", "ojigi", "formal bow");
        add(m, "emote_curtsy", "Graceful Curtsy", "social", "social", 2.8f, false, 0.32f, LAYER_FULL_BODY, "Blush",
                "riverenza", "inchino elegante", "inchino principessa", "fai la riverenza", "inchino reale",
                "inchino grazioso", "cortesia", "curtsy", "courtesy", "princess bow", "elegant bow", "lady bow",
                "royal curtsy", "skirt curtsy");
        add(m, "emote_beckon_come", "Beckon Come Here", "social", "social", 2.4f, false, 0.28f, LAYER_UPPER_BODY, "Smirk",
                "vieni", "vieni qui", "vieni qua", "seguimi", "avvicinati", "chiama", "fai cenno", "vieni da me",
                "beckon", "come here", "come on", "follow me", "cmere", "call over", "wave over");
        add(m, "emote_point_forward", "Point Forward", "social", "social", 2.2f, false, 0.25f, LAYER_UPPER_BODY, "Surprised",
                "indica", "indica avanti", "guarda li", "guarda la", "laggiu", "ecco", "di la", "guarda avanti",
                "point", "point forward", "look there", "over there", "that way", "objection", "direct");
        add(m, "emote_point_sky", "Point to the Sky", "social", "social", 2.6f, false, 0.28f, LAYER_FULL_BODY, "Happy",
                "indica il cielo", "guarda su", "guarda in alto", "verso le stelle", "su in alto", "numero uno",
                "point sky", "point up", "look up", "to the stars", "skyward", "number one", "victory point",
                "indica cielo");
        add(m, "emote_thumbs_up", "Thumbs Up", "social", "social", 2.2f, false, 0.26f, LAYER_UPPER_BODY, "Happy",
                "pollice in su", "pollice su", "ok", "perfetto", "ottimo", "bravissima", "approvo", "va bene",
                "fantastico", "thumbs up", "good job", "nice", "approve", "okay", "awesome", "great");
        add(m, "emote_peace_sign", "Peace Sign", "social", "social", 2.6f, true, 0.28f, LAYER_UPPER_BODY, "Wink",
                "pace", "segno di pace", "segno della pace", "segno vittoria", "sorridi", "carina", "due dita",
                "peace", "peace sign", "v sign", "victory sign", "cheese", "kawaii peace", "cute peace",
                "segno pace", "vittoria dita");
        add(m, "emote_clap_cheer", "Clap & Cheer", "social", "social", 3.0f, true, 0.28f, LAYER_FULL_BODY, "Happy",
                "applaudi", "applauso", "applausi", "bravo", "bravissimo", "esulta", "tifa", "evviva",
                "complimenti", "clap", "applause", "cheer", "clap hands", "bravo cheer", "congrats", "celebrate");
        add(m, "emote_high_five", "High Five", "social", "social", 2.2f, false, 0.26f, LAYER_UPPER_BODY, "Happy",
                "dammi il cinque", "batti cinque", "batti il cinque", "batti un cinque", "cinque", "cinque alto",
                "batti la mano", "high five", "highfive", "high 5", "give me five", "up high", "slap five");
        add(m, "emote_fist_bump", "Fist Bump", "social", "social", 2.2f, false, 0.26f, LAYER_UPPER_BODY, "Smirk",
                "pugno", "batti il pugno", "tocca il pugno", "pugno amico", "brofist", "ci sta", "fist bump",
                "fistbump", "pound it", "bump it", "knuckles", "bro fist", "batti pugno");
        add(m, "emote_shrug_nod_facepalm", "Shrug, Nod & Facepalm", "social", "social", 2.4f, false, 0.28f, LAYER_UPPER_BODY, "Surprised",
                "spallucce", "non so", "bo", "boh", "chissa", "annuisci", "annuire", "si", "facepalm",
                "mano in faccia", "mamma mia", "oh no", "incredibile", "shrug", "idk", "dunno", "nod", "yes nod",
                "sigh facepalm", "shrug nod facepalm");

        // Pack 15: EmotionalEmotesPack (14)
        add(m, "emote_laugh_belly", "Belly Laugh", "emotional", "emotional", 3.2f, false, 0.30f, LAYER_FULL_BODY, "Happy",
                "laugh", "belly laugh", "laughing", "hearty laugh", "haha", "lol", "hilarious", "ridi", "risata",
                "risata di pancia", "ridere", "sbellicarsi", "scoppiare a ridere", "ahahah");
        add(m, "emote_giggle_shy", "Shy Giggle", "emotional", "emotional", 2.8f, false, 0.30f, LAYER_UPPER_BODY, "Blush",
                "giggle", "shy giggle", "chuckle", "snicker", "hehe", "teehee", "ridacchia", "risatina",
                "risatina timida", "ridere piano", "ridacchiare", "risatina dolce");
        add(m, "emote_cry_sob", "Cry & Sob", "emotional", "emotional", 3.6f, true, 0.35f, LAYER_FULL_BODY, "Sad",
                "cry", "sob", "crying", "sobbing", "weep", "weeping", "tears", "sad cry", "piangi", "piangere",
                "singhiozza", "singhiozzare", "lacrime", "pianto", "triste");
        add(m, "emote_pout_crossed", "Crossed-Arms Pout", "emotional", "emotional", 3.5f, true, 0.32f, LAYER_FULL_BODY, "Pout",
                "pout", "pouting", "huff", "hmph", "sulking", "tsundere", "arms crossed", "broncio", "imbronciata",
                "imbronciato", "fai il broncio", "braccia conserte", "offesa", "sdegnata");
        add(m, "emote_angry_stomp", "Angry Stomp", "emotional", "emotional", 2.6f, false, 0.26f, LAYER_FULL_BODY, "Angry",
                "angry", "stomp", "angry stomp", "mad", "furious", "tantrum", "rage", "arrabbiata", "arrabbiato",
                "pesta i piedi", "pestare i piedi", "rabbia", "furiosa", "capriccio", "batti piede");
        add(m, "emote_scared_cower", "Scared Cower", "emotional", "emotional", 3.2f, true, 0.28f, LAYER_FULL_BODY, "Scared",
                "scared", "cower", "afraid", "fear", "frightened", "terrified", "hide", "spaventata", "spaventato",
                "paura", "rannicchiati", "rannicchiarsi", "terrore", "tremare di paura");
        add(m, "emote_surprised_jump", "Surprised Jump", "emotional", "emotional", 2.0f, false, 0.22f, LAYER_FULL_BODY, "Surprised",
                "surprised", "startled jump", "startled", "shock", "shocked", "gasp", "spooked", "sorpresa",
                "sorpreso", "sobbalzo", "sobbalzare", "salto di paura", "spavento", "colpo");
        add(m, "emote_blush_cover_face", "Blush Cover Face", "emotional", "emotional", 3.2f, true, 0.32f, LAYER_UPPER_BODY, "Blush",
                "blush", "blushing", "embarrassed", "shy", "flustered", "cover face", "hide face", "arrossisci",
                "arrossire", "imbarazzata", "imbarazzato", "vergogna", "copri il viso", "coprirsi la faccia");
        add(m, "emote_proud_hips", "Proud Hands on Hips", "emotional", "emotional", 3.4f, true, 0.30f, LAYER_FULL_BODY, "Smirk",
                "proud", "smug", "confident", "heroic", "hands on hips", "boast", "triumphant", "orgogliosa",
                "orgoglioso", "fiera", "fiero", "mani sui fianchi", "soddisfatta", "sicura di se", "hips");
        add(m, "emote_dramatic_faint", "Dramatic Faint", "emotional", "emotional", 3.6f, false, 0.32f, LAYER_FULL_BODY, "Sleepy",
                "faint", "dramatic faint", "swoon", "pass out", "collapse", "drama queen", "fainting", "svenire",
                "svieni", "svenimento", "svenimento drammatico", "collassa", "drammatica");
        add(m, "emote_yawn_stretch", "Yawn & Stretch", "emotional", "emotional", 3.4f, false, 0.35f, LAYER_FULL_BODY, "Sleepy",
                "yawn", "yawn and stretch", "yawn stretch", "sleepy", "tired stretch", "sleepy stretch", "yawning",
                "sbadiglio", "sbadiglia", "stiracchiata", "stiracchiarsi", "che sonno", "assonnata", "sbadigliare",
                "stiracchia");
        add(m, "emote_thinking_chin", "Thinking (Hand on Chin)", "emotional", "emotional", 3.6f, true, 0.32f, LAYER_UPPER_BODY, "Focused",
                "think", "thinking", "ponder", "pondering", "hmm", "chin", "thinking chin", "wonder", "pensa",
                "pensare", "pensierosa", "pensieroso", "rifletti", "riflettere", "mano sul mento",
                "fammi pensare");
        add(m, "emote_eureka_idea", "Eureka Idea!", "emotional", "emotional", 2.4f, false, 0.26f, LAYER_FULL_BODY, "Smile",
                "eureka", "idea", "aha", "lightbulb", "got it", "brainwave", "genius", "ho un idea",
                "idea geniale", "trovato", "ci sono", "lampadina", "geniale", "genio");
        add(m, "emote_bored_sigh", "Bored Sigh", "emotional", "emotional", 3.2f, false, 0.34f, LAYER_FULL_BODY, "Sleepy",
                "bored", "sigh", "bored sigh", "meh", "whatever", "sighing", "unimpressed", "annoiata", "annoiato",
                "sospiro", "sospira", "sospirare", "noia", "che noia", "sbuffa");

        // Pack 16: RelaxFantasyEmotesPack (14: 9 relax + 5 fantasy)
        add(m, "pose_sit_dangling", "Ledge Dangle Sit", "relax", "pose", 4.5f, true, 0.40f, LAYER_FULL_BODY, "Smile",
                "siediti", "seduta", "seduta bordo", "gambe a penzoloni", "penzoloni", "dondola gambe", "sit",
                "sit ledge", "sit dangling", "dangle legs", "ledge sit", "swing legs", "dangling",
                "seduta gambe penzoloni");
        add(m, "pose_sit_crosslegged", "Cross-Legged Sit", "relax", "pose", 4.5f, true, 0.40f, LAYER_FULL_BODY, "Happy",
                "gambe incrociate", "seduta a terra", "seduta gambe incrociate", "loto", "seduta comoda",
                "sit crosslegged", "cross legged", "sit floor", "crisscross", "lotus sit", "cozy floor sit",
                "crosslegged");
        add(m, "pose_sit_knees_hug", "Hug Knees Sit", "relax", "pose", 4.5f, true, 0.40f, LAYER_FULL_BODY, "Blush",
                "abbraccia ginocchia", "ginocchia al petto", "rannicchiata", "seduta rannicchiata",
                "coccola ginocchia", "hug knees", "knees hug", "curl sit", "cozy sit", "tuck knees", "shy sit",
                "seduta ginocchia");
        add(m, "pose_sit_side_grace", "Graceful Side Sit", "relax", "pose", 4.5f, true, 0.40f, LAYER_FULL_BODY, "Smile",
                "seduta laterale", "seduta elegante", "seduta sirena", "sirena", "posa elegante", "side sit",
                "graceful sit", "mermaid sit", "elegant sit", "pose side");
        add(m, "pose_lay_stargaze", "Stargazing Lay", "relax", "pose", 5.0f, true, 0.42f, LAYER_FULL_BODY, "Happy",
                "sdraiati", "sdraiata", "guarda le stelle", "stelle", "sdraiata supina", "cielo stellato", "lay",
                "lay back", "stargaze", "stargazing", "look at stars", "lie down", "guarda stelle");
        add(m, "pose_lay_stomach_kick", "Stomach Kick Lay", "relax", "pose", 4.2f, true, 0.40f, LAYER_FULL_BODY, "Happy",
                "pancia in giu", "sdraiata a pancia in giu", "scalcia", "piedini", "dondola piedi", "lay stomach",
                "stomach kick", "prone kick", "kick feet", "cozy prone", "lay cute");
        add(m, "pose_lean_wall", "Cool Wall Lean", "relax", "pose", 4.5f, true, 0.38f, LAYER_FULL_BODY, "Smirk",
                "appoggiata al muro", "appoggiati", "muro", "rilassata al muro", "posa cool", "lean wall",
                "wall lean", "cool lean", "chill wall", "casual lean", "appoggiata muro");
        add(m, "pose_meditate_float", "Floating Lotus Meditation", "fantasy", "pose", 4.8f, true, 0.42f, LAYER_FULL_BODY, "Smile",
                "medita", "meditazione", "levita", "fluttua", "fluttuazione", "zen", "meditazione fluttuante",
                "meditate", "meditate float", "levitate", "float lotus", "hover meditate", "zen float",
                "meditation");
        add(m, "pose_yoga_tree", "Yoga Tree Pose", "relax", "pose", 4.6f, true, 0.40f, LAYER_FULL_BODY, "Smile",
                "yoga", "albero", "posa dell albero", "equilibrio", "posa yoga", "namaste", "yoga tree",
                "tree pose", "vrksasana", "balance pose", "yoga balance");
        add(m, "pose_cat_stretch", "Feline Cat Stretch", "relax", "pose", 3.6f, false, 0.36f, LAYER_FULL_BODY, "Happy",
                "stiracchiati gatto", "gatto", "stretching gatto", "allungamento gatto", "posa del gatto", "micio",
                "cat stretch", "kitty stretch", "stretch floor", "feline stretch", "arch back",
                "stiramento gatto");
        add(m, "emote_cat_paw_nya", "Cute Cat Paw Nya", "fantasy", "fantasy", 3.2f, true, 0.30f, LAYER_FULL_BODY, "Heart Eyes",
                "nya", "miao", "gattina", "zampe di gatto", "zampette", "faccia da gatto", "neko", "cat paw",
                "cat nya", "meow", "kitty paws", "paw nya", "cute cat");
        add(m, "emote_magic_cast_orb", "Arcane Orb Channel", "fantasy", "fantasy", 3.4f, true, 0.32f, LAYER_FULL_BODY, "Smirk",
                "magia", "incantesimo", "sfera magica", "lancia magia", "strega", "maga", "evoca", "magic",
                "cast spell", "magic orb", "arcane orb", "spellcast", "conjure", "spell");
        add(m, "emote_superhero_land", "Three-Point Superhero Landing", "fantasy", "fantasy", 3.2f, false, 0.28f, LAYER_FULL_BODY, "Smirk",
                "supereroe", "atterraggio supereroe", "atterraggio epico", "eroina", "posa eroica", "superhero",
                "superhero land", "superhero landing", "three point landing", "hero land", "epic landing",
                "hero landing", "atterraggio eroico");
        add(m, "emote_photo_cute_cool", "Cute & Cool Photoshoot", "fantasy", "fantasy", 4.0f, true, 0.32f, LAYER_FULL_BODY, "Smile",
                "foto", "posa foto", "selfie", "posa carina", "posa figa", "modella", "scatto foto", "photo",
                "photo pose", "cute cool", "photoshoot", "peace pose", "model pose", "strike a pose");
    }
}
