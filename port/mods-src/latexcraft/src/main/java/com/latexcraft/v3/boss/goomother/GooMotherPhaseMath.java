package com.latexcraft.v3.boss.goomother;

import net.minecraft.core.BlockPos;

/**
 * Pure-Java deterministic math, combat-phase thresholds, tendril eruption kinematics, gravity-pull
 * physics, arena-unseal bounds, and summon-altar guard logic for
 * {@code latexcraft:v3_primordial_goomother}.
 *
 * <p>Strictly dedicated-server safe (zero client references) and 100% unit-testable without
 * Minecraft registry bootstrap.
 */
public final class GooMotherPhaseMath {

    // Canonical combat attributes (immense 6-block subterranean cavern boss)
    public static final double MAX_HEALTH = 1_080.0;
    public static final double ARMOR = 16.0;
    public static final double ARMOR_TOUGHNESS = 8.0;
    public static final double ATTACK_DAMAGE = 16.0;
    public static final double MOVEMENT_SPEED = 0.25;
    public static final double FOLLOW_RANGE = 64.0;
    public static final double KNOCKBACK_RESISTANCE = 0.95;
    public static final double STEP_HEIGHT = 2.0;
    public static final int EXPERIENCE_REWARD = 450;

    // 6-block subterranean hive hitbox dimensions
    public static final float HITBOX_WIDTH = 4.6F;
    public static final float HITBOX_HEIGHT = 5.8F;
    public static final float EYE_HEIGHT = 3.6F;
    public static final double ALTAR_SPAWN_Y_OFFSET = 1.5;

    // 3-Phase health ratio thresholds (inclusive <= triggers next phase)
    public static final int PHASE_1 = 1;
    public static final int PHASE_2 = 2;
    public static final int PHASE_3 = 3;
    public static final float PHASE_2_THRESHOLD = 0.65F;
    public static final float PHASE_3_THRESHOLD = 0.30F;

    // Tendril & ability geometry / caps
    public static final int TENDRIL_COUNT = 10;
    public static final double ERUPTION_RADIUS = 11.5;
    public static final double FLOODWAVE_RADIUS = 14.0;
    public static final double SPORE_RAIN_RADIUS = 15.0;
    public static final double GRAVITY_PULL_RADIUS = 18.0;
    public static final double MAW_CRUSH_RADIUS = 4.8;
    public static final int MAX_ACTIVE_BROOD_MINIONS = 6;
    public static final int MAX_ACTIVE_GOO_POOLS = 4;
    public static final int MAX_PENDING_BROOD_PODS = 4;

    // Audio throttling & volume safety constants
    public static final int AMBIENT_SOUND_INTERVAL_TICKS = 320;
    public static final float BASE_SOUND_VOLUME = 0.85F;
    public static final float MAX_PLAYSOUND_VOLUME = 1.15F;

    // Arena seal / unseal box half-extents (89x57x89 around Deep Cavern Brood Nexus altar)
    public static final int ARENA_UNSEAL_HALF_XZ = 44;
    public static final int ARENA_UNSEAL_DOWN_Y = 16;
    public static final int ARENA_UNSEAL_UP_Y = 40;

    // Summon altar safety constants
    public static final long ALTAR_COOLDOWN_TICKS = 1_200L;
    public static final double ACTIVE_BOSS_EXCLUSION_RADIUS = 64.0;
    public static final double ANNOUNCEMENT_RADIUS = 64.0;

    /** Pure-Java evaluation outcome for {@link GooMotherSummonAltarBlock} activation guards. */
    public enum SummonDecision {
        ALLOW,
        BLOCKED_PEACEFUL,
        BLOCKED_IN_FLIGHT,
        BLOCKED_ACTIVE_BOSS,
        BLOCKED_COOLDOWN,
        BLOCKED_NEEDS_CATALYST
    }

    private GooMotherPhaseMath() {}

    /** Computes normalized health fraction clamped strictly to {@code [0.0F, 1.0F]}. */
    public static float computeHealthFraction(float health, float maxHealth) {
        if (!Float.isFinite(health) || !Float.isFinite(maxHealth) || maxHealth <= 0.0F) {
            return 0.0F;
        }
        return Math.clamp(health / maxHealth, 0.0F, 1.0F);
    }

    /**
     * Resolves the 1-indexed combat phase for the given HP:
     * <ul>
     *   <li>{@code > 65% HP} -&gt; {@link #PHASE_1} (Seismic 10-Tendril Eruption + Goo Floodwave)</li>
     *   <li>{@code <= 65% HP} and {@code > 30% HP} -&gt; {@link #PHASE_2} (+ Hive Brood-Spawn Pods + Acidic Spore Rain)</li>
     *   <li>{@code <= 30% HP} -&gt; {@link #PHASE_3} (+ Abyssal Maw Gravity Pull + Hive Rampage)</li>
     * </ul>
     */
    public static int computePhaseForHealth(float health, float maxHealth) {
        float frac = computeHealthFraction(health, maxHealth);
        if (frac <= PHASE_3_THRESHOLD) {
            return PHASE_3;
        }
        if (frac <= PHASE_2_THRESHOLD) {
            return PHASE_2;
        }
        return PHASE_1;
    }

    /** Smooth radial falloff damage for seismic eruptions, floodwaves, and concussive maw snaps. */
    public static float computeRadialFalloffDamage(
            float baseDamage,
            double distance,
            double radius,
            double minEdgeFactor
    ) {
        if (!Float.isFinite(baseDamage) || baseDamage <= 0.0F
                || !Double.isFinite(distance) || !Double.isFinite(radius)
                || radius <= 0.0 || distance < 0.0 || distance >= radius) {
            return 0.0F;
        }
        double clampedEdge = Math.clamp(minEdgeFactor, 0.05, 1.0);
        double norm = Math.clamp(distance / radius, 0.0, 1.0);
        double factor = 1.0 - (1.0 - clampedEdge) * norm;
        return (float) (baseDamage * factor);
    }

    /**
     * Computes world XZ coordinates {@code {x, z}} for one of the 10 radial floor-eruption tendrils.
     */
    public static double[] computeTendrilEruptionPoint(
            double centerX,
            double centerZ,
            int tendrilIndex,
            double ringRadius,
            double angleOffsetRad
    ) {
        int safeIndex = Math.floorMod(tendrilIndex, TENDRIL_COUNT);
        double angle = angleOffsetRad + (Math.PI * 2.0 * safeIndex) / TENDRIL_COUNT;
        double r = Math.max(0.0, ringRadius);
        return new double[] {
                centerX + Math.cos(angle) * r,
                centerZ + Math.sin(angle) * r
        };
    }

    /**
     * Computes inward horizontal gravitational pull impulse per tick for Phase 3 Abyssal Maw
     * Gravity Pull (stronger at mid-range, clamped safely so targets never tunnel through blocks).
     */
    public static double computeGravityPullStrength(
            double distance,
            double innerStopRadius,
            double outerRadius,
            boolean rampageActive
    ) {
        if (!Double.isFinite(distance) || distance <= innerStopRadius || distance > outerRadius || outerRadius <= innerStopRadius) {
            return 0.0;
        }
        double norm = (distance - innerStopRadius) / (outerRadius - innerStopRadius);
        double base = 0.075 + 0.065 * (1.0 - norm);
        return rampageActive ? base * 1.22 : base;
    }

    /** Computes how many brood pods may hatch on this cast without exceeding {@link #MAX_ACTIVE_BROOD_MINIONS}. */
    public static int computeBroodPodCount(int phase, int activeNearbyMinions) {
        int remainingCap = Math.max(0, MAX_ACTIVE_BROOD_MINIONS - Math.max(0, activeNearbyMinions));
        if (remainingCap == 0) {
            return 0;
        }
        int desired = phase >= PHASE_3 ? 4 : 3;
        return Math.min(Math.min(desired, MAX_PENDING_BROOD_PODS), remainingCap);
    }

    /** Inclusive minimum corner of the Deep Cavern Brood Nexus {@code ArenaSealedTrimBlock} box. */
    public static BlockPos computeArenaUnsealMin(BlockPos origin) {
        return origin.offset(-ARENA_UNSEAL_HALF_XZ, -ARENA_UNSEAL_DOWN_Y, -ARENA_UNSEAL_HALF_XZ);
    }

    /** Inclusive maximum corner of the Deep Cavern Brood Nexus {@code ArenaSealedTrimBlock} box. */
    public static BlockPos computeArenaUnsealMax(BlockPos origin) {
        return origin.offset(ARENA_UNSEAL_HALF_XZ, ARENA_UNSEAL_UP_Y, ARENA_UNSEAL_HALF_XZ);
    }

    /**
     * Pure-Java decision guard for {@link GooMotherSummonAltarBlock}: enforces Peaceful block,
     * atomic in-flight lock, active nearby boss exclusion, 60-second replay cooldown, and catalyst
     * gate for repeat summons (first awakening on an unactivated dungeon altar may be bare-handed).
     */
    public static SummonDecision evaluateAltarSummon(
            boolean peaceful,
            boolean inFlight,
            boolean activeBossNearby,
            boolean altarAlreadyActivated,
            boolean hasValidCatalyst,
            long lastSummonTick,
            long currentTick
    ) {
        if (peaceful) {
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
        if (altarAlreadyActivated && !hasValidCatalyst) {
            return SummonDecision.BLOCKED_NEEDS_CATALYST;
        }
        return SummonDecision.ALLOW;
    }

    /** Computes whole ceiling seconds remaining on altar cooldown ({@code 0} when ready). */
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
