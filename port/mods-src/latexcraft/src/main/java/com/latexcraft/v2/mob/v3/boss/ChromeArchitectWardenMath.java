package com.latexcraft.v2.mob.v3.boss;

/**
 * Pure-Java combat, phase-transition, and kinematics math for Boss 3:
 * {@code latexcraft:chrome_architect_warden}.
 *
 * <p>Kept strictly free of Minecraft client or registry bootstrap calls so JUnit 5 tests can
 * verify every threshold, damage falloff, beam-sweep cone, and overdrive invariant directly.
 */
public final class ChromeArchitectWardenMath {

    public static final String ENTITY_ID = "chrome_architect_warden";
    public static final String TROPHY_ITEM_ID = "latexcraft:architect_prime_core";

    public static final double MAX_HEALTH = 380.0;
    public static final double ARMOR = 12.0;
    public static final double ARMOR_TOUGHNESS = 4.0;
    public static final double KNOCKBACK_RESISTANCE = 0.90;
    public static final double ATTACK_DAMAGE = 14.0;
    public static final double MOVEMENT_SPEED = 0.27;
    public static final double PHASE2_OVERDRIVE_SPEED_BONUS = 0.08;
    public static final double FOLLOW_RANGE = 48.0;
    public static final double STEP_HEIGHT = 1.5;
    public static final int EXPERIENCE_REWARD = 120;

    public static final float PHASE2_HEALTH_THRESHOLD = 0.50F;

    public static final int PHASE_1_CONTAINMENT = 1;
    public static final int PHASE_2_OVERDRIVE = 2;

    public static final int ATTACK_IDLE = 0;
    public static final int ATTACK_ARC_BEAM = 1;
    public static final int ATTACK_KNOCKBACK_SLAM = 2;
    public static final int ATTACK_OVERLOAD_PULSE = 3;

    public static final int ARC_BEAM_CHARGE_TICKS = 16;
    public static final int ARC_BEAM_SWEEP_TICKS = 18;
    public static final int ARC_BEAM_TOTAL_TICKS = ARC_BEAM_CHARGE_TICKS + ARC_BEAM_SWEEP_TICKS;

    public static final int SLAM_WINDUP_TICKS = 14;
    public static final int SLAM_RECOVERY_TICKS = 10;
    public static final int SLAM_TOTAL_TICKS = SLAM_WINDUP_TICKS + SLAM_RECOVERY_TICKS;

    public static final int OVERLOAD_PULSE_TOTAL_TICKS = 22;

    public static final double ARC_BEAM_RANGE = 22.0;
    public static final double ARC_BEAM_HALF_SWEEP_RAD = Math.toRadians(34.0);
    public static final double ARC_BEAM_HIT_CORRIDOR_RADIUS = 1.75;

    private ChromeArchitectWardenMath() {
    }

    /** Clamped normalized health fraction in {@code [0.0, 1.0]}. */
    public static float computeHealthFraction(float health, float maxHealth) {
        if (!Float.isFinite(health) || !Float.isFinite(maxHealth) || maxHealth <= 0.0F) {
            return 0.0F;
        }
        return Math.clamp(health / maxHealth, 0.0F, 1.0F);
    }

    /** Returns {@code 1} for Phase 1 ({@code >= 50% HP}) and {@code 2} for Phase 2 Overdrive ({@code < 50% HP}). */
    public static int phaseForHealth(float health, float maxHealth) {
        float frac = computeHealthFraction(health, maxHealth);
        return frac < PHASE2_HEALTH_THRESHOLD ? PHASE_2_OVERDRIVE : PHASE_1_CONTAINMENT;
    }

    /** Arc-beam cooldown ticks: faster in Phase 2 Overdrive. */
    public static int arcBeamCooldownTicks(int phase) {
        return phase >= PHASE_2_OVERDRIVE ? 58 : 92;
    }

    /** Knockback slam cooldown ticks: faster in Phase 2 Overdrive. */
    public static int knockbackSlamCooldownTicks(int phase) {
        return phase >= PHASE_2_OVERDRIVE ? 48 : 74;
    }

    /** Phase 2 Overload shockwave pulse cooldown ticks ({@code 0} when inactive in Phase 1). */
    public static int overloadPulseCooldownTicks(int phase) {
        return phase >= PHASE_2_OVERDRIVE ? 72 : 0;
    }

    /** Knockback slam AoE radius in blocks. */
    public static double slamRadius(int phase) {
        return phase >= PHASE_2_OVERDRIVE ? 7.5 : 6.2;
    }

    /** Knockback slam base damage before radial falloff. */
    public static float slamDamage(int phase) {
        return phase >= PHASE_2_OVERDRIVE ? 16.0F : 12.0F;
    }

    /** Overload pulse shockwave radius in blocks. */
    public static double overloadPulseRadius() {
        return 9.2;
    }

    /** Overload pulse shockwave base damage. */
    public static float overloadPulseDamage() {
        return 13.0F;
    }

    /** Arc-beam sweep damage per hit pulse. */
    public static float arcBeamDamage(int phase) {
        return phase >= PHASE_2_OVERDRIVE ? 7.5F : 5.5F;
    }

    /** Smooth radial falloff damage ({@code 0.0F} outside {@code maxRadius}, {@code >= 35%} at rim). */
    public static float falloffDamage(float baseDamage, double distance, double maxRadius) {
        if (!Double.isFinite(distance) || !Double.isFinite(maxRadius) || maxRadius <= 0.0 || distance > maxRadius) {
            return 0.0F;
        }
        double clamped = Math.max(0.0, distance);
        double factor = 1.0 - 0.65 * (clamped / maxRadius);
        return (float) Math.max(0.0, baseDamage * factor);
    }

    /**
     * Sweeping horizontal beam offset angle in radians during the active beam sweep phase
     * ({@code tickInAttack} in {@code [ARC_BEAM_CHARGE_TICKS .. ARC_BEAM_TOTAL_TICKS]}).
     */
    public static double computeBeamSweepOffsetRad(int tickInAttack) {
        if (tickInAttack < ARC_BEAM_CHARGE_TICKS) {
            return -ARC_BEAM_HALF_SWEEP_RAD;
        }
        double t = Math.clamp(
                (double) (tickInAttack - ARC_BEAM_CHARGE_TICKS) / (double) Math.max(1, ARC_BEAM_SWEEP_TICKS - 1),
                0.0,
                1.0);
        return -ARC_BEAM_HALF_SWEEP_RAD + t * (2.0 * ARC_BEAM_HALF_SWEEP_RAD);
    }

    /**
     * Returns whether a target offset {@code (dx, dy, dz)} from the boss muzzle intersects the
     * current sweeping horizontal beam direction {@code (dirX, dirZ)}.
     */
    public static boolean isTargetHitByBeamRay(
            double dx,
            double dy,
            double dz,
            double dirX,
            double dirZ,
            double maxRange,
            double corridorRadius) {
        if (!Double.isFinite(dx) || !Double.isFinite(dy) || !Double.isFinite(dz)
                || !Double.isFinite(dirX) || !Double.isFinite(dirZ)) {
            return false;
        }
        double lenSq = dirX * dirX + dirZ * dirZ;
        if (lenSq < 1.0e-8) {
            return false;
        }
        double invLen = 1.0 / Math.sqrt(lenSq);
        double nx = dirX * invLen;
        double nz = dirZ * invLen;

        double along = dx * nx + dz * nz;
        if (along < 0.25 || along > maxRange) {
            return false;
        }
        double perp = Math.abs(dx * (-nz) + dz * nx);
        return perp <= corridorRadius && Math.abs(dy) <= 2.6;
    }

    /** Normalized attack progress in {@code [0.0, 1.0]} for client animation state. */
    public static float normalizeAttackProgress(int attackState, int attackTick) {
        int duration = switch (attackState) {
            case ATTACK_ARC_BEAM -> ARC_BEAM_TOTAL_TICKS;
            case ATTACK_KNOCKBACK_SLAM -> SLAM_TOTAL_TICKS;
            case ATTACK_OVERLOAD_PULSE -> OVERLOAD_PULSE_TOTAL_TICKS;
            default -> 0;
        };
        if (duration <= 0 || attackTick <= 0) {
            return 0.0F;
        }
        return Math.clamp((float) attackTick / (float) duration, 0.0F, 1.0F);
    }
}
