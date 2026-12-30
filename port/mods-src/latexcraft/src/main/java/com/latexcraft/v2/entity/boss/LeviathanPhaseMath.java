package com.latexcraft.v2.entity.boss;

import com.latexcraft.v2.LatexV2Contracts.BossPhase;

/**
 * Pure-Java combat math, phase escalation, add spawn caps, and guaranteed drop ranges
 * for the {@code latex_leviathan} dimensional boss.
 *
 * <p>Contains zero Minecraft class dependencies so unit tests can exercise every formula directly.
 */
public final class LeviathanPhaseMath {

    // -------------------------------------------------------------------------
    // Core Boss Attributes
    // -------------------------------------------------------------------------
    public static final double MAX_HEALTH = 350.0;
    public static final double ARMOR = 10.0;
    public static final double KNOCKBACK_RESISTANCE = 0.85;
    public static final double ATTACK_DAMAGE = 12.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double FOLLOW_RANGE = 42.0;
    public static final int EXPERIENCE_REWARD = 120;

    // -------------------------------------------------------------------------
    // Add Summon Caps & Search Radius
    // -------------------------------------------------------------------------
    public static final int PHASE_2_SUMMON_BATCH = 2;
    public static final int PHASE_2_MAX_ACTIVE_ADDS = 2;
    public static final int PHASE_3_MAX_ACTIVE_ADDS = 4;
    public static final double ADD_CHECK_RADIUS = 24.0;
    public static final double ADD_SPAWN_RING_RADIUS = 4.5;

    // -------------------------------------------------------------------------
    // Phase HP Thresholds & Anti-Stunlock Telegraph Pacing
    // -------------------------------------------------------------------------
    public static final float PHASE_2_THRESHOLD = 0.66f;
    public static final float PHASE_3_THRESHOLD = 0.33f;
    public static final int SLAM_TELEGRAPH_TICKS = 16;
    public static final int GLOBAL_SPECIAL_RECOVERY_TICKS = 28;
    public static final int POST_SNARE_RECOVERY_TICKS = 36;
    public static final int POST_SHOCKWAVE_RECOVERY_TICKS = 32;
    public static final int POST_PHASE_SHIFT_RECOVERY_TICKS = 40;

    // -------------------------------------------------------------------------
    // Guaranteed Death Drops
    // -------------------------------------------------------------------------
    public static final int SEED_DROP_MIN = 2;
    public static final int SEED_DROP_MAX = 4;
    public static final int ORB_DROP_MIN = 4;
    public static final int ORB_DROP_MAX = 8;

    private LeviathanPhaseMath() {}

    /** Returns clamped health fraction in {@code [0.0f, 1.0f]}. */
    public static float computeHealthFraction(double currentHp, double maxHp) {
        if (maxHp <= 0.0 || currentHp <= 0.0) {
            return 0.0f;
        }
        double frac = currentHp / maxHp;
        return (float) Math.max(0.0, Math.min(1.0, frac));
    }

    /** Resolves the boss combat phase for the given current and maximum HP. */
    public static BossPhase phaseForHealth(double currentHp, double maxHp) {
        return BossPhase.fromHealthFraction(computeHealthFraction(currentHp, maxHp));
    }

    /** True strictly when transitioning to a higher (more aggressive) phase index. */
    public static boolean didPhaseEscalate(BossPhase previous, BossPhase next) {
        if (previous == null || next == null) {
            return false;
        }
        return next.index() > previous.index();
    }

    /** Sweeping tentacle slam radius in blocks for the given phase. */
    public static double slamRadius(BossPhase phase) {
        return switch (phase) {
            case PHASE_1_AWAKENED -> 4.75;
            case PHASE_2_SURGE -> 5.75;
            case PHASE_3_ABYSSAL_APEX -> 7.0;
        };
    }

    /** Base damage dealt by a tentacle slam in the given phase. */
    public static float slamDamage(BossPhase phase) {
        return switch (phase) {
            case PHASE_1_AWAKENED -> 12.0f;
            case PHASE_2_SURGE -> 14.5f;
            case PHASE_3_ABYSSAL_APEX -> 17.5f;
        };
    }

    /** Horizontal knockback impulse applied by a tentacle slam. */
    public static double slamKnockback(BossPhase phase) {
        return switch (phase) {
            case PHASE_1_AWAKENED -> 1.25;
            case PHASE_2_SURGE -> 1.60;
            case PHASE_3_ABYSSAL_APEX -> 2.00;
        };
    }

    /** Cooldown in ticks between sweeping tentacle slams (faster in higher phases). */
    public static int slamCooldownTicks(BossPhase phase) {
        return switch (phase) {
            case PHASE_1_AWAKENED -> 80;
            case PHASE_2_SURGE -> 58;
            case PHASE_3_ABYSSAL_APEX -> 38;
        };
    }

    /** Cooldown in ticks between rubber-bound snare bursts (0 = inactive in Phase 1). */
    public static int snareBurstCooldownTicks(BossPhase phase) {
        return switch (phase) {
            case PHASE_1_AWAKENED -> 0;
            case PHASE_2_SURGE -> 140;
            case PHASE_3_ABYSSAL_APEX -> 100;
        };
    }

    /** Radius in blocks of the Phase 2/3 rubber-bound snare burst. */
    public static double snareBurstRadius(BossPhase phase) {
        return switch (phase) {
            case PHASE_1_AWAKENED -> 0.0;
            case PHASE_2_SURGE -> 7.5;
            case PHASE_3_ABYSSAL_APEX -> 9.5;
        };
    }

    /** Duration in ticks of the {@code rubber_bound} effect applied by snare bursts. */
    public static int snareBoundDurationTicks(BossPhase phase) {
        return switch (phase) {
            case PHASE_1_AWAKENED -> 0;
            case PHASE_2_SURGE -> 80;
            case PHASE_3_ABYSSAL_APEX -> 100;
        };
    }

    /** Cooldown in ticks between Phase 3 steel shockwave pulses (0 = inactive in P1/P2). */
    public static int shockwaveCooldownTicks(BossPhase phase) {
        return phase == BossPhase.PHASE_3_ABYSSAL_APEX ? 110 : 0;
    }

    /** Radius in blocks of the Phase 3 steel shockwave pulse. */
    public static double shockwaveRadius(BossPhase phase) {
        return phase == BossPhase.PHASE_3_ABYSSAL_APEX ? 10.0 : 0.0;
    }

    /** Base damage of the Phase 3 steel shockwave pulse. */
    public static float shockwaveDamage(BossPhase phase) {
        return phase == BossPhase.PHASE_3_ABYSSAL_APEX ? 11.0f : 0.0f;
    }

    /** Radius in blocks of Phase 3 dark goo rain hazard. */
    public static double gooRainRadius(BossPhase phase) {
        return phase == BossPhase.PHASE_3_ABYSSAL_APEX ? 9.0 : 0.0;
    }

    /** Cooldown in ticks between Phase 3 dark goo rain ticks. */
    public static int gooRainIntervalTicks(BossPhase phase) {
        return phase == BossPhase.PHASE_3_ABYSSAL_APEX ? 45 : 0;
    }

    /** Maximum number of nearby adds allowed alive simultaneously in the given phase. */
    public static int maxActiveAdds(BossPhase phase) {
        return switch (phase) {
            case PHASE_1_AWAKENED -> 0;
            case PHASE_2_SURGE -> PHASE_2_MAX_ACTIVE_ADDS;
            case PHASE_3_ABYSSAL_APEX -> PHASE_3_MAX_ACTIVE_ADDS;
        };
    }

    /**
     * Computes how many adds to summon right now without exceeding the phase cap or batch size.
     *
     * @param phase active boss phase
     * @param currentlyAliveAdds number of nearby stalker/cultist adds currently alive
     * @return count in {@code [0, PHASE_2_SUMMON_BATCH]}
     */
    public static int addsToSummon(BossPhase phase, int currentlyAliveAdds) {
        int cap = maxActiveAdds(phase);
        int safeAlive = Math.max(0, currentlyAliveAdds);
        int remaining = Math.max(0, cap - safeAlive);
        return Math.min(PHASE_2_SUMMON_BATCH, remaining);
    }

    /**
     * Computes radial falloff damage for AoE slams and shockwaves.
     * Returns full damage at center, scaling smoothly down to 45% at edge, and 0 beyond {@code maxRadius}.
     */
    public static float falloffDamage(float baseDamage, double distance, double maxRadius) {
        if (baseDamage <= 0.0f || maxRadius <= 0.0 || distance > maxRadius) {
            return 0.0f;
        }
        double clampedDist = Math.max(0.0, distance);
        double factor = 1.0 - 0.55 * (clampedDist / maxRadius);
        return (float) (baseDamage * factor);
    }

    /**
     * Maps a uniform random double in {@code [0.0, 1.0)} to the guaranteed {@code latex_tree_seeds}
     * boss drop count in {@code [SEED_DROP_MIN, SEED_DROP_MAX]} ({@code 2..4}).
     */
    public static int computeSeedDropCount(double unitRandom) {
        return mapUnitToInclusiveRange(unitRandom, SEED_DROP_MIN, SEED_DROP_MAX);
    }

    /**
     * Maps a uniform random double in {@code [0.0, 1.0)} to the guaranteed {@code processed_latex_orb}
     * boss drop count in {@code [ORB_DROP_MIN, ORB_DROP_MAX]} ({@code 4..8}).
     */
    public static int computeOrbDropCount(double unitRandom) {
        return mapUnitToInclusiveRange(unitRandom, ORB_DROP_MIN, ORB_DROP_MAX);
    }

    private static int mapUnitToInclusiveRange(double unitRandom, int min, int max) {
        double clamped = Math.max(0.0, Math.min(0.999999999, unitRandom));
        int span = (max - min) + 1;
        return min + (int) Math.floor(clamped * span);
    }
}
