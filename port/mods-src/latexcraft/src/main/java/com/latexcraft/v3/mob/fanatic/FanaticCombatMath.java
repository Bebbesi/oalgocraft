package com.latexcraft.v3.mob.fanatic;

import java.util.List;

/**
 * Pure-Java canonical IDs, calibrated stats, and combat kinematics for the 4 Latex Fanatic Cultist
 * species. Free of Minecraft/NeoForge static registry initialization so both pure-Java and
 * FML-booted JUnit suites can verify combat math directly.
 */
public final class FanaticCombatMath {

    public static final String V3_FANATIC_ACOLYTE = "v3_fanatic_acolyte";
    public static final String V3_FANATIC_FLAGELLANT = "v3_fanatic_flagellant";
    public static final String V3_FANATIC_CENOBITE_WARDEN = "v3_fanatic_cenobite_warden";
    public static final String V3_FANATIC_CHORISTER = "v3_fanatic_chorister";
    public static final String V3_FANATIC_CLOTH = "v3_fanatic_cloth";

    public static final String V3_FANATIC_ACOLYTE_SPAWN_EGG = V3_FANATIC_ACOLYTE + "_spawn_egg";
    public static final String V3_FANATIC_FLAGELLANT_SPAWN_EGG = V3_FANATIC_FLAGELLANT + "_spawn_egg";
    public static final String V3_FANATIC_CENOBITE_WARDEN_SPAWN_EGG = V3_FANATIC_CENOBITE_WARDEN + "_spawn_egg";
    public static final String V3_FANATIC_CHORISTER_SPAWN_EGG = V3_FANATIC_CHORISTER + "_spawn_egg";

    public static final List<String> ALL_ENTITY_IDS = List.of(
            V3_FANATIC_ACOLYTE,
            V3_FANATIC_FLAGELLANT,
            V3_FANATIC_CENOBITE_WARDEN,
            V3_FANATIC_CHORISTER
    );

    public static final List<String> ALL_SPAWN_EGG_IDS = List.of(
            V3_FANATIC_ACOLYTE_SPAWN_EGG,
            V3_FANATIC_FLAGELLANT_SPAWN_EGG,
            V3_FANATIC_CENOBITE_WARDEN_SPAWN_EGG,
            V3_FANATIC_CHORISTER_SPAWN_EGG
    );

    public static final List<String> ALL_ITEM_IDS = List.of(
            V3_FANATIC_CLOTH,
            V3_FANATIC_ACOLYTE_SPAWN_EGG,
            V3_FANATIC_FLAGELLANT_SPAWN_EGG,
            V3_FANATIC_CENOBITE_WARDEN_SPAWN_EGG,
            V3_FANATIC_CHORISTER_SPAWN_EGG
    );

    public static final double ACOLYTE_FLANK_ANGLE_RAD = 0.42;
    public static final double WARDEN_SLAM_RADIUS = 4.6;
    public static final float WARDEN_SLAM_BASE_DAMAGE = 11.0F;

    private FanaticCombatMath() {}

    /**
     * Computes a normalized flanking ambush dash vector rotated by {@code flankAngleRad} around Y
     * from the line toward the target, scaled by {@code dashSpeed}.
     */
    public static double[] computeFlankDashVelocity(
            double dx,
            double dz,
            double flankAngleRad,
            double dashSpeed) {
        double len = Math.hypot(dx, dz);
        if (!Double.isFinite(len) || len < 1.0E-5 || !Double.isFinite(dashSpeed) || dashSpeed <= 0.0) {
            return new double[] {0.0, 0.0};
        }
        double nx = dx / len;
        double nz = dz / len;
        double cos = Math.cos(flankAngleRad);
        double sin = Math.sin(flankAngleRad);
        double rx = nx * cos - nz * sin;
        double rz = nx * sin + nz * cos;
        return new double[] {rx * dashSpeed, rz * dashSpeed};
    }

    /**
     * Computes the Cenobite Warden's rubber-chain ground slam damage with linear radial falloff
     * from 100% at epicenter down to 45% at the outer shockwave edge.
     */
    public static float computeSlamFalloffDamage(float baseDamage, double distance, double radius) {
        if (!Float.isFinite(baseDamage) || baseDamage <= 0.0F
                || !Double.isFinite(distance) || !Double.isFinite(radius)
                || radius <= 0.0 || distance > radius) {
            return 0.0F;
        }
        double clampedDist = Math.max(0.0, distance);
        double t = clampedDist / radius;
        double factor = 1.0 - 0.55 * t;
        return (float) (baseDamage * factor);
    }

    /**
     * Computes the Flagellant's zealot frenzy speed multiplier (1.0 above 50% HP, smoothly ramping
     * to 1.18 when critically wounded).
     */
    public static double computeFrenzySpeedMultiplier(float health, float maxHealth) {
        if (!Float.isFinite(health) || !Float.isFinite(maxHealth) || maxHealth <= 0.0F) {
            return 1.0;
        }
        double ratio = Math.clamp((double) health / (double) maxHealth, 0.0, 1.0);
        if (ratio > 0.5) {
            return 1.0;
        }
        return 1.0 + (0.5 - ratio) * 0.36;
    }
}
