package com.latexcraft.v2.relic;

/**
 * Pure-Java combat balance constants, 5-tendril Abyssal Crown Nova &amp; Violet Shard Wave
 * geometry, and scalar knockback math for Boss 5 Signature Weapon:
 * {@code latexcraft:empress_obsidian_scepter} ("Sovereign's Obsidian Scepter").
 *
 * <p>Intentionally free of Minecraft client or registry bootstrap calls so JUnit 5 tests can
 * directly verify every damage, attack speed, reach, durability, cooldown, 5-tendril crown arc,
 * forward violet shard fan, and NaN-safety invariant.
 */
public final class EmpressObsidianScepterMath {

    public static final String ITEM_ID = "empress_obsidian_scepter";
    public static final String SOURCE_TROPHY_ID = "empress_obsidian_diadem";

    // Weapon melee combat stats: 11.5 total attack dmg, 1.5 total attack speed, +1.0 reach, 1650 durability
    public static final float PLAYER_BASE_ATTACK_DAMAGE = 1.0F;
    public static final float PLAYER_BASE_ATTACK_SPEED = 4.0F;

    public static final float ATTACK_DAMAGE_TOTAL = 11.5F;
    public static final float ATTACK_DAMAGE_MODIFIER = ATTACK_DAMAGE_TOTAL - PLAYER_BASE_ATTACK_DAMAGE; // +10.5
    public static final float ATTACK_SPEED_TOTAL = 1.5F;
    public static final float ATTACK_SPEED_MODIFIER = ATTACK_SPEED_TOTAL - PLAYER_BASE_ATTACK_SPEED; // -2.5
    public static final double REACH_BONUS = 1.0;
    public static final int DURABILITY = 1650;

    // Right-click 5-Tendril Abyssal Crown Nova & Violet Shard Wave: 4.5s (90-tick) cooldown
    public static final int NOVA_COOLDOWN_TICKS = 90;
    public static final double NOVA_COOLDOWN_SECONDS = 4.5;
    public static final int TENDRIL_COUNT = 5;
    public static final double NOVA_INNER_RADIUS = 5.5;
    public static final double NOVA_OUTER_RADIUS = 8.5;
    public static final double SHARD_WAVE_RANGE = 11.5;
    public static final double SHARD_WAVE_HALF_ANGLE_DEGREES = 38.0;
    public static final double SHARD_WAVE_HALF_ANGLE_COS = Math.cos(Math.toRadians(SHARD_WAVE_HALF_ANGLE_DEGREES));
    public static final double MAX_VERTICAL_DELTA = 4.2;

    public static final float NOVA_INNER_MAX_DAMAGE = 10.5F;
    public static final float NOVA_INNER_RIM_DAMAGE = 8.5F;
    public static final float NOVA_OUTER_RIM_DAMAGE = 6.5F;
    public static final float SHARD_WAVE_NEAR_DAMAGE = 9.5F;
    public static final float SHARD_WAVE_FAR_DAMAGE = 7.0F;

    public static final int NOVA_SLOWNESS_TICKS = 70; // 3.5s Slowness II
    public static final int NOVA_SLOWNESS_AMPLIFIER = 1;
    public static final int NOVA_WEAKNESS_TICKS = 70; // 3.5s Weakness I
    public static final int NOVA_WEAKNESS_AMPLIFIER = 0;
    public static final int NOVA_GOO_COATING_TICKS = 90; // 4.5s Black Goo Coating
    public static final int MELEE_GOO_COATING_TICKS = 50; // 2.5s Black Goo Coating

    public static final double NOVA_KNOCKBACK_HORIZONTAL = 0.85;
    public static final double NOVA_KNOCKBACK_VERTICAL = 0.34;
    public static final int NOVA_DURABILITY_COST = 3;
    public static final int MAX_IMPACT_PARTICLE_TARGETS = 6;
    public static final int TENDRIL_SAMPLES_PER_ARM = 7;
    public static final int SHARD_WAVE_LANES = 5;
    public static final int SHARD_WAVE_STEPS_PER_LANE = 5;

    // Bliss-calibrated palette constants (all RGB channels <= 232)
    public static final int OBSIDIAN_CROWN_RGB = 0x2A1242;
    public static final int EMPRESS_VIOLET_RGB = 0xAE34E8;
    public static final int ROSE_ORCHID_RGB = 0xE252B4;
    public static final int CRYSTAL_HALO_RGB = 0xD292E8;

    // Precomputed trig lookup tables (zero trig allocation in hot cast path)
    public static final double[] TENDRIL_BASE_ANGLES = new double[TENDRIL_COUNT];
    public static final double[] SHARD_FAN_YAW_RADS = {
            Math.toRadians(-30.0),
            Math.toRadians(-15.0),
            0.0,
            Math.toRadians(15.0),
            Math.toRadians(30.0)
    };
    public static final double[] SHARD_FAN_COS = new double[SHARD_WAVE_LANES];
    public static final double[] SHARD_FAN_SIN = new double[SHARD_WAVE_LANES];

    static {
        for (int i = 0; i < TENDRIL_COUNT; i++) {
            TENDRIL_BASE_ANGLES[i] = (Math.PI * 2.0 * i) / TENDRIL_COUNT;
        }
        for (int i = 0; i < SHARD_WAVE_LANES; i++) {
            SHARD_FAN_COS[i] = Math.cos(SHARD_FAN_YAW_RADS[i]);
            SHARD_FAN_SIN[i] = Math.sin(SHARD_FAN_YAW_RADS[i]);
        }
    }

    private EmpressObsidianScepterMath() {}

    /**
     * Computes magic damage dealt to a hostile target offset {@code (dx, dy, dz)} from the wielder
     * during the 5-tendril Abyssal Crown Nova &amp; Violet Shard Wave cast.
     *
     * <p>Combines the full 360-degree 5-tendril Abyssal Crown Nova ({@code <= 8.5} blocks, peak
     * damage inside the {@code 5.5}-block inner crown) with the focused forward Violet Shard Wave
     * cone ({@code <= 11.5} blocks within {@code +-38°} of the wielder's look vector). Returns
     * {@code 0.0F} if outside both envelopes or on any non-finite input.
     */
    public static float computeCrownNovaDamage(
            double dx,
            double dy,
            double dz,
            double lookX,
            double lookY,
            double lookZ
    ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dy) || !Double.isFinite(dz)
                || !Double.isFinite(lookX) || !Double.isFinite(lookY) || !Double.isFinite(lookZ)) {
            return 0.0F;
        }
        if (Math.abs(dy) > MAX_VERTICAL_DELTA) {
            return 0.0F;
        }

        double horizDist = Math.hypot(dx, dz);
        if (horizDist > SHARD_WAVE_RANGE) {
            return 0.0F;
        }

        float novaDamage = 0.0F;
        if (horizDist <= NOVA_INNER_RADIUS) {
            float t = (float) (horizDist / NOVA_INNER_RADIUS);
            novaDamage = NOVA_INNER_MAX_DAMAGE + (NOVA_INNER_RIM_DAMAGE - NOVA_INNER_MAX_DAMAGE) * t;
        } else if (horizDist <= NOVA_OUTER_RADIUS) {
            float t = (float) ((horizDist - NOVA_INNER_RADIUS) / (NOVA_OUTER_RADIUS - NOVA_INNER_RADIUS));
            novaDamage = NOVA_INNER_RIM_DAMAGE + (NOVA_OUTER_RIM_DAMAGE - NOVA_INNER_RIM_DAMAGE) * t;
        }

        float shardDamage = 0.0F;
        double lookHoriz = Math.hypot(lookX, lookZ);
        if (horizDist >= 0.20 && lookHoriz > 1.0E-5) {
            double dot = (dx * lookX + dz * lookZ) / (horizDist * lookHoriz);
            if (dot >= SHARD_WAVE_HALF_ANGLE_COS) {
                float t = (float) Math.clamp(horizDist / SHARD_WAVE_RANGE, 0.0, 1.0);
                shardDamage = SHARD_WAVE_NEAR_DAMAGE + (SHARD_WAVE_FAR_DAMAGE - SHARD_WAVE_NEAR_DAMAGE) * t;
            }
        }

        return Math.max(novaDamage, shardDamage);
    }

    /**
     * Scalar horizontal knockback magnitude scaled smoothly by target distance and
     * {@code knockbackResistance} in {@code [0, 1]}. Zero heap allocation.
     */
    public static double computeKnockbackHorizontalMagnitude(
            double horizDist,
            double knockbackResistance
    ) {
        if (!Double.isFinite(horizDist) || horizDist < 0.0 || horizDist > SHARD_WAVE_RANGE) {
            return 0.0;
        }
        double kbRes = Math.clamp(
                Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0,
                0.0,
                1.0
        );
        double resistScale = 1.0 - kbRes * 0.68;
        double distScale = Math.clamp(1.0 - (horizDist / SHARD_WAVE_RANGE) * 0.35, 0.65, 1.0);
        return NOVA_KNOCKBACK_HORIZONTAL * resistScale * distScale;
    }

    /**
     * Scalar vertical knockback lift scaled by {@code knockbackResistance} in {@code [0, 1]}.
     */
    public static double computeKnockbackVertical(double knockbackResistance) {
        double kbRes = Math.clamp(
                Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0,
                0.0,
                1.0
        );
        return NOVA_KNOCKBACK_VERTICAL * (1.0 - kbRes * 0.60);
    }

    /**
     * Computes the world X coordinate along one of the 5 spiraling obsidian-amethyst crown
     * tendrils ({@code armIndex in [0..4]}, {@code frac in (0..1]}). Zero heap allocation.
     */
    public static double sampleTendrilX(
            double originX,
            int armIndex,
            double frac,
            double baseYawRad
    ) {
        double f = Math.clamp(Double.isFinite(frac) ? frac : 0.0, 0.0, 1.0);
        int idx = Math.floorMod(armIndex, TENDRIL_COUNT);
        double yaw = Double.isFinite(baseYawRad) ? baseYawRad : 0.0;
        double angle = yaw + TENDRIL_BASE_ANGLES[idx] + f * 0.62;
        double radius = 0.85 + f * (NOVA_OUTER_RADIUS - 0.85);
        return originX + Math.cos(angle) * radius;
    }

    /**
     * Computes the arched crown elevation Y along one of the 5 tendrils. Peaks mid-arc like a
     * regal tendril lash before sweeping down into the outer shard ring.
     */
    public static double sampleTendrilY(double originY, double frac) {
        double f = Math.clamp(Double.isFinite(frac) ? frac : 0.0, 0.0, 1.0);
        return originY + 0.35 + Math.sin(f * Math.PI) * 1.45;
    }

    /**
     * Computes the world Z coordinate along one of the 5 spiraling obsidian-amethyst crown
     * tendrils. Zero heap allocation.
     */
    public static double sampleTendrilZ(
            double originZ,
            int armIndex,
            double frac,
            double baseYawRad
    ) {
        double f = Math.clamp(Double.isFinite(frac) ? frac : 0.0, 0.0, 1.0);
        int idx = Math.floorMod(armIndex, TENDRIL_COUNT);
        double yaw = Double.isFinite(baseYawRad) ? baseYawRad : 0.0;
        double angle = yaw + TENDRIL_BASE_ANGLES[idx] + f * 0.62;
        double radius = 0.85 + f * (NOVA_OUTER_RADIUS - 0.85);
        return originZ + Math.sin(angle) * radius;
    }

    /**
     * Computes world X along one of the 5 forward violet shard wave fan lanes using precomputed
     * rotation tables (zero trig calls per lane).
     */
    public static double sampleShardWaveX(
            double originX,
            double fwdX,
            double fwdZ,
            int laneIndex,
            double frac
    ) {
        if (!Double.isFinite(originX) || !Double.isFinite(fwdX) || !Double.isFinite(fwdZ)) {
            return originX;
        }
        int lane = Math.clamp(laneIndex, 0, SHARD_WAVE_LANES - 1);
        double f = Math.clamp(Double.isFinite(frac) ? frac : 0.0, 0.0, 1.0);
        double dirX = fwdX * SHARD_FAN_COS[lane] - fwdZ * SHARD_FAN_SIN[lane];
        double dist = 1.4 + f * (SHARD_WAVE_RANGE - 1.4);
        return originX + dirX * dist;
    }

    /**
     * Computes world Z along one of the 5 forward violet shard wave fan lanes using precomputed
     * rotation tables (zero trig calls per lane).
     */
    public static double sampleShardWaveZ(
            double originZ,
            double fwdX,
            double fwdZ,
            int laneIndex,
            double frac
    ) {
        if (!Double.isFinite(originZ) || !Double.isFinite(fwdX) || !Double.isFinite(fwdZ)) {
            return originZ;
        }
        int lane = Math.clamp(laneIndex, 0, SHARD_WAVE_LANES - 1);
        double f = Math.clamp(Double.isFinite(frac) ? frac : 0.0, 0.0, 1.0);
        double dirZ = fwdX * SHARD_FAN_SIN[lane] + fwdZ * SHARD_FAN_COS[lane];
        double dist = 1.4 + f * (SHARD_WAVE_RANGE - 1.4);
        return originZ + dirZ * dist;
    }
}
