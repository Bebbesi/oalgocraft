package com.latexcraft.v2.relic;

/**
 * Pure-Java combat balance constants, 3D corridor ray-pierce geometry, and knockback math for
 * Signature Boss Weapon 3: {@code latexcraft:architect_arc_lance}.
 *
 * <p>Intentionally free of Minecraft client or registry bootstrap calls so JUnit 5 tests can
 * directly verify every damage, attack speed, durability, cooldown, 14-block piercing corridor,
 * and knockback invariant.
 */
public final class ArchitectArcLanceMath {

    public static final String ITEM_ID = "architect_arc_lance";
    public static final String SOURCE_TROPHY_ID = "architect_prime_core";

    // Weapon melee combat stats: 10.0 total attack dmg, 1.5 total attack speed, 1400 durability
    public static final float PLAYER_BASE_ATTACK_DAMAGE = 1.0F;
    public static final float PLAYER_BASE_ATTACK_SPEED = 4.0F;

    public static final float ATTACK_DAMAGE_TOTAL = 10.0F;
    public static final float ATTACK_DAMAGE_MODIFIER = ATTACK_DAMAGE_TOTAL - PLAYER_BASE_ATTACK_DAMAGE; // +9.0
    public static final float ATTACK_SPEED_TOTAL = 1.5F;
    public static final float ATTACK_SPEED_MODIFIER = ATTACK_SPEED_TOTAL - PLAYER_BASE_ATTACK_SPEED; // -2.5
    public static final double REACH_BONUS = 0.5;
    public static final int DURABILITY = 1400;

    // Right-click Arc-Beam Discharge: 4.5s cooldown (90 ticks), piercing 14-block cyan plasma beam
    public static final int BEAM_COOLDOWN_TICKS = 90;
    public static final double BEAM_COOLDOWN_SECONDS = 4.5;
    public static final double BEAM_RANGE = 14.0;
    public static final double BEAM_CORRIDOR_RADIUS = 1.25;
    public static final double BEAM_MIN_START_DISTANCE = 0.25;
    public static final float BEAM_DAMAGE = 9.0F;
    public static final double BEAM_KNOCKBACK_HORIZONTAL = 0.95;
    public static final double BEAM_KNOCKBACK_VERTICAL = 0.26;
    public static final int BEAM_DURABILITY_COST = 3;
    public static final double BEAM_PARTICLE_STEP = 0.70;
    public static final int BEAM_MAX_PARTICLE_STEPS = 20;

    private ArchitectArcLanceMath() {}

    /** Immutable 3D vector for pure-Java beam impulse & geometry tests. */
    public record Vec3d(double x, double y, double z) {
        public static final Vec3d ZERO = new Vec3d(0.0, 0.0, 0.0);

        public double horizontalLength() {
            return Math.hypot(x, z);
        }

        public double length() {
            return Math.sqrt(x * x + y * y + z * z);
        }

        public boolean isFinite() {
            return Double.isFinite(x) && Double.isFinite(y) && Double.isFinite(z);
        }
    }

    /**
     * Tests whether a target center offset {@code (dx, dy, dz)} from the beam muzzle lies inside
     * the piercing 3D cylindrical beam corridor oriented along {@code (dirX, dirY, dirZ)} up to
     * {@code effectiveRange} blocks.
     *
     * @param dx {@code targetCenterX - muzzleX}
     * @param dy {@code targetCenterY - muzzleY}
     * @param dz {@code targetCenterZ - muzzleZ}
     * @param dirX look vector X (normalized internally)
     * @param dirY look vector Y (normalized internally)
     * @param dirZ look vector Z (normalized internally)
     * @param effectiveRange wall-clipped beam range in {@code (0 .. BEAM_RANGE]}
     * @param targetHalfExtent half of target bounding width/radius padding ({@code >= 0})
     */
    public static boolean isTargetInBeamCorridor(
            double dx,
            double dy,
            double dz,
            double dirX,
            double dirY,
            double dirZ,
            double effectiveRange,
            double targetHalfExtent
    ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dy) || !Double.isFinite(dz)
                || !Double.isFinite(dirX) || !Double.isFinite(dirY) || !Double.isFinite(dirZ)
                || !Double.isFinite(effectiveRange) || !Double.isFinite(targetHalfExtent)) {
            return false;
        }
        double clampedRange = Math.clamp(effectiveRange, 0.0, BEAM_RANGE);
        if (clampedRange <= BEAM_MIN_START_DISTANCE) {
            return false;
        }
        double dirLenSq = dirX * dirX + dirY * dirY + dirZ * dirZ;
        if (dirLenSq < 1.0e-8) {
            return false;
        }
        double invLen = 1.0 / Math.sqrt(dirLenSq);
        double nx = dirX * invLen;
        double ny = dirY * invLen;
        double nz = dirZ * invLen;

        double pad = Math.clamp(targetHalfExtent, 0.0, 1.5);
        double along = dx * nx + dy * ny + dz * nz;
        if (along < BEAM_MIN_START_DISTANCE || along > clampedRange + pad) {
            return false;
        }

        double clampedAlong = Math.clamp(along, 0.0, clampedRange);
        double px = dx - nx * clampedAlong;
        double py = dy - ny * clampedAlong;
        double pz = dz - nz * clampedAlong;
        double perpSq = px * px + py * py + pz * pz;
        double hitRadius = BEAM_CORRIDOR_RADIUS + pad;
        return perpSq <= hitRadius * hitRadius;
    }

    /**
     * Computes the beam knockback velocity pushed along the plasma beam direction, scaled smoothly
     * by the target's {@code knockbackResistance} in {@code [0, 1]}.
     */
    public static Vec3d computeBeamKnockback(
            double dirX,
            double dirZ,
            double knockbackResistance
    ) {
        if (!Double.isFinite(dirX) || !Double.isFinite(dirZ)) {
            return Vec3d.ZERO;
        }
        double kbRes = Math.clamp(
                Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0,
                0.0,
                1.0
        );
        double scale = 1.0 - kbRes * 0.70;
        double horiz = Math.hypot(dirX, dirZ);
        if (horiz < 1.0e-5) {
            return new Vec3d(0.0, BEAM_KNOCKBACK_VERTICAL * scale, 0.0);
        }
        double push = BEAM_KNOCKBACK_HORIZONTAL * scale;
        return new Vec3d(
                (dirX / horiz) * push,
                BEAM_KNOCKBACK_VERTICAL * scale,
                (dirZ / horiz) * push
        );
    }

    /**
     * Computes the TPS-safe number of particle trail samples for a beam of length
     * {@code effectiveRange}, capped at {@link #BEAM_MAX_PARTICLE_STEPS}.
     */
    public static int computeTrailSampleCount(double effectiveRange) {
        if (!Double.isFinite(effectiveRange) || effectiveRange <= 0.6) {
            return 1;
        }
        double clamped = Math.clamp(effectiveRange, 0.6, BEAM_RANGE);
        int raw = (int) Math.ceil(clamped / BEAM_PARTICLE_STEP);
        return Math.clamp(raw, 1, BEAM_MAX_PARTICLE_STEPS);
    }
}
