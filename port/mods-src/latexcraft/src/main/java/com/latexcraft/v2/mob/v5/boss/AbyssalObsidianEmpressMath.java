package com.latexcraft.v2.mob.v5.boss;

/**
 * Pure-Java combat balance, 2-phase thresholds, sweeping scythe crescent arc geometry, domain
 * vortex pull math, and twin orbital crystal nova falloff for Boss 5:
 * {@code latexcraft:abyssal_obsidian_empress}.
 *
 * <p>Kept strictly free of {@code net.minecraft.*} imports so JUnit 5 tests can validate every
 * combat formula and NaN/Infinity guard without bootstrapping Minecraft registries.
 */
public final class AbyssalObsidianEmpressMath {
    public static final String ENTITY_ID = "abyssal_obsidian_empress";
    public static final String TROPHY_ID = "empress_obsidian_diadem";

    // Core Boss 5 combat attributes (#1204 contract)
    public static final double MAX_HEALTH = 420.0;
    public static final double ARMOR = 12.0;
    public static final double ARMOR_TOUGHNESS = 4.0;
    public static final double KNOCKBACK_RESISTANCE = 0.90;
    public static final double ATTACK_DAMAGE = 13.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double FOLLOW_RANGE = 48.0;
    public static final double PHASE_2_THRESHOLD = 0.50;

    // Ability geometry & combat constants
    public static final double SCYTHE_WAVE_RADIUS = 8.5;
    public static final double SCYTHE_WAVE_MIN_DOT = 0.342; // ~70 deg half-angle (140 deg sweeping twin-scythe arc)
    public static final float SCYTHE_WAVE_BASE_DAMAGE = 13.5F;

    public static final double BLINK_MIN_TRIGGER_DIST = 6.5;
    public static final double BLINK_MAX_TRIGGER_DIST = 26.0;
    public static final double BLINK_ARRIVAL_OFFSET = 3.4;
    public static final float BLINK_AMBUSH_DAMAGE = 11.0F;

    public static final double DOMAIN_VORTEX_RADIUS = 14.0;
    public static final double DOMAIN_INNER_TICK_RADIUS = 4.5;
    public static final float DOMAIN_TICK_DAMAGE = 4.5F;
    public static final int DOMAIN_DURATION_TICKS = 60;

    public static final double NOVA_INNER_RADIUS = 5.5;
    public static final double NOVA_OUTER_RADIUS = 10.5;
    public static final float NOVA_INNER_DAMAGE = 14.5F;
    public static final float NOVA_OUTER_DAMAGE = 11.5F;

    // Animation durations
    public static final int SCYTHE_ANIM_TICKS = 22;
    public static final int BLINK_ANIM_TICKS = 16;
    public static final int NOVA_ANIM_TICKS = 26;
    public static final int ROAR_ANIM_TICKS = 32;
    public static final int MAX_PARTICLE_BURST = 12;

    private AbyssalObsidianEmpressMath() {}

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
     * Checks whether a target offset {@code (dx, dz)} from the Empress lies inside her wide forward
     * sweeping scythe crescent arc aligned with horizontal facing {@code (fwdX, fwdZ)}.
     */
    public static boolean isInScytheCrescentArc(
            double dx,
            double dz,
            double fwdX,
            double fwdZ,
            double radius
    ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dz)
                || !Double.isFinite(fwdX) || !Double.isFinite(fwdZ)
                || !Double.isFinite(radius) || radius <= 0.0) {
            return false;
        }
        double distSq = dx * dx + dz * dz;
        if (distSq > radius * radius) {
            return false;
        }
        if (distSq <= 2.25) {
            return true; // point-blank scythe cleave hits all around her blades
        }
        double fwdLen = Math.hypot(fwdX, fwdZ);
        if (fwdLen < 1.0E-5) {
            return false;
        }
        double dot = (dx * fwdX + dz * fwdZ) / (Math.sqrt(distSq) * fwdLen);
        return dot >= SCYTHE_WAVE_MIN_DOT;
    }

    /**
     * Computes radial falloff damage for sweeping scythe waves and orbital crystal novas.
     */
    public static float computeRadialFalloffDamage(float baseDamage, double dist, double radius) {
        if (!Float.isFinite(baseDamage) || baseDamage <= 0.0F
                || !Double.isFinite(dist) || !Double.isFinite(radius)
                || radius <= 0.0 || dist < 0.0 || dist >= radius) {
            return 0.0F;
        }
        double factor = 1.0 - (dist / radius) * 0.50;
        return (float) Math.max(0.0, baseDamage * factor);
    }

    /**
     * Computes twin-orbital crystal nova damage across concentric inner ({@code 5.5}) and outer
     * ({@code 10.5}) resonance rings.
     */
    public static float computeTwinOrbitalNovaDamage(double dist) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist >= NOVA_OUTER_RADIUS) {
            return 0.0F;
        }
        if (dist <= NOVA_INNER_RADIUS) {
            return computeRadialFalloffDamage(NOVA_INNER_DAMAGE, dist, NOVA_INNER_RADIUS + 1.5);
        }
        double outerBandDist = Math.abs(dist - 8.0);
        double bandFactor = Math.max(0.35, 1.0 - (outerBandDist / 3.0) * 0.55);
        return (float) (NOVA_OUTER_DAMAGE * bandFactor);
    }

    /**
     * Computes scalar inward pull speed during Phase-2 Empress Domain Vortex.
     */
    public static double computeDomainVortexPullSpeed(double dist, double knockbackResistance) {
        if (!Double.isFinite(dist) || dist <= 2.1 || dist > DOMAIN_VORTEX_RADIUS) {
            return 0.0;
        }
        double kb = Math.clamp(Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0, 0.0, 1.0);
        double base = 0.095 * (1.0 - (dist / (DOMAIN_VORTEX_RADIUS + 2.5)));
        return Math.max(0.0, base * (1.0 - kb * 0.65));
    }
}
