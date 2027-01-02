package com.latexcraft.v3.boss.juggernaut;

/**
 * Pure-Java combat balance, phase transition, ability geometry, shielding mitigation, and arena
 * unseal bounds math for Giant Boss #4: {@code latexcraft:v3_ferro_juggernaut}.
 *
 * <p>Kept strictly free of Minecraft client and static registry dependencies so JUnit 5 suites can
 * verify every invariant deterministically with NaN/Infinity edge-case coverage.
 */
public final class FerroJuggernautMath {

    public static final String ENTITY_ID = JuggernautBossIds.ENTITY_ID;
    public static final String CORE_DROP_ID = JuggernautBossIds.REACTOR_CORE_ID;
    public static final String SUMMON_ALTAR_ID = JuggernautBossIds.SUMMON_ALTAR_ID;

    // -------------------------------------------------------------------------
    // Colossal 5.5-Block Industrial Mech-Behemoth Base Attributes
    // -------------------------------------------------------------------------
    public static final double MAX_HEALTH = 1_020.0;
    public static final double ARMOR = 22.0;
    public static final double ARMOR_TOUGHNESS = 10.0;
    public static final double KNOCKBACK_RESISTANCE = 0.95;
    public static final double ATTACK_DAMAGE = 20.0;
    public static final double MOVEMENT_SPEED = 0.255;
    public static final double FOLLOW_RANGE = 56.0;
    public static final double STEP_HEIGHT = 2.0;

    public static final float HITBOX_WIDTH = 3.2F;
    public static final float HITBOX_HEIGHT = 5.5F;
    public static final float EYE_HEIGHT = 4.65F;

    // -------------------------------------------------------------------------
    // 3-Phase Thresholds (Phase 1 > 65%, Phase 2 <= 65%, Phase 3 <= 30%)
    // -------------------------------------------------------------------------
    public static final int PHASE_1 = 1;
    public static final int PHASE_2 = 2;
    public static final int PHASE_3 = 3;

    public static final float PHASE_2_THRESHOLD = 0.65F;
    public static final float PHASE_3_THRESHOLD = 0.30F;

    // -------------------------------------------------------------------------
    // Phase 1: Hydraulic Seismic Stomp & Pilebunker Charge
    // -------------------------------------------------------------------------
    public static final int STOMP_WINDUP_TICKS = 22;
    public static final int STOMP_RING_WAVES = 4;
    public static final int STOMP_WAVE_INTERVAL_TICKS = 4;
    public static final double STOMP_RING_STEP_RADIUS = 3.5;
    public static final double STOMP_MAX_RADIUS = 14.0;
    public static final double STOMP_RING_HALF_THICKNESS = 2.1;
    public static final double STOMP_JUMP_DODGE_HEIGHT = 1.35;
    public static final float STOMP_JUMP_DAMAGE_FACTOR = 0.45F;

    public static final int CHARGE_WINDUP_TICKS = 18;
    public static final int CHARGE_DURATION_TICKS = 22;
    public static final double CHARGE_SPEED_BASE = 0.90;
    public static final double CHARGE_SPEED_OVERDRIVE = 1.06;
    public static final double CHARGE_HIT_RANGE = 5.2;
    public static final double CHARGE_HIT_HALF_WIDTH = 2.8;

    // -------------------------------------------------------------------------
    // Phase 2 (<= 65% HP): Twin Pressurized Latex Cannon Volley & Shield Stance
    // -------------------------------------------------------------------------
    public static final int CANNON_WINDUP_TICKS = 16;
    public static final int CANNON_VOLLEY_COUNT = 3;
    public static final int CANNON_VOLLEY_INTERVAL_TICKS = 7;
    public static final double CANNON_SPLASH_RADIUS = 3.5;
    public static final float CANNON_MAX_DAMAGE = 16.0F;
    public static final float CANNON_MIN_DAMAGE = 6.0F;
    public static final double[] CANNON_LEFT_OFFSET_X = {-1.8, -2.6, -1.2};
    public static final double[] CANNON_LEFT_OFFSET_Z = {0.9, -1.6, 2.2};
    public static final double[] CANNON_RIGHT_OFFSET_X = {1.8, 2.6, 1.2};
    public static final double[] CANNON_RIGHT_OFFSET_Z = {-0.9, 1.6, -2.2};

    public static final int SHIELD_DURATION_TICKS = 70;
    public static final float SHIELD_DAMAGE_MULTIPLIER = 0.35F;
    public static final double SHIELD_REFLECT_RADIUS = 4.4;
    public static final float SHIELD_REFLECT_DAMAGE = 5.0F;

    // -------------------------------------------------------------------------
    // Phase 3 (<= 30% HP): Reactor Overdrive Steam-Vent Fury & Arena Unseal Box
    // -------------------------------------------------------------------------
    public static final int OVERDRIVE_WINDUP_TICKS = 20;
    public static final int OVERDRIVE_DURATION_TICKS = 50;
    public static final int OVERDRIVE_VENT_INTERVAL_TICKS = 10;
    public static final int OVERDRIVE_JET_COUNT = 6;
    public static final double OVERDRIVE_VENT_RADIUS = 11.5;
    public static final double OVERDRIVE_JET_HALF_ANGLE_RAD = 0.24;
    public static final float OVERDRIVE_VENT_MAX_DAMAGE = 15.0F;
    public static final float OVERDRIVE_VENT_MIN_DAMAGE = 6.5F;

    // Titan Foundry Citadel Arena Unseal Box (89x51x89 volume centered on summon altar)
    public static final int ARENA_UNSEAL_HORIZONTAL_RADIUS = 44;
    public static final int ARENA_UNSEAL_DOWN = 14;
    public static final int ARENA_UNSEAL_UP = 36;
    public static final long ALTAR_COOLDOWN_TICKS = 1_200L;

    /** Pure-Java evaluation outcome for Titan Foundry summon console guards. */
    public enum SummonDecision {
        ALLOW,
        BLOCKED_PEACEFUL,
        BLOCKED_IN_FLIGHT,
        BLOCKED_ACTIVE_BOSS,
        BLOCKED_COOLDOWN
    }

    // Animation clip durations (ticks, synced via 1-byte entity events)
    public static final int STOMP_ANIM_TICKS = 24;
    public static final int CHARGE_ANIM_TICKS = 26;
    public static final int CANNON_ANIM_TICKS = 24;
    public static final int OVERDRIVE_ANIM_TICKS = 36;
    public static final int PHASE_ROAR_ANIM_TICKS = 34;

    // Calibrated audio limits
    public static final int AMBIENT_SOUND_INTERVAL_TICKS = 320;
    public static final float BOSS_SOUND_VOLUME = 0.85F;

    // Bliss-safe particle palette (industrial amber furnace, molten forge, gunmetal steel, pressurized black latex)
    public static final int AMBER_REACTOR_RGB = 0xE28422;
    public static final int MOLTEN_FORGE_RGB = 0xD44A1E;
    public static final int FERRO_STEEL_RGB = 0x626E7D;
    public static final int PRESSURIZED_LATEX_RGB = 0x1E1A28;
    public static final int STEAM_VENT_RGB = 0xC6CCD4;

    private FerroJuggernautMath() {}

    public static float computeHealthFraction(float health, float maxHealth) {
        if (!Float.isFinite(health) || !Float.isFinite(maxHealth) || maxHealth <= 0.0F) {
            return 0.0F;
        }
        return Math.clamp(health / maxHealth, 0.0F, 1.0F);
    }

    /**
     * Resolves the active combat phase ({@code 1}, {@code 2}, or {@code 3}) from normalized health.
     * Non-finite inputs safely default to {@link #PHASE_1}.
     */
    public static int computePhase(float healthFraction) {
        if (!Float.isFinite(healthFraction)) {
            return PHASE_1;
        }
        if (healthFraction <= PHASE_3_THRESHOLD && healthFraction > 0.0F) {
            return PHASE_3;
        }
        if (healthFraction <= PHASE_2_THRESHOLD && healthFraction > 0.0F) {
            return PHASE_2;
        }
        return PHASE_1;
    }

    /** Returns the expanding shockwave radius for Hydraulic Seismic Stomp wave {@code 0..3}. */
    public static double computeStompRingRadius(int waveIndex) {
        int clamped = Math.clamp(waveIndex, 0, STOMP_RING_WAVES - 1);
        return (clamped + 1) * STOMP_RING_STEP_RADIUS;
    }

    /** True when horizontal distance lies inside the active expanding Hydraulic Seismic Stomp ring. */
    public static boolean isInShockwaveRing(double horizontalDist, double ringRadius, double halfThickness) {
        if (!Double.isFinite(horizontalDist) || !Double.isFinite(ringRadius) || !Double.isFinite(halfThickness)) {
            return false;
        }
        if (horizontalDist < 0.0 || ringRadius <= 0.0 || halfThickness <= 0.0) {
            return false;
        }
        return Math.abs(horizontalDist - ringRadius) <= halfThickness;
    }

    /**
     * Computes Hydraulic Seismic Stomp shockwave damage (scales up in Phase 2/3, tapers gently at
     * outer rings, and rewards jumping clear of outer ground tremors).
     */
    public static float computeStompDamage(int phase, int waveIndex, double heightAboveBossFeet) {
        int p = Math.clamp(phase, PHASE_1, PHASE_3);
        int w = Math.clamp(waveIndex, 0, STOMP_RING_WAVES - 1);
        float base = 18.0F + (p - 1) * 2.5F - w * 1.6F;
        if (Double.isFinite(heightAboveBossFeet) && heightAboveBossFeet > STOMP_JUMP_DODGE_HEIGHT && w >= 1) {
            base *= STOMP_JUMP_DAMAGE_FACTOR;
        }
        return Math.max(4.0F, base);
    }

    public static double computeChargeSpeed(int phase) {
        return phase >= PHASE_3 ? CHARGE_SPEED_OVERDRIVE : CHARGE_SPEED_BASE;
    }

    public static float computeChargeDamage(int phase) {
        int p = Math.clamp(phase, PHASE_1, PHASE_3);
        return 20.0F + (p - 1) * 3.0F;
    }

    /**
     * Checks whether a target offset {@code (dx, dy, dz)} from the Juggernaut falls inside the
     * forward Pilebunker Charge impact envelope along normalized heading {@code (fwdX, fwdZ)}.
     */
    public static boolean isInPilebunkerHitbox(
            double dx,
            double dy,
            double dz,
            double fwdX,
            double fwdZ
    ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dy) || !Double.isFinite(dz)
                || !Double.isFinite(fwdX) || !Double.isFinite(fwdZ)) {
            return false;
        }
        if (dy < -1.5 || dy > 4.6) {
            return false;
        }
        double fLen = Math.hypot(fwdX, fwdZ);
        if (fLen < 1.0E-5) {
            return false;
        }
        double nx = fwdX / fLen;
        double nz = fwdZ / fLen;
        double forwardProj = dx * nx + dz * nz;
        if (forwardProj < -0.5 || forwardProj > CHARGE_HIT_RANGE) {
            return false;
        }
        double lateral = Math.abs(dx * (-nz) + dz * nx);
        return lateral <= CHARGE_HIT_HALF_WIDTH;
    }

    /** Radial splash damage for Twin Pressurized Latex Cannon Volley impacts. */
    public static float computeCannonSplashDamage(double dist, int phase) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist > CANNON_SPLASH_RADIUS) {
            return 0.0F;
        }
        double t = 1.0 - (dist / CANNON_SPLASH_RADIUS);
        float phaseBonus = phase >= PHASE_3 ? 2.5F : 0.0F;
        return (float) (CANNON_MIN_DAMAGE + (CANNON_MAX_DAMAGE - CANNON_MIN_DAMAGE) * t) + phaseBonus;
    }

    /**
     * Applies Industrial Shielding Stance 65% damage reduction to non-armor-bypassing attacks.
     * Never returns NaN or negative damage.
     */
    public static float computeShieldedDamage(float rawDamage, boolean shieldingActive, boolean bypassesInvulnerability) {
        if (!Float.isFinite(rawDamage) || rawDamage <= 0.0F) {
            return 0.0F;
        }
        if (!shieldingActive || bypassesInvulnerability) {
            return rawDamage;
        }
        return rawDamage * SHIELD_DAMAGE_MULTIPLIER;
    }

    /**
     * Checks whether a horizontal offset {@code (dx, dz)} lies inside any of the {@code jetCount}
     * rotating pressurized steam-vent plumes during Phase 3 Reactor Overdrive Steam-Vent Fury.
     */
    public static boolean isInSteamVentJet(
            double dx,
            double dz,
            double baseAngleRad,
            int jetCount,
            double maxRadius
    ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dz)
                || !Double.isFinite(baseAngleRad) || !Double.isFinite(maxRadius)) {
            return false;
        }
        if (jetCount <= 0 || maxRadius <= 0.0) {
            return false;
        }
        double dist = Math.hypot(dx, dz);
        if (dist > maxRadius) {
            return false;
        }
        // Close core blast zone around the overheated reactor chassis always hits
        if (dist <= 3.0) {
            return true;
        }
        double targetAngle = Math.atan2(dz, dx);
        double sector = (Math.PI * 2.0) / jetCount;
        double rel = ((targetAngle - baseAngleRad) % sector + sector) % sector;
        double distToJet = Math.min(rel, sector - rel);
        return distToJet <= OVERDRIVE_JET_HALF_ANGLE_RAD;
    }

    public static float computeOverdriveVentDamage(double dist) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist > OVERDRIVE_VENT_RADIUS) {
            return 0.0F;
        }
        double t = 1.0 - (dist / OVERDRIVE_VENT_RADIUS);
        return (float) (OVERDRIVE_VENT_MIN_DAMAGE + (OVERDRIVE_VENT_MAX_DAMAGE - OVERDRIVE_VENT_MIN_DAMAGE) * t);
    }

    public static int clampArenaBoxY(int y, int minBuildY, int maxBuildYExclusive) {
        int hi = Math.max(minBuildY, maxBuildYExclusive - 1);
        return Math.clamp(y, minBuildY, hi);
    }

    /** Pure-Java summon console decision evaluation (zero Minecraft bootstrap dependency). */
    public static SummonDecision evaluateSummonAttempt(
            boolean peacefulDifficulty,
            boolean inFlight,
            boolean activeBossNearby,
            long lastSummonTick,
            long currentTick
    ) {
        if (peacefulDifficulty) {
            return SummonDecision.BLOCKED_PEACEFUL;
        }
        if (inFlight) {
            return SummonDecision.BLOCKED_IN_FLIGHT;
        }
        if (activeBossNearby) {
            return SummonDecision.BLOCKED_ACTIVE_BOSS;
        }
        if (lastSummonTick >= 0L && currentTick >= lastSummonTick
                && (currentTick - lastSummonTick) < ALTAR_COOLDOWN_TICKS) {
            return SummonDecision.BLOCKED_COOLDOWN;
        }
        return SummonDecision.ALLOW;
    }

    /** Pure-Java remaining summon console cooldown in ceiling seconds ({@code 0} when ready). */
    public static long computeRemainingCooldownSeconds(long lastSummonTick, long currentTick) {
        if (lastSummonTick < 0L || currentTick < lastSummonTick) {
            return 0L;
        }
        long elapsed = currentTick - lastSummonTick;
        if (elapsed >= ALTAR_COOLDOWN_TICKS) {
            return 0L;
        }
        return ((ALTAR_COOLDOWN_TICKS - elapsed) + 19L) / 20L;
    }
}
