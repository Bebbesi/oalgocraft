package com.latexcraft.v2.mob.v8.boss;

/**
 * Pure-Java combat balance, two-phase threshold, Twin Solar-Rose Scythe Slash arc geometry,
 * Eclipse Gravity Vortex pull physics, and Twilight Meteor Barrage splash math for Boss 9:
 * {@code latexcraft:obsidian_eclipse_archon} ("Obsidian Eclipse Archon").
 *
 * <p>Intentionally free of {@code net.minecraft.*} imports so JUnit 5 tests can verify every
 * attribute, phase transition, arc check, vortex pull, meteor offset, and NaN/Infinity guard
 * without bootstrapping Minecraft registries.
 */
public final class ObsidianEclipseArchonMath {

    public static final String ENTITY_ID = "obsidian_eclipse_archon";
    public static final String TROPHY_ID = "archon_eclipse_halo";

    // Boss 9 Apocalyptic Attributes (500 HP, hitbox 2.0 x 3.4)
    public static final double MAX_HEALTH = 500.0;
    public static final double ARMOR = 14.0;
    public static final double ARMOR_TOUGHNESS = 6.0;
    public static final double KNOCKBACK_RESISTANCE = 0.92;
    public static final double ATTACK_DAMAGE = 15.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double FOLLOW_RANGE = 52.0;
    public static final float HITBOX_WIDTH = 2.0F;
    public static final float HITBOX_HEIGHT = 3.4F;
    public static final float EYE_HEIGHT = 2.90F;

    // Phase 2: Total Eclipse Apotheosis threshold (<50% HP)
    public static final float PHASE_2_THRESHOLD = 0.50F;

    // Signature 1: Twin Solar-Rose Scythe Slash (150-deg forward arc, 9.0m range)
    public static final double SLASH_RANGE = 9.0;
    public static final double SLASH_HALF_ANGLE_COS = Math.cos(Math.toRadians(75.0));
    public static final float SLASH_DAMAGE_PHASE_1 = 14.5F;
    public static final float SLASH_DAMAGE_PHASE_2 = 17.5F;
    public static final float SLASH_IGNITE_SECONDS = 2.5F;
    public static final int SLASH_WINDUP_TICKS = 12;
    public static final int SLASH_ANIM_TICKS = 22;

    // Signature 2: Eclipse Gravity Vortex (14.0m pull, 5.5m inner event horizon crush)
    public static final double VORTEX_RADIUS = 14.0;
    public static final double VORTEX_CRUSH_RADIUS = 5.5;
    public static final float VORTEX_CRUSH_DAMAGE = 5.5F;
    public static final double VORTEX_MAX_PULL_SPEED = 0.32;
    public static final double VORTEX_SWIRL_RATIO = 0.28;
    public static final int VORTEX_DURATION_TICKS = 50;

    // Signature 3 (Phase 2): Twilight Meteor Barrage (5 staggered orbital meteors, 4.2m splash)
    public static final int METEOR_WINDUP_TICKS = 16;
    public static final int METEOR_WAVE_COUNT = 5;
    public static final int METEOR_WAVE_INTERVAL_TICKS = 4;
    public static final double METEOR_SPLASH_RADIUS = 4.2;
    public static final float METEOR_MAX_DAMAGE = 13.5F;
    public static final float METEOR_MIN_DAMAGE = 7.5F;
    public static final float METEOR_IGNITE_SECONDS = 3.0F;
    public static final int METEOR_ANIM_TICKS = 26;
    public static final int ROAR_ANIM_TICKS = 34;

    // Precomputed pentagonal orbital meteor strike offsets around target (zero trig allocs)
    public static final double[] METEOR_OFFSET_X = {0.0, 3.6, -2.9, -2.9, 3.6};
    public static final double[] METEOR_OFFSET_Z = {0.0, 2.2,  2.8, -2.8, -2.2};

    // Bliss-calibrated Obsidian-Gold & Solar-Rose Eclipse RGB palette (all channels <= 232)
    public static final int OBSIDIAN_ECLIPSE_RGB = 0x1A1026;
    public static final int SOLAR_GOLD_RGB = 0xE2AF48;
    public static final int SOLAR_ROSE_RGB = 0xE4468E;
    public static final int TWILIGHT_AMETHYST_RGB = 0xA842E4;

    private ObsidianEclipseArchonMath() {}

    /** Clamps health fraction cleanly into {@code [0, 1]} with NaN/zero defense. */
    public static float computeHealthFraction(float currentHealth, float maxHealth) {
        if (!Float.isFinite(currentHealth) || !Float.isFinite(maxHealth) || maxHealth <= 0.0F) {
            return 0.0F;
        }
        return Math.clamp(currentHealth / maxHealth, 0.0F, 1.0F);
    }

    /** Returns {@code true} once the Archon drops to or below 50% health. */
    public static boolean isPhase2ThresholdReached(float healthFraction) {
        return Float.isFinite(healthFraction) && healthFraction > 0.0F && healthFraction <= PHASE_2_THRESHOLD;
    }

    /**
     * Tests whether a victim horizontal offset {@code (dx, dz)} lies inside the forward 150-degree
     * Twin Solar-Rose Scythe Slash cone oriented along {@code (lookX, lookZ)} within {@code range}.
     */
    public static boolean isInSolarRoseSlashArc(
            double dx,
            double dz,
            double lookX,
            double lookZ,
            double range
    ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dz)
                || !Double.isFinite(lookX) || !Double.isFinite(lookZ)
                || !Double.isFinite(range) || range <= 0.0) {
            return false;
        }
        double dist = Math.hypot(dx, dz);
        if (dist > range) {
            return false;
        }
        if (dist < 1.25) {
            return true;
        }
        double lookLen = Math.hypot(lookX, lookZ);
        if (lookLen < 1.0E-5) {
            return false;
        }
        double dot = (dx * lookX + dz * lookZ) / (dist * lookLen);
        return dot >= SLASH_HALF_ANGLE_COS;
    }

    /** Returns Twin Solar-Rose Scythe Slash damage scaled by active phase. */
    public static float computeSolarRoseSlashDamage(boolean phase2) {
        return phase2 ? SLASH_DAMAGE_PHASE_2 : SLASH_DAMAGE_PHASE_1;
    }

    /**
     * Computes horizontal Eclipse Gravity Vortex inward pull speed for a target at distance
     * {@code dist} with {@code knockbackResistance} in {@code [0, 1]}. Returns {@code 0.0} outside
     * {@link #VORTEX_RADIUS} or on non-finite inputs.
     */
    public static double computeEclipseVortexPullSpeed(double dist, double knockbackResistance) {
        if (!Double.isFinite(dist) || dist <= 0.5 || dist > VORTEX_RADIUS) {
            return 0.0;
        }
        double kbRes = Math.clamp(
                Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0,
                0.0,
                1.0
        );
        double falloff = 0.45 + 0.55 * (1.0 - (dist / VORTEX_RADIUS));
        return VORTEX_MAX_PULL_SPEED * falloff * (1.0 - kbRes * 0.65);
    }

    /**
     * Computes Twilight Meteor Barrage splash damage at horizontal distance {@code dist} from the
     * meteor impact center. Returns {@code 0.0F} outside {@link #METEOR_SPLASH_RADIUS} or on NaN.
     */
    public static float computeMeteorSplashDamage(double dist) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist > METEOR_SPLASH_RADIUS) {
            return 0.0F;
        }
        float t = (float) (dist / METEOR_SPLASH_RADIUS);
        return METEOR_MAX_DAMAGE + (METEOR_MIN_DAMAGE - METEOR_MAX_DAMAGE) * t;
    }
}
