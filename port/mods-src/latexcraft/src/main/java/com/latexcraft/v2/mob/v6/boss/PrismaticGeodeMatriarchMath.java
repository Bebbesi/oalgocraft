package com.latexcraft.v2.mob.v6.boss;

/**
 * Pure-Java, allocation-free combat constants and geometric math for Boss 8:
 * {@code latexcraft:prismatic_geode_matriarch} ("Prismatic Geode Matriarch").
 *
 * <p>Kept strictly free of Minecraft registry bootstrap so JUnit 5 tests can verify all combat
 * thresholds, crystal-spike ground eruption zones, 3D prismatic beam corridor intersections,
 * concentric geode shatter nova damage, and knockback impulses deterministically.
 */
public final class PrismaticGeodeMatriarchMath {

    public static final String ENTITY_ID = "prismatic_geode_matriarch";
    public static final String TROPHY_ID = "matriarch_prismatic_crown";
    public static final String MEGA_DUNGEON_ID = "mega_prismatic_geode_nexus";

    // Canonical Boss 8 Stats (450 HP, 2.2 x 3.2 hitbox)
    public static final double MAX_HEALTH = 450.0;
    public static final float HITBOX_WIDTH = 2.2F;
    public static final float HITBOX_HEIGHT = 3.2F;
    public static final double ARMOR = 13.0;
    public static final double ARMOR_TOUGHNESS = 5.0;
    public static final double KNOCKBACK_RESISTANCE = 0.92;
    public static final double ATTACK_DAMAGE = 14.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double FOLLOW_RANGE = 48.0;
    public static final float PHASE2_HEALTH_THRESHOLD = 0.50F;

    // Crystal-Spike Ground Eruption tuning
    public static final int SPIKE_TELEGRAPH_TICKS = 16;
    public static final double SPIKE_ERUPTION_RADIUS = 5.2;
    public static final float SPIKE_DAMAGE_P1 = 12.5F;
    public static final float SPIKE_DAMAGE_P2 = 15.0F;
    public static final int SPIKE_COOLDOWN_P1 = 88;
    public static final int SPIKE_COOLDOWN_P2 = 64;

    // Prismatic Beam Telegraph & Piercing Discharge tuning
    public static final int BEAM_TELEGRAPH_TICKS = 20;
    public static final double BEAM_MAX_RANGE = 18.0;
    public static final double BEAM_CORRIDOR_RADIUS = 1.65;
    public static final float BEAM_DAMAGE_P1 = 14.0F;
    public static final float BEAM_DAMAGE_P2 = 17.0F;
    public static final int BEAM_COOLDOWN_P1 = 120;
    public static final int BEAM_COOLDOWN_P2 = 88;

    // Phase-2 Concentric Geode Shatter Nova tuning
    public static final int NOVA_WINDUP_TICKS = 18;
    public static final double NOVA_INNER_RADIUS = 4.6;
    public static final double NOVA_OUTER_MIN_RADIUS = 5.4;
    public static final double NOVA_OUTER_MAX_RADIUS = 10.2;
    public static final float NOVA_INNER_DAMAGE = 15.5F;
    public static final float NOVA_OUTER_DAMAGE = 12.5F;
    public static final int NOVA_COOLDOWN_TICKS = 116;

    // Client animation durations (synced via 1-byte broadcastEntityEvent)
    public static final int SPIKE_ANIM_TICKS = 24;
    public static final int BEAM_ANIM_TICKS = 28;
    public static final int NOVA_ANIM_TICKS = 26;
    public static final int ROAR_ANIM_TICKS = 32;

    private PrismaticGeodeMatriarchMath() {}

    /** Computes clamped boss health fraction in {@code [0.0, 1.0]}, resilient to NaN/0 maxHealth. */
    public static float computeHealthFraction(float health, float maxHealth) {
        if (!Float.isFinite(health) || !Float.isFinite(maxHealth) || maxHealth <= 0.0F) {
            return 0.0F;
        }
        return Math.clamp(health / maxHealth, 0.0F, 1.0F);
    }

    /** Returns {@code true} when Boss 8 transitions to Phase 2 (strictly below 50% HP). */
    public static boolean isPhase2ThresholdReached(float healthFraction) {
        return Float.isFinite(healthFraction) && healthFraction > 0.0F && healthFraction < PHASE2_HEALTH_THRESHOLD;
    }

    /** Returns {@code true} if horizontal offset {@code (dx, dz)} lies inside the crystal-spike ring. */
    public static boolean isInCrystalSpikeZone(double dx, double dz, double radius) {
        if (!Double.isFinite(dx) || !Double.isFinite(dz) || !Double.isFinite(radius) || radius <= 0.0) {
            return false;
        }
        return (dx * dx + dz * dz) <= (radius * radius);
    }

    /**
     * Exact zero-allocation 3D ray-corridor intersection check for the Prismatic Beam.
     *
     * @param dx target X minus beam origin X
     * @param dy target mid-Y minus beam origin Y
     * @param dz target Z minus beam origin Z
     * @param dirX normalized (or unnormalized) beam direction X
     * @param dirY normalized (or unnormalized) beam direction Y
     * @param dirZ normalized (or unnormalized) beam direction Z
     * @param maxRange maximum beam reach in blocks
     * @param corridorRadius half-width hit cylinder radius in blocks
     */
    public static boolean isInPrismaticBeamCorridor(
            double dx,
            double dy,
            double dz,
            double dirX,
            double dirY,
            double dirZ,
            double maxRange,
            double corridorRadius
    ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dy) || !Double.isFinite(dz)
                || !Double.isFinite(dirX) || !Double.isFinite(dirY) || !Double.isFinite(dirZ)
                || !Double.isFinite(maxRange) || !Double.isFinite(corridorRadius)
                || maxRange <= 0.0 || corridorRadius <= 0.0) {
            return false;
        }
        double dirLenSq = dirX * dirX + dirY * dirY + dirZ * dirZ;
        if (dirLenSq < 1.0E-8) {
            return false;
        }
        double invLen = 1.0 / Math.sqrt(dirLenSq);
        double nx = dirX * invLen;
        double ny = dirY * invLen;
        double nz = dirZ * invLen;

        double along = dx * nx + dy * ny + dz * nz;
        if (along < 0.0 || along > maxRange) {
            return false;
        }
        double px = dx - nx * along;
        double py = dy - ny * along;
        double pz = dz - nz * along;
        double perpSq = px * px + py * py + pz * pz;
        return perpSq <= (corridorRadius * corridorRadius);
    }

    /**
     * Computes concentric Geode Shatter Nova damage: hits both the inner shatter zone
     * ({@code r <= 4.6}) and the outer refracted prism ring ({@code 5.4 <= r <= 10.2}), with a
     * brief safe annular gap in between so observant players can dodge.
     */
    public static float computeGeodeNovaDamage(double distance) {
        if (!Double.isFinite(distance) || distance < 0.0) {
            return 0.0F;
        }
        if (distance <= NOVA_INNER_RADIUS) {
            double falloff = 1.0 - 0.25 * (distance / NOVA_INNER_RADIUS);
            return (float) (NOVA_INNER_DAMAGE * falloff);
        }
        if (distance >= NOVA_OUTER_MIN_RADIUS && distance <= NOVA_OUTER_MAX_RADIUS) {
            double mid = 0.5 * (NOVA_OUTER_MIN_RADIUS + NOVA_OUTER_MAX_RADIUS);
            double halfBand = 0.5 * (NOVA_OUTER_MAX_RADIUS - NOVA_OUTER_MIN_RADIUS);
            double edgeFrac = Math.min(1.0, Math.abs(distance - mid) / Math.max(1.0E-4, halfBand));
            return (float) (NOVA_OUTER_DAMAGE * (1.0 - 0.22 * edgeFrac));
        }
        return 0.0F;
    }

    /** Computes resistance-scaled radial knockback speed, resilient to NaN/Inf inputs. */
    public static double computeKnockbackSpeed(double baseStrength, double knockbackResistance) {
        if (!Double.isFinite(baseStrength) || baseStrength <= 0.0) {
            return 0.0;
        }
        double resist = Double.isFinite(knockbackResistance) ? Math.clamp(knockbackResistance, 0.0, 1.0) : 0.0;
        return baseStrength * Math.max(0.18, 1.0 - resist);
    }
}
