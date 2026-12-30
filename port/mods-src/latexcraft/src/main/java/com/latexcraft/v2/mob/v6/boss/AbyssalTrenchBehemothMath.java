package com.latexcraft.v2.mob.v6.boss;

/**
 * Pure-Java combat balance, 2-phase thresholds, abyssal whirlpool pull physics, ink-pulse radial
 * wave falloff, and hydro-sonic shockwave geometry for Boss 7:
 * {@code latexcraft:abyssal_trench_behemoth}.
 *
 * <p>Kept strictly free of {@code net.minecraft.*} imports so JUnit 5 tests can validate every
 * combat formula and NaN/Infinity guard without bootstrapping Minecraft registries.
 */
public final class AbyssalTrenchBehemothMath {
    public static final String ENTITY_ID = "abyssal_trench_behemoth";
    public static final String TROPHY_ID = "behemoth_abyssal_fang";

    // Hitbox & core Boss 7 combat attributes (#1234 contract)
    public static final float HITBOX_WIDTH = 2.8F;
    public static final float HITBOX_HEIGHT = 2.4F;
    public static final double MAX_HEALTH = 480.0;
    public static final double ARMOR = 13.0;
    public static final double ARMOR_TOUGHNESS = 5.0;
    public static final double KNOCKBACK_RESISTANCE = 0.95;
    public static final double ATTACK_DAMAGE = 14.5;
    public static final double MOVEMENT_SPEED = 0.26;
    public static final double FOLLOW_RANGE = 48.0;
    public static final double PHASE_2_THRESHOLD = 0.50;

    // Ability 1: Abyssal Whirlpool Pull (sustained benthic undertow + inner crush)
    public static final double WHIRLPOOL_RADIUS = 13.5;
    public static final double WHIRLPOOL_INNER_CRUSH_RADIUS = 4.5;
    public static final float WHIRLPOOL_CRUSH_DAMAGE = 5.0F;
    public static final int WHIRLPOOL_DURATION_TICKS = 54;

    // Ability 2: Ink-Pulse Wave (telegraphed radial black-latex shock detonation)
    public static final double INK_PULSE_RADIUS = 9.5;
    public static final float INK_PULSE_BASE_DAMAGE = 13.0F;
    public static final float INK_PULSE_PHASE2_BONUS = 2.5F;
    public static final int INK_PULSE_WINDUP_TICKS = 12;

    // Ability 3: Hadal Sonar Shockwave (360-deg inner pressure core + wide forward sonic cone)
    public static final double SONAR_INNER_RADIUS = 6.0;
    public static final double SONAR_OUTER_RADIUS = 15.0;
    public static final double SONAR_CONE_MIN_DOT = 0.2588; // ~75 deg half-angle (150 deg sonic sweep)
    public static final float SONAR_INNER_DAMAGE = 15.5F;
    public static final float SONAR_OUTER_DAMAGE = 12.5F;
    public static final int SONAR_WINDUP_TICKS = 16;

    // Client + server animation durations
    public static final int JAW_SNAP_ANIM_TICKS = 18;
    public static final int INK_PULSE_ANIM_TICKS = 24;
    public static final int SONAR_ANIM_TICKS = 28;
    public static final int ROAR_ANIM_TICKS = 34;
    public static final int MAX_PARTICLE_BURST = 12;

    private AbyssalTrenchBehemothMath() {}

    public static float computeHealthFraction(float health, float maxHealth) {
        if (!Float.isFinite(health) || !Float.isFinite(maxHealth) || maxHealth <= 0.0F) {
            return 0.0F;
        }
        return Math.clamp(health / maxHealth, 0.0F, 1.0F);
    }

    public static boolean isPhase2ThresholdReached(float healthFraction) {
        return Float.isFinite(healthFraction) && healthFraction < PHASE_2_THRESHOLD;
    }

    /**
     * Computes scalar inward undertow pull speed during the Abyssal Whirlpool Pull.
     * Stronger in Phase 2, smoothly tapered by distance and target knockback resistance.
     */
    public static double computeWhirlpoolPullSpeed(
            double dist,
            double knockbackResistance,
            boolean phase2
    ) {
        if (!Double.isFinite(dist) || dist <= 2.2 || dist > WHIRLPOOL_RADIUS) {
            return 0.0;
        }
        double kb = Math.clamp(Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0, 0.0, 1.0);
        double baseStrength = phase2 ? 0.135 : 0.105;
        double distFactor = 1.0 - (dist / (WHIRLPOOL_RADIUS + 2.5));
        return Math.max(0.0, baseStrength * distFactor * (1.0 - kb * 0.65));
    }

    /**
     * Computes radial falloff damage for the Ink-Pulse Wave across {@code [0, INK_PULSE_RADIUS)}.
     */
    public static float computeInkPulseDamage(double dist, boolean phase2) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist >= INK_PULSE_RADIUS) {
            return 0.0F;
        }
        float base = INK_PULSE_BASE_DAMAGE + (phase2 ? INK_PULSE_PHASE2_BONUS : 0.0F);
        double factor = 1.0 - (dist / INK_PULSE_RADIUS) * 0.50;
        return (float) Math.max(0.0, base * factor);
    }

    /**
     * Returns true if target offset {@code (dx, dz)} lies within the 360-degree inner pressure
     * shell ({@code <= SONAR_INNER_RADIUS}) or the wide forward hydro-sonic cone out to
     * {@code SONAR_OUTER_RADIUS}.
     */
    public static boolean isInSonarShockwave(
            double dx,
            double dz,
            double fwdX,
            double fwdZ
    ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dz)
                || !Double.isFinite(fwdX) || !Double.isFinite(fwdZ)) {
            return false;
        }
        double distSq = dx * dx + dz * dz;
        if (distSq > SONAR_OUTER_RADIUS * SONAR_OUTER_RADIUS) {
            return false;
        }
        if (distSq <= SONAR_INNER_RADIUS * SONAR_INNER_RADIUS) {
            return true;
        }
        double fwdLen = Math.hypot(fwdX, fwdZ);
        if (fwdLen < 1.0E-5) {
            return false;
        }
        double dot = (dx * fwdX + dz * fwdZ) / (Math.sqrt(distSq) * fwdLen);
        return dot >= SONAR_CONE_MIN_DOT;
    }

    /**
     * Computes Hadal Sonar Shockwave resonance damage across inner ({@code <= 6.0}) and outer
     * ({@code 6.0..15.0}) pressure bands.
     */
    public static float computeSonarShockwaveDamage(double dist, boolean phase2) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist >= SONAR_OUTER_RADIUS) {
            return 0.0F;
        }
        float phaseMult = phase2 ? 1.15F : 1.0F;
        if (dist <= SONAR_INNER_RADIUS) {
            double innerFactor = 1.0 - (dist / (SONAR_INNER_RADIUS + 2.0)) * 0.35;
            return (float) Math.max(0.0, SONAR_INNER_DAMAGE * innerFactor * phaseMult);
        }
        double t = (dist - SONAR_INNER_RADIUS) / (SONAR_OUTER_RADIUS - SONAR_INNER_RADIUS);
        double outerFactor = Math.max(0.35, 1.0 - t * 0.60);
        return (float) Math.max(0.0, SONAR_OUTER_DAMAGE * outerFactor * phaseMult);
    }
}
