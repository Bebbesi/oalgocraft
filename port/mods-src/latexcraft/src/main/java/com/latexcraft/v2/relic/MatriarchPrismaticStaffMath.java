package com.latexcraft.v2.relic;

/**
 * Pure-Java combat balance, 18-block Prismatic Refracted Beam ray-corridor intersection, and
 * ground Crystal-Spike Ring falloff physics for Boss 8 Signature Weapon:
 * {@code latexcraft:matriarch_prismatic_staff} ("Matriarch's Prismatic Staff").
 *
 * <p>Kept strictly free of {@code net.minecraft.*} imports so JUnit 5 tests can validate every
 * beam geometry, spike eruption, knockback, and NaN/Infinity guard without bootstrapping registries.
 */
public final class MatriarchPrismaticStaffMath {
    public static final String ITEM_ID = "matriarch_prismatic_staff";

    // Combat stats (player base damage = 1.0, base attack speed = 4.0)
    public static final float ATTACK_DAMAGE_TOTAL = 10.5F;
    public static final float ATTACK_DAMAGE_MODIFIER = ATTACK_DAMAGE_TOTAL - 1.0F; // +9.5 -> 10.5 total
    public static final float ATTACK_SPEED_TOTAL = 1.5F;
    public static final float ATTACK_SPEED_MODIFIER = ATTACK_SPEED_TOTAL - 4.0F;   // -2.5 -> 1.5 atk/s
    public static final int DURABILITY = 1600;
    public static final double REACH_BONUS = 1.25;

    // Right-click Prismatic Refracted Beam & Crystal-Spike Ring constants
    public static final int STAFF_COOLDOWN_TICKS = 90; // 4.5 seconds
    public static final double BEAM_MAX_RANGE = 18.0;
    public static final double BEAM_CORRIDOR_RADIUS = 1.35;
    public static final double BEAM_STEP_SIZE = 0.75;
    public static final float BEAM_PIERCE_DAMAGE = 10.0F;
    public static final int BEAM_GLOWING_TICKS = 100; // 5.0 seconds
    public static final int MELEE_GLOWING_TICKS = 60; // 3.0 seconds

    public static final double SPIKE_RING_RADIUS = 4.8;
    public static final float SPIKE_RING_BASE_DAMAGE = 8.0F;
    public static final double SPIKE_RING_VERTICAL_LIFT = 0.42;
    public static final double SPIKE_RING_PUSH_HORIZ = 0.65;
    public static final int SPIKE_SLOWNESS_TICKS = 50; // 2.5 seconds
    public static final int SPIKE_SLOWNESS_AMPLIFIER = 1; // Slowness II

    public static final int STAFF_DURABILITY_COST_HIT = 3;
    public static final int STAFF_DURABILITY_COST_MISS = 1;

    // Bliss-calibrated prismatic refraction dust colors (max channel <= 232)
    public static final int PRISM_AMETHYST_RGB = 0xC458E8;
    public static final int PRISM_CYAN_RGB = 0x4CE0E8;
    public static final int PRISM_ROSE_RGB = 0xE862B8;

    private MatriarchPrismaticStaffMath() {}

    /**
     * Tests whether a target center at {@code (tx, ty, tz)} intersects the piercing prismatic beam
     * corridor originating at {@code (ox, oy, oz)} along unit direction {@code (dx, dy, dz)} up to
     * {@code beamLength}.
     */
    public static boolean isTargetInBeamCorridor(
            double ox,
            double oy,
            double oz,
            double dx,
            double dy,
            double dz,
            double beamLength,
            double tx,
            double ty,
            double tz,
            double targetRadiusPad
    ) {
        if (!Double.isFinite(ox) || !Double.isFinite(oy) || !Double.isFinite(oz)
                || !Double.isFinite(dx) || !Double.isFinite(dy) || !Double.isFinite(dz)
                || !Double.isFinite(beamLength) || beamLength <= 0.0
                || !Double.isFinite(tx) || !Double.isFinite(ty) || !Double.isFinite(tz)) {
            return false;
        }
        double dirLenSq = dx * dx + dy * dy + dz * dz;
        if (dirLenSq < 1.0E-6) {
            return false;
        }
        double invDirLen = 1.0 / Math.sqrt(dirLenSq);
        double ux = dx * invDirLen;
        double uy = dy * invDirLen;
        double uz = dz * invDirLen;

        double relX = tx - ox;
        double relY = ty - oy;
        double relZ = tz - oz;
        double proj = relX * ux + relY * uy + relZ * uz;
        if (proj < 0.0 || proj > beamLength + 0.5) {
            return false;
        }
        double perpX = relX - ux * proj;
        double perpY = relY - uy * proj;
        double perpZ = relZ - uz * proj;
        double pad = Double.isFinite(targetRadiusPad) ? Math.max(0.0, targetRadiusPad) : 0.0;
        double maxDist = BEAM_CORRIDOR_RADIUS + pad;
        return (perpX * perpX + perpY * perpY + perpZ * perpZ) <= maxDist * maxDist;
    }

    /**
     * Computes radial falloff damage for the ground Crystal-Spike Ring eruption at {@code dist}
     * blocks from the beam impact terminus. Returns {@code 0.0F} outside {@link #SPIKE_RING_RADIUS}.
     */
    public static float computeSpikeRingDamage(double dist) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist >= SPIKE_RING_RADIUS) {
            return 0.0F;
        }
        double factor = 0.45 + 0.55 * (1.0 - (dist / SPIKE_RING_RADIUS));
        return (float) (SPIKE_RING_BASE_DAMAGE * factor);
    }

    /**
     * Computes upward crystal-spike launch velocity scaled cleanly by target knockback resistance.
     */
    public static double computeSpikeVerticalLift(double dist, double knockbackResistance) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist >= SPIKE_RING_RADIUS) {
            return 0.0;
        }
        double kb = clamp(Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0, 0.0, 1.0);
        double falloff = 0.55 + 0.45 * (1.0 - (dist / SPIKE_RING_RADIUS));
        return clamp(SPIKE_RING_VERTICAL_LIFT * falloff * (1.0 - kb * 0.55), 0.12, 0.55);
    }

    /** Computes TPS-safe sample step count along the refracted beam trail. */
    public static int computeBeamSampleCount(double beamLength) {
        if (!Double.isFinite(beamLength) || beamLength <= 0.0) {
            return 0;
        }
        double clamped = clamp(beamLength, 0.5, BEAM_MAX_RANGE);
        return (int) Math.min(20, Math.max(4, Math.round(clamped * 1.1)));
    }

    private static double clamp(double value, double min, double max) {
        return Math.max(min, Math.min(max, value));
    }
}
