package com.latexcraft.v3.boss.leviathan;

/**
 * Pure-Java deterministic combat math, 3-phase thresholds, attack geometries, audio calibration
 * limits, and arena unsealing bounds for Giant Boss #1:
 * {@code latexcraft:v3_obsidian_leviathan} (The Obsidian Latex Leviathan).
 *
 * <p>100% NaN/Infinity-safe, zero allocations, strictly dedicated-server safe.
 */
public final class ObsidianLeviathanMath {

    public static final String ENTITY_ID = ObsidianLeviathanIds.ENTITY_ID;
    public static final String TROPHY_ID = ObsidianLeviathanIds.HEART_ITEM_ID;
    public static final String ALTAR_ID = ObsidianLeviathanIds.SUMMON_ALTAR_ID;

    // -------------------------------------------------------------------------
    // Core Boss Attributes (Colossal 3.2x Volcanic Serpentine Mega-Boss)
    // -------------------------------------------------------------------------
    public static final double MAX_HEALTH = 920.0;
    public static final double ARMOR = 16.0;
    public static final double ARMOR_TOUGHNESS = 8.0;
    public static final double KNOCKBACK_RESISTANCE = 0.96;
    public static final double ATTACK_DAMAGE = 18.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double FOLLOW_RANGE = 48.0;
    public static final double STEP_HEIGHT = 2.0;
    public static final double ENTITY_SCALE = 3.2;

    /** Base unscaled hitbox; with Attributes.SCALE=3.2 effective hitbox is 3.36w x 4.32h. */
    public static final float BASE_HITBOX_WIDTH = 1.05F;
    public static final float BASE_HITBOX_HEIGHT = 1.35F;
    public static final float BASE_EYE_HEIGHT = 1.08F;

    public static final int XP_REWARD = 450;

    // -------------------------------------------------------------------------
    // 3 Distinct Boss Phases
    // -------------------------------------------------------------------------
    public static final int PHASE_1_MOLTEN_COIL = 1;
    public static final int PHASE_2_PRESSURIZED_BREATH = 2;
    public static final int PHASE_3_CALDERA_FURY = 3;

    public static final float PHASE_2_HP_THRESHOLD = 0.65F;
    public static final float PHASE_3_HP_THRESHOLD = 0.30F;

    // -------------------------------------------------------------------------
    // Telegraphed Attack State Machine Constants
    // -------------------------------------------------------------------------
    public static final int ATTACK_IDLE = 0;
    public static final int ATTACK_GEYSER_SLAM = 1;
    public static final int ATTACK_COIL_SWEEP = 2;
    public static final int ATTACK_BREATH_WAVE = 3;
    public static final int ATTACK_SHARD_RING = 4;
    public static final int ATTACK_CALDERA_ERUPTION = 5;

    // Windup telegraph & animation durations (ticks)
    public static final int GEYSER_WINDUP_TICKS = 22;
    public static final int GEYSER_ANIM_TICKS = 26;
    public static final int COIL_WINDUP_TICKS = 18;
    public static final int COIL_ANIM_TICKS = 24;
    public static final int BREATH_WINDUP_TICKS = 22;
    public static final int BREATH_CHANNEL_TICKS = 36;
    public static final int BREATH_ANIM_TICKS = 38;
    public static final int SHARD_WINDUP_TICKS = 20;
    public static final int SHARD_ANIM_TICKS = 28;
    public static final int ERUPTION_WINDUP_TICKS = 26;
    public static final int ERUPTION_WAVE_COUNT = 5;
    public static final int ERUPTION_WAVE_INTERVAL_TICKS = 12;
    public static final int ERUPTION_ANIM_TICKS = 64;
    public static final int ROAR_ANIM_TICKS = 34;

    // Attack ranges, radii & damage tuning
    public static final double GEYSER_SLAM_CORE_RADIUS = 5.5;
    public static final double GEYSER_PLUME_INNER_DIST = 5.5;
    public static final double GEYSER_PLUME_OUTER_DIST = 9.5;
    public static final double GEYSER_PLUME_HIT_RADIUS = 2.8;
    public static final float GEYSER_BASE_DAMAGE = 16.0F;

    public static final double COIL_SWEEP_RANGE = 10.5;
    /** 210-degree wide serpentine sweep => cos(105 deg) ~= -0.2588. */
    public static final double COIL_SWEEP_MIN_DOT = -0.2588;
    public static final float COIL_BASE_DAMAGE = 15.0F;

    public static final double BREATH_RANGE = 16.0;
    /** 52-degree total cone (26 deg half-angle) => cos(26 deg) ~= 0.8988. */
    public static final double BREATH_CONE_MIN_DOT = 0.8988;
    public static final double BREATH_MAX_VERTICAL_DELTA = 4.5;
    public static final float BREATH_TICK_DAMAGE = 6.5F;

    public static final double SHARD_INNER_RING_RADIUS = 6.2;
    public static final double SHARD_OUTER_RING_RADIUS = 11.4;
    public static final double SHARD_RING_HALF_WIDTH = 2.3;
    public static final int SHARD_RING_SPOKES = 12;
    public static final float SHARD_BASE_DAMAGE = 14.0F;

    public static final double ERUPTION_PLUME_RADIUS = 3.6;
    public static final float ERUPTION_MAX_DAMAGE = 18.0F;
    public static final float ERUPTION_MIN_DAMAGE = 7.5F;
    public static final double PHASE_3_SPEED_BONUS = 0.055;

    /** Deterministic Caldera Eruption plume offsets around the locked target anchor (3 plumes per wave). */
    public static final double[][] ERUPTION_PLUME_OFFSET_X = {
            { 0.0,  4.2, -4.2},
            { 3.0, -3.5,  0.0},
            {-4.8,  4.8,  1.5},
            { 1.8, -2.5,  5.6},
            {-1.5,  3.8, -5.2}
    };
    public static final double[][] ERUPTION_PLUME_OFFSET_Z = {
            { 0.0,  2.8, -2.8},
            {-4.2,  3.4,  5.2},
            { 2.0, -2.2, -5.4},
            { 4.6, -4.4, -1.2},
            {-3.8,  4.2,  2.4}
    };

    // Arena seal / unseal half-extents centered on Caldera Mega-Crucible summon altar
    public static final int ARENA_BOX_HALF_XZ = 42;
    public static final int ARENA_BOX_DOWN_Y = 16;
    public static final int ARENA_BOX_UP_Y = 44;
    public static final long ALTAR_COOLDOWN_TICKS = 1_200L;

    /** Pure-Java decision outcome for unit-testable Leviathan altar summon guards. */
    public enum AltarSummonDecision {
        ALLOW,
        BLOCKED_WRONG_DIMENSION,
        BLOCKED_PEACEFUL,
        BLOCKED_IN_FLIGHT,
        BLOCKED_ACTIVE_BOSS,
        BLOCKED_COOLDOWN
    }

    /** Pure-Java guard evaluating dimension, difficulty, in-flight lock, active boss &amp; cooldown. */
    public static AltarSummonDecision evaluateAltarSummon(
            boolean inLatexDimension,
            boolean isPeaceful,
            boolean inFlight,
            boolean activeBossNearby,
            long lastSummonTick,
            long currentTick
    ) {
        if (!inLatexDimension) {
            return AltarSummonDecision.BLOCKED_WRONG_DIMENSION;
        }
        if (isPeaceful) {
            return AltarSummonDecision.BLOCKED_PEACEFUL;
        }
        if (inFlight) {
            return AltarSummonDecision.BLOCKED_IN_FLIGHT;
        }
        if (activeBossNearby) {
            return AltarSummonDecision.BLOCKED_ACTIVE_BOSS;
        }
        if (lastSummonTick >= 0L && currentTick >= lastSummonTick
                && (currentTick - lastSummonTick) < ALTAR_COOLDOWN_TICKS) {
            return AltarSummonDecision.BLOCKED_COOLDOWN;
        }
        return AltarSummonDecision.ALLOW;
    }

    /** Pure-Java remaining altar cooldown in whole ceiling seconds ({@code 0} when ready). */
    public static long computeAltarCooldownSeconds(long lastSummonTick, long currentTick) {
        if (lastSummonTick < 0L || currentTick < lastSummonTick) {
            return 0L;
        }
        long elapsed = currentTick - lastSummonTick;
        if (elapsed >= ALTAR_COOLDOWN_TICKS) {
            return 0L;
        }
        return ((ALTAR_COOLDOWN_TICKS - elapsed) + 19L) / 20L;
    }

    // Audio calibration bounds (strictly satisfying SoundBalanceRegressionTest + brief)
    public static final int AMBIENT_SOUND_INTERVAL = 320;
    public static final float BASE_SOUND_VOLUME = 0.85F;
    public static final float MAX_PLAYSOUND_VOLUME = 1.10F;
    public static final long TELEGRAPH_SFX_COOLDOWN_TICKS = 16L;

    // Bliss-safe volcanic particle RGB constants
    public static final int OBSIDIAN_LATEX_RGB = 0x1A131C;
    public static final int CRIMSON_MAGMA_RGB = 0xD92B2B;
    public static final int MOLTEN_EMBER_RGB = 0xE6641E;
    public static final int VOLCANIC_ASH_RGB = 0x3A2C32;

    private ObsidianLeviathanMath() {}

    /** Returns normalized health fraction in {@code [0.0, 1.0]} with NaN/Infinity safety. */
    public static float computeHealthFraction(float health, float maxHealth) {
        if (!Float.isFinite(health) || !Float.isFinite(maxHealth) || maxHealth <= 0.0F) {
            return 0.0F;
        }
        return Math.clamp(health / maxHealth, 0.0F, 1.0F);
    }

    /**
     * Resolves the Leviathan's 3-phase state from normalized HP fraction:
     * <ul>
     *   <li>Phase 1 ({@code > 65%} HP): Molten Geyser Slam + Magma Coil Sweep</li>
     *   <li>Phase 2 ({@code <= 65%} and {@code > 30%} HP): Pressurized Breath Wave + Obsidian Shard Ring</li>
     *   <li>Phase 3 ({@code <= 30%} HP): Caldera Eruption Fury</li>
     * </ul>
     */
    public static int resolvePhase(float healthFraction) {
        if (!Float.isFinite(healthFraction) || healthFraction <= 0.0F) {
            return PHASE_1_MOLTEN_COIL;
        }
        if (healthFraction <= PHASE_3_HP_THRESHOLD) {
            return PHASE_3_CALDERA_FURY;
        }
        if (healthFraction <= PHASE_2_HP_THRESHOLD) {
            return PHASE_2_PRESSURIZED_BREATH;
        }
        return PHASE_1_MOLTEN_COIL;
    }

    /** Computes radial Molten Geyser Slam damage with distance falloff and phase escalation. */
    public static float computeGeyserSlamDamage(double dist, int phase) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist > GEYSER_SLAM_CORE_RADIUS) {
            return 0.0F;
        }
        float phaseMult = phase >= PHASE_3_CALDERA_FURY ? 1.25F
                : (phase >= PHASE_2_PRESSURIZED_BREATH ? 1.12F : 1.0F);
        double falloff = 1.0 - (dist / GEYSER_SLAM_CORE_RADIUS) * 0.45;
        return (float) (GEYSER_BASE_DAMAGE * phaseMult * falloff);
    }

    /** Tests whether horizontal delta {@code (dx, dz)} lies inside the 210-degree Magma Coil Sweep arc. */
    public static boolean isInCoilSweepArc(double dx, double dz, double fwdX, double fwdZ, double maxRange) {
        if (!Double.isFinite(dx) || !Double.isFinite(dz)
                || !Double.isFinite(fwdX) || !Double.isFinite(fwdZ)
                || !Double.isFinite(maxRange) || maxRange <= 0.0) {
            return false;
        }
        double distSq = dx * dx + dz * dz;
        if (distSq > maxRange * maxRange) {
            return false;
        }
        if (distSq <= 2.25) {
            return true;
        }
        double invDist = 1.0 / Math.sqrt(distSq);
        double fwdLen = Math.hypot(fwdX, fwdZ);
        if (fwdLen <= 1.0E-6) {
            return false;
        }
        double dot = (dx * invDist) * (fwdX / fwdLen) + (dz * invDist) * (fwdZ / fwdLen);
        return dot >= COIL_SWEEP_MIN_DOT;
    }

    public static float computeCoilSweepDamage(int phase) {
        if (phase >= PHASE_3_CALDERA_FURY) {
            return COIL_BASE_DAMAGE * 1.28F;
        }
        if (phase >= PHASE_2_PRESSURIZED_BREATH) {
            return COIL_BASE_DAMAGE * 1.14F;
        }
        return COIL_BASE_DAMAGE;
    }

    /** Tests whether target offset {@code (dx, dy, dz)} lies inside the Pressurized Molten-Latex Breath cone. */
    public static boolean isInBreathWaveCone(
            double dx,
            double dy,
            double dz,
            double fwdX,
            double fwdZ,
            double maxRange
    ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dy) || !Double.isFinite(dz)
                || !Double.isFinite(fwdX) || !Double.isFinite(fwdZ)
                || !Double.isFinite(maxRange) || maxRange <= 0.0) {
            return false;
        }
        if (Math.abs(dy) > BREATH_MAX_VERTICAL_DELTA) {
            return false;
        }
        double distSq = dx * dx + dz * dz;
        if (distSq < 1.0 || distSq > maxRange * maxRange) {
            return false;
        }
        double fwdLen = Math.hypot(fwdX, fwdZ);
        if (fwdLen <= 1.0E-6) {
            return false;
        }
        double invDist = 1.0 / Math.sqrt(distSq);
        double dot = (dx * invDist) * (fwdX / fwdLen) + (dz * invDist) * (fwdZ / fwdLen);
        return dot >= BREATH_CONE_MIN_DOT;
    }

    public static float computeBreathTickDamage(int phase) {
        return phase >= PHASE_3_CALDERA_FURY ? BREATH_TICK_DAMAGE * 1.25F : BREATH_TICK_DAMAGE;
    }

    /** Computes Obsidian Shard Ring band damage (zero outside ring annulus). */
    public static float computeShardRingDamage(double dist, double ringRadius, double ringHalfWidth, int phase) {
        if (!Double.isFinite(dist) || !Double.isFinite(ringRadius) || !Double.isFinite(ringHalfWidth)
                || ringHalfWidth <= 0.0) {
            return 0.0F;
        }
        double bandOffset = Math.abs(dist - ringRadius);
        if (bandOffset > ringHalfWidth) {
            return 0.0F;
        }
        float phaseMult = phase >= PHASE_3_CALDERA_FURY ? 1.22F : 1.0F;
        double sharpness = 1.0 - (bandOffset / ringHalfWidth) * 0.40;
        return (float) (SHARD_BASE_DAMAGE * phaseMult * sharpness);
    }

    /** Computes Phase-3 Caldera Eruption Fury plume splash damage with smooth radial attenuation. */
    public static float computeCalderaEruptionDamage(double dist) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist > ERUPTION_PLUME_RADIUS) {
            return 0.0F;
        }
        double t = dist / ERUPTION_PLUME_RADIUS;
        return (float) (ERUPTION_MAX_DAMAGE + (ERUPTION_MIN_DAMAGE - ERUPTION_MAX_DAMAGE) * t);
    }

    /** Clamps a world Y coordinate cleanly into {@code [minY, maxY]} for safe arena box unsealing. */
    public static int clampWorldY(int y, int minY, int maxY) {
        if (minY > maxY) {
            return minY;
        }
        return Math.clamp(y, minY, maxY);
    }
}
