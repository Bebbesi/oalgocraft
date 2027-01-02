package com.latexcraft.v3.boss.kraken;

/**
 * Pure-Java combat balance, 3-phase threshold logic, sweeping 8-tentacle lash geometry,
 * bioluminescent ink-latex blindness wave math, abyssal whirlpool spiral pull physics, phosphor
 * orb volley spread trajectories, radiant deep-trench tempest twin-wave damage, and arena unseal
 * box bounds for Giant Boss #3: {@code latexcraft:v3_abyssal_kraken_empress}.
 *
 * <p>Strictly zero Minecraft runtime imports so JUnit 5 tests can exhaustively verify every combat
 * formula, NaN/Infinity guard, and phase threshold without bootstrapping registries.
 */
public final class KrakenEmpressMath {

    public static final String ENTITY_ID = "v3_abyssal_kraken_empress";
    public static final String PHOSPHOR_ORB_ENTITY_ID = "v3_kraken_phosphor_orb";
    public static final String SUMMON_ALTAR_ID = "v3_kraken_summon_altar";
    public static final String ABYSSAL_PEARL_ID = "v3_kraken_abyssal_pearl";
    public static final String SPAWN_EGG_ID = "v3_abyssal_kraken_empress_spawn_egg";

    // Sound event IDs
    public static final String SOUND_AMBIENT_ID = "v3_kraken_ambient";
    public static final String SOUND_ROAR_ID = "v3_kraken_roar";
    public static final String SOUND_LASH_ID = "v3_kraken_lash";
    public static final String SOUND_WHIRLPOOL_ID = "v3_kraken_whirlpool";
    public static final String SOUND_ORB_ID = "v3_kraken_orb";
    public static final String SOUND_TEMPEST_ID = "v3_kraken_tempest";
    public static final String SOUND_HURT_ID = "v3_kraken_hurt";
    public static final String SOUND_DEATH_ID = "v3_kraken_death";

    // Core Boss #3 attributes
    public static final float HITBOX_WIDTH = 4.2F;
    public static final float HITBOX_HEIGHT = 4.4F;
    public static final float EYE_HEIGHT = 3.1F;
    public static final double MAX_HEALTH = 960.0;
    public static final double ARMOR = 14.0;
    public static final double ARMOR_TOUGHNESS = 6.0;
    public static final double KNOCKBACK_RESISTANCE = 0.95;
    public static final double ATTACK_DAMAGE = 18.0;
    public static final double MOVEMENT_SPEED = 0.30;
    public static final double FLYING_SWIM_SPEED = 0.42;
    public static final double FOLLOW_RANGE = 60.0;
    public static final int XP_REWARD = 450;

    // 3-Phase HP thresholds (Phase 1: >65%, Phase 2: <=65%, Phase 3: <=30%)
    public static final int PHASE_1 = 1;
    public static final int PHASE_2 = 2;
    public static final int PHASE_3 = 3;
    public static final float PHASE_2_THRESHOLD = 0.65F;
    public static final float PHASE_3_THRESHOLD = 0.30F;

    // Arena seal / unseal box half-extents (matches v3_boss_arena_abyssal_maw ~72x72 mega-arena)
    public static final int ARENA_UNSEAL_HALF_XZ = 42;
    public static final int ARENA_UNSEAL_BELOW_Y = 18;
    public static final int ARENA_UNSEAL_ABOVE_Y = 34;

    // Phase 1 Ability A: Sweeping 8-Tentacle Lash
    public static final int TENTACLE_COUNT = 8;
    public static final double TENTACLE_LASH_RADIUS = 11.5;
    public static final float TENTACLE_LASH_BASE_DAMAGE = 16.0F;
    public static final float TENTACLE_LASH_PHASE_BONUS = 2.5F;
    public static final int TENTACLE_LASH_WINDUP_TICKS = 16;

    // Phase 1 Ability B: Bioluminescent Ink-Latex Blindness Wave
    public static final double INK_WAVE_RADIUS = 15.0;
    public static final float INK_WAVE_BASE_DAMAGE = 11.5F;
    public static final float INK_WAVE_PHASE_BONUS = 2.0F;
    public static final int INK_WAVE_WINDUP_TICKS = 14;
    public static final int INK_BLINDNESS_TICKS = 100;
    public static final int INK_BIOLUM_GOO_TICKS = 220;

    // Phase 2 Ability A: Abyssal Whirlpool Pull
    public static final double WHIRLPOOL_RADIUS = 18.0;
    public static final double WHIRLPOOL_CRUSH_RADIUS = 5.5;
    public static final float WHIRLPOOL_TICK_DAMAGE = 5.0F;
    public static final int WHIRLPOOL_WINDUP_TICKS = 18;
    public static final int WHIRLPOOL_DURATION_TICKS = 48;

    // Phase 2 Ability B: Phosphor Orb Barrage
    public static final int ORB_BARRAGE_COUNT_P2 = 5;
    public static final int ORB_BARRAGE_COUNT_P3 = 7;
    public static final double ORB_LAUNCH_SPEED = 1.15;
    public static final float ORB_IMPACT_DAMAGE = 12.0F;
    public static final double ORB_SPLASH_RADIUS = 3.2;
    public static final int ORB_MAX_FLIGHT_TICKS = 120;
    public static final int ORB_BARRAGE_WINDUP_TICKS = 14;

    // Phase 3 Apex Ability: Radiant Deep-Trench Tempest
    public static final double TEMPEST_INNER_RADIUS = 9.0;
    public static final double TEMPEST_OUTER_RADIUS = 20.0;
    public static final float TEMPEST_INNER_DAMAGE = 21.0F;
    public static final float TEMPEST_OUTER_DAMAGE = 14.0F;
    public static final int TEMPEST_WINDUP_TICKS = 22;
    public static final int TEMPEST_DURATION_TICKS = 44;

    // Client + server animation durations (ticks)
    public static final int LASH_ANIM_TICKS = 24;
    public static final int INK_WAVE_ANIM_TICKS = 22;
    public static final int ORB_BARRAGE_ANIM_TICKS = 20;
    public static final int ROAR_ANIM_TICKS = 36;

    // Sound calibration constants
    public static final int AMBIENT_SOUND_INTERVAL_TICKS = 320;
    public static final float BASE_SOUND_VOLUME = 0.82F;
    public static final float MAX_PLAYSOUND_VOLUME = 1.10F;

    // Altar summoning guard constants
    public static final long ALTAR_COOLDOWN_TICKS = 1_200L;
    public static final double ACTIVE_BOSS_EXCLUSION_RADIUS = 64.0;
    public static final double ANNOUNCEMENT_RADIUS = 64.0;

    private KrakenEmpressMath() {}

    /** Computes sanitized health fraction in {@code [0.0F, 1.0F]}. */
    public static float computeHealthFraction(float health, float maxHealth) {
        if (!Float.isFinite(health) || !Float.isFinite(maxHealth) || maxHealth <= 0.0F) {
            return 0.0F;
        }
        return Math.clamp(health / maxHealth, 0.0F, 1.0F);
    }

    /** Resolves boss phase ({@code 1}, {@code 2}, or {@code 3}) from health fraction. */
    public static int resolvePhase(float healthFraction) {
        if (!Float.isFinite(healthFraction)) {
            return PHASE_1;
        }
        if (healthFraction <= PHASE_3_THRESHOLD) {
            return PHASE_3;
        }
        if (healthFraction <= PHASE_2_THRESHOLD) {
            return PHASE_2;
        }
        return PHASE_1;
    }

    /** Computes Sweeping 8-Tentacle Lash damage with smooth radial falloff. */
    public static float computeTentacleLashDamage(double distance, int phase) {
        if (!Double.isFinite(distance) || distance < 0.0 || distance > TENTACLE_LASH_RADIUS) {
            return 0.0F;
        }
        int safePhase = Math.clamp(phase, PHASE_1, PHASE_3);
        double falloff = 1.0 - 0.35 * (distance / TENTACLE_LASH_RADIUS);
        double base = TENTACLE_LASH_BASE_DAMAGE + (safePhase - 1) * TENTACLE_LASH_PHASE_BONUS;
        return (float) Math.max(0.0, base * falloff);
    }

    /** Computes horizontal knock-sweep velocity magnitude for Sweeping 8-Tentacle Lash. */
    public static double computeTentacleLashKnockback(double distance, double knockbackResistance, int phase) {
        if (!Double.isFinite(distance) || distance < 0.0 || distance > TENTACLE_LASH_RADIUS) {
            return 0.0;
        }
        double kbRes = Double.isFinite(knockbackResistance) ? Math.clamp(knockbackResistance, 0.0, 0.95) : 0.0;
        int safePhase = Math.clamp(phase, PHASE_1, PHASE_3);
        double raw = (0.78 + (safePhase - 1) * 0.14) * (1.0 - 0.30 * (distance / TENTACLE_LASH_RADIUS));
        return raw * (1.0 - kbRes * 0.65);
    }

    /** Computes Bioluminescent Ink-Latex Blindness Wave damage with radial falloff. */
    public static float computeInkWaveDamage(double distance, int phase) {
        if (!Double.isFinite(distance) || distance < 0.0 || distance > INK_WAVE_RADIUS) {
            return 0.0F;
        }
        int safePhase = Math.clamp(phase, PHASE_1, PHASE_3);
        double falloff = 1.0 - 0.40 * (distance / INK_WAVE_RADIUS);
        double base = INK_WAVE_BASE_DAMAGE + (safePhase - 1) * INK_WAVE_PHASE_BONUS;
        return (float) Math.max(0.0, base * falloff);
    }

    /**
     * Computes inward suction pull speed per pulse for the Phase 2/3 Abyssal Whirlpool Pull.
     * Targets very close to the center receive tangential vortex spin without teleport-clipping.
     */
    public static double computeWhirlpoolPullSpeed(double distance, double knockbackResistance, int phase) {
        if (!Double.isFinite(distance) || distance <= 1.6 || distance > WHIRLPOOL_RADIUS) {
            return 0.0;
        }
        double kbRes = Double.isFinite(knockbackResistance) ? Math.clamp(knockbackResistance, 0.0, 0.95) : 0.0;
        int safePhase = Math.clamp(phase, PHASE_1, PHASE_3);
        double norm = (distance - 1.6) / (WHIRLPOOL_RADIUS - 1.6);
        // Peaks at mid-range so enemies are steadily drawn toward the Kraken's 8 tentacles
        double curve = 0.55 + 0.45 * Math.sin(norm * Math.PI);
        double raw = (safePhase >= PHASE_3 ? 0.36 : 0.28) * curve;
        return raw * (1.0 - kbRes * 0.55);
    }

    /** Computes tangential cyclonic spin speed per tick during Abyssal Whirlpool Pull. */
    public static double computeWhirlpoolSwirlSpeed(double distance, int phase) {
        if (!Double.isFinite(distance) || distance <= 1.2 || distance > WHIRLPOOL_RADIUS) {
            return 0.0;
        }
        int safePhase = Math.clamp(phase, PHASE_1, PHASE_3);
        double falloff = 1.0 - 0.45 * (distance / WHIRLPOOL_RADIUS);
        return (safePhase >= PHASE_3 ? 0.24 : 0.18) * falloff;
    }

    /** Computes Phase 2/3 Phosphor Orb salvo size. */
    public static int computeOrbBarrageCount(int phase) {
        return phase >= PHASE_3 ? ORB_BARRAGE_COUNT_P3 : ORB_BARRAGE_COUNT_P2;
    }

    /** Computes yaw spread offset (radians) for orb {@code index} in a salvo of {@code count}. */
    public static double computeOrbSpreadYawRad(int index, int count) {
        if (count <= 1) {
            return 0.0;
        }
        double t = (index / (double) (count - 1)) - 0.5; // [-0.5, +0.5]
        return t * Math.toRadians(68.0);
    }

    /** Computes Radiant Deep-Trench Tempest twin-ring damage (inner crush vs outer surge). */
    public static float computeTempestDamage(double distance) {
        if (!Double.isFinite(distance) || distance < 0.0 || distance > TEMPEST_OUTER_RADIUS) {
            return 0.0F;
        }
        if (distance <= TEMPEST_INNER_RADIUS) {
            double falloff = 1.0 - 0.20 * (distance / TEMPEST_INNER_RADIUS);
            return (float) (TEMPEST_INNER_DAMAGE * falloff);
        }
        double outerT = (distance - TEMPEST_INNER_RADIUS) / (TEMPEST_OUTER_RADIUS - TEMPEST_INNER_RADIUS);
        double falloff = 1.0 - 0.40 * outerT;
        return (float) Math.max(0.0, TEMPEST_OUTER_DAMAGE * falloff);
    }

    /** Computes outward wave launch velocity for Radiant Deep-Trench Tempest. */
    public static double computeTempestLaunchSpeed(double distance, double knockbackResistance) {
        if (!Double.isFinite(distance) || distance < 0.0 || distance > TEMPEST_OUTER_RADIUS) {
            return 0.0;
        }
        double kbRes = Double.isFinite(knockbackResistance) ? Math.clamp(knockbackResistance, 0.0, 0.95) : 0.0;
        double base = distance <= TEMPEST_INNER_RADIUS ? 1.15 : 0.72;
        return base * (1.0 - kbRes * 0.65);
    }

    /** Pure-Java evaluation outcome for {@link KrakenSummonAltarBlock} summon guards. */
    public enum SummonDecision {
        ALLOW,
        BLOCKED_PEACEFUL,
        BLOCKED_IN_FLIGHT,
        BLOCKED_ACTIVE_BOSS,
        BLOCKED_COOLDOWN
    }

    /** Validates summon guard conditions without Minecraft world bootstrapping. */
    public static SummonDecision evaluateAltarSummon(
            boolean peaceful,
            boolean inFlight,
            boolean activeBossNearby,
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
        return SummonDecision.ALLOW;
    }

    /** Computes whole ceiling cooldown seconds remaining ({@code 0} when ready). */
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

    /** Computes smooth cyan-violet bioluminescent pulse factor in {@code [0.0F, 1.0F]}. */
    public static float computeBiolumPulse(float ageInTicks, int phase, boolean tempestOrWindup) {
        if (!Float.isFinite(ageInTicks)) {
            return 0.5F;
        }
        int safePhase = Math.clamp(phase, PHASE_1, PHASE_3);
        float freq = tempestOrWindup ? 0.24F : (0.09F + (safePhase - 1) * 0.045F);
        return 0.5F + 0.5F * (float) Math.sin(ageInTicks * freq);
    }
}
