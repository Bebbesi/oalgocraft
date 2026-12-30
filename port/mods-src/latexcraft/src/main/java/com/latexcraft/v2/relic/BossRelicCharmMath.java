package com.latexcraft.v2.relic;

/**
 * Pure-Java, allocation-free math and tuning constants for Wave v1.0.62's 4 Boss Relic Charms
 * ({@link ModBossCharmsV4}).
 *
 * <p>Kept strictly free of Minecraft registry bootstrap so JUnit 5 tests can verify tick cadence,
 * effect refresh thresholds, underground ceiling checks, half-health regeneration thresholds, and
 * fall-damage mitigation deterministically without loading Minecraft registries.
 */
public final class BossRelicCharmMath {

    /** Passive charm tick interval in game ticks (20 ticks = 1.0 second). */
    public static final long PASSIVE_TICK_INTERVAL = 20L;

    /** Standard passive buff duration (65 ticks = 3.25s) ensuring zero gap across 20t pulses. */
    public static final int STANDARD_BUFF_DURATION_TICKS = 65;

    /** Refresh threshold for standard buffs (skip allocation when >= 35t remain). */
    public static final int STANDARD_BUFF_REFRESH_THRESHOLD_TICKS = 35;

    /** Underground Y ceiling for {@code broodmother_chitin_sigil} Night Vision (strictly below Y=56). */
    public static final double NIGHT_VISION_MAX_Y = 56.0;

    /**
     * Night Vision duration (260 ticks = 13s, strictly above Minecraft's 200t fade-flash threshold)
     * so underground vision never flickers.
     */
    public static final int NIGHT_VISION_DURATION_TICKS = 260;

    /** Refresh threshold for underground Night Vision (refreshes cleanly above 200t flash line). */
    public static final int NIGHT_VISION_REFRESH_THRESHOLD_TICKS = 220;

    /** Fall damage multiplier for {@code architect_kinetic_capacitor} (-50% fall damage). */
    public static final float ARCHITECT_FALL_DAMAGE_MULTIPLIER = 0.50F;

    /** Extra safe fall distance grace in blocks for {@code architect_kinetic_capacitor}. */
    public static final double ARCHITECT_SAFE_FALL_BONUS_BLOCKS = 2.0;

    /** Health ratio below which {@code seraph_radiant_signet} grants Regeneration I (< 50% HP). */
    public static final float SERAPH_REGEN_HEALTH_RATIO = 0.50F;

    /**
     * Regeneration I duration (105 ticks) paired with a 20-tick refresh threshold so 20t polling
     * hits vanilla's 50-tick heal cadence (d=100, d=50) cleanly without skipping or accelerating
     * heals.
     */
    public static final int SERAPH_REGEN_DURATION_TICKS = 105;

    /** Refresh threshold for {@code seraph_radiant_signet} Regeneration I. */
    public static final int SERAPH_REGEN_REFRESH_THRESHOLD_TICKS = 20;

    private BossRelicCharmMath() {}

    /**
     * Returns {@code true} on the entity's staggered 20-tick passive pulse, distributing work
     * smoothly across players while staying strictly synchronized across all charms held by the
     * same player.
     */
    public static boolean shouldTickPassive(long gameTime, int entityId) {
        return Math.floorMod(gameTime + entityId, PASSIVE_TICK_INTERVAL) == 0L;
    }

    /**
     * Determines whether a passive MobEffect should be applied or refreshed.
     *
     * <p>Never overwrites a stronger active amplifier (e.g. Speed II or Regeneration II from a
     * beacon, potion, or Boss Trophy fanfare), and avoids allocating a new {@code MobEffectInstance}
     * while sufficient duration remains.
     *
     * @param currentDurationTicks remaining ticks on the entity, or {@code < 0} if absent
     * @param currentAmplifier active amplifier (ignored when {@code currentDurationTicks < 0})
     * @param targetAmplifier amplifier granted by the charm
     * @param refreshThresholdTicks minimum remaining duration before refreshing
     */
    public static boolean shouldRefreshEffect(
            int currentDurationTicks,
            int currentAmplifier,
            int targetAmplifier,
            int refreshThresholdTicks
    ) {
        if (currentDurationTicks < 0) {
            return true;
        }
        if (currentAmplifier > targetAmplifier) {
            return false;
        }
        if (currentAmplifier < targetAmplifier) {
            return true;
        }
        return currentDurationTicks < Math.max(1, refreshThresholdTicks);
    }

    /** Returns {@code true} when {@code y} is strictly below {@link #NIGHT_VISION_MAX_Y} (Y=56). */
    public static boolean isBelowNightVisionCeiling(double y) {
        return Double.isFinite(y) && y < NIGHT_VISION_MAX_Y;
    }

    /**
     * Returns {@code true} when the bearer is alive ({@code health > 0}) and strictly below 50% of
     * {@code maxHealth}.
     */
    public static boolean isBelowHalfHealth(float health, float maxHealth) {
        if (!Float.isFinite(health) || !Float.isFinite(maxHealth)) {
            return false;
        }
        return health > 0.0F && maxHealth > 0.0F && health < (maxHealth * SERAPH_REGEN_HEALTH_RATIO);
    }

    /** Subtracts {@link #ARCHITECT_SAFE_FALL_BONUS_BLOCKS} safe fall grace, clamped to {@code >= 0}. */
    public static double computeReducedFallDistance(double rawFallDistance) {
        if (!Double.isFinite(rawFallDistance) || rawFallDistance <= 0.0) {
            return 0.0;
        }
        return Math.max(0.0, rawFallDistance - ARCHITECT_SAFE_FALL_BONUS_BLOCKS);
    }

    /** Applies {@link #ARCHITECT_FALL_DAMAGE_MULTIPLIER} (-50%) to a positive fall multiplier. */
    public static float computeReducedFallMultiplier(float currentMultiplier) {
        if (!Float.isFinite(currentMultiplier) || currentMultiplier <= 0.0F) {
            return 0.0F;
        }
        return currentMultiplier * ARCHITECT_FALL_DAMAGE_MULTIPLIER;
    }

    /** Pure-Java helper returning the reduced fall damage for unit tests. */
    public static float computeReducedFallDamage(float rawFallDamage) {
        if (!Float.isFinite(rawFallDamage) || rawFallDamage <= 0.0F) {
            return 0.0F;
        }
        return rawFallDamage * ARCHITECT_FALL_DAMAGE_MULTIPLIER;
    }
}
