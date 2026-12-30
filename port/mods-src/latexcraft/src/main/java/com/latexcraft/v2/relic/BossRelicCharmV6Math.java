package com.latexcraft.v2.relic;

/**
 * Pure-Java, allocation-free math and tuning constants for Wave v1.0.64 Boss 5 &amp; Boss 6 Relic
 * Charms ({@link ModBossCharmsV6}).
 */
public final class BossRelicCharmV6Math {

    /** Passive charm tick cadence in ticks (20 ticks = 1.0s). */
    public static final long PASSIVE_TICK_INTERVAL = 20L;

    /** Flicker-free Night Vision duration (> 200t fade line) for Empress Velvet Veil Charm. */
    public static final int NIGHT_VISION_DURATION_TICKS = 260;
    public static final int NIGHT_VISION_REFRESH_THRESHOLD_TICKS = 220;

    /** Sky light threshold below which Empress nocturnal vision activates even at daytime (caves/indoors). */
    public static final int NOCTURNAL_SKY_LIGHT_THRESHOLD = 8;
    public static final long NIGHT_START_DAY_TIME = 12_500L;
    public static final long NIGHT_END_DAY_TIME = 23_500L;

    /** Passive Fire Resistance duration &amp; refresh threshold for Colossus Magma Core Charm. */
    public static final int FIRE_RES_DURATION_TICKS = 65;
    public static final int FIRE_RES_REFRESH_THRESHOLD_TICKS = 35;

    /** 80% knockback resistance -> outgoing knockback multiplied by 0.20F. */
    public static final float COLOSSUS_KNOCKBACK_MULTIPLIER = 0.20F;

    /** Burning melee retaliation parameters for Colossus Magma Core Charm. */
    public static final float RETALIATION_BURN_SECONDS = 4.0F;
    public static final float RETALIATION_FIRE_DAMAGE = 3.5F;

    /** Minimum fall distance (blocks) to emit soft amethyst feather-veil landing particles. */
    public static final double AMETHYST_LANDING_PARTICLE_MIN_FALL = 3.5;

    private BossRelicCharmV6Math() {}

    public static boolean shouldTickPassive(long gameTime, int entityId) {
        return Math.floorMod(gameTime + entityId, PASSIVE_TICK_INTERVAL) == 0L;
    }

    /**
     * Returns {@code true} when nocturnal Night Vision should activate: during night/twilight,
     * under dim sky light (caverns/interiors), or inside {@code latexcraft:latex_dimension}.
     */
    public static boolean shouldGrantNocturnalNightVision(long dayTime, int skyLight, boolean inLatexDimension) {
        if (inLatexDimension) {
            return true;
        }
        if (skyLight < NOCTURNAL_SKY_LIGHT_THRESHOLD) {
            return true;
        }
        long mod = Math.floorMod(dayTime, 24_000L);
        return mod >= NIGHT_START_DAY_TIME && mod <= NIGHT_END_DAY_TIME;
    }

    /** Computes reduced knockback strength under Colossus Magma Core Charm's 80% knockback resistance. */
    public static float computeColossusKnockbackStrength(float rawStrength) {
        if (!Float.isFinite(rawStrength) || rawStrength <= 0.0F) {
            return 0.0F;
        }
        return rawStrength * COLOSSUS_KNOCKBACK_MULTIPLIER;
    }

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
