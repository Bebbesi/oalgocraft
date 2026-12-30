package com.latexcraft.v2.relic;

/**
 * Pure-Java, allocation-free combat and passive charm math for Wave v1.0.66 Boss 9 &amp; Boss 10
 * Pantheon Arsenal ({@link ModRelicPantheonV8} and {@link BossCharmEventsV8}).
 */
public final class PantheonV8Math {

    // -------------------------------------------------------------------------
    // Boss 9 Signature Weapon: Archon's Eclipse Scythe (archon_eclipse_scythe)
    // -------------------------------------------------------------------------
    public static final int SCYTHE_DURABILITY = 1_650;
    /** 1.0 base + 11.5 = 12.5 total melee attack damage. */
    public static final float SCYTHE_ATTACK_DAMAGE_MODIFIER = 11.5F;
    /** 4.0 base - 2.65 = 1.35 melee attack speed. */
    public static final float SCYTHE_ATTACK_SPEED_MODIFIER = -2.65F;
    public static final double SCYTHE_REACH_BONUS = 1.25;
    public static final int SCYTHE_COOLDOWN_TICKS = 90;
    public static final double SCYTHE_RIFT_RADIUS = 7.5;
    /** cos(55 deg) = ~0.5736 -> sweeping 110-degree forward crescent arc. */
    public static final double SCYTHE_RIFT_MIN_COS = 0.5736;
    public static final float SCYTHE_RIFT_DAMAGE = 12.5F;
    public static final int SCYTHE_RIFT_WEAKNESS_TICKS = 80;
    public static final int SCYTHE_RIFT_DARKNESS_TICKS = 60;
    public static final int SCYTHE_MELEE_WEAKNESS_TICKS = 60;
    public static final double SCYTHE_SHADOW_STEP_BLOCKS = 3.2;
    public static final int SCYTHE_GOLD_RGB = 0xE6B84C;
    public static final int SCYTHE_VIOLET_RGB = 0x8F42E6;
    public static final int SCYTHE_ROSE_RGB = 0xDC5A9E;

    // -------------------------------------------------------------------------
    // Boss 10 Signature Weapon: Hydra Queen's Velvet Glaive (hydra_velvet_glaive)
    // -------------------------------------------------------------------------
    public static final int GLAIVE_DURABILITY = 1_650;
    /** 1.0 base + 11.0 = 12.0 total melee attack damage. */
    public static final float GLAIVE_ATTACK_DAMAGE_MODIFIER = 11.0F;
    /** 4.0 base - 2.55 = 1.45 melee attack speed. */
    public static final float GLAIVE_ATTACK_SPEED_MODIFIER = -2.55F;
    public static final double GLAIVE_REACH_BONUS = 1.50;
    public static final int GLAIVE_COOLDOWN_TICKS = 90;
    public static final double GLAIVE_LASH_REACH = 10.5;
    public static final double GLAIVE_LASH_CORRIDOR_RADIUS = 1.35;
    public static final double[] GLAIVE_TENDRIL_ANGLES_RAD = {
            Math.toRadians(-24.0),
            0.0,
            Math.toRadians(24.0)
    };
    public static final float GLAIVE_LASH_BASE_DAMAGE = 9.5F;
    public static final float GLAIVE_MULTI_LASH_BONUS = 3.0F;
    public static final int GLAIVE_LASH_POISON_TICKS = 80;
    public static final int GLAIVE_LASH_SLOWNESS_TICKS = 50;
    public static final int GLAIVE_MELEE_POISON_TICKS = 60;
    public static final int GLAIVE_VELVET_RGB = 0xC83C8A;
    public static final int GLAIVE_CYAN_RGB = 0x38D8E4;
    public static final int GLAIVE_ORCHID_RGB = 0x9C46DC;

    // -------------------------------------------------------------------------
    // Boss 9 & Boss 10 Relic Charms (archon_eclipse_charm, hydra_regeneration_charm)
    // -------------------------------------------------------------------------
    public static final long PASSIVE_TICK_INTERVAL = 20L;
    public static final long GLIDE_POLL_INTERVAL = 4L;
    public static final int STANDARD_BUFF_DURATION_TICKS = 65;
    public static final int STANDARD_BUFF_REFRESH_THRESHOLD_TICKS = 35;
    public static final int ARCHON_SPEED_AMPLIFIER = 1; // Speed II
    public static final int ARCHON_SLOW_FALL_DURATION_TICKS = 24;
    public static final int ARCHON_SLOW_FALL_REFRESH_THRESHOLD_TICKS = 14;
    public static final double ARCHON_GLIDE_MIN_FALL_VELOCITY = -0.14;
    public static final double ARCHON_GLIDE_MIN_FALL_DISTANCE = 1.2;
    /** 120t duration with 55t refresh threshold never stalls Minecraft's 50-tick Regen I heal cycle. */
    public static final int HYDRA_REGEN_DURATION_TICKS = 120;
    public static final int HYDRA_REGEN_REFRESH_THRESHOLD_TICKS = 55;

    private PantheonV8Math() {}

    public static boolean shouldTickPassive(long gameTime, int entityId) {
        return Math.floorMod(gameTime + entityId, PASSIVE_TICK_INTERVAL) == 0L;
    }

    public static boolean shouldPollGlide(long gameTime, int entityId) {
        return Math.floorMod(gameTime + entityId, GLIDE_POLL_INTERVAL) == 0L;
    }

    /**
     * Returns {@code true} when {@code archon_eclipse_charm} should apply feathered eclipse Slow-Fall
     * glide (airborne, falling, not sneaking, and not swimming in water).
     */
    public static boolean shouldGrantEclipseSlowFall(
            boolean onGround,
            boolean isShiftKeyDown,
            double deltaY,
            double fallDistance,
            boolean isInWater
    ) {
        if (onGround || isShiftKeyDown || isInWater) {
            return false;
        }
        if (Double.isFinite(deltaY) && deltaY <= ARCHON_GLIDE_MIN_FALL_VELOCITY) {
            return true;
        }
        return Double.isFinite(fallDistance) && fallDistance >= ARCHON_GLIDE_MIN_FALL_DISTANCE;
    }

    /**
     * Pure-Java sweeping crescent test for {@code archon_eclipse_scythe}'s Twilight Rift Slash.
     * Targets within {@code 1.85} blocks always hit (close point-blank slash); targets further out
     * up to {@link #SCYTHE_RIFT_RADIUS} must lie inside the 110-degree forward cone.
     */
    public static boolean isTargetInEclipseSlashArc(
            double ox,
            double oy,
            double oz,
            double fwdX,
            double fwdZ,
            double tx,
            double ty,
            double tz
    ) {
        if (!Double.isFinite(ox) || !Double.isFinite(tx) || !Double.isFinite(fwdX) || !Double.isFinite(fwdZ)) {
            return false;
        }
        double dx = tx - ox;
        double dy = ty - oy;
        double dz = tz - oz;
        if (Math.abs(dy) > 3.2) {
            return false;
        }
        double horizSq = dx * dx + dz * dz;
        if (horizSq > SCYTHE_RIFT_RADIUS * SCYTHE_RIFT_RADIUS) {
            return false;
        }
        if (horizSq <= 1.85 * 1.85) {
            return true;
        }
        double fwdLen = Math.hypot(fwdX, fwdZ);
        if (fwdLen < 1.0e-5) {
            return false;
        }
        double horizLen = Math.sqrt(horizSq);
        double dot = (dx * fwdX + dz * fwdZ) / (horizLen * fwdLen);
        return dot >= SCYTHE_RIFT_MIN_COS;
    }

    /** Computes knockback-resistance-scaled inward vortex pull speed for Eclipse Rift Slash. */
    public static double computeEclipsePullSpeed(double knockbackResistance) {
        double kb = Double.isFinite(knockbackResistance) ? Math.clamp(knockbackResistance, 0.0, 1.0) : 0.0;
        return 0.52 * (1.0 - kb * 0.72);
    }

    /**
     * Pure-Java ray-corridor intersection for one tendril of {@code hydra_velvet_glaive}'s
     * Tri-Tendril Lash.
     */
    public static boolean isTargetInTendrilCorridor(
            double ox,
            double oy,
            double oz,
            double dirX,
            double dirY,
            double dirZ,
            double length,
            double tx,
            double ty,
            double tz,
            double halfWidth
    ) {
        if (!Double.isFinite(length) || length <= 0.0 || !Double.isFinite(tx)) {
            return false;
        }
        double rx = tx - ox;
        double ry = ty - oy;
        double rz = tz - oz;
        double proj = rx * dirX + ry * dirY + rz * dirZ;
        if (proj < -0.5 || proj > length + 0.75) {
            return false;
        }
        double clampedProj = Math.clamp(proj, 0.0, length);
        double px = rx - dirX * clampedProj;
        double py = ry - dirY * clampedProj;
        double pz = rz - dirZ * clampedProj;
        double radius = GLAIVE_LASH_CORRIDOR_RADIUS + (Double.isFinite(halfWidth) ? Math.max(0.0, halfWidth) : 0.0);
        return (px * px + py * py + pz * pz) <= radius * radius;
    }

    /** Computes total Tri-Tendril Lash damage when {@code tendrilHits} (1..3) connect on a target. */
    public static float computeHydraLashDamage(int tendrilHits) {
        if (tendrilHits <= 0) {
            return 0.0F;
        }
        int clamped = Math.min(3, tendrilHits);
        return GLAIVE_LASH_BASE_DAMAGE + (clamped - 1) * GLAIVE_MULTI_LASH_BONUS;
    }

    /** Computes knockback-resistance-scaled inward snare pull speed for Tri-Tendril Lash. */
    public static double computeHydraSnarePullSpeed(double knockbackResistance) {
        double kb = Double.isFinite(knockbackResistance) ? Math.clamp(knockbackResistance, 0.0, 1.0) : 0.0;
        return 0.58 * (1.0 - kb * 0.75);
    }

    public static boolean shouldRefreshEffect(
            int currentDurationTicks,
            int currentAmplifier,
            int targetAmplifier,
            int refreshThresholdTicks
    ) {
        return BossRelicCharmMath.shouldRefreshEffect(
                currentDurationTicks,
                currentAmplifier,
                targetAmplifier,
                refreshThresholdTicks
        );
    }
}
