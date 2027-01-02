package com.latexcraft.v3.weapon.tactical;

/**
 * Pure-Java deterministic combat, shield-rebound, prismatic-absorption, grappling-tether physics,
 * fall-cushioning, and Omega Boss Locator geometry math for {@link ModTacticalGearV3}.
 *
 * <p>Strictly decoupled from Minecraft registry bootstrap and client classes so unit tests verify
 * every edge case directly.
 */
public final class TacticalGearMath {

    // -------------------------------------------------------------------------
    // Ferro-Polymer Riot Shield Constants
    // -------------------------------------------------------------------------

    public static final int RIOT_SHIELD_DURABILITY = 1280;
    public static final float RIOT_SHIELD_BLOCK_DELAY_SECONDS = 0.15F;
    public static final float RIOT_SHIELD_DISABLE_SCALE = 0.80F;
    public static final float RIOT_SHIELD_BLOCK_ARC_DEG = 98.0F;
    public static final double RIOT_SHIELD_KNOCKBACK_HORIZONTAL = 0.92;
    public static final double RIOT_SHIELD_KNOCKBACK_VERTICAL = 0.34;
    public static final int RIOT_SHIELD_BLACK_GOO_TICKS = 100;
    public static final int RIOT_SHIELD_SLOWNESS_TICKS = 40;
    public static final long RIOT_SHIELD_COUNTER_SFX_COOLDOWN_TICKS = 10L;

    // -------------------------------------------------------------------------
    // Prismatic Barrier Aegis Constants
    // -------------------------------------------------------------------------

    public static final int PRISMATIC_AEGIS_DURABILITY = 2400;
    public static final float PRISMATIC_AEGIS_BLOCK_DELAY_SECONDS = 0.10F;
    public static final float PRISMATIC_AEGIS_DISABLE_SCALE = 0.65F;
    public static final float PRISMATIC_AEGIS_BLOCK_ARC_DEG = 110.0F;
    public static final float PRISMATIC_ABSORPTION_RESTORE = 2.0F;
    public static final float PRISMATIC_ABSORPTION_CAP = 4.0F;
    public static final int PRISMATIC_ABSORPTION_DURATION_TICKS = 180;
    public static final long PRISMATIC_PULSE_COOLDOWN_TICKS = 50L;
    public static final double PRISMATIC_PULSE_RADIUS = 3.2;
    public static final int PRISMATIC_PULSE_POINTS = 16;
    public static final double PRISMATIC_REPULSE_HORIZONTAL = 0.56;
    public static final double PRISMATIC_REPULSE_VERTICAL = 0.22;

    // -------------------------------------------------------------------------
    // Elastomer Grappling Hook Constants
    // -------------------------------------------------------------------------

    public static final int GRAPPLE_HOOK_DURABILITY = 720;
    public static final float GRAPPLE_LAUNCH_SPEED = 2.45F;
    public static final float GRAPPLE_LAUNCH_INACCURACY = 0.45F;
    public static final double GRAPPLE_GRAVITY = 0.032;
    public static final double GRAPPLE_MAX_RANGE = 44.0;
    public static final double GRAPPLE_BREAK_DISTANCE = 54.0;
    public static final double GRAPPLE_ARRIVAL_RELEASE_DISTANCE = 2.6;
    public static final int GRAPPLE_MAX_FLIGHT_TICKS = 60;
    public static final int GRAPPLE_MAX_LATCHED_TICKS = 160;
    public static final int GRAPPLE_FIRE_COOLDOWN_TICKS = 8;
    public static final int GRAPPLE_RELEASE_COOLDOWN_TICKS = 12;
    public static final double GRAPPLE_PULL_BASE_SPEED = 0.52;
    public static final double GRAPPLE_PULL_DISTANCE_SCALE = 0.028;
    public static final double GRAPPLE_MAX_PULL_SPEED = 1.48;
    public static final double GRAPPLE_CHASM_LIFT_BONUS = 0.16;
    public static final double GRAPPLE_VAULT_UPWARD_BOOST = 0.46;
    public static final double GRAPPLE_VAULT_FORWARD_SCALE = 0.35;

    // Fall-damage cushioning constants
    public static final long GRAPPLE_CUSHION_WINDOW_TICKS = 140L;
    public static final double GRAPPLE_CUSHION_SAFE_FALL_BLOCKS = 24.0;
    public static final float GRAPPLE_CUSHION_RESIDUAL_MULTIPLIER = 0.15F;
    public static final float GRAPPLE_PASSIVE_HOLD_MULTIPLIER = 0.75F;

    // -------------------------------------------------------------------------
    // Omega Boss Locator Compass Constants
    // -------------------------------------------------------------------------

    public static final int OMEGA_COMPASS_LOCATE_COOLDOWN_TICKS = 160;
    public static final int OMEGA_COMPASS_NOT_FOUND_COOLDOWN_TICKS = 50;
    public static final int OMEGA_COMPASS_SEARCH_RADIUS_CHUNKS = 128;
    public static final double OMEGA_COMPASS_BEAM_LENGTH_BLOCKS = 16.0;
    public static final int OMEGA_COMPASS_BEAM_STEPS = 26;

    // Dedicated LatexSoundThrottle channel IDs (non-overlapping with base 1..14)
    public static final int SOUND_CHANNEL_RIOT_SHIELD_BLOCK = 71;
    public static final int SOUND_CHANNEL_PRISMATIC_AEGIS_PULSE = 72;
    public static final int SOUND_CHANNEL_GRAPPLE_CUSHION = 73;

    public record Vec3d(double x, double y, double z) {}

    private TacticalGearMath() {}

    /**
     * Computes a bounded horizontal + slight upward knockback vector directed away from the
     * defender toward the attacker. Safe against zero distance and non-finite coordinates.
     */
    public static Vec3d computeShieldKnockback(
            double dx,
            double dz,
            double horizontalStrength,
            double verticalLift
    ) {
        double safeHoriz = Double.isFinite(horizontalStrength) ? Math.max(0.0, horizontalStrength) : 0.0;
        double safeVert = Double.isFinite(verticalLift) ? Math.clamp(verticalLift, 0.0, 0.85) : 0.0;
        if (!Double.isFinite(dx) || !Double.isFinite(dz)) {
            return new Vec3d(0.0, safeVert, 0.0);
        }
        double dist = Math.hypot(dx, dz);
        if (dist < 1.0e-5) {
            return new Vec3d(0.0, safeVert, 0.0);
        }
        return new Vec3d((dx / dist) * safeHoriz, safeVert, (dz / dist) * safeHoriz);
    }

    /**
     * Computes the post-pulse absorption amount for {@link PrismaticBarrierAegisItem}.
     * Restores {@code restoreAmount} up to {@code min(entityMaxAbsorption, pulseCap)} while
     * strictly preserving any higher pre-existing absorption (e.g. Golden Apple shields).
     */
    public static float computeRestoredAbsorption(
            float currentAbsorption,
            float entityMaxAbsorption,
            float restoreAmount,
            float pulseCap
    ) {
        float safeCurrent = Float.isFinite(currentAbsorption) ? Math.max(0.0F, currentAbsorption) : 0.0F;
        float safeMax = Float.isFinite(entityMaxAbsorption) ? Math.max(0.0F, entityMaxAbsorption) : 0.0F;
        float safeRestore = Float.isFinite(restoreAmount) ? Math.max(0.0F, restoreAmount) : 0.0F;
        float safeCap = Float.isFinite(pulseCap) ? Math.max(0.0F, pulseCap) : 0.0F;

        float effectiveCap = Math.min(safeMax, safeCap);
        float boosted = Math.min(effectiveCap, safeCurrent + safeRestore);
        return Math.min(safeMax, Math.max(safeCurrent, boosted));
    }

    /**
     * Samples a point along the horizontal glowing prismatic barrier pulse ring around the
     * defender.
     */
    public static Vec3d samplePrismaticRingPoint(
            double centerX,
            double centerY,
            double centerZ,
            int index,
            int totalPoints,
            double radius
    ) {
        if (totalPoints <= 0) {
            return new Vec3d(centerX, centerY, centerZ);
        }
        double safeRadius = Double.isFinite(radius) ? Math.max(0.1, radius) : PRISMATIC_PULSE_RADIUS;
        double angle = (2.0 * Math.PI * index) / totalPoints;
        double px = centerX + Math.cos(angle) * safeRadius;
        double pz = centerZ + Math.sin(angle) * safeRadius;
        double py = centerY + Math.sin(angle * 2.0) * 0.14;
        return new Vec3d(px, py, pz);
    }

    /**
     * Computes the elastic tether pull velocity vector from player position toward anchor point.
     * Scales smoothly with tether stretch, caps maximum speed for collision safety, and injects a
     * subtle upward chasm-clearing arc when swinging horizontally or slightly upward.
     */
    public static Vec3d computeGrapplePullVelocity(
            double playerX,
            double playerY,
            double playerZ,
            double anchorX,
            double anchorY,
            double anchorZ,
            double currentVx,
            double currentVy,
            double currentVz
    ) {
        if (!Double.isFinite(playerX) || !Double.isFinite(playerY) || !Double.isFinite(playerZ)
                || !Double.isFinite(anchorX) || !Double.isFinite(anchorY) || !Double.isFinite(anchorZ)) {
            return new Vec3d(0.0, 0.0, 0.0);
        }
        double dx = anchorX - playerX;
        double dy = anchorY - playerY;
        double dz = anchorZ - playerZ;
        double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (dist < 1.0e-4) {
            return new Vec3d(0.0, 0.0, 0.0);
        }

        double speed = Math.min(GRAPPLE_MAX_PULL_SPEED, GRAPPLE_PULL_BASE_SPEED + dist * GRAPPLE_PULL_DISTANCE_SCALE);
        double targetVx = (dx / dist) * speed;
        double targetVy = (dy / dist) * speed + GRAPPLE_CHASM_LIFT_BONUS;
        double targetVz = (dz / dist) * speed;

        double safeCurVx = Double.isFinite(currentVx) ? currentVx : 0.0;
        double safeCurVy = Double.isFinite(currentVy) ? currentVy : 0.0;
        double safeCurVz = Double.isFinite(currentVz) ? currentVz : 0.0;

        // Smooth elastic blend (65% spring pull + 35% momentum preservation)
        double vx = safeCurVx * 0.35 + targetVx * 0.65;
        double vy = Math.clamp(safeCurVy * 0.30 + targetVy * 0.70, -0.85, GRAPPLE_MAX_PULL_SPEED);
        double vz = safeCurVz * 0.35 + targetVz * 0.65;

        double mag = Math.sqrt(vx * vx + vy * vy + vz * vz);
        if (mag > GRAPPLE_MAX_PULL_SPEED) {
            double scale = GRAPPLE_MAX_PULL_SPEED / mag;
            vx *= scale;
            vy *= scale;
            vz *= scale;
        }
        return new Vec3d(vx, vy, vz);
    }

    /**
     * Computes a crisp controlled vault boost when detaching from an elevated grapple tether.
     */
    public static Vec3d computeGrappleVaultBoost(double currentVx, double currentVy, double currentVz) {
        double safeVx = Double.isFinite(currentVx) ? Math.clamp(currentVx * (1.0 + GRAPPLE_VAULT_FORWARD_SCALE), -1.15, 1.15) : 0.0;
        double safeVz = Double.isFinite(currentVz) ? Math.clamp(currentVz * (1.0 + GRAPPLE_VAULT_FORWARD_SCALE), -1.15, 1.15) : 0.0;
        double safeVy = Double.isFinite(currentVy) ? Math.clamp(Math.max(currentVy, GRAPPLE_VAULT_UPWARD_BOOST), 0.25, 0.88) : GRAPPLE_VAULT_UPWARD_BOOST;
        return new Vec3d(safeVx, safeVy, safeVz);
    }

    /**
     * Computes cushioned effective fall distance when landing after an elastomer grapple swing
     * (zero damage up to {@value #GRAPPLE_CUSHION_SAFE_FALL_BLOCKS} blocks) or when passively
     * holding the grappling hook.
     */
    public static double computeCushionedFallDistance(double rawFallDistance, boolean activeGrappleCushion) {
        if (!Double.isFinite(rawFallDistance) || rawFallDistance <= 0.0) {
            return 0.0;
        }
        if (activeGrappleCushion) {
            if (rawFallDistance <= GRAPPLE_CUSHION_SAFE_FALL_BLOCKS) {
                return 0.0;
            }
            return rawFallDistance - GRAPPLE_CUSHION_SAFE_FALL_BLOCKS;
        }
        return rawFallDistance;
    }

    /**
     * Computes the final damage multiplier applied by {@link TacticalGearEventsV3} on fall impact.
     */
    public static float computeCushionedFallMultiplier(
            float rawMultiplier,
            double rawFallDistance,
            boolean activeGrappleCushion,
            boolean holdingGrapplingHook
    ) {
        float safeMult = Float.isFinite(rawMultiplier) ? Math.max(0.0F, rawMultiplier) : 1.0F;
        if (activeGrappleCushion) {
            if (!Double.isFinite(rawFallDistance) || rawFallDistance <= GRAPPLE_CUSHION_SAFE_FALL_BLOCKS) {
                return 0.0F;
            }
            return safeMult * GRAPPLE_CUSHION_RESIDUAL_MULTIPLIER;
        }
        if (holdingGrapplingHook) {
            return safeMult * GRAPPLE_PASSIVE_HOLD_MULTIPLIER;
        }
        return safeMult;
    }

    /**
     * Safely wraps any target index into {@code [0, count - 1]}.
     */
    public static int normalizeIndex(int index, int count) {
        if (count <= 0) {
            throw new IllegalArgumentException("count must be positive: " + count);
        }
        return Math.floorMod(index, count);
    }

    /**
     * Advances a compass target index by one with safe wrap-around.
     */
    public static int cycleTargetIndex(int currentIndex, int count) {
        return normalizeIndex(normalizeIndex(currentIndex, count) + 1, count);
    }

    /**
     * Samples a slightly arching guiding particle beam from origin toward a located structure's XZ
     * coordinates.
     */
    public static Vec3d sampleGuidingBeamPoint(
            double originX,
            double originY,
            double originZ,
            double targetX,
            double targetZ,
            int stepIndex,
            int totalSteps,
            double maxBeamLength
    ) {
        if (totalSteps <= 0) {
            return new Vec3d(originX, originY, originZ);
        }
        double t = Math.clamp((double) (stepIndex + 1) / totalSteps, 0.0, 1.0);
        double dx = targetX - originX;
        double dz = targetZ - originZ;
        double dist = Math.hypot(dx, dz);
        if (!Double.isFinite(dist) || dist < 1.0e-4) {
            return new Vec3d(originX, originY + 0.45 + t * 3.2, originZ);
        }
        double length = Math.min(Math.max(0.0, maxBeamLength), dist);
        double px = originX + (dx / dist) * (length * t);
        double pz = originZ + (dz / dist) * (length * t);
        double archY = Math.sin(t * Math.PI) * 0.92 + t * 0.68;
        return new Vec3d(px, originY + archY, pz);
    }
}
