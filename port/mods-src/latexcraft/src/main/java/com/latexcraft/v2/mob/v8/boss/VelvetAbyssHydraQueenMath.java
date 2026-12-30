package com.latexcraft.v2.mob.v8.boss;

/**
 * Pure-Java combat balance, 2-phase thresholds, Tri-Elemental Goo Breath cone geometry,
 * Constricting Tendril Nova radial falloff/pull physics, and Primordial Tidal Surge twin-ring
 * shockwave math for Boss 10: {@code latexcraft:velvet_abyss_hydra_queen}.
 *
 * <p>Kept strictly free of Minecraft runtime imports so JUnit 5 tests can validate every combat
 * formula and NaN/Infinity guard without bootstrapping registries.
 */
public final class VelvetAbyssHydraQueenMath {

    public static final String ENTITY_ID = "velvet_abyss_hydra_queen";
    public static final String TROPHY_ID = "hydra_velvet_crown";

    // Hitbox & core Boss 10 apex sovereign attributes (#1304 contract)
    public static final float HITBOX_WIDTH = 3.2F;
    public static final float HITBOX_HEIGHT = 3.0F;
    public static final double MAX_HEALTH = 540.0;
    public static final double ARMOR = 14.0;
    public static final double ARMOR_TOUGHNESS = 5.5;
    public static final double KNOCKBACK_RESISTANCE = 0.95;
    public static final double ATTACK_DAMAGE = 15.5;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double FOLLOW_RANGE = 52.0;
    public static final double PHASE_2_THRESHOLD = 0.50;

    // Elemental head indices (0 = Left Frost-White, 1 = Center Obsidian Alpha, 2 = Right Crimson)
    public static final int HEAD_LEFT_FROST = 0;
    public static final int HEAD_CENTER_OBSIDIAN = 1;
    public static final int HEAD_RIGHT_CRIMSON = 2;

    // Ability 1: Tri-Elemental Goo Breath (3 diverging cones: -34 deg, 0 deg, +34 deg)
    public static final double TRI_BREATH_RANGE = 13.5;
    public static final double TRI_BREATH_SIDE_ANGLE_RAD = Math.toRadians(34.0);
    public static final double TRI_BREATH_CONE_MIN_DOT = Math.cos(Math.toRadians(22.0)); // ~44 deg per head
    public static final float TRI_BREATH_BASE_DAMAGE = 5.5F;
    public static final float TRI_BREATH_ALPHA_BONUS = 1.5F;
    public static final float TRI_BREATH_PHASE2_BONUS = 1.5F;
    public static final int TRI_BREATH_WINDUP_TICKS = 14;
    public static final int TRI_BREATH_DURATION_TICKS = 36;

    // Ability 2: Constricting Tendril Nova (radial 6-tendril lash + inward bind pull)
    public static final double TENDRIL_NOVA_RADIUS = 10.5;
    public static final float TENDRIL_NOVA_BASE_DAMAGE = 13.5F;
    public static final float TENDRIL_NOVA_PHASE2_BONUS = 3.0F;
    public static final int TENDRIL_NOVA_WINDUP_TICKS = 12;

    // Ability 3: Primordial Tidal Surge (Phase 2 twin-ring abyssal tidal shockwave)
    public static final double TIDAL_INNER_RADIUS = 7.5;
    public static final double TIDAL_OUTER_RADIUS = 16.0;
    public static final float TIDAL_INNER_DAMAGE = 17.0F;
    public static final float TIDAL_OUTER_DAMAGE = 12.5F;
    public static final int TIDAL_SURGE_WINDUP_TICKS = 16;

    // Client + server animation durations
    public static final int BITE_ANIM_TICKS = 18;
    public static final int TENDRIL_NOVA_ANIM_TICKS = 24;
    public static final int TIDAL_SURGE_ANIM_TICKS = 30;
    public static final int ROAR_ANIM_TICKS = 36;
    public static final int MAX_PARTICLE_BURST = 12;

    private static final double COS_SIDE = Math.cos(TRI_BREATH_SIDE_ANGLE_RAD);
    private static final double SIN_SIDE = Math.sin(TRI_BREATH_SIDE_ANGLE_RAD);

    private VelvetAbyssHydraQueenMath() {}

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
     * Classifies which of the three diverging Tri-Elemental Goo Breath cones hits target offset
     * {@code (dx, dz)} relative to entity forward vector {@code (fwdX, fwdZ)}.
     *
     * @return {@link #HEAD_LEFT_FROST} (0), {@link #HEAD_CENTER_OBSIDIAN} (1),
     *         {@link #HEAD_RIGHT_CRIMSON} (2), or {@code -1} if outside all 3 cones.
     */
    public static int classifyTriBreathHead(double dx, double dz, double fwdX, double fwdZ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dz)
                || !Double.isFinite(fwdX) || !Double.isFinite(fwdZ)) {
            return -1;
        }
        double distSq = dx * dx + dz * dz;
        if (distSq < 1.0E-5 || distSq > TRI_BREATH_RANGE * TRI_BREATH_RANGE) {
            return -1;
        }
        double fwdLen = Math.hypot(fwdX, fwdZ);
        if (fwdLen < 1.0E-5) {
            return -1;
        }
        double invDist = 1.0 / Math.sqrt(distSq);
        double ux = dx * invDist;
        double uz = dz * invDist;
        double fx = fwdX / fwdLen;
        double fz = fwdZ / fwdLen;

        // Center Alpha head (0 deg)
        double dotCenter = ux * fx + uz * fz;
        // Left Frost head (-34 deg in XZ plane -> rotate forward by -angle)
        double leftX = fx * COS_SIDE + fz * SIN_SIDE;
        double leftZ = -fx * SIN_SIDE + fz * COS_SIDE;
        double dotLeft = ux * leftX + uz * leftZ;
        // Right Crimson head (+34 deg in XZ plane -> rotate forward by +angle)
        double rightX = fx * COS_SIDE - fz * SIN_SIDE;
        double rightZ = fx * SIN_SIDE + fz * COS_SIDE;
        double dotRight = ux * rightX + uz * rightZ;

        int bestHead = -1;
        double bestDot = TRI_BREATH_CONE_MIN_DOT;
        if (dotCenter >= bestDot) {
            bestDot = dotCenter;
            bestHead = HEAD_CENTER_OBSIDIAN;
        }
        if (dotLeft >= bestDot) {
            bestDot = dotLeft;
            bestHead = HEAD_LEFT_FROST;
        }
        if (dotRight >= bestDot) {
            bestHead = HEAD_RIGHT_CRIMSON;
        }
        return bestHead;
    }

    /**
     * Computes per-pulse Tri-Elemental Goo Breath damage for a given head index and distance.
     */
    public static float computeTriBreathDamage(double dist, int headIndex, boolean phase2) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist >= TRI_BREATH_RANGE
                || headIndex < HEAD_LEFT_FROST || headIndex > HEAD_RIGHT_CRIMSON) {
            return 0.0F;
        }
        float base = TRI_BREATH_BASE_DAMAGE
                + (headIndex == HEAD_CENTER_OBSIDIAN ? TRI_BREATH_ALPHA_BONUS : 0.0F)
                + (phase2 ? TRI_BREATH_PHASE2_BONUS : 0.0F);
        double falloff = 1.0 - (dist / TRI_BREATH_RANGE) * 0.42;
        return (float) Math.max(0.0, base * falloff);
    }

    /**
     * Computes radial falloff damage for the Constricting Tendril Nova across
     * {@code [0, TENDRIL_NOVA_RADIUS)}.
     */
    public static float computeTendrilNovaDamage(double dist, boolean phase2) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist >= TENDRIL_NOVA_RADIUS) {
            return 0.0F;
        }
        float base = TENDRIL_NOVA_BASE_DAMAGE + (phase2 ? TENDRIL_NOVA_PHASE2_BONUS : 0.0F);
        double factor = 1.0 - (dist / TENDRIL_NOVA_RADIUS) * 0.48;
        return (float) Math.max(0.0, base * factor);
    }

    /**
     * Computes inward constricting tendril-pull impulse speed for mid-range prey caught in the
     * Constricting Tendril Nova.
     */
    public static double computeTendrilPullSpeed(double dist, double knockbackResistance, boolean phase2) {
        if (!Double.isFinite(dist) || dist <= 2.4 || dist >= TENDRIL_NOVA_RADIUS) {
            return 0.0;
        }
        double kb = Math.clamp(Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0, 0.0, 1.0);
        double strength = phase2 ? 0.88 : 0.68;
        double distScale = (dist - 2.4) / (TENDRIL_NOVA_RADIUS - 2.4);
        return Math.max(0.0, strength * (0.45 + 0.55 * distScale) * (1.0 - kb * 0.60));
    }

    /**
     * Computes twin-ring damage for the Phase 2 Primordial Tidal Surge across inner
     * ({@code <= 7.5m}) and outer ({@code 7.5..16.0m}) abyssal wave bands.
     */
    public static float computeTidalSurgeDamage(double dist, boolean phase2) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist >= TIDAL_OUTER_RADIUS) {
            return 0.0F;
        }
        float phaseMult = phase2 ? 1.15F : 1.0F;
        if (dist <= TIDAL_INNER_RADIUS) {
            double innerFactor = 1.0 - (dist / (TIDAL_INNER_RADIUS + 2.5)) * 0.30;
            return (float) Math.max(0.0, TIDAL_INNER_DAMAGE * innerFactor * phaseMult);
        }
        double t = (dist - TIDAL_INNER_RADIUS) / (TIDAL_OUTER_RADIUS - TIDAL_INNER_RADIUS);
        double outerFactor = Math.max(0.38, 1.0 - t * 0.58);
        return (float) Math.max(0.0, TIDAL_OUTER_DAMAGE * outerFactor * phaseMult);
    }

    /**
     * Computes outward horizontal launch speed for the Primordial Tidal Surge.
     */
    public static double computeTidalLaunchSpeed(double dist, double knockbackResistance, boolean phase2) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist >= TIDAL_OUTER_RADIUS) {
            return 0.0;
        }
        double kb = Math.clamp(Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0, 0.0, 1.0);
        double base = dist <= TIDAL_INNER_RADIUS ? (phase2 ? 1.85 : 1.55) : (phase2 ? 1.25 : 1.05);
        return Math.max(0.0, base * (1.0 - kb * 0.55));
    }
}
