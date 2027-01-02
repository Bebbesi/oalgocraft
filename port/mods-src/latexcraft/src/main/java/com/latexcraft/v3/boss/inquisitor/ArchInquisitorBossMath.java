package com.latexcraft.v3.boss.inquisitor;

import java.util.List;

/**
 * Pure-Java combat balance, 3-phase thresholds, Censer-Scythe Wide Cleave arc geometry,
 * Rubber-Chain Binding Stakes tether physics, Fanatic Choir Summon cap, Crimson Ritual Nova
 * falloff, Judgment Halo Beam segment collision, and Arena Seal/Unseal bounding-box math for
 * Giant Boss #2: {@code latexcraft:v3_arch_inquisitor} ("Arch-Zealot High Inquisitor of Latex").
 *
 * <p>Intentionally free of {@code net.minecraft.*} imports so JUnit 5 tests can verify every
 * constant, phase transition, geometry formula, and NaN/Infinity guard without registry bootstrap.
 */
public final class ArchInquisitorBossMath {

    public static final String MOD_ID = "latexcraft";
    public static final String ENTITY_ID = "v3_arch_inquisitor";
    public static final String SPAWN_EGG_ID = "v3_arch_inquisitor_spawn_egg";
    public static final String SUMMON_ALTAR_ID = "v3_inquisitor_summon_altar";
    public static final String SEAL_RELIC_ID = "v3_inquisitor_seal_relic";

    // Custom balanced 44.1 kHz mono OGG sound event IDs
    public static final String SOUND_CHANT_ID = "v3_inquisitor_chant";
    public static final String SOUND_CLEAVE_ID = "v3_inquisitor_cleave";
    public static final String SOUND_CHAINS_ID = "v3_inquisitor_chains";
    public static final String SOUND_RITUAL_NOVA_ID = "v3_inquisitor_ritual_nova";
    public static final String SOUND_JUDGMENT_BEAM_ID = "v3_inquisitor_judgment_beam";
    public static final String SOUND_HURT_ID = "v3_inquisitor_hurt";
    public static final String SOUND_DEFEAT_ID = "v3_inquisitor_defeat";

    public static final List<String> ALL_SOUND_IDS = List.of(
            SOUND_CHANT_ID,
            SOUND_CLEAVE_ID,
            SOUND_CHAINS_ID,
            SOUND_RITUAL_NOVA_ID,
            SOUND_JUDGMENT_BEAM_ID,
            SOUND_HURT_ID,
            SOUND_DEFEAT_ID
    );

    public static final long ALTAR_COOLDOWN_TICKS = 1_200L;

    /** Pure-Java summon guard decision outcome for {@code latexcraft:v3_inquisitor_summon_altar}. */
    public enum AltarSummonDecision {
        ALLOW,
        BLOCKED_PEACEFUL,
        BLOCKED_IN_FLIGHT,
        BLOCKED_ACTIVE_BOSS,
        BLOCKED_COOLDOWN
    }

    // Towering 4.5-block Cathedral Boss Attributes
    public static final double MAX_HEALTH = 860.0;
    public static final double ARMOR = 18.0;
    public static final double ARMOR_TOUGHNESS = 10.0;
    public static final double KNOCKBACK_RESISTANCE = 0.96;
    public static final double ATTACK_DAMAGE = 18.0;
    public static final double MOVEMENT_SPEED = 0.27;
    public static final double FOLLOW_RANGE = 56.0;
    public static final float HITBOX_WIDTH = 1.85F;
    public static final float HITBOX_HEIGHT = 4.50F;
    public static final float EYE_HEIGHT = 3.95F;

    // 3-Phase Thresholds (Phase 1: >65%, Phase 2: <=65%, Phase 3: <=30%)
    public static final int PHASE_1 = 1;
    public static final int PHASE_2 = 2;
    public static final int PHASE_3 = 3;
    public static final float PHASE_2_THRESHOLD = 0.65F;
    public static final float PHASE_3_THRESHOLD = 0.30F;

    // Synced active attack state IDs
    public static final int ATTACK_NONE = 0;
    public static final int ATTACK_CLEAVE = 1;
    public static final int ATTACK_CHAINS = 2;
    public static final int ATTACK_CHOIR = 3;
    public static final int ATTACK_NOVA = 4;
    public static final int ATTACK_BEAM = 5;

    // Phase 1 Signature A: Censer-Scythe Wide Cleave (165-deg sweeping arc, 8.5m range)
    public static final double CLEAVE_RANGE = 8.5;
    public static final double CLEAVE_HALF_ANGLE_COS = Math.cos(Math.toRadians(82.5));
    public static final float CLEAVE_DAMAGE_PHASE_1 = 15.0F;
    public static final float CLEAVE_DAMAGE_PHASE_2 = 17.5F;
    public static final float CLEAVE_DAMAGE_PHASE_3 = 20.0F;
    public static final int CLEAVE_WINDUP_TICKS = 16;
    public static final int CLEAVE_ANIM_TICKS = 24;

    // Phase 1 Signature B: Rubber-Chain Binding Stakes (roots/slows targets with visual chains)
    public static final double STAKE_CAST_RANGE = 18.0;
    public static final double STAKE_BIND_RADIUS = 3.6;
    public static final double STAKE_MAX_PULL_SPEED = 0.28;
    public static final float STAKE_IMPACT_DAMAGE = 9.0F;
    public static final float STAKE_TICK_DAMAGE = 2.5F;
    public static final int STAKE_WINDUP_TICKS = 18;
    public static final int STAKE_DURATION_TICKS = 60;
    public static final int STAKE_SLOWNESS_TICKS = 70;
    public static final int STAKE_ANIM_TICKS = 26;

    // Phase 2 Signature A (<=65% HP): Fanatic Choir Summon (spawns cultists with strict cap)
    public static final int CHOIR_WINDUP_TICKS = 20;
    public static final int CHOIR_ANIM_TICKS = 28;
    public static final int CHOIR_SPAWN_PHASE_2 = 2;
    public static final int CHOIR_SPAWN_PHASE_3 = 3;
    public static final int MAX_ACTIVE_CHOIR_CULTISTS = 5;
    public static final double CHOIR_COUNT_RADIUS = 38.0;
    public static final double CHOIR_RING_RADIUS = 5.5;

    // Phase 2 Signature B (<=65% HP): Crimson Ritual Nova (telegraphed radial shockwave)
    public static final int NOVA_WINDUP_TICKS = 24;
    public static final int NOVA_ANIM_TICKS = 28;
    public static final double NOVA_RADIUS = 13.0;
    public static final float NOVA_MAX_DAMAGE = 18.5F;
    public static final float NOVA_MIN_DAMAGE = 8.0F;

    // Phase 3 Signature (<=30% HP): Judgment Halo Beam (cathedral halo laser sweep)
    public static final int BEAM_WINDUP_TICKS = 22;
    public static final int BEAM_CHANNEL_TICKS = 36;
    public static final double BEAM_RANGE = 24.0;
    public static final double BEAM_HALF_WIDTH = 1.65;
    public static final double BEAM_VERTICAL_TOLERANCE = 2.4;
    public static final float BEAM_TICK_DAMAGE = 6.5F;
    public static final float BEAM_IGNITE_SECONDS = 3.0F;
    public static final int ROAR_ANIM_TICKS = 34;

    // Arena Seal / Unseal Bounding Box around Grand Fanatic Basilica Sanctum (69x32x75 -> ±40 XZ margin)
    public static final int ARENA_SEAL_HALF_XZ = 40;
    public static final int ARENA_SEAL_BELOW_Y = 14;
    public static final int ARENA_SEAL_ABOVE_Y = 38;

    // Audio throttling bounds (strictly adheres to LatexSoundThrottle / Wave 2 QA)
    public static final int AMBIENT_SOUND_INTERVAL_TICKS = 280;
    public static final float BASE_SOUND_VOLUME = 0.85F;

    // Bliss-calibrated Crimson-Gold-Obsidian Cathedral RGB palette (all channels <= 232)
    public static final int CRIMSON_SEAL_RGB = 0xD82438;
    public static final int LITURGICAL_GOLD_RGB = 0xE0AE3C;
    public static final int OBSIDIAN_RUBBER_RGB = 0x1A1018;
    public static final int JUDGMENT_CORONA_RGB = 0xE4523A;

    // Precomputed choir ritual ring unit directions (zero per-tick trig allocations)
    public static final double[] CHOIR_OFFSET_COS = {1.0, -0.5, -0.5};
    public static final double[] CHOIR_OFFSET_SIN = {0.0, 0.8660254037844386, -0.8660254037844386};

    private ArchInquisitorBossMath() {}

    /** Clamps current/max health fraction into {@code [0, 1]} with NaN/zero defense. */
    public static float computeHealthFraction(float currentHealth, float maxHealth) {
        if (!Float.isFinite(currentHealth) || !Float.isFinite(maxHealth) || maxHealth <= 0.0F) {
            return 0.0F;
        }
        return Math.clamp(currentHealth / maxHealth, 0.0F, 1.0F);
    }

    /**
     * Resolves the active boss phase from remaining health fraction:
     * {@code >0.65 -> Phase 1}, {@code <=0.65 -> Phase 2}, {@code <=0.30 -> Phase 3}.
     */
    public static int computePhaseForHealthFraction(float healthFraction) {
        if (!Float.isFinite(healthFraction) || healthFraction <= 0.0F) {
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

    /**
     * Tests whether target offset {@code (dx, dz)} falls within the forward 165-degree
     * Censer-Scythe Wide Cleave arc oriented along {@code (lookX, lookZ)} within {@code range}.
     */
    public static boolean isInCenserCleaveArc(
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
        if (dist < 1.35) {
            return true;
        }
        double lookLen = Math.hypot(lookX, lookZ);
        if (lookLen < 1.0E-5) {
            return false;
        }
        double dot = (dx * lookX + dz * lookZ) / (dist * lookLen);
        return dot >= CLEAVE_HALF_ANGLE_COS;
    }

    /** Returns phase-scaled damage for Censer-Scythe Wide Cleave. */
    public static float computeCleaveDamage(int phase) {
        if (phase >= PHASE_3) {
            return CLEAVE_DAMAGE_PHASE_3;
        }
        if (phase == PHASE_2) {
            return CLEAVE_DAMAGE_PHASE_2;
        }
        return CLEAVE_DAMAGE_PHASE_1;
    }

    /**
     * Computes inward tether pull speed toward a Rubber-Chain Binding Stake for a victim at
     * horizontal distance {@code distFromStake} with {@code knockbackResistance} in {@code [0, 1]}.
     */
    public static double computeChainStakeBindingPull(double distFromStake, double knockbackResistance) {
        if (!Double.isFinite(distFromStake) || distFromStake <= 0.45 || distFromStake > STAKE_BIND_RADIUS * 2.2) {
            return 0.0;
        }
        double kbRes = Math.clamp(
                Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0,
                0.0,
                1.0
        );
        double stretch = Math.clamp(distFromStake / (STAKE_BIND_RADIUS * 1.5), 0.25, 1.0);
        return STAKE_MAX_PULL_SPEED * stretch * (1.0 - kbRes * 0.55);
    }

    /**
     * Computes how many cultists Fanatic Choir Summon may spawn without exceeding
     * {@value #MAX_ACTIVE_CHOIR_CULTISTS} active nearby cultists.
     */
    public static int computeChoirSpawnCount(int phase, int existingNearbyCultists) {
        if (phase < PHASE_2) {
            return 0;
        }
        int safeExisting = Math.max(0, existingNearbyCultists);
        int headroom = Math.max(0, MAX_ACTIVE_CHOIR_CULTISTS - safeExisting);
        int desired = (phase >= PHASE_3) ? CHOIR_SPAWN_PHASE_3 : CHOIR_SPAWN_PHASE_2;
        return Math.min(desired, headroom);
    }

    /**
     * Computes radial falloff damage for Phase 2 Crimson Ritual Nova at distance {@code dist}.
     * Returns {@code 0.0F} outside {@link #NOVA_RADIUS} or on non-finite distance.
     */
    public static float computeCrimsonNovaDamage(double dist) {
        if (!Double.isFinite(dist) || dist < 0.0 || dist > NOVA_RADIUS) {
            return 0.0F;
        }
        float t = (float) (dist / NOVA_RADIUS);
        return NOVA_MAX_DAMAGE + (NOVA_MIN_DAMAGE - NOVA_MAX_DAMAGE) * t;
    }

    /**
     * Computes squared horizontal distance from point {@code (px, pz)} to segment
     * {@code (ax, az) -> (bx, bz)}. Returns {@code Double.POSITIVE_INFINITY} on non-finite input.
     */
    public static double pointToSegmentHorizontalDistSq(
            double px,
            double pz,
            double ax,
            double az,
            double bx,
            double bz
    ) {
        if (!Double.isFinite(px) || !Double.isFinite(pz)
                || !Double.isFinite(ax) || !Double.isFinite(az)
                || !Double.isFinite(bx) || !Double.isFinite(bz)) {
            return Double.POSITIVE_INFINITY;
        }
        double segX = bx - ax;
        double segZ = bz - az;
        double segLenSq = segX * segX + segZ * segZ;
        if (segLenSq < 1.0E-8) {
            double dx = px - ax;
            double dz = pz - az;
            return dx * dx + dz * dz;
        }
        double t = Math.clamp(((px - ax) * segX + (pz - az) * segZ) / segLenSq, 0.0, 1.0);
        double projX = ax + t * segX;
        double projZ = az + t * segZ;
        double dx = px - projX;
        double dz = pz - projZ;
        return dx * dx + dz * dz;
    }

    /**
     * Evaluates whether a target centered at {@code (px, py, pz)} intersects the Phase 3
     * Judgment Halo Beam segment {@code (ox, oy, oz) -> (ex, ey, ez)} within horizontal
     * {@code halfWidth} and vertical tolerance {@value #BEAM_VERTICAL_TOLERANCE}.
     */
    public static boolean isInsideJudgmentBeam(
            double px,
            double py,
            double pz,
            double ox,
            double oy,
            double oz,
            double ex,
            double ey,
            double ez,
            double halfWidth
    ) {
        if (!Double.isFinite(py) || !Double.isFinite(oy) || !Double.isFinite(ey)
                || !Double.isFinite(halfWidth) || halfWidth <= 0.0) {
            return false;
        }
        double horizDistSq = pointToSegmentHorizontalDistSq(px, pz, ox, oz, ex, ez);
        if (horizDistSq > halfWidth * halfWidth) {
            return false;
        }
        double segX = ex - ox;
        double segZ = ez - oz;
        double segLenSq = segX * segX + segZ * segZ;
        double t = (segLenSq < 1.0E-8)
                ? 0.0
                : Math.clamp(((px - ox) * segX + (pz - oz) * segZ) / segLenSq, 0.0, 1.0);
        double beamYAtT = oy + t * (ey - oy);
        return Math.abs(py - beamYAtT) <= BEAM_VERTICAL_TOLERANCE;
    }

    /** Pure-Java arena unseal minimum corner X/Y/Z offsets from arena anchor. */
    public static int arenaMinX(int anchorX) {
        return anchorX - ARENA_SEAL_HALF_XZ;
    }

    public static int arenaMinY(int anchorY) {
        return anchorY - ARENA_SEAL_BELOW_Y;
    }

    public static int arenaMinZ(int anchorZ) {
        return anchorZ - ARENA_SEAL_HALF_XZ;
    }

    /** Pure-Java arena unseal maximum corner X/Y/Z offsets from arena anchor. */
    public static int arenaMaxX(int anchorX) {
        return anchorX + ARENA_SEAL_HALF_XZ;
    }

    public static int arenaMaxY(int anchorY) {
        return anchorY + ARENA_SEAL_ABOVE_Y;
    }

    public static int arenaMaxZ(int anchorZ) {
        return anchorZ + ARENA_SEAL_HALF_XZ;
    }

    /** Pure-Java summon guard logic for {@code latexcraft:v3_inquisitor_summon_altar}. */
    public static AltarSummonDecision evaluateAltarSummonAttempt(
            boolean peaceful,
            boolean inFlight,
            boolean activeBossNearby,
            long lastSummonTick,
            long currentTick
    ) {
        if (peaceful) {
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

    /** Pure-Java remaining cooldown in ceiling whole seconds ({@code 0} when ready). */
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
}
