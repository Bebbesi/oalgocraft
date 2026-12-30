package com.latexcraft.v2.mob.v5.boss;

/**
 * Pure-Java constants, phase transitions, and seismic combat math for Boss 6:
 * {@code latexcraft:vulcanized_titan_colossus}.
 */
public final class VulcanizedTitanColossusMath {

    public static final String ENTITY_ID = "vulcanized_titan_colossus";
    public static final String TROPHY_ID = "colossus_vulcan_heart";

    public static final float HITBOX_WIDTH = 2.4F;
    public static final float HITBOX_HEIGHT = 4.2F;

    public static final double MAX_HEALTH = 460.0;
    public static final double ARMOR = 14.0;
    public static final double ARMOR_TOUGHNESS = 6.0;
    public static final double KNOCKBACK_RESISTANCE = 0.95;
    public static final double ATTACK_DAMAGE = 15.0;
    public static final double MOVEMENT_SPEED = 0.24;
    public static final double MELTDOWN_SPEED_BONUS = 0.065;
    public static final double FOLLOW_RANGE = 38.0;
    public static final double STEP_HEIGHT = 1.5;
    public static final int EXPERIENCE_REWARD = 110;

    public static final int PHASE_1_SIEGE = 1;
    public static final int PHASE_2_MELTDOWN = 2;
    public static final float PHASE_2_THRESHOLD = 0.50F;

    public static final int ATTACK_IDLE = 0;
    public static final int ATTACK_FISSURE_SLAM = 1;
    public static final int ATTACK_MOLTEN_SHOCKWAVE = 2;
    public static final int ATTACK_MELTDOWN_RINGS = 3;

    // Tectonic Ground-Fissure Slam (forward 10-block seismic trench + inner radial shock)
    public static final int FISSURE_TOTAL_TICKS = 32;
    public static final int FISSURE_IMPACT_TICK = 16;
    public static final double FISSURE_LENGTH = 10.5;
    public static final double FISSURE_HALF_WIDTH = 2.4;
    public static final double FISSURE_INNER_RADIUS = 4.2;
    public static final float FISSURE_BASE_DAMAGE = 13.5F;

    // Molten Resin Shockwave (radial coating + burn pulse)
    public static final int SHOCKWAVE_TOTAL_TICKS = 28;
    public static final int SHOCKWAVE_IMPACT_TICK = 14;
    public static final double SHOCKWAVE_RADIUS = 6.5;
    public static final float SHOCKWAVE_BASE_DAMAGE = 11.5F;

    // Phase 2 Reactor Meltdown Triple Radial Seismic Rings
    public static final int RINGS_TOTAL_TICKS = 48;
    public static final int RING_1_TICK = 14;
    public static final int RING_2_TICK = 26;
    public static final int RING_3_TICK = 38;
    public static final double RING_1_RADIUS = 3.4;
    public static final double RING_2_RADIUS = 6.0;
    public static final double RING_3_RADIUS = 8.6;
    public static final double RING_BAND_HALF_WIDTH = 1.75;
    public static final float RING_DAMAGE = 12.0F;

    private VulcanizedTitanColossusMath() {}

    public static float computeHealthFraction(float health, float maxHealth) {
        if (!Float.isFinite(health) || !Float.isFinite(maxHealth) || maxHealth <= 0.0F) {
            return 0.0F;
        }
        return Math.clamp(health / maxHealth, 0.0F, 1.0F);
    }

    public static int phaseForHealth(float health, float maxHealth) {
        float frac = computeHealthFraction(health, maxHealth);
        return frac < PHASE_2_THRESHOLD ? PHASE_2_MELTDOWN : PHASE_1_SIEGE;
    }

    public static float computeRadialDamage(double distance, double radius, float baseDamage) {
        if (!Double.isFinite(distance) || !Double.isFinite(radius) || radius <= 0.0 || distance < 0.0 || distance > radius) {
            return 0.0F;
        }
        float falloff = Math.clamp(1.0F - (float) (distance / radius) * 0.45F, 0.55F, 1.0F);
        return baseDamage * falloff;
    }

    /**
     * Checks whether a relative offset {@code (dx, dz)} lies inside the forward ground-fissure
     * corridor oriented along {@code (dirX, dirZ)} or inside the epicenter blast radius.
     */
    public static boolean isInsideFissureCorridor(double dx, double dz, double dirX, double dirZ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dz) || !Double.isFinite(dirX) || !Double.isFinite(dirZ)) {
            return false;
        }
        double distSq = dx * dx + dz * dz;
        if (distSq <= FISSURE_INNER_RADIUS * FISSURE_INNER_RADIUS) {
            return true;
        }
        double forward = dx * dirX + dz * dirZ;
        if (forward < 0.0 || forward > FISSURE_LENGTH) {
            return false;
        }
        double lateral = Math.abs(dx * (-dirZ) + dz * dirX);
        return lateral <= FISSURE_HALF_WIDTH;
    }

    /** Checks whether a horizontal distance lies within an active expanding seismic ring band. */
    public static boolean isInsideSeismicRingBand(double distance, double ringRadius) {
        if (!Double.isFinite(distance) || !Double.isFinite(ringRadius) || distance < 0.0) {
            return false;
        }
        return Math.abs(distance - ringRadius) <= RING_BAND_HALF_WIDTH;
    }
}
