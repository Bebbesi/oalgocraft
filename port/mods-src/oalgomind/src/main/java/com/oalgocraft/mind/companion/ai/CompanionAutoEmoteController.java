package com.oalgocraft.mind.companion.ai;

import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.CatalogItem;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.GoGoLocoState;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.ModelCatalog;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.companion.voice.CompanionVoiceManager;
import java.lang.reflect.Method;
import java.util.AbstractMap;
import java.util.AbstractSet;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.NoSuchElementException;
import java.util.Optional;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicReferenceArray;
import net.minecraft.world.entity.LivingEntity;
import net.neoforged.fml.loading.FMLEnvironment;

/**
 * Pure common/server autonomous emotion-to-expression and contextual idle GoGoLoco controller
 * for {@link OalgoCompanionEntity}.
 *
 * <p>Strictly free of client-side rendering and external FBX skin bytecode imports. Looks up facial
 * expressions generically through {@link FbxModelCatalogReader.ModelCatalog} so it adapts cleanly
 * to any installed FBX avatar model rather than hardcoding a single avatar's menu paths.
 *
 * <p>Key guarantees:
 * <ul>
 *   <li>Strictly respects {@code autoEmotes} and {@code autoIdlePose} toggles persisted on
 *       {@link CompanionProfile} / {@link OalgoCompanionEntity}.</li>
 *   <li>Never stomps a player/AI manual expression lock (or a manually toggled expression in the
 *       FBX menu) and never overrides GoGoLoco {@code poseLock}.</li>
 *   <li>Timed emotions (praise, heal, gift, task complete, acute damage) decay cleanly back to
 *       neutral without leaking stale toggles.</li>
 *   <li>Contextual idle GoGoLoco poses ({@code sit_crossed}, {@code stand_relaxed},
 *       {@code sit_floor}) activate only after {@code idleDelaySec} in calm {@code STAY} mode and
 *       smoothly stand up on {@code FOLLOW}, combat, task activity, or movement.</li>
 * </ul>
 */
public final class CompanionAutoEmoteController {
    public static final int DEFAULT_IDLE_DELAY_SEC = 20;
    public static final int MIN_IDLE_DELAY_SEC = 3;
    public static final int MAX_IDLE_DELAY_SEC = 600;
    public static final float LOW_HEALTH_RATIO = 0.35f;

    public static final long DAMAGE_REACTION_MS = 3_500L;
    public static final long COMBAT_HOLD_MS = 4_000L;
    public static final long HAPPY_DECAY_MS = 5_500L;
    public static final long DELIGHTED_DECAY_MS = 6_500L;
    /**
     * Maximum bounded duration (ms) for any transient closed-eye reaction
     * ({@code Soft Smile}, {@code Laugh}, {@code Sleepy}, {@code Blush}) before settling back
     * cleanly to an open-eyed expression ({@code Smile} or neutral).
     */
    public static final long MAX_CLOSED_EYE_EXPRESSION_MS = 2_500L;
    public static final int TICK_INTERVAL_TICKS = 5;

    /** Default smoothstep expression crossfade duration (seconds) matching FBXCraft v5 bounds. */
    public static final float DEFAULT_EXPRESSION_BLEND_SEC = 0.30f;
    public static final float MIN_EXPRESSION_BLEND_SEC = 0.05f;
    public static final float MAX_EXPRESSION_BLEND_SEC = 2.0f;
    /** Smooth crossfade cadence used while gently pulsing conversational expressions during speech. */
    public static final float SPEAKING_PULSE_BLEND_SEC = 0.28f;
    /** Gentle settle-back crossfade duration when speech finishes and returns to idle/mood. */
    public static final float SPEAKING_SETTLE_BLEND_SEC = 0.50f;
    /** Duration (ms) over which conversational speaking weights settle smoothly back to idle/mood. */
    public static final long SPEAKING_SETTLE_MS = 650L;
    /** Minimum per-channel weight delta required to emit a smooth expression weight update. */
    public static final float EXPRESSION_WEIGHT_EPSILON = 0.025f;

    /**
     * Canonical animation {@code expressionHint} vocabulary covered by smooth mood-to-expression
     * weight maps across all 192 FBXCraft v5 skeletal animation clips.
     */
    public static final List<String> SUPPORTED_EXPRESSION_HINTS = List.of(
            "Happy", "Smile", "Soft Smile", "Laugh", "Blush", "Heart Eyes",
            "Surprised", "Angry", "Sad", "Smirk", "Blep", "OwO",
            "Sleepy", "Pout", "Flirty", "Focused", "Curious", "Excited",
            "Determined", "Tired", "Scared", "Wink"
    );

    private static final String FBX_BRIDGE_CLASS =
            "com.oalgocraft.mind.companion.client.FbxCompanionBridge";
    private static final List<String> COMBAT_CANDIDATES =
            List.of("Angry", "Fierce", "Mad", "Sneer");
    private static final List<String> SURPRISED_CANDIDATES =
            List.of("Surprised", "Wide Eyes", "Shock", "Sad");
    private static final List<String> SAD_CANDIDATES =
            List.of("Sad", "Pout", "Surprised");
    private static final List<String> DELIGHTED_CANDIDATES =
            List.of("Heart Eyes", "Happy", "Smile");
    private static final List<String> HAPPY_CANDIDATES =
            List.of("Smile", "Happy");
    private static final List<String> WARM_BLUSH_CANDIDATES =
            List.of("Smile", "Happy", "Heart Eyes");
    private static final List<String> SOFT_SMILE_CANDIDATES =
            List.of("Smile", "Happy");
    private static final List<String> LAUGH_CANDIDATES =
            List.of("Laugh", "Happy", "Smile");
    private static final List<String> SMIRK_CANDIDATES =
            List.of("Smirk", "Flirty", "Smile", "Happy", "Blep");
    private static final List<String> BLEP_CANDIDATES =
            List.of("Blep", "Smirk", "Smile", "Happy");
    private static final List<String> OWO_CANDIDATES =
            List.of("OwO", "Blep", "Surprised", "Happy", "Smile");
    private static final List<String> SLEEPY_CANDIDATES =
            List.of("Sleepy", "Sad", "Pout");
    private static final List<String> POUT_CANDIDATES =
            List.of("Pout", "Sad", "Angry");
    private static final List<String> FLIRTY_CANDIDATES =
            List.of("Flirty", "Smirk", "Smile", "Happy");
    private static final List<String> FOCUSED_CANDIDATES =
            List.of("Focused", "Determined", "Smirk", "Smile", "Happy", "Angry", "Mad");
    private static final List<String> CURIOUS_CANDIDATES =
            List.of("Curious", "Smile", "Surprised", "Happy");
    private static final List<String> EXCITED_CANDIDATES =
            List.of("Excited", "Happy", "Smile", "Heart Eyes");
    private static final List<String> DETERMINED_CANDIDATES =
            List.of("Determined", "Fierce", "Focused", "Smirk", "Angry", "Mad");
    private static final List<String> TIRED_CANDIDATES =
            List.of("Tired", "Sad", "Pout");
    private static final List<String> SCARED_CANDIDATES =
            List.of("Scared", "Surprised", "Wide Eyes", "Shock", "Sad");
    private static final List<String> WINK_CANDIDATES =
            List.of("Wink", "Flirty", "Smirk", "Smile", "Happy");
    private static final List<String> SPEAKING_ACCENT_CANDIDATES =
            List.of("Happy", "Smile", "Curious");

    private record ExpressionHintRecipe(
            String canonicalHint,
            List<String> primaryCandidates,
            float primaryWeight,
            List<String> accentCandidates,
            float accentWeight,
            float blendSec
    ) {
    }

    private static final Map<String, ExpressionHintRecipe> HINT_RECIPES = buildHintRecipes();
    private static final Map<String, ExpressionHintRecipe> EXACT_HINT_RECIPES = buildExactHintRecipes(HINT_RECIPES);

    private static final String EMPTY_WEIGHTS_JSON_030 = "{\"blendSec\":0.3,\"weights\":{}}";
    private static final String EMPTY_WEIGHTS_JSON_050 = "{\"blendSec\":0.5,\"weights\":{}}";
    private static final int WEIGHT_JSON_CACHE_SIZE = 64;
    private static final int WEIGHT_JSON_CACHE_MASK = WEIGHT_JSON_CACHE_SIZE - 1;
    private static final AtomicReferenceArray<CachedWeightJson> WEIGHT_JSON_CACHE =
            new AtomicReferenceArray<>(WEIGHT_JSON_CACHE_SIZE);
    private static volatile CachedWeightJson lastEncodedWeightJson = null;

    private record CachedWeightJson(
            long payloadHash,
            int blendMillis,
            String legacyPath,
            Map<String, Float> sanitizedWeights,
            String json
    ) {
    }

    /**
     * Compact, immutable, key-sorted, already-clamped expression weight map carrying a precomputed
     * 64-bit content hash so identical weight maps skip redundant TreeMap copies and JSON re-encoding.
     */
    private static final class SanitizedWeightMap extends AbstractMap<String, Float> {
        private final String[] keys;
        private final float[] values;
        private final long contentHash;
        private Set<Entry<String, Float>> cachedEntrySet;

        SanitizedWeightMap(String[] keys, float[] values) {
            this.keys = keys;
            this.values = values;
            this.contentHash = computeSortedArrayHash(keys, values);
        }

        static Map<String, Float> ofSingle(String key, float roundedVal) {
            if (key == null || key.isEmpty() || !(roundedVal > 0.0f)) {
                return Map.of();
            }
            return new SanitizedWeightMap(new String[]{key}, new float[]{roundedVal});
        }

        static Map<String, Float> ofPair(String k1, float v1, String k2, float v2) {
            boolean ok1 = k1 != null && !k1.isEmpty() && v1 > 0.0f;
            boolean ok2 = k2 != null && !k2.isEmpty() && v2 > 0.0f;
            if (!ok1 && !ok2) {
                return Map.of();
            }
            if (!ok1) {
                return new SanitizedWeightMap(new String[]{k2}, new float[]{v2});
            }
            if (!ok2) {
                return new SanitizedWeightMap(new String[]{k1}, new float[]{v1});
            }
            int cmp = k1.compareTo(k2);
            if (cmp == 0) {
                return new SanitizedWeightMap(new String[]{k2}, new float[]{v2});
            }
            if (cmp < 0) {
                return new SanitizedWeightMap(new String[]{k1, k2}, new float[]{v1, v2});
            }
            return new SanitizedWeightMap(new String[]{k2, k1}, new float[]{v2, v1});
        }

        long contentHash() {
            return contentHash;
        }

        int keyCount() {
            return keys.length;
        }

        String keyAt(int idx) {
            return keys[idx];
        }

        float valueAt(int idx) {
            return values[idx];
        }

        @Override
        public int size() {
            return keys.length;
        }

        @Override
        public boolean isEmpty() {
            return keys.length == 0;
        }

        @Override
        public boolean containsKey(Object key) {
            return key instanceof String s && indexOf(s) >= 0;
        }

        @Override
        public Float get(Object key) {
            if (key instanceof String s) {
                int idx = indexOf(s);
                if (idx >= 0) {
                    return values[idx];
                }
            }
            return null;
        }

        private int indexOf(String key) {
            int n = keys.length;
            if (n <= 4) {
                for (int i = 0; i < n; i++) {
                    if (keys[i].equals(key)) {
                        return i;
                    }
                }
                return -1;
            }
            return Arrays.binarySearch(keys, key);
        }

        boolean exactEquals(SanitizedWeightMap other) {
            if (this == other) {
                return true;
            }
            if (this.contentHash != other.contentHash || this.keys.length != other.keys.length) {
                return false;
            }
            for (int i = 0; i < keys.length; i++) {
                if (Float.floatToRawIntBits(values[i]) != Float.floatToRawIntBits(other.values[i])
                        || !keys[i].equals(other.keys[i])) {
                    return false;
                }
            }
            return true;
        }

        boolean nearlyEquals(SanitizedWeightMap other) {
            if (this == other) {
                return true;
            }
            if (this.keys.length != other.keys.length) {
                return false;
            }
            for (int i = 0; i < keys.length; i++) {
                if (Math.abs(values[i] - other.values[i]) >= EXPRESSION_WEIGHT_EPSILON
                        || !keys[i].equals(other.keys[i])) {
                    return false;
                }
            }
            return true;
        }

        @Override
        public Set<Entry<String, Float>> entrySet() {
            Set<Entry<String, Float>> es = cachedEntrySet;
            if (es != null) {
                return es;
            }
            es = new AbstractSet<>() {
                @Override
                public int size() {
                    return keys.length;
                }

                @Override
                public Iterator<Entry<String, Float>> iterator() {
                    return new Iterator<>() {
                        private int idx = 0;

                        @Override
                        public boolean hasNext() {
                            return idx < keys.length;
                        }

                        @Override
                        public Entry<String, Float> next() {
                            if (idx >= keys.length) {
                                throw new NoSuchElementException();
                            }
                            int i = idx++;
                            return new SimpleImmutableEntry<>(keys[i], values[i]);
                        }
                    };
                }
            };
            cachedEntrySet = es;
            return es;
        }
    }

    private static Map<String, ExpressionHintRecipe> buildExactHintRecipes(
            Map<String, ExpressionHintRecipe> normalizedMap
    ) {
        Map<String, ExpressionHintRecipe> exact = new HashMap<>(normalizedMap.size() * 2);
        for (Map.Entry<String, ExpressionHintRecipe> e : normalizedMap.entrySet()) {
            exact.put(e.getKey(), e.getValue());
            exact.put(e.getValue().canonicalHint(), e.getValue());
        }
        return Map.copyOf(exact);
    }

    private static Map<String, ExpressionHintRecipe> buildHintRecipes() {
        Map<String, ExpressionHintRecipe> map = new LinkedHashMap<>();
        registerRecipe(map, new ExpressionHintRecipe(
                "Happy", List.of("Happy", "Smile"), 0.95f,
                List.of("Smile"), 0.25f, 0.28f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Smile", HAPPY_CANDIDATES, 0.85f,
                List.of("Happy"), 0.20f, 0.30f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Soft Smile", SOFT_SMILE_CANDIDATES, 0.62f,
                List.of("Happy"), 0.20f, 0.42f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Laugh", LAUGH_CANDIDATES, 1.00f,
                List.of("Happy", "Smile"), 0.35f, 0.22f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Blush", WARM_BLUSH_CANDIDATES, 0.90f,
                List.of("Smile", "Happy"), 0.38f, 0.35f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Heart Eyes", DELIGHTED_CANDIDATES, 1.00f,
                List.of("Smile", "Happy"), 0.42f, 0.26f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Surprised", SURPRISED_CANDIDATES, 0.95f,
                List.of(), 0.0f, 0.16f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Angry", COMBAT_CANDIDATES, 0.95f,
                List.of("Fierce"), 0.30f, 0.18f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Sad", SAD_CANDIDATES, 0.85f,
                List.of("Pout"), 0.25f, 0.45f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Smirk", SMIRK_CANDIDATES, 0.85f,
                List.of("Smile"), 0.20f, 0.26f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Blep", BLEP_CANDIDATES, 0.95f,
                List.of("Smile", "Happy"), 0.25f, 0.22f));
        registerRecipe(map, new ExpressionHintRecipe(
                "OwO", OWO_CANDIDATES, 0.95f,
                List.of("Smile", "Happy"), 0.30f, 0.22f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Sleepy", SLEEPY_CANDIDATES, 0.85f,
                List.of(), 0.0f, 0.55f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Pout", POUT_CANDIDATES, 0.85f,
                List.of("Sad"), 0.30f, 0.32f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Flirty", FLIRTY_CANDIDATES, 0.88f,
                List.of("Smirk", "Smile"), 0.38f, 0.32f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Focused", FOCUSED_CANDIDATES, 0.72f,
                List.of("Determined", "Smirk"), 0.22f, 0.30f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Curious", CURIOUS_CANDIDATES, 0.68f,
                List.of("Surprised", "Smile"), 0.28f, 0.32f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Excited", EXCITED_CANDIDATES, 1.00f,
                List.of("Heart Eyes", "Smile"), 0.40f, 0.20f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Determined", DETERMINED_CANDIDATES, 0.78f,
                List.of("Angry", "Smirk"), 0.30f, 0.24f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Tired", TIRED_CANDIDATES, 0.78f,
                List.of("Sad"), 0.25f, 0.55f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Scared", SCARED_CANDIDATES, 0.90f,
                List.of("Sad"), 0.35f, 0.16f));
        registerRecipe(map, new ExpressionHintRecipe(
                "Wink", WINK_CANDIDATES, 0.90f,
                List.of("Smile", "Happy"), 0.32f, 0.22f));
        return Collections.unmodifiableMap(map);
    }

    private static void registerRecipe(Map<String, ExpressionHintRecipe> map, ExpressionHintRecipe recipe) {
        map.put(normalizeHintKey(recipe.canonicalHint()), recipe);
    }

    private static volatile ExpressionWeightSink expressionWeightSink = null;
    private static volatile boolean bridgeWeightLookupAttempted = false;
    private static volatile Method cachedSetExpressionWeightsMethod = null;

    private static final List<String> IDLE_POSES_DEFAULT =
            List.of("sit_crossed", "stand_relaxed", "sit_floor");
    private static final List<String> IDLE_POSES_GUARD =
            List.of("stand_relaxed", "sit_crossed", "sit_floor");
    private static final List<String> IDLE_POSES_SCOUT =
            List.of("sit_floor", "sit_crossed", "stand_relaxed");

    private static final List<String> PRAISE_PHRASES = List.of(
            "brava", "bravo", "ottimo lavoro", "bel lavoro", "grazie mille", "grazie",
            "fantastica", "fantastico", "sei grande", "adorabile", "ti voglio bene",
            "ti amo", "perfetto", "perfetta", "mitica", "mitico",
            "good job", "great job", "well done", "nice work", "thank you", "thanks",
            "awesome", "amazing", "love you", "you're the best", "you are the best",
            "good girl", "good boy", "cute", "sweet", "proud of you"
    );

    private static final ConcurrentHashMap<UUID, CompanionEmoteState> STATES = new ConcurrentHashMap<>();
    private static final ThreadLocal<Boolean> APPLYING_AUTO_EXPRESSION = ThreadLocal.withInitial(() -> Boolean.FALSE);
    private static final ThreadLocal<Boolean> APPLYING_AUTO_POSE = ThreadLocal.withInitial(() -> Boolean.FALSE);

    public enum Mood {
        NEUTRAL,
        COMBAT,
        SURPRISED,
        SAD,
        DELIGHTED,
        HAPPY
    }

    /**
     * Optional v5 smooth expression crossfade sink (wired to
     * {@code FbxCompanionBridge::setEntityExpressionWeights} on the client, or mocked in unit tests).
     * Returning {@code false} triggers automatic fallback to legacy binary {@code fbxMenu} sync.
     */
    @FunctionalInterface
    public interface ExpressionWeightSink {
        boolean setEntityExpressionWeights(UUID entityId, Map<String, Float> weights, float blendSec);
    }

    /**
     * Smooth expression crossfade plan mapping an active mood, animation {@code expressionHint},
     * or conversational speaking phase to catalog {@code fbxMenu} expression weights in
     * {@code [0.0..1.0]} ready for {@code FbxCompanionBridge.setEntityExpressionWeights}.
     */
    public record ExpressionWeightPlan(
            Map<String, Float> weights,
            float blendSec,
            String primaryExpressionPath,
            String sourceHint
    ) {
        public static final ExpressionWeightPlan NEUTRAL =
                new ExpressionWeightPlan(Map.of(), DEFAULT_EXPRESSION_BLEND_SEC, "", "");

        public ExpressionWeightPlan {
            weights = sanitizeWeightMap(weights);
            blendSec = clampExpressionBlendSec(blendSec);
            primaryExpressionPath = primaryExpressionPath == null ? "" : primaryExpressionPath.trim();
            sourceHint = sourceHint == null ? "" : sourceHint.trim();
        }

        public boolean isNeutral() {
            return weights.isEmpty();
        }
    }

    /**
     * Pure-Java snapshot of a companion's live state for deterministic evaluation and unit testing.
     */
    public record CompanionEmoteSnapshot(
            UUID companionId,
            String role,
            boolean autoEmotes,
            boolean autoIdlePose,
            int idleDelaySec,
            float health,
            float maxHealth,
            boolean inCombat,
            boolean isStayMode,
            boolean isFollowOrActiveMode,
            boolean isMovingOrNavigating,
            boolean hasActiveTask,
            boolean onGround,
            boolean inWater,
            String currentPose,
            boolean poseLock,
            Map<String, Float> currentMenuOverrides,
            boolean speaking,
            float speakingAmplitude,
            String activeExpressionHint
    ) {
        /** Backwards-compatible 17-argument constructor defaulting speech/animation hints to idle. */
        public CompanionEmoteSnapshot(
                UUID companionId,
                String role,
                boolean autoEmotes,
                boolean autoIdlePose,
                int idleDelaySec,
                float health,
                float maxHealth,
                boolean inCombat,
                boolean isStayMode,
                boolean isFollowOrActiveMode,
                boolean isMovingOrNavigating,
                boolean hasActiveTask,
                boolean onGround,
                boolean inWater,
                String currentPose,
                boolean poseLock,
                Map<String, Float> currentMenuOverrides
        ) {
            this(
                    companionId, role, autoEmotes, autoIdlePose, idleDelaySec,
                    health, maxHealth, inCombat, isStayMode, isFollowOrActiveMode,
                    isMovingOrNavigating, hasActiveTask, onGround, inWater,
                    currentPose, poseLock, currentMenuOverrides,
                    false, -1.0f, ""
            );
        }

        public CompanionEmoteSnapshot {
            role = role == null ? CompanionProfile.ROLE_ASSISTANT : role;
            idleDelaySec = clampIdleDelaySec(idleDelaySec);
            currentPose = CompanionProfile.normalizeFbxPose(currentPose);
            currentMenuOverrides = currentMenuOverrides == null ? Map.of() : Map.copyOf(currentMenuOverrides);
            speakingAmplitude = Float.isFinite(speakingAmplitude)
                    ? (speakingAmplitude < 0.0f ? -1.0f : Math.max(0.0f, Math.min(1.0f, speakingAmplitude)))
                    : -1.0f;
            activeExpressionHint = activeExpressionHint == null ? "" : activeExpressionHint.trim();
        }

        public CompanionEmoteSnapshot withSpeaking(boolean isSpeaking, float amplitude) {
            return new CompanionEmoteSnapshot(
                    companionId, role, autoEmotes, autoIdlePose, idleDelaySec,
                    health, maxHealth, inCombat, isStayMode, isFollowOrActiveMode,
                    isMovingOrNavigating, hasActiveTask, onGround, inWater,
                    currentPose, poseLock, currentMenuOverrides,
                    isSpeaking, amplitude, activeExpressionHint
            );
        }

        public CompanionEmoteSnapshot withExpressionHint(String expressionHint) {
            return new CompanionEmoteSnapshot(
                    companionId, role, autoEmotes, autoIdlePose, idleDelaySec,
                    health, maxHealth, inCombat, isStayMode, isFollowOrActiveMode,
                    isMovingOrNavigating, hasActiveTask, onGround, inWater,
                    currentPose, poseLock, currentMenuOverrides,
                    speaking, speakingAmplitude, expressionHint
            );
        }
    }

    /**
     * Pure-Java decision emitted by {@link #evaluate(CompanionEmoteSnapshot, ModelCatalog, long)}.
     *
     * <p>Carries both legacy binary {@code fbxMenu} sync fields ({@code expressionChanged},
     * {@code expressionToClear}, {@code expressionToEnable}) AND smooth v5 expression crossfade
     * weights ({@code weightsChanged}, {@code expressionWeights}, {@code expressionBlendSec})
     * ready for {@code FbxCompanionBridge.setEntityExpressionWeights}.</p>
     */
    public record EmoteDecision(
            Mood resolvedMood,
            boolean expressionChanged,
            String expressionToClear,
            String expressionToEnable,
            boolean poseChanged,
            String targetPose,
            boolean weightsChanged,
            Map<String, Float> expressionWeights,
            float expressionBlendSec
    ) {
        /** Backwards-compatible 6-argument constructor. */
        public EmoteDecision(
                Mood resolvedMood,
                boolean expressionChanged,
                String expressionToClear,
                String expressionToEnable,
                boolean poseChanged,
                String targetPose
        ) {
            this(
                    resolvedMood,
                    expressionChanged,
                    expressionToClear,
                    expressionToEnable,
                    poseChanged,
                    targetPose,
                    false,
                    Map.of(),
                    DEFAULT_EXPRESSION_BLEND_SEC
            );
        }

        public EmoteDecision {
            expressionToClear = expressionToClear == null ? "" : expressionToClear;
            expressionToEnable = expressionToEnable == null ? "" : expressionToEnable;
            expressionWeights = sanitizeWeightMap(expressionWeights);
            expressionBlendSec = clampExpressionBlendSec(expressionBlendSec);
        }

        public static EmoteDecision noOp(Mood mood) {
            return new EmoteDecision(
                    mood, false, "", "", false, null,
                    false, Map.of(), DEFAULT_EXPRESSION_BLEND_SEC
            );
        }
    }

    /**
     * Mutable per-companion runtime tracking state (thread-safe via synchronization per entry).
     */
    private static final class CompanionEmoteState {
        int tickCounter = 0;
        float lastKnownHealth = Float.NaN;
        long lastSeenGiftTimeMs = 0L;

        long combatUntilMs = 0L;
        long damagedUntilMs = 0L;
        long delightedUntilMs = 0L;
        long happyUntilMs = 0L;

        boolean manualLocked = false;
        String manualExpressionPath = "";
        long manualExpiresAtMs = 0L;

        String autoAppliedExpression = "";
        String lastLegacyFbxMenuPath = "";
        String interactionExpressionPath = "";
        String interactionExpressionHint = "";
        Map<String, Float> interactionExpressionWeights = Map.of();
        float interactionExpressionBlendSec = DEFAULT_EXPRESSION_BLEND_SEC;
        long interactionExpressionUntilMs = 0L;
        String closedEyeAnimHint = "";
        long closedEyeAnimStartedAtMs = 0L;
        String externalClosedEyePath = "";
        long externalClosedEyeSeenAtMs = 0L;
        Mood lastMood = Mood.NEUTRAL;

        boolean wasSpeaking = false;
        long speakingStartedAtMs = 0L;
        long speakingEndedAtMs = 0L;
        Map<String, Float> lastSpeakingWeights = Map.of();
        Map<String, Float> lastExpressionWeights = Map.of();
        float lastExpressionBlendSec = DEFAULT_EXPRESSION_BLEND_SEC;

        long stayIdleSinceMs = 0L;
        boolean autoIdlePoseActive = false;
        String autoAppliedPose = "";
        int idlePoseCycle = 0;

        // Dirty-hash cache for synced expression weights JSON so identical payloads never re-serialize
        boolean syncedJsonValid = false;
        long lastSyncedWeightsHash = 0L;
        int lastSyncedBlendMillis = -1;
        String lastSyncedLegacyPath = "";
        Map<String, Float> lastSyncedWeights = Map.of();
        String lastSyncedJson = "";
    }

    private CompanionAutoEmoteController() {
    }

    // -------------------------------------------------------------------------
    // Public Configuration & Helper Utilities
    // -------------------------------------------------------------------------

    public static int clampIdleDelaySec(int raw) {
        if (raw <= 0) {
            return DEFAULT_IDLE_DELAY_SEC;
        }
        return Math.max(MIN_IDLE_DELAY_SEC, Math.min(MAX_IDLE_DELAY_SEC, raw));
    }

    public static float clampExpressionBlendSec(float blendSec) {
        if (!Float.isFinite(blendSec)) {
            return DEFAULT_EXPRESSION_BLEND_SEC;
        }
        float clamped = Math.max(MIN_EXPRESSION_BLEND_SEC, Math.min(MAX_EXPRESSION_BLEND_SEC, blendSec));
        return clamped == -0.0f ? 0.0f : clamped;
    }

    /**
     * Returns {@code true} if {@code pathOrHint} names a closed-eye expression
     * ({@code Soft Smile}, {@code Laugh}, {@code Sleepy}, or {@code Blush}) that must never be
     * picked as a resting/default expression or held indefinitely past
     * {@link #MAX_CLOSED_EYE_EXPRESSION_MS}.
     */
    public static boolean isClosedEyeExpression(String pathOrHint) {
        if (pathOrHint == null || pathOrHint.isBlank()) {
            return false;
        }
        String norm = normalizeHintKey(pathOrHint);
        int slash = norm.lastIndexOf('/');
        String leaf = slash >= 0 ? norm.substring(slash + 1).trim() : norm;
        return leaf.equals("soft smile")
                || leaf.equals("softsmile")
                || leaf.equals("closed eye smile")
                || leaf.contains("closed eye")
                || leaf.equals("laugh")
                || leaf.equals("sleepy")
                || leaf.equals("blush");
    }

    /**
     * Registers an optional v5 smooth expression weight sink (e.g.
     * {@code FbxCompanionBridge::setEntityExpressionWeights} on the client, or a test stub).
     * Passing {@code null} restores default optional reflective bridge lookup with full
     * {@code fbxMenu} fallback.
     */
    public static void setExpressionWeightSink(ExpressionWeightSink sink) {
        expressionWeightSink = sink;
    }

    /**
     * Dispatches smooth expression weights in {@code [0.0..1.0]} over {@code blendSec} seconds to
     * the registered v5 sink or optional client {@code FbxCompanionBridge.setEntityExpressionWeights}.
     *
     * @return {@code true} if v5 smooth expression crossfade accepted the weights, {@code false}
     *         when callers should fall back to legacy binary {@code fbxMenu} sync
     */
    public static boolean pushExpressionWeights(
            UUID companionId,
            Map<String, Float> weights,
            float blendSec
    ) {
        if (companionId == null) {
            return false;
        }
        Map<String, Float> safeWeights = sanitizeWeightMap(weights);
        float safeBlend = clampExpressionBlendSec(blendSec);

        ExpressionWeightSink sink = expressionWeightSink;
        if (sink != null) {
            try {
                return sink.setEntityExpressionWeights(companionId, safeWeights, safeBlend);
            } catch (Throwable ignored) {
                return false;
            }
        }
        if (!isClientDist()) {
            return false;
        }
        Method m = resolveBridgeSetExpressionWeightsMethod();
        if (m == null) {
            return false;
        }
        try {
            return Boolean.TRUE.equals(m.invoke(null, companionId, safeWeights, safeBlend));
        } catch (Throwable ignored) {
            return false;
        }
    }

    /**
     * Encodes smooth expression crossfade weights, {@code blendSec}, and optional server-side
     * legacy {@code fbxMenu} fallback path into a compact JSON string synced via
     * {@link OalgoCompanionEntity#setFbxExpressionWeightsJson(String)} so dedicated servers drive
     * {@code FbxCompanionBridge.setEntityExpressionWeights} on every v5 client while preserving
     * full legacy {@code fbxMenu} fallback on pre-v5 clients.
     *
     * <p>Dirty-hash cached: identical sanitized weight maps, blend durations, and legacy paths
     * return the pre-serialized immutable JSON string in O(1) without re-serializing.
     */
    public static String encodeSyncedExpressionWeightsJson(
            Map<String, Float> weights,
            float blendSec,
            String legacyFallbackPath
    ) {
        float safeBlend = clampExpressionBlendSec(blendSec);
        int blendMillis = Math.round(safeBlend * 1_000.0f);
        String safeLegacy = trimFast(legacyFallbackPath);

        if (weights == null || weights.isEmpty()) {
            if (safeLegacy.isEmpty()) {
                if (blendMillis == 300) {
                    return EMPTY_WEIGHTS_JSON_030;
                }
                if (blendMillis == 500) {
                    return EMPTY_WEIGHTS_JSON_050;
                }
            }
            return encodeFromSanitized(Map.of(), blendMillis, safeLegacy);
        }

        if (weights instanceof SanitizedWeightMap) {
            return encodeFromSanitized(weights, blendMillis, safeLegacy);
        }

        // Zero-alloc steady-state probe via Map.get (avoids entrySet/iterator allocation on Map.of/HashMap)
        CachedWeightJson last = lastEncodedWeightJson;
        if (last != null
                && last.blendMillis() == blendMillis
                && safeLegacy.equals(last.legacyPath())
                && matchesRawWeightsExact(weights, last.sanitizedWeights())) {
            return last.json();
        }

        // Fast zero-alloc cache probe for plain 1- or 2-entry maps (e.g. Map.of / HashMap)
        int sz = weights.size();
        if (sz == 1) {
            Map.Entry<String, Float> e = weights.entrySet().iterator().next();
            String k = e.getKey();
            Float v = e.getValue();
            if (k != null && !k.isBlank() && v != null && Float.isFinite(v)) {
                float rounded = roundWeight(v);
                if (rounded > 0.0f) {
                    String tk = trimFast(k);
                    long wHash = hashSingleWeight(tk, rounded);
                    long payloadHash = mixPayloadHash(wHash, blendMillis, safeLegacy);
                    int slotIdx = ((int) (payloadHash ^ (payloadHash >>> 32))) & WEIGHT_JSON_CACHE_MASK;
                    CachedWeightJson cached = WEIGHT_JSON_CACHE.get(slotIdx);
                    if (cached != null
                            && cached.payloadHash() == payloadHash
                            && cached.blendMillis() == blendMillis
                            && safeLegacy.equals(cached.legacyPath())
                            && cached.sanitizedWeights() instanceof SanitizedWeightMap swm
                            && swm.keyCount() == 1
                            && Float.floatToRawIntBits(swm.valueAt(0)) == Float.floatToRawIntBits(rounded)
                            && swm.keyAt(0).equals(tk)) {
                        lastEncodedWeightJson = cached;
                        return cached.json();
                    }
                    return encodeFromSanitized(SanitizedWeightMap.ofSingle(tk, rounded), blendMillis, safeLegacy);
                }
            }
        } else if (sz == 2) {
            Iterator<Map.Entry<String, Float>> it = weights.entrySet().iterator();
            Map.Entry<String, Float> e1 = it.next();
            Map.Entry<String, Float> e2 = it.next();
            String k1 = e1.getKey();
            Float v1 = e1.getValue();
            String k2 = e2.getKey();
            Float v2 = e2.getValue();
            if (k1 != null && !k1.isBlank() && v1 != null && Float.isFinite(v1)
                    && k2 != null && !k2.isBlank() && v2 != null && Float.isFinite(v2)) {
                float r1 = roundWeight(v1);
                float r2 = roundWeight(v2);
                if (r1 > 0.0f && r2 > 0.0f) {
                    String tk1 = trimFast(k1);
                    String tk2 = trimFast(k2);
                    int cmp = tk1.compareTo(tk2);
                    if (cmp != 0) {
                        String aKey = cmp < 0 ? tk1 : tk2;
                        float aVal = cmp < 0 ? r1 : r2;
                        String bKey = cmp < 0 ? tk2 : tk1;
                        float bVal = cmp < 0 ? r2 : r1;
                        long wHash = hashPairWeights(aKey, aVal, bKey, bVal);
                        long payloadHash = mixPayloadHash(wHash, blendMillis, safeLegacy);
                        int slotIdx = ((int) (payloadHash ^ (payloadHash >>> 32))) & WEIGHT_JSON_CACHE_MASK;
                        CachedWeightJson cached = WEIGHT_JSON_CACHE.get(slotIdx);
                        if (cached != null
                                && cached.payloadHash() == payloadHash
                                && cached.blendMillis() == blendMillis
                                && safeLegacy.equals(cached.legacyPath())
                                && cached.sanitizedWeights() instanceof SanitizedWeightMap swm
                                && swm.keyCount() == 2
                                && Float.floatToRawIntBits(swm.valueAt(0)) == Float.floatToRawIntBits(aVal)
                                && Float.floatToRawIntBits(swm.valueAt(1)) == Float.floatToRawIntBits(bVal)
                                && swm.keyAt(0).equals(aKey)
                                && swm.keyAt(1).equals(bKey)) {
                            lastEncodedWeightJson = cached;
                            return cached.json();
                        }
                        return encodeFromSanitized(
                                new SanitizedWeightMap(new String[]{aKey, bKey}, new float[]{aVal, bVal}),
                                blendMillis, safeLegacy);
                    }
                }
            }
        }

        return encodeFromSanitized(sanitizeWeightMap(weights), blendMillis, safeLegacy);
    }

    private static String encodeFromSanitized(
            Map<String, Float> safeWeights,
            int blendMillis,
            String safeLegacy
    ) {
        if (safeWeights.isEmpty() && safeLegacy.isEmpty()) {
            if (blendMillis == 300) {
                return EMPTY_WEIGHTS_JSON_030;
            }
            if (blendMillis == 500) {
                return EMPTY_WEIGHTS_JSON_050;
            }
        }
        long payloadHash = computeWeightPayloadHash(safeWeights, blendMillis, safeLegacy);
        int slotIdx = ((int) (payloadHash ^ (payloadHash >>> 32))) & WEIGHT_JSON_CACHE_MASK;
        CachedWeightJson cached = WEIGHT_JSON_CACHE.get(slotIdx);
        if (cached != null
                && cached.payloadHash() == payloadHash
                && cached.blendMillis() == blendMillis
                && safeLegacy.equals(cached.legacyPath())
                && weightsExactEqual(safeWeights, cached.sanitizedWeights())) {
            lastEncodedWeightJson = cached;
            return cached.json();
        }
        String json = serializeExpressionWeightsJsonDirect(safeWeights, blendMillis / 1_000.0f, safeLegacy);
        CachedWeightJson entry = new CachedWeightJson(
                payloadHash, blendMillis, safeLegacy, safeWeights, json);
        WEIGHT_JSON_CACHE.set(slotIdx, entry);
        lastEncodedWeightJson = entry;
        return json;
    }

    private static boolean matchesRawWeightsExact(Map<String, Float> raw, Map<String, Float> sanitized) {
        if (!(sanitized instanceof SanitizedWeightMap swm)) {
            return false;
        }
        int n = swm.keyCount();
        if (raw.size() != n) {
            return false;
        }
        for (int i = 0; i < n; i++) {
            Float v = raw.get(swm.keyAt(i));
            if (v == null || !Float.isFinite(v)) {
                return false;
            }
            float rounded = roundWeight(v.floatValue());
            if (Float.floatToRawIntBits(rounded) != Float.floatToRawIntBits(swm.valueAt(i))) {
                return false;
            }
        }
        return true;
    }

    private static String trimFast(String s) {
        if (s == null || s.isEmpty()) {
            return "";
        }
        int len = s.length();
        if (s.charAt(0) > ' ' && s.charAt(len - 1) > ' ') {
            return s;
        }
        return s.trim();
    }

    private static long hashSingleWeight(String k, float v) {
        long h = 0xCBF29CE484222325L;
        h = (h ^ k.length()) * 0x100000001B3L;
        h = (h ^ k.hashCode()) * 0x100000001B3L;
        h = (h ^ Float.floatToRawIntBits(v)) * 0x100000001B3L;
        return h ^ (h >>> 33);
    }

    private static long hashPairWeights(String k1, float v1, String k2, float v2) {
        long h = 0xCBF29CE484222325L;
        h = (h ^ k1.length()) * 0x100000001B3L;
        h = (h ^ k1.hashCode()) * 0x100000001B3L;
        h = (h ^ Float.floatToRawIntBits(v1)) * 0x100000001B3L;
        h = (h ^ k2.length()) * 0x100000001B3L;
        h = (h ^ k2.hashCode()) * 0x100000001B3L;
        h = (h ^ Float.floatToRawIntBits(v2)) * 0x100000001B3L;
        return h ^ (h >>> 33);
    }

    private static long mixPayloadHash(long wHash, int blendMillis, String safeLegacy) {
        long h = wHash;
        h = (h ^ (blendMillis * 0x9E3779B97F4A7C15L)) * 0xBF58476D1CE4E5B9L;
        h = (h ^ safeLegacy.hashCode()) * 0x94D049BB133111EBL;
        return h ^ (h >>> 31);
    }

    /**
     * Computes a deterministic 64-bit dirty hash over sanitized expression weights, blend duration,
     * and legacy fallback path.
     */
    public static long expressionWeightsDirtyHash(
            Map<String, Float> weights,
            float blendSec,
            String legacyFallbackPath
    ) {
        Map<String, Float> safeWeights = sanitizeWeightMap(weights);
        int blendMillis = Math.round(clampExpressionBlendSec(blendSec) * 1_000.0f);
        String safeLegacy = trimFast(legacyFallbackPath);
        return computeWeightPayloadHash(safeWeights, blendMillis, safeLegacy);
    }

    private static long computeWeightPayloadHash(
            Map<String, Float> safeWeights,
            int blendMillis,
            String safeLegacy
    ) {
        long wHash;
        if (safeWeights.isEmpty()) {
            wHash = 0x9E3779B97F4A7C15L;
        } else if (safeWeights instanceof SanitizedWeightMap swm) {
            wHash = swm.contentHash();
        } else {
            wHash = 0xCBF29CE484222325L;
            for (Map.Entry<String, Float> e : safeWeights.entrySet()) {
                wHash = (wHash ^ e.getKey().length()) * 0x100000001B3L;
                wHash = (wHash ^ e.getKey().hashCode()) * 0x100000001B3L;
                wHash = (wHash ^ Float.floatToRawIntBits(e.getValue())) * 0x100000001B3L;
            }
            wHash = wHash ^ (wHash >>> 33);
        }
        return mixPayloadHash(wHash, blendMillis, safeLegacy);
    }

    private static long computeSortedArrayHash(String[] keys, float[] values) {
        long h = 0xCBF29CE484222325L;
        for (int i = 0; i < keys.length; i++) {
            String k = keys[i];
            h = (h ^ k.length()) * 0x100000001B3L;
            h = (h ^ k.hashCode()) * 0x100000001B3L;
            h = (h ^ Float.floatToRawIntBits(values[i])) * 0x100000001B3L;
        }
        return h ^ (h >>> 33);
    }

    private static String serializeExpressionWeightsJsonDirect(
            Map<String, Float> safeWeights,
            float roundedBlend,
            String safeLegacy
    ) {
        int estCap = 40 + safeLegacy.length() + safeWeights.size() * 32;
        StringBuilder sb = new StringBuilder(estCap);
        sb.append("{\"blendSec\":").append(roundedBlend);
        if (!safeLegacy.isEmpty()) {
            sb.append(",\"legacyPath\":");
            appendJsonString(sb, safeLegacy);
        }
        sb.append(",\"weights\":{");
        if (safeWeights instanceof SanitizedWeightMap swm) {
            int n = swm.keyCount();
            for (int i = 0; i < n; i++) {
                if (i > 0) {
                    sb.append(',');
                }
                appendJsonString(sb, swm.keyAt(i));
                sb.append(':').append(swm.valueAt(i));
            }
        } else {
            boolean first = true;
            for (Map.Entry<String, Float> e : safeWeights.entrySet()) {
                if (!first) {
                    sb.append(',');
                }
                first = false;
                appendJsonString(sb, e.getKey());
                sb.append(':').append(e.getValue().floatValue());
            }
        }
        sb.append("}}");
        return sb.toString();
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

    private static void syncExpressionWeightsJsonDirtyChecked(
            OalgoCompanionEntity companion,
            CompanionEmoteState state,
            Map<String, Float> weights,
            float blendSec,
            String legacyFallbackPath
    ) {
        Map<String, Float> safeWeights = sanitizeWeightMap(weights);
        float safeBlend = clampExpressionBlendSec(blendSec);
        int blendMillis = Math.round(safeBlend * 1_000.0f);
        String safeLegacy = legacyFallbackPath == null ? "" : legacyFallbackPath.trim();
        long payloadHash = computeWeightPayloadHash(safeWeights, blendMillis, safeLegacy);

        String jsonToSync;
        synchronized (state) {
            if (state.syncedJsonValid
                    && state.lastSyncedWeightsHash == payloadHash
                    && state.lastSyncedBlendMillis == blendMillis
                    && safeLegacy.equals(state.lastSyncedLegacyPath)
                    && weightsExactEqual(safeWeights, state.lastSyncedWeights)) {
                return;
            }
            jsonToSync = encodeSyncedExpressionWeightsJson(safeWeights, safeBlend, safeLegacy);
            state.syncedJsonValid = true;
            state.lastSyncedWeightsHash = payloadHash;
            state.lastSyncedBlendMillis = blendMillis;
            state.lastSyncedLegacyPath = safeLegacy;
            state.lastSyncedWeights = safeWeights;
            state.lastSyncedJson = jsonToSync;
        }
        companion.setFbxExpressionWeightsJson(jsonToSync);
    }

    private static void clearSyncedExpressionWeightsJsonIfNeeded(
            OalgoCompanionEntity companion,
            CompanionEmoteState state
    ) {
        boolean alreadyCleared;
        synchronized (state) {
            alreadyCleared = state.syncedJsonValid && state.lastSyncedJson.isEmpty();
            if (!alreadyCleared) {
                state.syncedJsonValid = true;
                state.lastSyncedWeightsHash = 0L;
                state.lastSyncedBlendMillis = -1;
                state.lastSyncedLegacyPath = "";
                state.lastSyncedWeights = Map.of();
                state.lastSyncedJson = "";
            }
        }
        if (!alreadyCleared || !companion.getFbxExpressionWeightsJson().isEmpty()) {
            companion.setFbxExpressionWeightsJson("");
        }
    }

    /**
     * Returns the recommended smooth crossfade duration (seconds) for {@code expressionHint}.
     */
    public static float recommendedExpressionBlendSec(String expressionHint) {
        ExpressionHintRecipe recipe = lookupHintRecipe(expressionHint);
        return recipe != null ? recipe.blendSec() : DEFAULT_EXPRESSION_BLEND_SEC;
    }

    /**
     * Resolves an animation or interaction {@code expressionHint} (supporting all 22 canonical
     * hints: {@code Happy}, {@code Smile}, {@code Soft Smile}, {@code Laugh}, {@code Blush},
     * {@code Heart Eyes}, {@code Surprised}, {@code Angry}, {@code Sad}, {@code Smirk},
     * {@code Blep}, {@code OwO}, {@code Sleepy}, {@code Pout}, {@code Flirty}, {@code Focused},
     * {@code Curious}, {@code Excited}, {@code Determined}, {@code Tired}, {@code Scared},
     * {@code Wink} plus fuzzy variants) into a smooth {@code fbxMenu} weight map ready for
     * {@code FbxCompanionBridge.setEntityExpressionWeights}.
     */
    public static ExpressionWeightPlan resolveExpressionWeightsForHint(
            ModelCatalog catalog,
            String expressionHint
    ) {
        if (catalog == null || catalog.isEmpty() || expressionHint == null || expressionHint.isBlank()) {
            return ExpressionWeightPlan.NEUTRAL;
        }
        String trimmed = expressionHint.trim();
        if (isNeutralHintToken(trimmed)) {
            return ExpressionWeightPlan.NEUTRAL;
        }
        ExpressionHintRecipe recipe = lookupHintRecipe(trimmed);
        Optional<CatalogItem> primary = catalog.findExpression(trimmed);
        if (primary.isEmpty() && recipe != null) {
            primary = findFirstExpression(catalog, recipe.primaryCandidates());
        }
        if (primary.isEmpty()) {
            primary = findFirstExpression(catalog, HAPPY_CANDIDATES);
        }
        if (primary.isEmpty()) {
            return ExpressionWeightPlan.NEUTRAL;
        }

        String primaryPath = primary.get().path();
        float primaryWeight = roundWeight(recipe != null ? recipe.primaryWeight() : 0.90f);
        float blendSec = recipe != null ? recipe.blendSec() : DEFAULT_EXPRESSION_BLEND_SEC;
        String canonicalHint = recipe != null ? recipe.canonicalHint() : trimmed;

        Map<String, Float> weights;
        if (recipe != null && recipe.accentWeight() > 0.0f && !recipe.accentCandidates().isEmpty()) {
            Optional<CatalogItem> accent = findFirstExpressionExcluding(
                    catalog, recipe.accentCandidates(), primaryPath);
            if (accent.isPresent()) {
                weights = SanitizedWeightMap.ofPair(
                        primaryPath, primaryWeight,
                        accent.get().path(), roundWeight(recipe.accentWeight()));
            } else {
                weights = SanitizedWeightMap.ofSingle(primaryPath, primaryWeight);
            }
        } else {
            weights = SanitizedWeightMap.ofSingle(primaryPath, primaryWeight);
        }
        return new ExpressionWeightPlan(weights, blendSec, primaryPath, canonicalHint);
    }

    /**
     * Resolves an autonomous {@link Mood} into a smooth {@link ExpressionWeightPlan} whose primary
     * path matches {@link #resolveExpressionForMood(ModelCatalog, Mood)}.
     */
    public static ExpressionWeightPlan resolveMoodExpressionPlan(ModelCatalog catalog, Mood mood) {
        if (catalog == null || catalog.isEmpty() || mood == null || mood == Mood.NEUTRAL) {
            return ExpressionWeightPlan.NEUTRAL;
        }
        Optional<CatalogItem> primary = resolveExpressionForMood(catalog, mood);
        if (primary.isEmpty()) {
            return ExpressionWeightPlan.NEUTRAL;
        }
        String hintName = switch (mood) {
            case COMBAT -> "Angry";
            case SURPRISED -> "Surprised";
            case SAD -> "Sad";
            case DELIGHTED -> "Heart Eyes";
            case HAPPY -> "Smile";
            case NEUTRAL -> "";
        };
        ExpressionHintRecipe recipe = lookupHintRecipe(hintName);
        String primaryPath = primary.get().path();
        float primaryWeight = roundWeight(recipe != null ? recipe.primaryWeight() : 0.90f);
        float blendSec = recipe != null ? recipe.blendSec() : DEFAULT_EXPRESSION_BLEND_SEC;

        Map<String, Float> weights;
        if (recipe != null && recipe.accentWeight() > 0.0f && !recipe.accentCandidates().isEmpty()) {
            Optional<CatalogItem> accent = findFirstExpressionExcluding(
                    catalog, recipe.accentCandidates(), primaryPath);
            if (accent.isPresent()) {
                weights = SanitizedWeightMap.ofPair(
                        primaryPath, primaryWeight,
                        accent.get().path(), roundWeight(recipe.accentWeight()));
            } else {
                weights = SanitizedWeightMap.ofSingle(primaryPath, primaryWeight);
            }
        } else {
            weights = SanitizedWeightMap.ofSingle(primaryPath, primaryWeight);
        }
        return new ExpressionWeightPlan(weights, blendSec, primaryPath, hintName);
    }

    /**
     * Convenience wrapper returning the immutable smooth expression weight map for {@code mood}.
     */
    public static Map<String, Float> resolveExpressionWeightsForMood(ModelCatalog catalog, Mood mood) {
        return resolveMoodExpressionPlan(catalog, mood).weights();
    }

    /**
     * Computes subtle, organic conversational facial expression weights while {@code speaking == true}
     * (gently pulsing warm conversational weights in neutral idle so the face never looks frozen, or
     * subtly breathing active mood/animation weights without overriding urgent negative moods with a
     * smile). Returns {@code basePlan} unchanged when {@code speaking == false}.
     */
    public static ExpressionWeightPlan computeSpeakingExpressionPlan(
            ModelCatalog catalog,
            ExpressionWeightPlan basePlan,
            Mood mood,
            boolean speaking,
            float speakingAmplitude,
            double speakingElapsedSec
    ) {
        ExpressionWeightPlan safeBase = basePlan != null ? basePlan : ExpressionWeightPlan.NEUTRAL;
        if (!speaking || catalog == null || catalog.isEmpty()) {
            return safeBase;
        }
        float amp = resolveEffectiveSpeakingAmplitude(speakingAmplitude);
        double t = Double.isFinite(speakingElapsedSec) ? Math.max(0.0, speakingElapsedSec) : 0.0;

        if (safeBase.isNeutral()) {
            Optional<CatalogItem> warmPrimary = findFirstExpression(catalog, HAPPY_CANDIDATES);
            if (warmPrimary.isEmpty()) {
                return ExpressionWeightPlan.NEUTRAL;
            }
            String primaryPath = warmPrimary.get().path();
            // Dual-frequency organic conversational warmth wave so the companion never holds a frozen stare.
            double phraseWave = 0.5 + 0.5 * Math.sin(t * 1.50 + 0.35);
            double syllableWave = 0.5 + 0.5 * Math.sin(t * 3.25 + 1.15);
            double rhythm = 0.65 * phraseWave + 0.35 * syllableWave;
            float primaryWeight = roundWeight((float) (0.24 + 0.22 * rhythm + 0.16 * amp));

            Map<String, Float> weights;
            Optional<CatalogItem> accent = findFirstExpressionExcluding(
                    catalog, SPEAKING_ACCENT_CANDIDATES, primaryPath);
            if (accent.isPresent()) {
                double accentPhase = 0.5 + 0.5 * Math.sin(t * 0.95 - 0.60);
                float accentWeight = roundWeight((float) ((0.08 + 0.14 * accentPhase) * (0.45 + 0.55 * amp)));
                if (accentWeight >= 0.06f) {
                    weights = SanitizedWeightMap.ofPair(
                            primaryPath, primaryWeight,
                            accent.get().path(), Math.min(0.32f, accentWeight));
                } else {
                    weights = SanitizedWeightMap.ofSingle(primaryPath, primaryWeight);
                }
            } else {
                weights = SanitizedWeightMap.ofSingle(primaryPath, primaryWeight);
            }
            return new ExpressionWeightPlan(weights, SPEAKING_PULSE_BLEND_SEC, primaryPath, "Speaking");
        }

        // Preserve active mood or animation hint while adding subtle organic speech cadence breathing
        // (never injecting a smile over combat, surprised, or sad moods).
        double microWave = Math.sin(t * 2.10 + 0.50);
        float delta = (float) (0.05 * microWave + 0.07 * (amp - 0.35));
        Map<String, Float> baseWeights = safeBase.weights();
        Map<String, Float> modulated;
        if (baseWeights instanceof SanitizedWeightMap swm) {
            int n = swm.keyCount();
            String[] keys = new String[n];
            float[] vals = new float[n];
            int outIdx = 0;
            for (int i = 0; i < n; i++) {
                float baseW = swm.valueAt(i);
                float floor = Math.max(0.18f, baseW * 0.80f);
                float ceil = Math.min(1.0f, baseW + 0.10f);
                float next = roundWeight(Math.max(floor, Math.min(ceil, baseW + delta)));
                if (next > 0.0f) {
                    keys[outIdx] = swm.keyAt(i);
                    vals[outIdx] = next;
                    outIdx++;
                }
            }
            modulated = outIdx == 0 ? Map.of()
                    : new SanitizedWeightMap(
                            outIdx == n ? keys : Arrays.copyOf(keys, outIdx),
                            outIdx == n ? vals : Arrays.copyOf(vals, outIdx));
        } else {
            TreeMap<String, Float> modMap = new TreeMap<>();
            for (Map.Entry<String, Float> entry : baseWeights.entrySet()) {
                float baseW = entry.getValue();
                float floor = Math.max(0.18f, baseW * 0.80f);
                float ceil = Math.min(1.0f, baseW + 0.10f);
                float next = Math.max(floor, Math.min(ceil, baseW + delta));
                modMap.put(entry.getKey(), roundWeight(next));
            }
            modulated = modMap;
        }
        float pulseBlend = Math.max(0.20f, Math.min(0.35f, safeBase.blendSec()));
        return new ExpressionWeightPlan(modulated, pulseBlend, safeBase.primaryExpressionPath(), safeBase.sourceHint());
    }

    /**
     * Detects bilingual Italian/English praise or gratitude phrases suitable for triggering a
     * happy/delighted auto-emote reaction. Zero-allocation ASCII scan.
     */
    public static boolean isPraiseMessage(String text) {
        if (text == null || text.isEmpty()) {
            return false;
        }
        int len = text.length();
        int start = 0;
        while (start < len && text.charAt(start) <= ' ') {
            start++;
        }
        int end = len;
        while (end > start && text.charAt(end - 1) <= ' ') {
            end--;
        }
        if (start >= end) {
            return false;
        }
        for (int i = 0, n = PRAISE_PHRASES.size(); i < n; i++) {
            if (containsIgnoreCaseAscii(text, start, end, PRAISE_PHRASES.get(i))) {
                return true;
            }
        }
        return false;
    }

    /**
     * Generically resolves the best available expression in {@code catalog} for {@code mood}.
     * Returns {@link Optional#empty()} for {@link Mood#NEUTRAL} or if the avatar defines no
     * matching expression.
     */
    public static Optional<CatalogItem> resolveExpressionForMood(ModelCatalog catalog, Mood mood) {
        if (catalog == null || catalog.isEmpty() || mood == null || mood == Mood.NEUTRAL) {
            return Optional.empty();
        }
        List<String> candidates = switch (mood) {
            case COMBAT -> COMBAT_CANDIDATES;
            case SURPRISED -> SURPRISED_CANDIDATES;
            case SAD -> SAD_CANDIDATES;
            case DELIGHTED -> DELIGHTED_CANDIDATES;
            case HAPPY -> HAPPY_CANDIDATES;
            case NEUTRAL -> List.of();
        };
        for (String candidate : candidates) {
            Optional<CatalogItem> found = catalog.findExpression(candidate);
            if (found.isPresent()) {
                return found;
            }
        }
        return Optional.empty();
    }

    /**
     * Generically resolves a preferred expression hint (covering all 22 canonical animation hints:
     * {@code Happy}, {@code Smile}, {@code Soft Smile}, {@code Laugh}, {@code Blush},
     * {@code Heart Eyes}, {@code Surprised}, {@code Angry}, {@code Sad}, {@code Smirk},
     * {@code Blep}, {@code OwO}, {@code Sleepy}, {@code Pout}, {@code Flirty}, {@code Focused},
     * {@code Curious}, {@code Excited}, {@code Determined}, {@code Tired}, {@code Scared},
     * {@code Wink}) against {@code catalog} with warm fallback chains so it adapts cleanly to any
     * installed FBX avatar.
     */
    public static Optional<CatalogItem> resolveExpressionHint(ModelCatalog catalog, String hint) {
        if (catalog == null || catalog.isEmpty() || hint == null || hint.isBlank()) {
            return Optional.empty();
        }
        String trimmed = hint.trim();
        if (isNeutralHintToken(trimmed)) {
            return Optional.empty();
        }
        Optional<CatalogItem> direct = catalog.findExpression(trimmed);
        if (direct.isPresent()) {
            return direct;
        }
        ExpressionHintRecipe recipe = lookupHintRecipe(trimmed);
        if (recipe != null) {
            Optional<CatalogItem> fromRecipe = findFirstExpression(catalog, recipe.primaryCandidates());
            if (fromRecipe.isPresent()) {
                return fromRecipe;
            }
        }
        return findFirstExpression(catalog, HAPPY_CANDIDATES);
    }

    /**
     * Picks a contextual idle GoGoLoco pose ({@code sit_crossed}, {@code stand_relaxed}, or
     * {@code sit_floor}) deterministically based on companion role and idle cycle.
     */
    public static String pickContextualIdlePose(String role, int cycle) {
        String normRole = CompanionProfile.normalizeRole(role);
        List<String> pool = switch (normRole) {
            case CompanionProfile.ROLE_GUARD -> IDLE_POSES_GUARD;
            case CompanionProfile.ROLE_MINER, CompanionProfile.ROLE_BUILDER -> IDLE_POSES_SCOUT;
            default -> IDLE_POSES_DEFAULT;
        };
        return pool.get(Math.floorMod(cycle, pool.size()));
    }

    // -------------------------------------------------------------------------
    // Public Event & Manual Override Notification Hooks
    // -------------------------------------------------------------------------

    /**
     * Records a manual (player or AI) expression override.
     *
     * @param companionId       companion UUID
     * @param canonicalExprPath canonical catalog expression path, or null/blank/"clear"/"none" to unlock
     * @param durationSec       auto-expiry duration in seconds ({@code <= 0} locks indefinitely until cleared)
     */
    public static void notifyManualExpression(UUID companionId, String canonicalExprPath, int durationSec) {
        notifyManualExpression(companionId, canonicalExprPath, durationSec, System.currentTimeMillis());
    }

    public static void notifyManualExpression(
            UUID companionId,
            String canonicalExprPath,
            int durationSec,
            long nowMs
    ) {
        if (companionId == null || Boolean.TRUE.equals(APPLYING_AUTO_EXPRESSION.get())) {
            return;
        }
        String trimmed = canonicalExprPath == null ? "" : canonicalExprPath.trim();
        if (trimmed.isEmpty() || "clear".equalsIgnoreCase(trimmed) || "none".equalsIgnoreCase(trimmed)
                || "off".equalsIgnoreCase(trimmed) || "neutral".equalsIgnoreCase(trimmed)) {
            clearManualExpression(companionId);
            return;
        }
        CompanionEmoteState state = stateOf(companionId);
        synchronized (state) {
            state.manualLocked = true;
            state.manualExpressionPath = trimmed;
            if (isClosedEyeExpression(trimmed)) {
                long requestedMs = durationSec > 0 ? (durationSec * 1_000L) : MAX_CLOSED_EYE_EXPRESSION_MS;
                state.manualExpiresAtMs = nowMs + Math.min(requestedMs, MAX_CLOSED_EYE_EXPRESSION_MS);
            } else {
                state.manualExpiresAtMs = durationSec > 0 ? (nowMs + durationSec * 1_000L) : 0L;
            }
            state.autoAppliedExpression = "";
            state.lastLegacyFbxMenuPath = "";
            state.interactionExpressionPath = "";
            state.interactionExpressionHint = "";
            state.interactionExpressionWeights = Map.of();
            state.interactionExpressionBlendSec = DEFAULT_EXPRESSION_BLEND_SEC;
            state.interactionExpressionUntilMs = 0L;
            state.closedEyeAnimHint = "";
            state.closedEyeAnimStartedAtMs = 0L;
            state.externalClosedEyePath = "";
            state.externalClosedEyeSeenAtMs = 0L;
            state.lastExpressionWeights = Map.of();
            state.lastSpeakingWeights = Map.of();
            state.speakingEndedAtMs = 0L;
            state.syncedJsonValid = false;
        }
    }

    /**
     * Releases any manual expression lock for {@code companionId} and clears tracked auto-expression.
     */
    public static void clearManualExpression(UUID companionId) {
        if (companionId == null || Boolean.TRUE.equals(APPLYING_AUTO_EXPRESSION.get())) {
            return;
        }
        CompanionEmoteState state = STATES.get(companionId);
        if (state == null) {
            return;
        }
        synchronized (state) {
            state.manualLocked = false;
            state.manualExpressionPath = "";
            state.manualExpiresAtMs = 0L;
            state.autoAppliedExpression = "";
            state.lastLegacyFbxMenuPath = "";
            state.interactionExpressionPath = "";
            state.interactionExpressionHint = "";
            state.interactionExpressionWeights = Map.of();
            state.interactionExpressionBlendSec = DEFAULT_EXPRESSION_BLEND_SEC;
            state.interactionExpressionUntilMs = 0L;
            state.closedEyeAnimHint = "";
            state.closedEyeAnimStartedAtMs = 0L;
            state.externalClosedEyePath = "";
            state.externalClosedEyeSeenAtMs = 0L;
            state.lastExpressionWeights = Map.of();
            state.lastSpeakingWeights = Map.of();
            state.speakingEndedAtMs = 0L;
            state.syncedJsonValid = false;
        }
    }

    /**
     * Notifies the controller that a player or AI explicitly changed the companion's GoGoLoco pose,
     * ensuring the auto-idle pose manager never stomps or prematurely stands up a manual pose.
     */
    public static void notifyManualPose(UUID companionId, String pose) {
        if (companionId == null || Boolean.TRUE.equals(APPLYING_AUTO_POSE.get())) {
            return;
        }
        CompanionEmoteState state = stateOf(companionId);
        synchronized (state) {
            state.autoIdlePoseActive = false;
            state.autoAppliedPose = "";
            state.stayIdleSinceMs = 0L;
        }
    }

    public static void notifyDamaged(OalgoCompanionEntity companion) {
        if (companion != null) {
            notifyDamaged(companion.getUUID(), System.currentTimeMillis());
        }
    }

    public static void notifyDamaged(UUID companionId, long nowMs) {
        if (companionId == null) {
            return;
        }
        CompanionEmoteState state = stateOf(companionId);
        synchronized (state) {
            state.damagedUntilMs = Math.max(state.damagedUntilMs, nowMs + DAMAGE_REACTION_MS);
            state.stayIdleSinceMs = 0L;
        }
    }

    public static void notifyCombatAction(OalgoCompanionEntity companion) {
        if (companion != null) {
            notifyCombatAction(companion.getUUID(), System.currentTimeMillis());
        }
    }

    public static void notifyCombatAction(UUID companionId, long nowMs) {
        if (companionId == null) {
            return;
        }
        CompanionEmoteState state = stateOf(companionId);
        synchronized (state) {
            state.combatUntilMs = Math.max(state.combatUntilMs, nowMs + COMBAT_HOLD_MS);
            state.stayIdleSinceMs = 0L;
        }
    }

    public static void notifyHealed(OalgoCompanionEntity companion) {
        if (companion != null) {
            notifyHealed(companion.getUUID(), System.currentTimeMillis());
        }
    }

    public static void notifyHealed(UUID companionId, long nowMs) {
        if (companionId == null) {
            return;
        }
        CompanionEmoteState state = stateOf(companionId);
        synchronized (state) {
            state.happyUntilMs = Math.max(state.happyUntilMs, nowMs + HAPPY_DECAY_MS);
        }
    }

    public static void notifyItemGifted(OalgoCompanionEntity companion) {
        if (companion != null) {
            notifyItemGifted(companion.getUUID(), System.currentTimeMillis());
        }
    }

    public static void notifyItemGifted(UUID companionId, long nowMs) {
        if (companionId == null) {
            return;
        }
        CompanionEmoteState state = stateOf(companionId);
        synchronized (state) {
            state.delightedUntilMs = Math.max(state.delightedUntilMs, nowMs + DELIGHTED_DECAY_MS);
        }
    }

    public static void notifyPraised(OalgoCompanionEntity companion) {
        if (companion != null) {
            notifyPraised(companion.getUUID(), System.currentTimeMillis());
        }
    }

    public static void notifyPraised(UUID companionId, long nowMs) {
        if (companionId == null) {
            return;
        }
        CompanionEmoteState state = stateOf(companionId);
        synchronized (state) {
            state.delightedUntilMs = Math.max(state.delightedUntilMs, nowMs + DELIGHTED_DECAY_MS);
        }
    }

    public static void notifyTaskCompleted(OalgoCompanionEntity companion) {
        if (companion != null) {
            notifyTaskCompleted(companion.getUUID(), System.currentTimeMillis());
        }
    }

    public static void notifyTaskCompleted(UUID companionId, long nowMs) {
        if (companionId == null) {
            return;
        }
        CompanionEmoteState state = stateOf(companionId);
        synchronized (state) {
            state.happyUntilMs = Math.max(state.happyUntilMs, nowMs + HAPPY_DECAY_MS);
        }
    }

    /**
     * Triggers a timed, non-sticky facial expression hint for an interactive animation (such as a
     * hug's {@code Blush}/{@code Heart Eyes}, caress's {@code Soft Smile}, or dance's {@code Happy})
     * without permanently locking manual expressions or stomping player-locked expressions.
     */
    public static boolean triggerInteractionExpression(
            OalgoCompanionEntity companion,
            String expressionHint,
            int durationSec
    ) {
        if (companion == null || companion.level().isClientSide() || !companion.isAlive()) {
            return false;
        }
        if (expressionHint == null || expressionHint.isBlank() || !companion.isAutoEmotes()) {
            return false;
        }
        UUID id = companion.getUUID();
        long nowMs = System.currentTimeMillis();
        if (isManualExpressionLocked(id, nowMs)) {
            return false;
        }
        String modelKey = CompanionAvatarBrainExecutor.resolveEffectiveModel(companion);
        if (modelKey.isEmpty()) {
            return false;
        }
        ModelCatalog catalog = FbxModelCatalogReader.loadCatalog(modelKey);
        ExpressionWeightPlan plan = resolveExpressionWeightsForHint(catalog, expressionHint);
        if (plan.isNeutral() || plan.primaryExpressionPath().isEmpty()) {
            return false;
        }
        String targetPath = plan.primaryExpressionPath();
        String prevToClear = "";
        String staleLegacy = "";
        CompanionEmoteState state = stateOf(id);
        synchronized (state) {
            if (state.manualLocked && (state.manualExpiresAtMs <= 0L || nowMs < state.manualExpiresAtMs)) {
                return false;
            }
            if (hasExternalActiveExpression(catalog, companion.getFbxMenuOverrides(), state.autoAppliedExpression, "")) {
                return false;
            }
            if (!state.autoAppliedExpression.isEmpty() && !state.autoAppliedExpression.equals(targetPath)) {
                prevToClear = state.autoAppliedExpression;
            }
            staleLegacy = state.lastLegacyFbxMenuPath;
            int safeDurSec = Math.max(2, Math.min(300, durationSec > 0 ? durationSec : 4));
            long durationMs = safeDurSec * 1_000L;
            if (isClosedEyeExpression(expressionHint) || isClosedEyeExpression(targetPath)) {
                durationMs = Math.min(durationMs, MAX_CLOSED_EYE_EXPRESSION_MS);
            }
            state.interactionExpressionPath = targetPath;
            state.interactionExpressionHint = expressionHint.trim();
            state.interactionExpressionWeights = plan.weights();
            state.interactionExpressionBlendSec = plan.blendSec();
            state.interactionExpressionUntilMs = nowMs + durationMs;
            state.autoAppliedExpression = targetPath;
            state.lastExpressionWeights = plan.weights();
            state.lastExpressionBlendSec = plan.blendSec();
        }

        boolean v5Applied = pushExpressionWeights(id, plan.weights(), plan.blendSec());
        APPLYING_AUTO_EXPRESSION.set(Boolean.TRUE);
        try {
            if (v5Applied) {
                Map<String, Float> liveOverrides = companion.getFbxMenuOverrides();
                if (!staleLegacy.isEmpty() && liveOverrides.getOrDefault(staleLegacy, 0.0f) > 0.5f) {
                    CompanionAvatarBrainExecutor.setOutfitItem(companion, staleLegacy, 0.0f);
                }
                if (!prevToClear.isEmpty() && !prevToClear.equals(staleLegacy)
                        && liveOverrides.getOrDefault(prevToClear, 0.0f) > 0.5f) {
                    CompanionAvatarBrainExecutor.setOutfitItem(companion, prevToClear, 0.0f);
                }
                synchronized (state) {
                    state.lastLegacyFbxMenuPath = "";
                }
            } else {
                if (!prevToClear.isEmpty()) {
                    CompanionAvatarBrainExecutor.setOutfitItem(companion, prevToClear, 0.0f);
                }
                CompanionAvatarBrainExecutor.setOutfitItem(companion, targetPath, 1.0f);
                synchronized (state) {
                    state.lastLegacyFbxMenuPath = targetPath;
                }
            }
        } finally {
            APPLYING_AUTO_EXPRESSION.set(Boolean.FALSE);
        }
        syncExpressionWeightsJsonDirtyChecked(
                companion, state, plan.weights(), plan.blendSec(), v5Applied ? "" : targetPath);
        return true;
    }

    /**
     * Returns {@code true} if {@code statusText} represents an active guard combat engagement
     * (melee defending, ranged shooting, or shield blocking).
     */
    public static boolean isGuardCombatStatus(String statusText) {
        if (statusText == null || statusText.isEmpty()) {
            return false;
        }
        return statusText.startsWith("Defending")
                || statusText.startsWith("Shooting ")
                || statusText.startsWith("Blocking ");
    }

    /**
     * Releases any temporary hug/caress/dance interaction expression lock so live mood evaluation
     * resumes immediately instead of holding the interaction expression until its timeout.
     */
    public static void clearInteractionExpression(UUID companionId) {
        if (companionId == null) {
            return;
        }
        CompanionEmoteState state = STATES.get(companionId);
        if (state == null) {
            return;
        }
        synchronized (state) {
            state.interactionExpressionPath = "";
            state.interactionExpressionHint = "";
            state.interactionExpressionWeights = Map.of();
            state.interactionExpressionBlendSec = DEFAULT_EXPRESSION_BLEND_SEC;
            state.interactionExpressionUntilMs = 0L;
        }
    }

    /**
     * Immediately releases and clears an active temporary interaction expression on
     * {@code companion} (respecting any manual player expression lock).
     */
    public static void clearInteractionExpression(OalgoCompanionEntity companion) {
        if (companion == null) {
            return;
        }
        UUID id = companion.getUUID();
        CompanionEmoteState state = STATES.get(id);
        if (state == null) {
            return;
        }
        String pathToClear = "";
        boolean shouldClearWeights = false;
        synchronized (state) {
            String prevInteraction = state.interactionExpressionPath;
            state.interactionExpressionPath = "";
            state.interactionExpressionHint = "";
            state.interactionExpressionWeights = Map.of();
            state.interactionExpressionBlendSec = DEFAULT_EXPRESSION_BLEND_SEC;
            state.interactionExpressionUntilMs = 0L;
            if (!prevInteraction.isEmpty() && !state.manualLocked
                    && prevInteraction.equals(state.autoAppliedExpression)) {
                pathToClear = prevInteraction;
                state.autoAppliedExpression = "";
                state.lastExpressionWeights = Map.of();
                state.lastExpressionBlendSec = SPEAKING_SETTLE_BLEND_SEC;
                if (prevInteraction.equals(state.lastLegacyFbxMenuPath)) {
                    state.lastLegacyFbxMenuPath = "";
                }
                shouldClearWeights = true;
            }
        }
        if (shouldClearWeights && !companion.level().isClientSide()) {
            pushExpressionWeights(id, Map.of(), SPEAKING_SETTLE_BLEND_SEC);
            syncExpressionWeightsJsonDirtyChecked(
                    companion, state, Map.of(), SPEAKING_SETTLE_BLEND_SEC, "");
        }
        if (!pathToClear.isEmpty() && !companion.level().isClientSide()) {
            if (companion.getFbxMenuOverrides().getOrDefault(pathToClear, 0.0f) > 0.5f) {
                APPLYING_AUTO_EXPRESSION.set(Boolean.TRUE);
                try {
                    CompanionAvatarBrainExecutor.setOutfitItem(companion, pathToClear, 0.0f);
                } finally {
                    APPLYING_AUTO_EXPRESSION.set(Boolean.FALSE);
                }
            }
        }
    }

    /**
     * Releases any temporary hug/caress/dance interaction expression and pulses a gentle warm
     * {@code Smile} ({@link Mood#HAPPY}) that decays naturally back to neutral.
     */
    public static void notifyWarmReturn(OalgoCompanionEntity companion) {
        if (companion != null) {
            notifyWarmReturn(companion.getUUID(), System.currentTimeMillis());
        }
    }

    public static void notifyWarmReturn(UUID companionId, long nowMs) {
        if (companionId == null) {
            return;
        }
        CompanionEmoteState state = stateOf(companionId);
        synchronized (state) {
            state.interactionExpressionPath = "";
            state.interactionExpressionHint = "";
            state.interactionExpressionWeights = Map.of();
            state.interactionExpressionBlendSec = DEFAULT_EXPRESSION_BLEND_SEC;
            state.interactionExpressionUntilMs = 0L;
            state.happyUntilMs = Math.max(state.happyUntilMs, nowMs + HAPPY_DECAY_MS);
        }
    }

    /**
     * Signals a combat victory so lingering combat anger yields immediately to a warm
     * {@link Mood#HAPPY} victory expression.
     */
    public static void notifyCombatVictory(OalgoCompanionEntity companion) {
        if (companion != null) {
            notifyCombatVictory(companion.getUUID(), System.currentTimeMillis());
        }
    }

    public static void notifyCombatVictory(UUID companionId, long nowMs) {
        if (companionId == null) {
            return;
        }
        CompanionEmoteState state = stateOf(companionId);
        synchronized (state) {
            state.combatUntilMs = 0L;
            state.happyUntilMs = Math.max(state.happyUntilMs, nowMs + HAPPY_DECAY_MS);
        }
    }

    public static boolean isManualExpressionLocked(UUID companionId) {
        return isManualExpressionLocked(companionId, System.currentTimeMillis());
    }

    public static boolean isManualExpressionLocked(UUID companionId, long nowMs) {
        if (companionId == null) {
            return false;
        }
        CompanionEmoteState state = STATES.get(companionId);
        if (state == null) {
            return false;
        }
        synchronized (state) {
            if (!state.manualLocked) {
                return false;
            }
            return state.manualExpiresAtMs <= 0L || nowMs < state.manualExpiresAtMs;
        }
    }

    /**
     * Returns the currently active expression path (manual if locked, otherwise auto-applied), or
     * {@code ""} when neutral.
     */
    public static String getActiveExpression(UUID companionId) {
        if (companionId == null) {
            return "";
        }
        CompanionEmoteState state = STATES.get(companionId);
        if (state == null) {
            return "";
        }
        synchronized (state) {
            if (state.manualLocked && !state.manualExpressionPath.isEmpty()) {
                return state.manualExpressionPath;
            }
            return state.autoAppliedExpression;
        }
    }

    /**
     * Returns an immutable snapshot of the currently active smooth expression weights in
     * {@code [0.0..1.0]} for {@code companionId}, or an empty map when neutral/manual-locked.
     */
    public static Map<String, Float> getActiveExpressionWeights(UUID companionId) {
        if (companionId == null) {
            return Map.of();
        }
        CompanionEmoteState state = STATES.get(companionId);
        if (state == null) {
            return Map.of();
        }
        synchronized (state) {
            if (state.manualLocked) {
                return state.manualExpressionPath.isEmpty()
                        ? Map.of()
                        : Map.of(state.manualExpressionPath, 1.0f);
            }
            return state.lastExpressionWeights;
        }
    }

    /**
     * Returns the last resolved smooth expression crossfade duration (seconds) for {@code companionId}.
     */
    public static float getActiveExpressionBlendSec(UUID companionId) {
        if (companionId == null) {
            return DEFAULT_EXPRESSION_BLEND_SEC;
        }
        CompanionEmoteState state = STATES.get(companionId);
        if (state == null) {
            return DEFAULT_EXPRESSION_BLEND_SEC;
        }
        synchronized (state) {
            return state.lastExpressionBlendSec;
        }
    }

    public static boolean isAutoIdlePoseActive(UUID companionId) {
        if (companionId == null) {
            return false;
        }
        CompanionEmoteState state = STATES.get(companionId);
        if (state == null) {
            return false;
        }
        synchronized (state) {
            return state.autoIdlePoseActive;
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
    // Live Entity Tick Entry Point
    // -------------------------------------------------------------------------

    /**
     * Server-side tick entry point invoked from {@code CompanionGoals.tickCompanion}.
     * Throttled to {@link #TICK_INTERVAL_TICKS} ticks per companion for negligible TPS overhead.
     */
    public static void tick(OalgoCompanionEntity companion) {
        if (companion == null || companion.level().isClientSide() || !companion.isAlive()) {
            return;
        }
        // Keep server-side animation transitions, social alignment, and micro-life triggers in sync
        // (idempotent per server tick via gameTime deduplication).
        CompanionAnimationController.tick(companion);

        UUID id = companion.getUUID();
        CompanionEmoteState state = stateOf(id);
        long nowMs = System.currentTimeMillis();

        synchronized (state) {
            // Observe health deltas every tick so quick damage/heal events are never missed.
            float hp = companion.getHealth();
            if (!Float.isNaN(state.lastKnownHealth)) {
                if (hp < state.lastKnownHealth - 0.01f) {
                    state.damagedUntilMs = Math.max(state.damagedUntilMs, nowMs + DAMAGE_REACTION_MS);
                    state.stayIdleSinceMs = 0L;
                } else if (hp > state.lastKnownHealth + 0.5f) {
                    state.happyUntilMs = Math.max(state.happyUntilMs, nowMs + HAPPY_DECAY_MS);
                }
            }
            state.lastKnownHealth = hp;

            long giftTs = companion.getLastGiftTimeMs();
            if (giftTs > state.lastSeenGiftTimeMs) {
                state.lastSeenGiftTimeMs = giftTs;
                state.delightedUntilMs = Math.max(state.delightedUntilMs, nowMs + DELIGHTED_DECAY_MS);
            }

            if (++state.tickCounter < TICK_INTERVAL_TICKS) {
                return;
            }
            state.tickCounter = 0;
        }

        String modelKey = CompanionAvatarBrainExecutor.resolveEffectiveModel(companion);
        if (modelKey.isEmpty()) {
            clearSyncedExpressionWeightsJsonIfNeeded(companion, state);
            return;
        }

        ModelCatalog catalog = FbxModelCatalogReader.loadCatalog(modelKey);
        CompanionEmoteSnapshot snapshot = captureSnapshot(companion);
        EmoteDecision decision = evaluate(snapshot, catalog, nowMs);

        boolean manualOrExternalLocked;
        String activeLegacyPath;
        synchronized (state) {
            boolean externalManual = !state.manualLocked && hasExternalActiveExpression(
                    catalog, snapshot.currentMenuOverrides(), state.autoAppliedExpression, decision.expressionToClear());
            manualOrExternalLocked = state.manualLocked || externalManual;
            activeLegacyPath = state.lastLegacyFbxMenuPath;
        }

        if (manualOrExternalLocked) {
            clearSyncedExpressionWeightsJsonIfNeeded(companion, state);
        } else if (decision.weightsChanged() || decision.expressionChanged()) {
            boolean v5Applied = pushExpressionWeights(
                    id, decision.expressionWeights(), decision.expressionBlendSec());
            APPLYING_AUTO_EXPRESSION.set(Boolean.TRUE);
            try {
                if (v5Applied) {
                    String staleLegacy;
                    synchronized (state) {
                        staleLegacy = state.lastLegacyFbxMenuPath;
                        state.lastLegacyFbxMenuPath = "";
                        activeLegacyPath = "";
                    }
                    Map<String, Float> liveOverrides = companion.getFbxMenuOverrides();
                    if (!decision.expressionToClear().isEmpty()
                            && liveOverrides.getOrDefault(decision.expressionToClear(), 0.0f) > 0.5f) {
                        CompanionAvatarBrainExecutor.setOutfitItem(companion, decision.expressionToClear(), 0.0f);
                    }
                    if (!staleLegacy.isEmpty() && !staleLegacy.equals(decision.expressionToClear())
                            && liveOverrides.getOrDefault(staleLegacy, 0.0f) > 0.5f) {
                        CompanionAvatarBrainExecutor.setOutfitItem(companion, staleLegacy, 0.0f);
                    }
                } else if (decision.expressionChanged()) {
                    if (!decision.expressionToClear().isEmpty()) {
                        CompanionAvatarBrainExecutor.setOutfitItem(companion, decision.expressionToClear(), 0.0f);
                    }
                    if (!decision.expressionToEnable().isEmpty()) {
                        CompanionAvatarBrainExecutor.setOutfitItem(companion, decision.expressionToEnable(), 1.0f);
                    }
                    synchronized (state) {
                        state.lastLegacyFbxMenuPath = decision.expressionToEnable();
                        activeLegacyPath = state.lastLegacyFbxMenuPath;
                    }
                }
            } finally {
                APPLYING_AUTO_EXPRESSION.set(Boolean.FALSE);
            }
            syncExpressionWeightsJsonDirtyChecked(
                    companion,
                    state,
                    decision.expressionWeights(),
                    decision.expressionBlendSec(),
                    v5Applied ? "" : activeLegacyPath
            );
        }

        if (decision.poseChanged() && decision.targetPose() != null) {
            APPLYING_AUTO_POSE.set(Boolean.TRUE);
            try {
                String poseArg = decision.targetPose().isEmpty() ? "off" : decision.targetPose();
                CompanionAvatarBrainExecutor.setGoGoLoco(
                        companion, poseArg, null, null, null, null);
            } finally {
                APPLYING_AUTO_POSE.set(Boolean.FALSE);
            }
        }
    }

    private static CompanionEmoteSnapshot captureSnapshot(OalgoCompanionEntity companion) {
        UUID id = companion.getUUID();
        CompanionActionExecutor.BehaviorState behavior = CompanionActionExecutor.getBehavior(id);
        CompanionActionExecutor.BehaviorMode mode = behavior != null
                ? behavior.mode : CompanionActionExecutor.BehaviorMode.IDLE;

        LivingEntity target = companion.getTarget();
        boolean guardingThreat = mode == CompanionActionExecutor.BehaviorMode.GUARD
                && isGuardCombatStatus(companion.getStatusText());
        boolean inCombat = (target != null && target.isAlive()) || guardingThreat || companion.isAggressive();

        boolean isStay = mode == CompanionActionExecutor.BehaviorMode.STAY;
        boolean isFollowOrActive = mode == CompanionActionExecutor.BehaviorMode.FOLLOW
                || mode == CompanionActionExecutor.BehaviorMode.GUARD
                || mode == CompanionActionExecutor.BehaviorMode.PATROL;

        boolean navigating = companion.getNavigation() != null && !companion.getNavigation().isDone();
        boolean moving = companion.getDeltaMovement().horizontalDistanceSqr()
                > CompanionProfile.AUTO_STAND_MOVE_SPEED_SQ;
        boolean hasTask = (CompanionTaskQueue.get(companion).hasActiveTask()
                && !CompanionTaskQueue.get(companion).isPaused())
                || CompanionAnimationController.hasActiveAnimation(id);

        GoGoLocoState gogo = CompanionAvatarBrainExecutor.readGoGoLocoState(companion);

        boolean speaking = companion.isSpeaking();
        float speakingAmp = -1.0f;
        if (speaking) {
            CompanionVoiceManager voiceMgr = CompanionVoiceManager.getInstance();
            if (voiceMgr.isSpeaking(id)) {
                speakingAmp = voiceMgr.getSmoothedSpeakingAmplitude(id);
            } else {
                speakingAmp = companion.getVoiceAmplitude();
            }
        }
        String activeAnimHint = CompanionAnimationController.getActiveState(id).expressionHint();

        return new CompanionEmoteSnapshot(
                id,
                companion.getRole(),
                companion.isAutoEmotes(),
                companion.isAutoIdlePose(),
                companion.getIdleDelaySec(),
                companion.getHealth(),
                companion.getMaxHealth(),
                inCombat,
                isStay,
                isFollowOrActive,
                moving || navigating,
                hasTask,
                companion.onGround(),
                companion.isInWater(),
                gogo.pose(),
                gogo.poseLock(),
                companion.getFbxMenuOverrides(),
                speaking,
                speakingAmp,
                activeAnimHint
        );
    }

    // -------------------------------------------------------------------------
    // Pure-Java Core Decision Engine (100% Unit-Testable Without Minecraft)
    // -------------------------------------------------------------------------

    /**
     * Evaluates both autonomous facial expression and contextual idle GoGoLoco pose transitions
     * for {@code snapshot} at timestamp {@code nowMs}.
     */
    public static EmoteDecision evaluate(
            CompanionEmoteSnapshot snapshot,
            ModelCatalog catalog,
            long nowMs
    ) {
        if (snapshot == null || snapshot.companionId() == null) {
            return EmoteDecision.noOp(Mood.NEUTRAL);
        }
        CompanionEmoteState state = stateOf(snapshot.companionId());
        synchronized (state) {
            // --- 1. Expression evaluation (smooth v5 weights + legacy fbxMenu fallback) ---
            boolean exprChanged = false;
            String exprToClear = "";
            String exprToEnable = "";
            boolean weightsChanged = false;
            Map<String, Float> resolvedWeights = state.lastExpressionWeights;
            float resolvedBlendSec = state.lastExpressionBlendSec;

            if (snapshot.inCombat()) {
                state.combatUntilMs = Math.max(state.combatUntilMs, nowMs + COMBAT_HOLD_MS);
            }

            // Check timed manual expression expiry first.
            boolean manualExpiredNow = false;
            if (state.manualLocked && state.manualExpiresAtMs > 0L && nowMs >= state.manualExpiresAtMs) {
                exprToClear = state.manualExpressionPath;
                exprChanged = !exprToClear.isEmpty();
                state.manualLocked = false;
                state.manualExpressionPath = "";
                state.manualExpiresAtMs = 0L;
                manualExpiredNow = true;
            }

            Mood mood = resolveMoodLocked(snapshot, state, nowMs);
            state.lastMood = mood;

            if (!state.manualLocked) {
                Optional<String> externalExprOpt = findExternalActiveExpression(
                        catalog, snapshot.currentMenuOverrides(), state.autoAppliedExpression, exprToClear);
                boolean externalManualExprActive = false;
                if (externalExprOpt.isPresent()) {
                    String extPath = externalExprOpt.get();
                    if (isClosedEyeExpression(extPath)) {
                        if (!extPath.equals(state.externalClosedEyePath)) {
                            state.externalClosedEyePath = extPath;
                            state.externalClosedEyeSeenAtMs = nowMs;
                            externalManualExprActive = true;
                        } else if ((nowMs - state.externalClosedEyeSeenAtMs) < MAX_CLOSED_EYE_EXPRESSION_MS) {
                            externalManualExprActive = true;
                        } else {
                            // Stale or elapsed closed-eye toggle in fbxMenu -> clear cleanly back to open eyes.
                            state.externalClosedEyePath = "";
                            state.externalClosedEyeSeenAtMs = 0L;
                            if (exprToClear.isEmpty()) {
                                exprToClear = extPath;
                            }
                            exprChanged = true;
                            manualExpiredNow = true;
                            externalManualExprActive = false;
                        }
                    } else {
                        state.externalClosedEyePath = "";
                        state.externalClosedEyeSeenAtMs = 0L;
                        externalManualExprActive = true;
                    }
                } else {
                    state.externalClosedEyePath = "";
                    state.externalClosedEyeSeenAtMs = 0L;
                }

                boolean interactionHolding = !state.interactionExpressionPath.isEmpty()
                        && nowMs < state.interactionExpressionUntilMs;
                if (!interactionHolding && !state.interactionExpressionPath.isEmpty()) {
                    state.interactionExpressionPath = "";
                    state.interactionExpressionHint = "";
                    state.interactionExpressionWeights = Map.of();
                    state.interactionExpressionBlendSec = DEFAULT_EXPRESSION_BLEND_SEC;
                    state.interactionExpressionUntilMs = 0L;
                }

                if (!snapshot.autoEmotes()) {
                    // Auto-emotes disabled: clear any previously auto-applied expression once, never add new ones.
                    state.interactionExpressionPath = "";
                    state.interactionExpressionHint = "";
                    state.interactionExpressionWeights = Map.of();
                    state.interactionExpressionBlendSec = DEFAULT_EXPRESSION_BLEND_SEC;
                    state.interactionExpressionUntilMs = 0L;
                    state.closedEyeAnimHint = "";
                    state.closedEyeAnimStartedAtMs = 0L;
                    state.wasSpeaking = false;
                    state.speakingEndedAtMs = 0L;
                    state.lastSpeakingWeights = Map.of();
                    if (!state.autoAppliedExpression.isEmpty()) {
                        exprToClear = state.autoAppliedExpression;
                        exprChanged = true;
                        state.autoAppliedExpression = "";
                    }
                    if (!state.lastExpressionWeights.isEmpty() || manualExpiredNow) {
                        state.lastExpressionWeights = Map.of();
                        state.lastExpressionBlendSec = DEFAULT_EXPRESSION_BLEND_SEC;
                        weightsChanged = true;
                    }
                    resolvedWeights = Map.of();
                    resolvedBlendSec = DEFAULT_EXPRESSION_BLEND_SEC;
                } else if (!externalManualExprActive) {
                    ExpressionWeightPlan basePlan = resolveBaseExpressionPlanLocked(
                            snapshot, catalog, state, mood, interactionHolding, nowMs);
                    ExpressionWeightPlan finalPlan = applySpeakingLifecycleLocked(
                            snapshot, catalog, state, basePlan, mood, nowMs);

                    resolvedWeights = finalPlan.weights();
                    resolvedBlendSec = finalPlan.blendSec();
                    if (!weightsNearlyEqual(state.lastExpressionWeights, resolvedWeights) || manualExpiredNow) {
                        state.lastExpressionWeights = resolvedWeights;
                        state.lastExpressionBlendSec = resolvedBlendSec;
                        weightsChanged = true;
                    }

                    if (!interactionHolding) {
                        String desiredPath = finalPlan.primaryExpressionPath();
                        if (!desiredPath.equals(state.autoAppliedExpression)) {
                            if (!state.autoAppliedExpression.isEmpty()) {
                                exprToClear = state.autoAppliedExpression;
                            }
                            if (!desiredPath.isEmpty()) {
                                exprToEnable = desiredPath;
                            }
                            if (exprToClear.equals(exprToEnable)) {
                                exprToClear = "";
                            }
                            exprChanged = manualExpiredNow || !exprToClear.isEmpty() || !exprToEnable.isEmpty();
                            state.autoAppliedExpression = desiredPath;
                        } else if (manualExpiredNow && !exprToClear.isEmpty()) {
                            exprChanged = true;
                        }
                    }
                }
            }

            // --- 2. Contextual Idle GoGoLoco Pose evaluation ---
            boolean poseChanged = false;
            String targetPose = null;
            String curPose = snapshot.currentPose();

            boolean calmStay = snapshot.isStayMode()
                    && !snapshot.inCombat()
                    && !snapshot.hasActiveTask()
                    && !snapshot.isMovingOrNavigating()
                    && snapshot.onGround()
                    && !snapshot.inWater();

            if (state.autoIdlePoseActive) {
                // If pose was externally changed or cleared, release ownership without stomping.
                if (!curPose.equals(state.autoAppliedPose)) {
                    state.autoIdlePoseActive = false;
                    state.autoAppliedPose = "";
                    if (!calmStay) {
                        state.stayIdleSinceMs = 0L;
                    }
                } else if (!snapshot.autoIdlePose()
                        || snapshot.isFollowOrActiveMode()
                        || snapshot.inCombat()
                        || snapshot.hasActiveTask()
                        || snapshot.isMovingOrNavigating()
                        || snapshot.inWater()) {
                    state.stayIdleSinceMs = 0L;
                    if (!snapshot.poseLock()) {
                        poseChanged = true;
                        targetPose = "";
                        state.autoIdlePoseActive = false;
                        state.autoAppliedPose = "";
                    }
                }
            } else {
                if (snapshot.autoIdlePose() && !snapshot.poseLock() && calmStay && curPose.isEmpty()) {
                    if (state.stayIdleSinceMs == 0L) {
                        state.stayIdleSinceMs = nowMs;
                    }
                    long elapsedMs = nowMs - state.stayIdleSinceMs;
                    long requiredMs = snapshot.idleDelaySec() * 1000L;
                    if (elapsedMs >= requiredMs) {
                        String chosen = pickContextualIdlePose(snapshot.role(), state.idlePoseCycle++);
                        state.autoIdlePoseActive = true;
                        state.autoAppliedPose = chosen;
                        poseChanged = true;
                        targetPose = chosen;
                    }
                } else {
                    state.stayIdleSinceMs = 0L;
                }
            }

            return new EmoteDecision(
                    mood,
                    exprChanged,
                    exprToClear,
                    exprToEnable,
                    poseChanged,
                    targetPose,
                    weightsChanged,
                    resolvedWeights,
                    resolvedBlendSec
            );
        }
    }

    private static ExpressionWeightPlan resolveBaseExpressionPlanLocked(
            CompanionEmoteSnapshot snapshot,
            ModelCatalog catalog,
            CompanionEmoteState state,
            Mood mood,
            boolean interactionHolding,
            long nowMs
    ) {
        if (interactionHolding) {
            if (!state.interactionExpressionWeights.isEmpty()) {
                return new ExpressionWeightPlan(
                        state.interactionExpressionWeights,
                        state.interactionExpressionBlendSec,
                        state.interactionExpressionPath,
                        state.interactionExpressionHint
                );
            }
            if (!state.interactionExpressionHint.isEmpty()) {
                ExpressionWeightPlan resolved = resolveExpressionWeightsForHint(catalog, state.interactionExpressionHint);
                if (!resolved.isNeutral()) {
                    return resolved;
                }
            }
            return new ExpressionWeightPlan(
                    Map.of(state.interactionExpressionPath, 1.0f),
                    DEFAULT_EXPRESSION_BLEND_SEC,
                    state.interactionExpressionPath,
                    state.interactionExpressionHint
            );
        }

        // Urgent combat/acute damage moods take precedence over passive animation expression hints
        // unless the active animation itself carries a combat/alarm hint.
        String animHint = snapshot.activeExpressionHint();
        boolean urgentMood = (mood == Mood.COMBAT || mood == Mood.SURPRISED);
        if (!animHint.isEmpty() && (!urgentMood || isUrgentOrDefensiveHint(animHint))) {
            ExpressionWeightPlan hintPlan = resolveExpressionWeightsForHint(catalog, animHint);
            if (!hintPlan.isNeutral()) {
                boolean closedEye = isClosedEyeExpression(animHint)
                        || isClosedEyeExpression(hintPlan.primaryExpressionPath());
                if (closedEye) {
                    String normHint = normalizeHintKey(animHint);
                    if (!normHint.equals(state.closedEyeAnimHint)) {
                        state.closedEyeAnimHint = normHint;
                        state.closedEyeAnimStartedAtMs = nowMs;
                    }
                    if ((nowMs - state.closedEyeAnimStartedAtMs) >= MAX_CLOSED_EYE_EXPRESSION_MS) {
                        if (mood != Mood.NEUTRAL) {
                            return resolveMoodExpressionPlan(catalog, mood);
                        }
                        if ("sleepy".equals(normHint)) {
                            return ExpressionWeightPlan.NEUTRAL;
                        }
                        return resolveExpressionWeightsForHint(catalog, "Smile");
                    }
                } else {
                    state.closedEyeAnimHint = "";
                    state.closedEyeAnimStartedAtMs = 0L;
                }
                return hintPlan;
            }
        }
        state.closedEyeAnimHint = "";
        state.closedEyeAnimStartedAtMs = 0L;
        return resolveMoodExpressionPlan(catalog, mood);
    }

    private static ExpressionWeightPlan applySpeakingLifecycleLocked(
            CompanionEmoteSnapshot snapshot,
            ModelCatalog catalog,
            CompanionEmoteState state,
            ExpressionWeightPlan basePlan,
            Mood mood,
            long nowMs
    ) {
        if (snapshot.speaking()) {
            if (!state.wasSpeaking) {
                state.wasSpeaking = true;
                state.speakingStartedAtMs = nowMs;
                state.speakingEndedAtMs = 0L;
            }
            double elapsedSec = Math.max(0.0, (nowMs - state.speakingStartedAtMs) / 1000.0);
            ExpressionWeightPlan speakingPlan = computeSpeakingExpressionPlan(
                    catalog, basePlan, mood, true, snapshot.speakingAmplitude(), elapsedSec);
            state.lastSpeakingWeights = speakingPlan.weights();
            return speakingPlan;
        }

        if (state.wasSpeaking) {
            state.wasSpeaking = false;
            state.speakingEndedAtMs = nowMs;
        }

        if (state.speakingEndedAtMs > 0L) {
            long settleElapsedMs = nowMs - state.speakingEndedAtMs;
            if (settleElapsedMs >= 0L && settleElapsedMs < SPEAKING_SETTLE_MS
                    && !state.lastSpeakingWeights.isEmpty()) {
                // Begin easing smoothly on the exact tick speech ends (~10% initial release)
                // and complete C1-smooth settle by SPEAKING_SETTLE_MS.
                float u = Math.min(1.0f, (settleElapsedMs + 160.0f) / (SPEAKING_SETTLE_MS + 160.0f));
                float s = u * u * (3.0f - 2.0f * u);
                Map<String, Float> blended = interpolateWeightMaps(state.lastSpeakingWeights, basePlan.weights(), s);
                String primaryPath = basePlan.primaryExpressionPath();
                if (primaryPath.isEmpty()) {
                    primaryPath = strongestPath(blended);
                }
                return new ExpressionWeightPlan(
                        blended,
                        SPEAKING_SETTLE_BLEND_SEC,
                        primaryPath,
                        basePlan.sourceHint()
                );
            }
            // Settle complete: cleanly return to exact idle/base weights with smooth blendSec.
            state.speakingEndedAtMs = 0L;
            state.lastSpeakingWeights = Map.of();
            return new ExpressionWeightPlan(
                    basePlan.weights(),
                    Math.max(basePlan.blendSec(), SPEAKING_SETTLE_BLEND_SEC),
                    basePlan.primaryExpressionPath(),
                    basePlan.sourceHint()
            );
        }

        return basePlan;
    }

    private static boolean isUrgentOrDefensiveHint(String hint) {
        String k = normalizeHintKey(hint);
        return k.equals("angry") || k.equals("surprised") || k.equals("scared")
                || k.equals("determined") || k.equals("focused");
    }

    private static boolean isNeutralHintToken(String trimmed) {
        String k = normalizeHintKey(trimmed);
        return k.isEmpty() || k.equals("none") || k.equals("off")
                || k.equals("neutral") || k.equals("clear") || k.equals("reset");
    }

    private static String normalizeHintKey(String raw) {
        if (raw == null || raw.isBlank()) {
            return "";
        }
        StringBuilder sb = new StringBuilder(raw.length());
        boolean lastSpace = false;
        for (int i = 0; i < raw.length(); i++) {
            char c = raw.charAt(i);
            if (c == '_' || c == '-' || Character.isWhitespace(c)) {
                if (sb.length() > 0 && !lastSpace) {
                    sb.append(' ');
                    lastSpace = true;
                }
            } else {
                sb.append(Character.toLowerCase(c));
                lastSpace = false;
            }
        }
        int end = sb.length();
        if (end > 0 && sb.charAt(end - 1) == ' ') {
            sb.setLength(end - 1);
        }
        return sb.toString();
    }

    private static ExpressionHintRecipe lookupHintRecipe(String hint) {
        if (hint == null || hint.isEmpty()) {
            return null;
        }
        ExpressionHintRecipe fast = EXACT_HINT_RECIPES.get(hint);
        if (fast != null) {
            return fast;
        }
        String key = normalizeHintKey(hint);
        if (key.isEmpty()) {
            return null;
        }
        ExpressionHintRecipe exact = HINT_RECIPES.get(key);
        if (exact != null) {
            return exact;
        }
        if (key.contains("heart") || key.contains("love") || key.contains("kiss") || key.contains("ador")) {
            return HINT_RECIPES.get("heart eyes");
        }
        if (key.contains("soft")) {
            return HINT_RECIPES.get("soft smile");
        }
        if (key.contains("blush") || key.contains("shy")) {
            return HINT_RECIPES.get("blush");
        }
        if (key.contains("laugh") || key.contains("giggle") || key.contains("chuckle")) {
            return HINT_RECIPES.get("laugh");
        }
        if (key.contains("excit") || key.contains("cheer") || key.contains("ecstat") || key.contains("joy")) {
            return HINT_RECIPES.get("excited");
        }
        if (key.contains("flirt") || key.contains("teas") || key.contains("charm")) {
            return HINT_RECIPES.get("flirty");
        }
        if (key.contains("wink")) {
            return HINT_RECIPES.get("wink");
        }
        if (key.contains("blep") || key.contains("tongue")) {
            return HINT_RECIPES.get("blep");
        }
        if (key.contains("owo") || key.contains("uwu")) {
            return HINT_RECIPES.get("owo");
        }
        if (key.contains("smirk") || key.contains("proud") || key.contains("grin") || key.contains("confident")) {
            return HINT_RECIPES.get("smirk");
        }
        if (key.contains("determin") || key.contains("fierce") || key.contains("ready") || key.contains("battle")) {
            return HINT_RECIPES.get("determined");
        }
        if (key.contains("focus") || key.contains("concentr") || key.contains("aim") || key.contains("serious")) {
            return HINT_RECIPES.get("focused");
        }
        if (key.contains("curious") || key.contains("wonder") || key.contains("think") || key.contains("ponder")) {
            return HINT_RECIPES.get("curious");
        }
        if (key.contains("sleep") || key.contains("yawn") || key.contains("doze") || key.contains("drowsy")) {
            return HINT_RECIPES.get("sleepy");
        }
        if (key.contains("tired") || key.contains("exhaust") || key.contains("fatigue") || key.contains("weary")) {
            return HINT_RECIPES.get("tired");
        }
        if (key.contains("pout") || key.contains("sulk") || key.contains("grumpy")) {
            return HINT_RECIPES.get("pout");
        }
        if (key.contains("scared") || key.contains("fear") || key.contains("afraid") || key.contains("panic")) {
            return HINT_RECIPES.get("scared");
        }
        if (key.contains("surpris") || key.contains("shock") || key.contains("startl") || key.contains("gasp")) {
            return HINT_RECIPES.get("surprised");
        }
        if (key.contains("angry") || key.contains("mad") || key.contains("furious") || key.contains("rage")) {
            return HINT_RECIPES.get("angry");
        }
        if (key.contains("sad") || key.contains("cry") || key.contains("hurt") || key.contains("sorrow")) {
            return HINT_RECIPES.get("sad");
        }
        if (key.contains("happy") || key.contains("glad")) {
            return HINT_RECIPES.get("happy");
        }
        if (key.contains("smile") || key.contains("warm") || key.contains("friendly")
                || key.contains("calm") || key.contains("relax") || key.contains("idle")
                || key.contains("gentle")) {
            return HINT_RECIPES.get("smile");
        }
        return null;
    }

    private static Optional<CatalogItem> findFirstExpression(ModelCatalog catalog, List<String> candidates) {
        if (catalog == null || catalog.isEmpty() || candidates == null) {
            return Optional.empty();
        }
        for (String candidate : candidates) {
            Optional<CatalogItem> found = catalog.findExpression(candidate);
            if (found.isPresent()) {
                return found;
            }
        }
        return Optional.empty();
    }

    private static Optional<CatalogItem> findFirstExpressionExcluding(
            ModelCatalog catalog,
            List<String> candidates,
            String excludedPath
    ) {
        if (catalog == null || catalog.isEmpty() || candidates == null) {
            return Optional.empty();
        }
        for (String candidate : candidates) {
            Optional<CatalogItem> found = catalog.findExpression(candidate);
            if (found.isPresent() && !found.get().path().equals(excludedPath)) {
                return found;
            }
        }
        return Optional.empty();
    }

    private static float resolveEffectiveSpeakingAmplitude(float rawAmplitude) {
        if (!Float.isFinite(rawAmplitude) || rawAmplitude < 0.0f) {
            // Synthetic conversational baseline when live audio RMS envelope is unavailable.
            return 0.35f;
        }
        return Math.max(0.0f, Math.min(1.0f, rawAmplitude));
    }

    private static Map<String, Float> interpolateWeightMaps(
            Map<String, Float> from,
            Map<String, Float> to,
            float progress
    ) {
        float t = Math.max(0.0f, Math.min(1.0f, progress));
        boolean fromEmpty = (from == null || from.isEmpty());
        boolean toEmpty = (to == null || to.isEmpty());
        if (fromEmpty && toEmpty) {
            return Map.of();
        }
        // Zero-TreeSet fast path when settling from speaking weights back to empty idle
        if (toEmpty && from instanceof SanitizedWeightMap swm) {
            int n = swm.keyCount();
            float oneMinusT = 1.0f - t;
            String[] keys = new String[n];
            float[] vals = new float[n];
            int outIdx = 0;
            for (int i = 0; i < n; i++) {
                float v = roundWeight(swm.valueAt(i) * oneMinusT);
                if (v >= 0.01f) {
                    keys[outIdx] = swm.keyAt(i);
                    vals[outIdx] = v;
                    outIdx++;
                }
            }
            return outIdx == 0 ? Map.of()
                    : new SanitizedWeightMap(
                            outIdx == n ? keys : Arrays.copyOf(keys, outIdx),
                            outIdx == n ? vals : Arrays.copyOf(vals, outIdx));
        }
        // Merge-join fast path when both maps are already sorted SanitizedWeightMaps
        if (from instanceof SanitizedWeightMap fa && to instanceof SanitizedWeightMap tb) {
            int na = fa.keyCount();
            int nb = tb.keyCount();
            String[] keys = new String[na + nb];
            float[] vals = new float[na + nb];
            int ia = 0;
            int ib = 0;
            int outIdx = 0;
            while (ia < na || ib < nb) {
                String key;
                float a;
                float b;
                if (ia < na && ib < nb) {
                    int cmp = fa.keyAt(ia).compareTo(tb.keyAt(ib));
                    if (cmp == 0) {
                        key = fa.keyAt(ia);
                        a = fa.valueAt(ia++);
                        b = tb.valueAt(ib++);
                    } else if (cmp < 0) {
                        key = fa.keyAt(ia);
                        a = fa.valueAt(ia++);
                        b = 0.0f;
                    } else {
                        key = tb.keyAt(ib);
                        a = 0.0f;
                        b = tb.valueAt(ib++);
                    }
                } else if (ia < na) {
                    key = fa.keyAt(ia);
                    a = fa.valueAt(ia++);
                    b = 0.0f;
                } else {
                    key = tb.keyAt(ib);
                    a = 0.0f;
                    b = tb.valueAt(ib++);
                }
                float v = roundWeight(a + (b - a) * t);
                if (v >= 0.01f || b >= 0.01f) {
                    keys[outIdx] = key;
                    vals[outIdx] = v;
                    outIdx++;
                }
            }
            return outIdx == 0 ? Map.of()
                    : new SanitizedWeightMap(
                            outIdx == keys.length ? keys : Arrays.copyOf(keys, outIdx),
                            outIdx == vals.length ? vals : Arrays.copyOf(vals, outIdx));
        }
        TreeSet<String> keys = new TreeSet<>();
        if (from != null) {
            keys.addAll(from.keySet());
        }
        if (to != null) {
            keys.addAll(to.keySet());
        }
        if (keys.isEmpty()) {
            return Map.of();
        }
        TreeMap<String, Float> out = new TreeMap<>();
        for (String key : keys) {
            float a = (from != null && from.containsKey(key)) ? from.get(key) : 0.0f;
            float b = (to != null && to.containsKey(key)) ? to.get(key) : 0.0f;
            float v = roundWeight(a + (b - a) * t);
            if (v >= 0.01f || b >= 0.01f) {
                out.put(key, v);
            }
        }
        return out.isEmpty() ? Map.of() : sanitizeWeightMap(out);
    }

    private static String strongestPath(Map<String, Float> weights) {
        if (weights == null || weights.isEmpty()) {
            return "";
        }
        if (weights instanceof SanitizedWeightMap swm) {
            String bestKey = "";
            float bestVal = -1.0f;
            for (int i = 0, n = swm.keyCount(); i < n; i++) {
                float v = swm.valueAt(i);
                if (v > bestVal) {
                    bestVal = v;
                    bestKey = swm.keyAt(i);
                }
            }
            return bestKey;
        }
        String bestKey = "";
        float bestVal = -1.0f;
        for (Map.Entry<String, Float> e : weights.entrySet()) {
            if (e.getValue() != null && e.getValue() > bestVal) {
                bestVal = e.getValue();
                bestKey = e.getKey();
            }
        }
        return bestKey;
    }

    private static boolean weightsNearlyEqual(Map<String, Float> a, Map<String, Float> b) {
        if (a == b) {
            return true;
        }
        if (a instanceof SanitizedWeightMap sa && b instanceof SanitizedWeightMap sb) {
            return sa.nearlyEquals(sb);
        }
        Map<String, Float> left = a == null ? Map.of() : a;
        Map<String, Float> right = b == null ? Map.of() : b;
        if (left.size() != right.size()) {
            return false;
        }
        for (Map.Entry<String, Float> e : left.entrySet()) {
            Float other = right.get(e.getKey());
            if (other == null || Math.abs(e.getValue() - other) >= EXPRESSION_WEIGHT_EPSILON) {
                return false;
            }
        }
        return true;
    }

    private static boolean weightsExactEqual(Map<String, Float> a, Map<String, Float> b) {
        if (a == b) {
            return true;
        }
        if (a instanceof SanitizedWeightMap sa && b instanceof SanitizedWeightMap sb) {
            return sa.exactEquals(sb);
        }
        Map<String, Float> left = a == null ? Map.of() : a;
        Map<String, Float> right = b == null ? Map.of() : b;
        if (left.size() != right.size()) {
            return false;
        }
        for (Map.Entry<String, Float> e : left.entrySet()) {
            Float other = right.get(e.getKey());
            if (other == null || Float.floatToRawIntBits(e.getValue()) != Float.floatToRawIntBits(other)) {
                return false;
            }
        }
        return true;
    }

    private static Map<String, Float> sanitizeWeightMap(Map<String, Float> raw) {
        if (raw == null || raw.isEmpty()) {
            return Map.of();
        }
        if (raw instanceof SanitizedWeightMap) {
            return raw;
        }
        int sz = raw.size();
        if (sz == 1) {
            Map.Entry<String, Float> e = raw.entrySet().iterator().next();
            String k = e.getKey();
            Float v = e.getValue();
            if (k == null || k.isBlank() || v == null || !Float.isFinite(v)) {
                return Map.of();
            }
            float clamped = roundWeight(v);
            return clamped > 0.0f ? SanitizedWeightMap.ofSingle(k.trim(), clamped) : Map.of();
        }
        if (sz == 2) {
            Iterator<Map.Entry<String, Float>> it = raw.entrySet().iterator();
            Map.Entry<String, Float> e1 = it.next();
            Map.Entry<String, Float> e2 = it.next();
            String k1 = e1.getKey();
            Float v1 = e1.getValue();
            String k2 = e2.getKey();
            Float v2 = e2.getValue();
            float c1 = (k1 != null && !k1.isBlank() && v1 != null && Float.isFinite(v1)) ? roundWeight(v1) : 0.0f;
            float c2 = (k2 != null && !k2.isBlank() && v2 != null && Float.isFinite(v2)) ? roundWeight(v2) : 0.0f;
            return SanitizedWeightMap.ofPair(
                    c1 > 0.0f ? k1.trim() : "", c1,
                    c2 > 0.0f ? k2.trim() : "", c2);
        }
        TreeMap<String, Float> out = new TreeMap<>();
        for (Map.Entry<String, Float> e : raw.entrySet()) {
            String k = e.getKey();
            Float v = e.getValue();
            if (k == null || k.isBlank() || v == null || !Float.isFinite(v)) {
                continue;
            }
            float clamped = roundWeight(v);
            if (clamped > 0.0f) {
                out.put(k.trim(), clamped);
            }
        }
        if (out.isEmpty()) {
            return Map.of();
        }
        int n = out.size();
        String[] keys = new String[n];
        float[] vals = new float[n];
        int i = 0;
        for (Map.Entry<String, Float> e : out.entrySet()) {
            keys[i] = e.getKey();
            vals[i] = e.getValue();
            i++;
        }
        return new SanitizedWeightMap(keys, vals);
    }

    private static boolean containsIgnoreCaseAscii(String haystack, int hStart, int hEnd, String lowerNeedle) {
        int nLen = lowerNeedle.length();
        if (nLen == 0) {
            return true;
        }
        int limit = hEnd - nLen;
        if (limit < hStart) {
            return false;
        }
        char first = lowerNeedle.charAt(0);
        char firstUpper = (first >= 'a' && first <= 'z') ? (char) (first - 32) : first;
        for (int i = hStart; i <= limit; i++) {
            char c = haystack.charAt(i);
            if (c == first || c == firstUpper) {
                int j = 1;
                while (j < nLen) {
                    char hc = haystack.charAt(i + j);
                    char nc = lowerNeedle.charAt(j);
                    if (hc != nc && (hc < 'A' || hc > 'Z' || (char) (hc + 32) != nc)) {
                        break;
                    }
                    j++;
                }
                if (j == nLen) {
                    return true;
                }
            }
        }
        return false;
    }

    private static float roundWeight(float value) {
        if (!Float.isFinite(value) || value <= 0.0f) {
            return 0.0f;
        }
        float clamped = Math.min(1.0f, value);
        float rounded = Math.round(clamped * 1_000.0f) / 1_000.0f;
        return rounded == -0.0f ? 0.0f : rounded;
    }

    private static boolean isClientDist() {
        try {
            return FMLEnvironment.getDist().isClient();
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static Method resolveBridgeSetExpressionWeightsMethod() {
        if (bridgeWeightLookupAttempted) {
            return cachedSetExpressionWeightsMethod;
        }
        bridgeWeightLookupAttempted = true;
        try {
            Class<?> cls = Class.forName(FBX_BRIDGE_CLASS);
            cachedSetExpressionWeightsMethod = cls.getMethod(
                    "setEntityExpressionWeights", UUID.class, Map.class, float.class);
        } catch (Throwable ignored) {
            cachedSetExpressionWeightsMethod = null;
        }
        return cachedSetExpressionWeightsMethod;
    }

    private static Mood resolveMoodLocked(
            CompanionEmoteSnapshot snapshot,
            CompanionEmoteState state,
            long nowMs
    ) {
        if (snapshot.inCombat() || nowMs < state.combatUntilMs) {
            return Mood.COMBAT;
        }
        if (nowMs < state.damagedUntilMs) {
            return Mood.SURPRISED;
        }
        if (snapshot.maxHealth() > 0.0f && (snapshot.health() / snapshot.maxHealth()) < LOW_HEALTH_RATIO) {
            return Mood.SAD;
        }
        if (nowMs < state.delightedUntilMs) {
            return Mood.DELIGHTED;
        }
        if (nowMs < state.happyUntilMs) {
            return Mood.HAPPY;
        }
        return Mood.NEUTRAL;
    }

    /**
     * Returns {@code true} if the companion's live menu overrides contain an active expression
     * toggle that was NOT applied by this controller (e.g. toggled manually via radial wheel),
     * excluding {@code autoAppliedExpression} and any expression currently being cleared.
     */
    private static boolean hasExternalActiveExpression(
            ModelCatalog catalog,
            Map<String, Float> overrides,
            String autoAppliedExpression,
            String clearingExpression
    ) {
        return findExternalActiveExpression(catalog, overrides, autoAppliedExpression, clearingExpression).isPresent();
    }

    private static Optional<String> findExternalActiveExpression(
            ModelCatalog catalog,
            Map<String, Float> overrides,
            String autoAppliedExpression,
            String clearingExpression
    ) {
        if (catalog == null || catalog.isEmpty() || overrides == null || overrides.isEmpty()) {
            return Optional.empty();
        }
        String closedEyeCandidate = null;
        for (CatalogItem expr : catalog.expressions()) {
            String path = expr.path();
            if (path.equals(autoAppliedExpression) || path.equals(clearingExpression)) {
                continue;
            }
            Float val = overrides.get(path);
            if (val != null && val > 0.5f) {
                if (!isClosedEyeExpression(path)) {
                    return Optional.of(path);
                }
                if (closedEyeCandidate == null) {
                    closedEyeCandidate = path;
                }
            }
        }
        return Optional.ofNullable(closedEyeCandidate);
    }

    private static CompanionEmoteState stateOf(UUID id) {
        return STATES.computeIfAbsent(id, k -> new CompanionEmoteState());
    }
}
