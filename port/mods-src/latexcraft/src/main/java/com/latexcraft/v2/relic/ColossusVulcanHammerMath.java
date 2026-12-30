package com.latexcraft.v2.relic;

/**
 * Pure-Java combat balance, Seismic Molten Slam radial shockwave falloff, falling-slam bonus,
 * and knockback vector physics for Boss 6 Signature Weapon:
 * {@code latexcraft:colossus_vulcan_hammer} ("Vulcanized Siege Greatmaul").
 *
 * <p>Kept strictly free of {@code net.minecraft.*} imports so JUnit 5 tests can validate every
 * damage, knockback, falloff, and NaN/Infinity safety invariant without bootstrapping registries.
 */
public final class ColossusVulcanHammerMath {
    public static final String ITEM_ID = "colossus_vulcan_hammer";

    // Combat stats (player base damage = 1.0, base attack speed = 4.0)
    public static final float ATTACK_DAMAGE_TOTAL = 13.0F;
    public static final float ATTACK_DAMAGE_MODIFIER = ATTACK_DAMAGE_TOTAL - 1.0F; // +12.0 -> 13.0 total
    public static final float ATTACK_SPEED_TOTAL = 1.1F;
    public static final float ATTACK_SPEED_MODIFIER = ATTACK_SPEED_TOTAL - 4.0F;   // -2.9 -> 1.1 atk/s
    public static final int DURABILITY = 1600;
    public static final double ATTACK_KNOCKBACK_BONUS = 1.6;
    public static final double REACH_BONUS = 0.75;
    public static final float SHIELD_DISABLE_SECONDS = 5.0F;

    // Right-click Seismic Molten Slam constants
    public static final int SLAM_COOLDOWN_TICKS = 100; // 5.0 seconds
    public static final double SLAM_RADIUS = 6.5;
    public static final float SLAM_BASE_DAMAGE = 11.5F;
    public static final float SLAM_MAX_DAMAGE = 17.5F;
    public static final double SLAM_FALL_THRESHOLD = 1.5;
    public static final float SLAM_FALL_DAMAGE_PER_BLOCK = 1.5F;
    public static final float SLAM_FALL_BONUS_CAP = 6.0F;
    public static final double SLAM_KNOCKBACK_HORIZONTAL = 1.35;
    public static final double SLAM_KNOCKBACK_VERTICAL = 0.55;
    public static final float SLAM_IGNITE_SECONDS = 3.0F;
    public static final float MELEE_IGNITE_SECONDS = 2.0F;
    public static final int SLAM_SLOWNESS_TICKS = 50; // 2.5 seconds
    public static final int SLAM_SLOWNESS_AMPLIFIER = 1; // Slowness II
    public static final int SLAM_DURABILITY_COST_HIT = 3;
    public static final int SLAM_DURABILITY_COST_MISS = 1;

    // Static calibrated molten-forge particle colors
    public static final int MOLTEN_AMBER_RGB = 0xFF8C1A;
    public static final int FORGE_EMBER_RGB = 0xFF4214;
    public static final int BASALT_SMOKE_RGB = 0x262228;

    private ColossusVulcanHammerMath() {}

    /** Computes extra Seismic Molten Slam damage from falling past {@link #SLAM_FALL_THRESHOLD}. */
    public static float computeFallBonusDamage(double fallDistance) {
        if (!Double.isFinite(fallDistance) || fallDistance < SLAM_FALL_THRESHOLD) {
            return 0.0F;
        }
        double extra = fallDistance - SLAM_FALL_THRESHOLD;
        return (float) Math.min(SLAM_FALL_BONUS_CAP, extra * SLAM_FALL_DAMAGE_PER_BLOCK);
    }

    /**
     * Computes radial Seismic Molten Slam shockwave damage for a hostile at {@code dist} blocks
     * when slammed from {@code fallDistance}. Returns {@code 0.0F} outside {@link #SLAM_RADIUS}.
     */
    public static float computeSeismicSlamDamage(double fallDistance, double dist) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist >= SLAM_RADIUS) {
            return 0.0F;
        }
        double safeFall = Double.isFinite(fallDistance) ? Math.max(0.0, fallDistance) : 0.0;
        double raw = Math.min(SLAM_MAX_DAMAGE, SLAM_BASE_DAMAGE + computeFallBonusDamage(safeFall));
        double falloff = 0.45 + 0.55 * (1.0 - (dist / SLAM_RADIUS));
        return (float) (raw * falloff);
    }

    /**
     * Computes horizontal radial knockback speed for a hostile at {@code dist} with
     * {@code knockbackResistance} in {@code [0, 1]}.
     */
    public static double computeSlamHorizontalKnockback(double dist, double knockbackResistance) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist >= SLAM_RADIUS) {
            return 0.0;
        }
        double kb = clamp(Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0, 0.0, 1.0);
        double falloff = 0.45 + 0.55 * (1.0 - (dist / SLAM_RADIUS));
        return SLAM_KNOCKBACK_HORIZONTAL * falloff * (1.0 - kb * 0.72);
    }

    /**
     * Computes vertical launch velocity for a hostile caught inside Seismic Molten Slam.
     */
    public static double computeSlamVerticalLift(double dist, double fallDistance, double knockbackResistance) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist >= SLAM_RADIUS) {
            return 0.0;
        }
        double kb = clamp(Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0, 0.0, 1.0);
        double safeFall = Double.isFinite(fallDistance) ? Math.max(0.0, fallDistance) : 0.0;
        double fallScale = 1.0 + Math.min(0.35, Math.max(0.0, safeFall - SLAM_FALL_THRESHOLD) * 0.05);
        double falloff = 0.55 + 0.45 * (1.0 - (dist / SLAM_RADIUS));
        return clamp(SLAM_KNOCKBACK_VERTICAL * fallScale * falloff * (1.0 - kb * 0.55), 0.12, 0.85);
    }

    private static double clamp(double value, double min, double max) {
        return Math.max(min, Math.min(max, value));
    }
}
