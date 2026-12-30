package com.latexcraft.v2.relic;

/**
 * Pure-Java, allocation-free math and tuning constants for Wave v1.0.65 Boss 7 &amp; Boss 8 Relic
 * Charms ({@link ModBossCharmsV7}).
 */
public final class BossRelicCharmV7Math {

    /** Passive charm tick cadence in ticks (20 ticks = 1.0s). */
    public static final long PASSIVE_TICK_INTERVAL = 20L;

    /** Standard passive effect duration &amp; refresh threshold (3.25s / 1.75s). */
    public static final int STANDARD_BUFF_DURATION_TICKS = 65;
    public static final int STANDARD_BUFF_REFRESH_THRESHOLD_TICKS = 35;

    /** Permanent Haste II amplifier for Matriarch Prism Focus Charm (0 = I, 1 = II). */
    public static final int HASTE_AMPLIFIER = 1;

    /** Liquid-latex swim Speed II amplifier &amp; +65% swim-speed attribute bonus for Behemoth Hadal Gill Charm. */
    public static final int LATEX_SWIM_SPEED_AMPLIFIER = 1;
    public static final double LATEX_SWIM_SPEED_BONUS = 0.65;

    /** Flicker-free Underground Night Vision (> 200t fade line) for Matriarch Prism Focus Charm. */
    public static final int NIGHT_VISION_DURATION_TICKS = 260;
    public static final int NIGHT_VISION_REFRESH_THRESHOLD_TICKS = 220;
    public static final double UNDERGROUND_NIGHT_VISION_MAX_Y = 60.0;
    public static final int UNDERGROUND_SKY_LIGHT_THRESHOLD = 8;

    /**
     * Periodic Absorption shield refresh cadence (240t = 12.0s, an exact multiple of
     * {@link #PASSIVE_TICK_INTERVAL} so zero per-player timer maps are ever required).
     */
    public static final long ABSORPTION_SHIELD_PERIOD_TICKS = 240L;
    public static final int ABSORPTION_SHIELD_DURATION_TICKS = 300;
    public static final int ABSORPTION_SHIELD_REAPPLY_DURATION_THRESHOLD = 260;
    public static final int ABSORPTION_SHIELD_AMPLIFIER = 0;
    public static final float ABSORPTION_SHIELD_HEARTS = 4.0F;

    private BossRelicCharmV7Math() {}

    /** Staggered per-entity 20-tick passive pulse gate. */
    public static boolean shouldTickPassive(long gameTime, int entityId) {
        return Math.floorMod(gameTime + entityId, PASSIVE_TICK_INTERVAL) == 0L;
    }

    /**
     * Stateless 12-second periodic Absorption shield refresh gate aligned with
     * {@link #shouldTickPassive(long, int)}.
     */
    public static boolean shouldRefreshAbsorptionShield(long gameTime, int entityId) {
        return Math.floorMod(gameTime + entityId, ABSORPTION_SHIELD_PERIOD_TICKS) == 0L;
    }

    /**
     * Returns {@code true} when the periodic Absorption I (4.0F / 2 golden hearts) shield should
     * be refreshed or topped up without overriding stronger Golden Apple / Trophy Absorption buffs.
     */
    public static boolean shouldTopUpAbsorptionShield(
            float currentAbsorptionAmount,
            int currentDurationTicks,
            int currentAmplifier
    ) {
        if (currentAmplifier > ABSORPTION_SHIELD_AMPLIFIER) {
            return false;
        }
        if (!Float.isFinite(currentAbsorptionAmount) || currentAbsorptionAmount < ABSORPTION_SHIELD_HEARTS) {
            return true;
        }
        return currentDurationTicks < ABSORPTION_SHIELD_REAPPLY_DURATION_THRESHOLD;
    }

    /**
     * Returns {@code true} when underground Night Vision should activate for Matriarch Prism Focus
     * Charm: underground elevation ({@code y < 60}), dim sky light (caverns/interiors), or inside
     * {@code latexcraft:latex_dimension}.
     */
    public static boolean shouldGrantUndergroundNightVision(
            double playerY,
            int skyLight,
            boolean inLatexDimension
    ) {
        if (inLatexDimension) {
            return true;
        }
        if (Double.isFinite(playerY) && playerY < UNDERGROUND_NIGHT_VISION_MAX_Y) {
            return true;
        }
        return skyLight < UNDERGROUND_SKY_LIGHT_THRESHOLD;
    }

    /** Pure-Java passive effect refresh guard matching V4/V6 boss relic charms. */
    public static boolean shouldRefreshEffect(
            int currentDurationTicks,
            int currentAmplifier,
            int targetAmplifier,
            int refreshThresholdTicks
    ) {
        return BossRelicCharmMath.shouldRefreshEffect(
                currentDurationTicks,
                currentAmplifier,
                targetAmplifier,
                refreshThresholdTicks
        );
    }
}
