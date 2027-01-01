package com.oalgocraft.mind.companion.ai;

import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.CatalogItem;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.GoGoLocoState;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.ModelCatalog;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.world.entity.LivingEntity;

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
    public static final int TICK_INTERVAL_TICKS = 5;

    private static final List<String> COMBAT_CANDIDATES =
            List.of("Angry", "Fierce", "Sneer", "Squint", "Mad");
    private static final List<String> SURPRISED_CANDIDATES =
            List.of("Surprised", "Wide Eyes", "Shock", "Sad");
    private static final List<String> SAD_CANDIDATES =
            List.of("Sad", "Pout", "Surprised", "Half-Lidded");
    private static final List<String> DELIGHTED_CANDIDATES =
            List.of("Heart Eyes", "Happy", "Smile", "Blush", "Soft Smile");
    private static final List<String> HAPPY_CANDIDATES =
            List.of("Smile", "Happy", "Soft Smile", "Laugh");
    private static final List<String> WARM_BLUSH_CANDIDATES =
            List.of("Blush", "Heart Eyes", "Soft Smile", "Smile", "Happy");
    private static final List<String> SOFT_SMILE_CANDIDATES =
            List.of("Soft Smile", "Smile", "Happy", "Blush");
    private static final List<String> SMIRK_CANDIDATES =
            List.of("Smirk", "Smile", "Happy", "Blep");
    private static final List<String> SLEEPY_CANDIDATES =
            List.of("Sleepy", "Half-Lidded", "Soft Smile", "Sad");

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
            Map<String, Float> currentMenuOverrides
    ) {
        public CompanionEmoteSnapshot {
            role = role == null ? CompanionProfile.ROLE_ASSISTANT : role;
            idleDelaySec = clampIdleDelaySec(idleDelaySec);
            currentPose = CompanionProfile.normalizeFbxPose(currentPose);
            currentMenuOverrides = currentMenuOverrides == null ? Map.of() : Map.copyOf(currentMenuOverrides);
        }
    }

    /**
     * Pure-Java decision emitted by {@link #evaluate(CompanionEmoteSnapshot, ModelCatalog, long)}.
     */
    public record EmoteDecision(
            Mood resolvedMood,
            boolean expressionChanged,
            String expressionToClear,
            String expressionToEnable,
            boolean poseChanged,
            String targetPose
    ) {
        public static EmoteDecision noOp(Mood mood) {
            return new EmoteDecision(mood, false, "", "", false, null);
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
        String interactionExpressionPath = "";
        long interactionExpressionUntilMs = 0L;
        Mood lastMood = Mood.NEUTRAL;

        long stayIdleSinceMs = 0L;
        boolean autoIdlePoseActive = false;
        String autoAppliedPose = "";
        int idlePoseCycle = 0;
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

    /**
     * Detects bilingual Italian/English praise or gratitude phrases suitable for triggering a
     * happy/delighted auto-emote reaction.
     */
    public static boolean isPraiseMessage(String text) {
        if (text == null || text.isBlank()) {
            return false;
        }
        String low = text.toLowerCase(Locale.ROOT).trim();
        for (String phrase : PRAISE_PHRASES) {
            if (low.contains(phrase)) {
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
     * Generically resolves a preferred expression hint (such as {@code "Blush"},
     * {@code "Heart Eyes"}, {@code "Soft Smile"}, {@code "Happy"}, {@code "Smile"},
     * {@code "Smirk"}, {@code "Sleepy"}) against {@code catalog} with warm fallback chains so it
     * adapts cleanly to any installed FBX avatar.
     */
    public static Optional<CatalogItem> resolveExpressionHint(ModelCatalog catalog, String hint) {
        if (catalog == null || catalog.isEmpty() || hint == null || hint.isBlank()) {
            return Optional.empty();
        }
        String trimmed = hint.trim();
        Optional<CatalogItem> direct = catalog.findExpression(trimmed);
        if (direct.isPresent()) {
            return direct;
        }
        String low = trimmed.toLowerCase(Locale.ROOT);
        List<String> fallbacks;
        if (low.contains("blush") || low.contains("shy")) {
            fallbacks = WARM_BLUSH_CANDIDATES;
        } else if (low.contains("heart") || low.contains("love") || low.contains("kiss")) {
            fallbacks = DELIGHTED_CANDIDATES;
        } else if (low.contains("soft")) {
            fallbacks = SOFT_SMILE_CANDIDATES;
        } else if (low.contains("smirk") || low.contains("proud")) {
            fallbacks = SMIRK_CANDIDATES;
        } else if (low.contains("sleep") || low.contains("yawn")) {
            fallbacks = SLEEPY_CANDIDATES;
        } else if (low.contains("angry") || low.contains("fierce")) {
            fallbacks = COMBAT_CANDIDATES;
        } else if (low.contains("sad") || low.contains("cry") || low.contains("pout")) {
            fallbacks = SAD_CANDIDATES;
        } else if (low.contains("surpris") || low.contains("shock") || low.contains("scared")) {
            fallbacks = SURPRISED_CANDIDATES;
        } else {
            fallbacks = HAPPY_CANDIDATES;
        }
        for (String candidate : fallbacks) {
            Optional<CatalogItem> found = catalog.findExpression(candidate);
            if (found.isPresent()) {
                return found;
            }
        }
        return Optional.empty();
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
            state.manualExpiresAtMs = durationSec > 0 ? (nowMs + durationSec * 1000L) : 0L;
            state.autoAppliedExpression = "";
            state.interactionExpressionPath = "";
            state.interactionExpressionUntilMs = 0L;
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
            state.interactionExpressionPath = "";
            state.interactionExpressionUntilMs = 0L;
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
        Optional<CatalogItem> resolved = resolveExpressionHint(catalog, expressionHint);
        if (resolved.isEmpty()) {
            return false;
        }
        String targetPath = resolved.get().path();
        String prevToClear = "";
        CompanionEmoteState state = stateOf(id);
        synchronized (state) {
            if (state.manualLocked && (state.manualExpiresAtMs <= 0L || nowMs < state.manualExpiresAtMs)) {
                return false;
            }
            if (hasExternalActiveExpression(catalog, companion.getFbxMenuOverrides(), state.autoAppliedExpression)) {
                return false;
            }
            if (!state.autoAppliedExpression.isEmpty() && !state.autoAppliedExpression.equals(targetPath)) {
                prevToClear = state.autoAppliedExpression;
            }
            int safeDurSec = Math.max(2, Math.min(300, durationSec > 0 ? durationSec : 4));
            state.interactionExpressionPath = targetPath;
            state.interactionExpressionUntilMs = nowMs + safeDurSec * 1000L;
            state.autoAppliedExpression = targetPath;
        }

        APPLYING_AUTO_EXPRESSION.set(Boolean.TRUE);
        try {
            if (!prevToClear.isEmpty()) {
                CompanionAvatarBrainExecutor.setOutfitItem(companion, prevToClear, 0.0f);
            }
            CompanionAvatarBrainExecutor.setOutfitItem(companion, targetPath, 1.0f);
        } finally {
            APPLYING_AUTO_EXPRESSION.set(Boolean.FALSE);
        }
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
        synchronized (state) {
            String prevInteraction = state.interactionExpressionPath;
            state.interactionExpressionPath = "";
            state.interactionExpressionUntilMs = 0L;
            if (!prevInteraction.isEmpty() && !state.manualLocked
                    && prevInteraction.equals(state.autoAppliedExpression)) {
                pathToClear = prevInteraction;
                state.autoAppliedExpression = "";
            }
        }
        if (!pathToClear.isEmpty() && !companion.level().isClientSide()) {
            APPLYING_AUTO_EXPRESSION.set(Boolean.TRUE);
            try {
                CompanionAvatarBrainExecutor.setOutfitItem(companion, pathToClear, 0.0f);
            } finally {
                APPLYING_AUTO_EXPRESSION.set(Boolean.FALSE);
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
            return;
        }

        ModelCatalog catalog = FbxModelCatalogReader.loadCatalog(modelKey);
        CompanionEmoteSnapshot snapshot = captureSnapshot(companion);
        EmoteDecision decision = evaluate(snapshot, catalog, nowMs);

        if (decision.expressionChanged()) {
            APPLYING_AUTO_EXPRESSION.set(Boolean.TRUE);
            try {
                if (!decision.expressionToClear().isEmpty()) {
                    CompanionAvatarBrainExecutor.setOutfitItem(companion, decision.expressionToClear(), 0.0f);
                }
                if (!decision.expressionToEnable().isEmpty()) {
                    CompanionAvatarBrainExecutor.setOutfitItem(companion, decision.expressionToEnable(), 1.0f);
                }
            } finally {
                APPLYING_AUTO_EXPRESSION.set(Boolean.FALSE);
            }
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
                companion.getFbxMenuOverrides()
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
            // --- 1. Expression evaluation ---
            boolean exprChanged = false;
            String exprToClear = "";
            String exprToEnable = "";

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
                boolean externalManualExprActive = hasExternalActiveExpression(
                        catalog, snapshot.currentMenuOverrides(), state.autoAppliedExpression);

                boolean interactionHolding = !state.interactionExpressionPath.isEmpty()
                        && nowMs < state.interactionExpressionUntilMs;
                if (!interactionHolding && !state.interactionExpressionPath.isEmpty()) {
                    state.interactionExpressionPath = "";
                    state.interactionExpressionUntilMs = 0L;
                }

                if (!snapshot.autoEmotes()) {
                    // Auto-emotes disabled: clear any previously auto-applied expression once, never add new ones.
                    state.interactionExpressionPath = "";
                    state.interactionExpressionUntilMs = 0L;
                    if (!state.autoAppliedExpression.isEmpty()) {
                        exprToClear = state.autoAppliedExpression;
                        exprChanged = true;
                        state.autoAppliedExpression = "";
                    }
                } else if (!externalManualExprActive && !interactionHolding) {
                    Optional<CatalogItem> desired = resolveExpressionForMood(catalog, mood);
                    String desiredPath = desired.map(CatalogItem::path).orElse("");

                    if (!desiredPath.equals(state.autoAppliedExpression)) {
                        if (!state.autoAppliedExpression.isEmpty()) {
                            exprToClear = state.autoAppliedExpression;
                        }
                        if (!desiredPath.isEmpty()) {
                            exprToEnable = desiredPath;
                        }
                        // Avoid redundantly clearing the exact same path we're enabling.
                        if (exprToClear.equals(exprToEnable)) {
                            exprToClear = "";
                        }
                        exprChanged = manualExpiredNow || !exprToClear.isEmpty() || !exprToEnable.isEmpty();
                        state.autoAppliedExpression = desiredPath;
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

            return new EmoteDecision(mood, exprChanged, exprToClear, exprToEnable, poseChanged, targetPose);
        }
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
     * toggle that was NOT applied by this controller (e.g. toggled manually via radial wheel).
     */
    private static boolean hasExternalActiveExpression(
            ModelCatalog catalog,
            Map<String, Float> overrides,
            String autoAppliedExpression
    ) {
        if (catalog == null || catalog.isEmpty() || overrides == null || overrides.isEmpty()) {
            return false;
        }
        for (CatalogItem expr : catalog.expressions()) {
            if (expr.path().equals(autoAppliedExpression)) {
                continue;
            }
            Float val = overrides.get(expr.path());
            if (val != null && val > 0.5f) {
                return true;
            }
        }
        return false;
    }

    private static CompanionEmoteState stateOf(UUID id) {
        return STATES.computeIfAbsent(id, k -> new CompanionEmoteState());
    }
}
