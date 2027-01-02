package com.latexcraft.v3.boss.seraph;

import net.minecraft.core.BlockPos;

/**
 * Pure-Java, zero-allocation, NaN-safe combat math, 3-phase thresholds, flight kinematics,
 * arena unseal geometry, and altar summon guards for Giant Boss #5:
 * {@code latexcraft:v3_prismatic_seraph}.
 */
public final class PrismaticSeraphMath {

    public static final String ENTITY_ID = PrismaticSeraphIds.ENTITY_ID;

    // Canonical Boss #5 Combat Attributes
    public static final double MAX_HEALTH = 880.0;
    public static final double ARMOR = 15.0;
    public static final double ARMOR_TOUGHNESS = 8.0;
    public static final double KNOCKBACK_RESISTANCE = 0.94;
    public static final double ATTACK_DAMAGE = 18.0;
    public static final double MOVEMENT_SPEED = 0.34;
    public static final double FLYING_SPEED = 0.56;
    public static final double FOLLOW_RANGE = 64.0;
    public static final int EXPERIENCE_REWARD = 450;

    // Towering multi-winged hitbox & spawn clearance
    public static final float HITBOX_WIDTH = 2.4F;
    public static final float HITBOX_HEIGHT = 4.2F;
    public static final float EYE_HEIGHT = 3.55F;
    public static final double ALTAR_SPAWN_Y_OFFSET = 3.0;

    // 3-Phase Health Thresholds
    public static final int PHASE_1 = 1;
    public static final int PHASE_2 = 2;
    public static final int PHASE_3 = 3;
    public static final float PHASE_2_HP_THRESHOLD = 0.65F;
    public static final float PHASE_3_HP_THRESHOLD = 0.30F;

    // Synced Boss Action States
    public static final int ACTION_IDLE = 0;
    public static final int ACTION_SHARD_BARRAGE = 1;
    public static final int ACTION_LANCE_DASH = 2;
    public static final int ACTION_LASER_SWEEP = 3;
    public static final int ACTION_REFRACTIVE_DECOYS = 4;
    public static final int ACTION_SUPERNOVA_ASCENT = 5;
    public static final int ACTION_SUPERNOVA_DIVE = 6;

    // Action Timings (ticks, 20 ticks = 1.0s)
    public static final int SHARD_BARRAGE_TELEGRAPH_TICKS = 12;
    public static final int SHARD_BARRAGE_TOTAL_TICKS = 22;

    public static final int LANCE_DASH_TELEGRAPH_TICKS = 14;
    public static final int LANCE_DASH_FLIGHT_TICKS = 14;
    public static final int LANCE_DASH_TOTAL_TICKS = LANCE_DASH_TELEGRAPH_TICKS + LANCE_DASH_FLIGHT_TICKS;
    public static final double LANCE_DASH_HIT_RADIUS = 2.9;

    public static final int LASER_SWEEP_TELEGRAPH_TICKS = 16;
    public static final int LASER_SWEEP_ACTIVE_TICKS = 44;
    public static final int LASER_SWEEP_TOTAL_TICKS = LASER_SWEEP_TELEGRAPH_TICKS + LASER_SWEEP_ACTIVE_TICKS;
    public static final int LASER_SWEEP_SPOKE_COUNT = 4;
    public static final double LASER_SWEEP_RANGE = 16.0;
    public static final double LASER_SWEEP_HALF_WIDTH = 1.35;
    public static final double LASER_SWEEP_VERTICAL_BAND = 3.4;

    public static final int DECOY_DURATION_TICKS = 36;
    public static final double DECOY_RING_RADIUS = 7.5;

    public static final int SUPERNOVA_ASCENT_TICKS = 24;
    public static final int SUPERNOVA_DIVE_MAX_TICKS = 26;
    public static final double SUPERNOVA_ASCENT_HEIGHT = 11.0;
    public static final double SUPERNOVA_DIVE_SPEED = 2.05;
    public static final double SUPERNOVA_INNER_RADIUS = 7.0;
    public static final double SUPERNOVA_OUTER_RADIUS = 15.0;
    public static final float SUPERNOVA_CORE_DAMAGE = 28.0F;
    public static final float SUPERNOVA_OUTER_MIN_DAMAGE = 6.0F;

    public static final int PHASE_SHIFT_ANIM_TICKS = 34;
    public static final int GLOBAL_RECOVERY_TICKS = 14;
    public static final int POST_SUPERNOVA_RECOVERY_TICKS = 24;

    // 3D Flight Altitude Band & Arena Anchor Unseal Bounds (matches v3_boss_arena_prismatic_sanctum)
    public static final double PREFERRED_HOVER_MIN_ABOVE_GROUND = 4.5;
    public static final double PREFERRED_HOVER_MAX_ABOVE_GROUND = 11.5;
    public static final int ARENA_UNSEAL_HALF_XZ = 44;
    public static final int ARENA_UNSEAL_BELOW_Y = 16;
    public static final int ARENA_UNSEAL_ABOVE_Y = 44;

    // Summon Altar Cooldown & Exclusion
    public static final long ALTAR_COOLDOWN_TICKS = 1_200L;
    public static final double ACTIVE_SERAPH_EXCLUSION_RADIUS = 72.0;
    public static final double ANNOUNCEMENT_RADIUS = 72.0;

    // Audio Calibration Constants
    public static final int AMBIENT_SOUND_INTERVAL_TICKS = 280;
    public static final float ENTITY_SOUND_VOLUME = 0.84F;

    // Bliss-Safe Iridescent Prismatic Particle Palette (maxRGB <= 232)
    public static final int PRISM_VIOLET_RGB = 0xB45CF0;
    public static final int PRISM_CYAN_RGB = 0x4CE0EC;
    public static final int PRISM_ROSE_RGB = 0xE664C4;
    public static final int PRISM_GOLD_RGB = 0xE8C864;
    public static final int RESIN_OBSIDIAN_RGB = 0x2A1C40;

    /** Pure-Java outcome of a Prismatic Spire Sanctum altar summoning attempt. */
    public enum AltarSummonDecision {
        ALLOW,
        BLOCKED_WRONG_DIMENSION,
        BLOCKED_PEACEFUL,
        BLOCKED_IN_FLIGHT,
        BLOCKED_ACTIVE_BOSS,
        BLOCKED_COOLDOWN
    }

    /** Inclusive bounding box corners for sealing/unsealing {@code ArenaSealedTrimBlock}. */
    public record ArenaBounds(BlockPos minCorner, BlockPos maxCorner) {}

    private PrismaticSeraphMath() {}

    /** Computes NaN-safe normalized health fraction in {@code [0.0, 1.0]}. */
    public static float computeHealthFraction(float health, float maxHealth) {
        if (!Float.isFinite(health) || !Float.isFinite(maxHealth) || maxHealth <= 0.0F) {
            return 0.0F;
        }
        return Math.clamp(health / maxHealth, 0.0F, 1.0F);
    }

    /**
     * Resolves the 3-phase boss tier for current HP:
     * <ul>
     *   <li>Phase 1: {@code > 65% HP}</li>
     *   <li>Phase 2: {@code <= 65% HP} and {@code > 30% HP}</li>
     *   <li>Phase 3: {@code <= 30% HP}</li>
     * </ul>
     */
    public static int phaseForHealth(float health, float maxHealth) {
        if (!Float.isFinite(health) || !Float.isFinite(maxHealth) || maxHealth <= 0.0F) {
            return PHASE_1;
        }
        float frac = computeHealthFraction(health, maxHealth);
        if (frac <= PHASE_3_HP_THRESHOLD) {
            return PHASE_3;
        }
        if (frac <= PHASE_2_HP_THRESHOLD) {
            return PHASE_2;
        }
        return PHASE_1;
    }

    /** Number of crystalline shards launched per Prismatic Shard Fan Barrage by phase. */
    public static int shardFanCount(int phase) {
        if (phase >= PHASE_3) {
            return 9;
        }
        if (phase == PHASE_2) {
            return 7;
        }
        return 5;
    }

    /**
     * Symmetric yaw spread offset in radians for shard {@code index} in {@code [0, count - 1]}
     * across {@code ±32 deg} (P1), {@code ±42 deg} (P2), or {@code ±50 deg} (P3).
     */
    public static double shardFanAngleOffsetRad(int phase, int index) {
        int count = shardFanCount(phase);
        if (count <= 1) {
            return 0.0;
        }
        int clampedIdx = Math.clamp(index, 0, count - 1);
        double halfArcDeg = phase >= PHASE_3 ? 50.0 : (phase == PHASE_2 ? 42.0 : 32.0);
        double t = (2.0 * clampedIdx / (count - 1)) - 1.0;
        return Math.toRadians(halfArcDeg * t);
    }

    public static float shardDamage(int phase) {
        if (phase >= PHASE_3) {
            return 12.0F;
        }
        if (phase == PHASE_2) {
            return 10.5F;
        }
        return 9.0F;
    }

    public static double shardSpeed(int phase) {
        if (phase >= PHASE_3) {
            return 1.55;
        }
        if (phase == PHASE_2) {
            return 1.40;
        }
        return 1.28;
    }

    public static float lanceDashDamage(int phase) {
        if (phase >= PHASE_3) {
            return 22.0F;
        }
        if (phase == PHASE_2) {
            return 19.0F;
        }
        return 16.0F;
    }

    public static double lanceDashSpeed(int phase) {
        if (phase >= PHASE_3) {
            return 1.85;
        }
        if (phase == PHASE_2) {
            return 1.65;
        }
        return 1.45;
    }

    public static float orbitalLaserDamage(int phase) {
        return phase >= PHASE_3 ? 10.5F : 8.5F;
    }

    /**
     * Exact geometric segment-hit check for the rotating N-spoke Orbital Crystal Ring Laser Sweep.
     * Tests whether relative offset {@code (dx, dy, dz)} from the boss lies within
     * {@code halfWidth} horizontally of any active spoke ray up to {@code maxRange} and inside
     * {@code |dy| <= maxVerticalBand}.
     */
    public static boolean isHitByOrbitalLaserSweep(
            double dx,
            double dy,
            double dz,
            double sweepAngleRad,
            int spokeCount,
            double maxRange,
            double halfWidth,
            double maxVerticalBand
    ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dy) || !Double.isFinite(dz)
                || !Double.isFinite(sweepAngleRad)
                || spokeCount <= 0 || maxRange <= 0.0 || halfWidth <= 0.0 || maxVerticalBand <= 0.0) {
            return false;
        }
        if (Math.abs(dy) > maxVerticalBand) {
            return false;
        }
        double horizDistSq = dx * dx + dz * dz;
        if (horizDistSq < 0.25 || horizDistSq > (maxRange + halfWidth) * (maxRange + halfWidth)) {
            return false;
        }
        double step = (Math.PI * 2.0) / spokeCount;
        double halfWidthSq = halfWidth * halfWidth;
        for (int i = 0; i < spokeCount; i++) {
            double ang = sweepAngleRad + i * step;
            double ux = Math.cos(ang);
            double uz = Math.sin(ang);
            double proj = dx * ux + dz * uz;
            if (proj < 0.5 || proj > maxRange) {
                continue;
            }
            double perp = dx * (-uz) + dz * ux;
            if ((perp * perp) <= halfWidthSq) {
                return true;
            }
        }
        return false;
    }

    public static int decoyCount(int phase) {
        return phase >= PHASE_3 ? 4 : 3;
    }

    public static double decoyOffsetX(int index, int count, double radius, double phaseAngleRad) {
        if (count <= 0 || !Double.isFinite(radius) || !Double.isFinite(phaseAngleRad)) {
            return 0.0;
        }
        double ang = phaseAngleRad + (Math.PI * 2.0 * index) / count;
        return Math.cos(ang) * radius;
    }

    public static double decoyOffsetZ(int index, int count, double radius, double phaseAngleRad) {
        if (count <= 0 || !Double.isFinite(radius) || !Double.isFinite(phaseAngleRad)) {
            return 0.0;
        }
        double ang = phaseAngleRad + (Math.PI * 2.0 * index) / count;
        return Math.sin(ang) * radius;
    }

    /**
     * Twin-zone Phase 3 Supernova Dive-Slam damage: heavy inner core ({@code <= 7.0m}) and
     * refractive outer wave ({@code 7.0m..15.0m}), returning {@code 0.0F} outside range or on NaN.
     */
    public static float computeSupernovaDamage(double horizDist, double vertDist) {
        if (!Double.isFinite(horizDist) || !Double.isFinite(vertDist)
                || horizDist < 0.0 || Math.abs(vertDist) > 6.5 || horizDist > SUPERNOVA_OUTER_RADIUS) {
            return 0.0F;
        }
        if (horizDist <= SUPERNOVA_INNER_RADIUS) {
            double t = horizDist / SUPERNOVA_INNER_RADIUS;
            return (float) (SUPERNOVA_CORE_DAMAGE - 10.0 * t);
        }
        double outerSpan = SUPERNOVA_OUTER_RADIUS - SUPERNOVA_INNER_RADIUS;
        double t = (horizDist - SUPERNOVA_INNER_RADIUS) / outerSpan;
        return (float) (15.0 - (15.0 - SUPERNOVA_OUTER_MIN_DAMAGE) * t);
    }

    public static double computeSupernovaLaunchSpeed(double horizDist, double knockbackResistance) {
        if (!Double.isFinite(horizDist) || horizDist < 0.0 || horizDist > SUPERNOVA_OUTER_RADIUS) {
            return 0.0;
        }
        double kbRes = Double.isFinite(knockbackResistance) ? Math.clamp(knockbackResistance, 0.0, 0.95) : 0.0;
        double falloff = 1.0 - (horizDist / SUPERNOVA_OUTER_RADIUS) * 0.65;
        return 1.85 * falloff * (1.0 - kbRes * 0.72);
    }

    /** Clamps desired aerial altitude safely above ground and within world build limits. */
    public static double clampFlightAltitude(
            double desiredY,
            double groundY,
            int minBuildY,
            int maxBuildY,
            double minAboveGround,
            double maxAboveGround
    ) {
        double safeGround = Double.isFinite(groundY) ? groundY : minBuildY + 64.0;
        double safeDesired = Double.isFinite(desiredY) ? desiredY : (safeGround + minAboveGround);
        double lo = Math.max(minBuildY + 4.0, safeGround + Math.max(1.5, minAboveGround));
        double hi = Math.min(maxBuildY - 8.0, safeGround + Math.max(minAboveGround + 1.0, maxAboveGround));
        if (hi < lo) {
            return lo;
        }
        return Math.clamp(safeDesired, lo, hi);
    }

    /** Computes build-height-clamped arena bounding box around the sanctum altar/anchor. */
    public static ArenaBounds computeArenaUnsealBounds(BlockPos center, int minBuildY, int maxBuildY) {
        BlockPos safeCenter = center != null ? center : BlockPos.ZERO;
        int minY = Math.max(minBuildY, safeCenter.getY() - ARENA_UNSEAL_BELOW_Y);
        int maxY = Math.min(maxBuildY - 1, safeCenter.getY() + ARENA_UNSEAL_ABOVE_Y);
        if (maxY < minY) {
            maxY = minY;
        }
        BlockPos minCorner = new BlockPos(
                safeCenter.getX() - ARENA_UNSEAL_HALF_XZ,
                minY,
                safeCenter.getZ() - ARENA_UNSEAL_HALF_XZ
        );
        BlockPos maxCorner = new BlockPos(
                safeCenter.getX() + ARENA_UNSEAL_HALF_XZ,
                maxY,
                safeCenter.getZ() + ARENA_UNSEAL_HALF_XZ
        );
        return new ArenaBounds(minCorner, maxCorner);
    }

    /** Pure-Java evaluation of Prismatic Spire Sanctum altar summon preconditions. */
    public static AltarSummonDecision evaluateAltarSummon(
            boolean inAllowedDimension,
            boolean peaceful,
            boolean inFlight,
            boolean activeSeraphNearby,
            long lastSummonTick,
            long currentTick
    ) {
        if (!inAllowedDimension) {
            return AltarSummonDecision.BLOCKED_WRONG_DIMENSION;
        }
        if (peaceful) {
            return AltarSummonDecision.BLOCKED_PEACEFUL;
        }
        if (inFlight) {
            return AltarSummonDecision.BLOCKED_IN_FLIGHT;
        }
        if (activeSeraphNearby) {
            return AltarSummonDecision.BLOCKED_ACTIVE_BOSS;
        }
        if (lastSummonTick >= 0L && currentTick >= lastSummonTick
                && (currentTick - lastSummonTick) < ALTAR_COOLDOWN_TICKS) {
            return AltarSummonDecision.BLOCKED_COOLDOWN;
        }
        return AltarSummonDecision.ALLOW;
    }

    /** Remaining whole ceiling seconds on altar cooldown ({@code 0} when ready). */
    public static long remainingAltarCooldownSeconds(long lastSummonTick, long currentTick) {
        if (lastSummonTick < 0L || currentTick < lastSummonTick) {
            return 0L;
        }
        long elapsed = currentTick - lastSummonTick;
        if (elapsed >= ALTAR_COOLDOWN_TICKS) {
            return 0L;
        }
        return (ALTAR_COOLDOWN_TICKS - elapsed + 19L) / 20L;
    }

    public static int shardBarrageCooldown(int phase) {
        return phase >= PHASE_3 ? 52 : (phase == PHASE_2 ? 68 : 82);
    }

    public static int lanceDashCooldown(int phase) {
        return phase >= PHASE_3 ? 64 : (phase == PHASE_2 ? 80 : 96);
    }

    public static int laserSweepCooldown(int phase) {
        return phase >= PHASE_3 ? 112 : 140;
    }

    public static int decoyCooldown(int phase) {
        return phase >= PHASE_3 ? 118 : 148;
    }

    public static int supernovaCooldown() {
        return 145;
    }
}
