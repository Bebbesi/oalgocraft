package com.latexcraft.v2.relic;

/**
 * Pure-Java combat balance constants, 10-block cone sweep geometry, and pull-vector physics for
 * Signature Boss Weapon 1: {@code latexcraft:sovereign_abyssal_whip}.
 *
 * <p>Kept strictly free of {@code net.minecraft.*} imports so JUnit 5 tests can exhaustively
 * validate cone membership, pull-strength damping, reach, and NaN/Infinity safety without
 * bootstrapping Minecraft registries.
 */
public final class SovereignAbyssalWhipMath {
    public static final String ITEM_ID = "sovereign_abyssal_whip";

    // Weapon combat stats (base player attack damage = 1.0, base attack speed = 4.0)
    public static final float ATTACK_DAMAGE_TOTAL = 9.5F;
    public static final float ATTACK_DAMAGE_MODIFIER = ATTACK_DAMAGE_TOTAL - 1.0F; // +8.5 -> 9.5 total
    public static final float ATTACK_SPEED_TOTAL = 1.6F;
    public static final float ATTACK_SPEED_MODIFIER = ATTACK_SPEED_TOTAL - 4.0F;   // -2.4 -> 1.6 atk/s
    public static final int DURABILITY = 1200;
    public static final double REACH_BONUS = 2.5;
    public static final double TOTAL_REACH = 3.0 + REACH_BONUS; // 5.5 blocks

    // Right-click Abyssal Lash ability constants
    public static final int LASH_COOLDOWN_TICKS = 80; // 4.0 seconds
    public static final double LASH_CONE_RANGE = 10.0;
    public static final double LASH_CONE_HALF_ANGLE_DEG = 34.0;
    public static final double LASH_CONE_MIN_DOT = Math.cos(Math.toRadians(LASH_CONE_HALF_ANGLE_DEG));
    public static final double LASH_POINT_BLANK_RADIUS = 1.65;
    public static final float LASH_SWEEP_DAMAGE = 6.5F;
    public static final int LASH_SLOWNESS_TICKS = 60;      // 3.0 seconds
    public static final int LASH_SLOWNESS_AMPLIFIER = 1;   // Slowness II
    public static final int LASH_GOO_COATING_TICKS = 80;   // 4.0 seconds
    public static final int MELEE_GOO_COATING_TICKS = 60;  // 3.0 seconds
    public static final int LASH_DURABILITY_COST_HIT = 2;
    public static final int LASH_DURABILITY_COST_MISS = 1;

    // Inward pull physics constants
    public static final double PULL_BASE_STRENGTH = 1.12;
    public static final double PULL_MIN_HORIZONTAL = 0.28;
    public static final double PULL_MAX_HORIZONTAL = 1.25;
    public static final double PULL_VERTICAL_LIFT = 0.30;
    public static final double PULL_STOP_STANDOFF_DISTANCE = 1.75;

    // Particle colors (calibrated dark obsidian + abyssal violet + sovereign rose-gold)
    public static final int ABYSSAL_PURPLE_RGB = 0x9E26F2;
    public static final int SOVEREIGN_ROSE_RGB = 0xF252A8;
    public static final int OBSIDIAN_INK_RGB = 0x1A1026;

    private SovereignAbyssalWhipMath() {}

    /** Immutable 3D vector for pure-Java cone and pull calculations. */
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
     * Tests whether a target displacement {@code (dx, dy, dz) = target - origin} lies inside the
     * 10-block forward Abyssal Lash sweep cone aligned along {@code (lookX, lookY, lookZ)}.
     *
     * <p>Targets within {@link #LASH_POINT_BLANK_RADIUS} in front of the wielder (dot &gt;= 0.2)
     * are accepted generously so close-quarters lunging mobs never slip past the whip's arc.
     */
    public static boolean isInAbyssalLashCone(
            double dx,
            double dy,
            double dz,
            double lookX,
            double lookY,
            double lookZ
    ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dy) || !Double.isFinite(dz)
                || !Double.isFinite(lookX) || !Double.isFinite(lookY) || !Double.isFinite(lookZ)) {
            return false;
        }
        double distSq = dx * dx + dy * dy + dz * dz;
        if (distSq < 1.0E-6 || distSq > LASH_CONE_RANGE * LASH_CONE_RANGE) {
            return false;
        }
        double lookLenSq = lookX * lookX + lookY * lookY + lookZ * lookZ;
        if (lookLenSq < 1.0E-6) {
            return false;
        }
        double dist = Math.sqrt(distSq);
        double lookLen = Math.sqrt(lookLenSq);
        double dot = (dx * lookX + dy * lookY + dz * lookZ) / (dist * lookLen);
        if (dist <= LASH_POINT_BLANK_RADIUS) {
            return dot >= 0.20;
        }
        return dot >= LASH_CONE_MIN_DOT;
    }

    /**
     * Computes the inward tentacle-pull impulse drawing a hostile entity toward the wielder.
     *
     * @param towardPlayerX {@code playerX - targetX}
     * @param towardPlayerY {@code playerY - targetY}
     * @param towardPlayerZ {@code playerZ - targetZ}
     * @param knockbackResistance target knockback resistance in {@code [0, 1]}
     */
    public static Vec3d computeAbyssalPullVector(
            double towardPlayerX,
            double towardPlayerY,
            double towardPlayerZ,
            double knockbackResistance
    ) {
        if (!Double.isFinite(towardPlayerX)
                || !Double.isFinite(towardPlayerY)
                || !Double.isFinite(towardPlayerZ)) {
            return Vec3d.ZERO;
        }
        double kbRes = clamp(Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0, 0.0, 1.0);
        // Bosses/heavies still feel a subtle yank (25% floor) without breaking encounter positioning
        double resistScale = 1.0 - kbRes * 0.75;
        double horiz = Math.hypot(towardPlayerX, towardPlayerZ);
        if (horiz < 1.0E-4) {
            return new Vec3d(0.0, PULL_VERTICAL_LIFT * 0.65 * resistScale, 0.0);
        }

        // Pull scales up across the 10-block cone while stopping cleanly near melee standoff range
        double effectivePullDist = Math.max(0.0, horiz - PULL_STOP_STANDOFF_DISTANCE);
        double distFactor = clamp(0.32 + (effectivePullDist / LASH_CONE_RANGE) * 0.85, 0.25, 1.15);
        double horizontalSpeed = clamp(
                PULL_BASE_STRENGTH * distFactor * resistScale,
                PULL_MIN_HORIZONTAL * resistScale,
                PULL_MAX_HORIZONTAL * resistScale
        );

        double verticalDelta = clamp(towardPlayerY * 0.06, -0.06, 0.16);
        double verticalSpeed = clamp((PULL_VERTICAL_LIFT + verticalDelta) * resistScale, 0.12 * resistScale, 0.44);

        return new Vec3d(
                (towardPlayerX / horiz) * horizontalSpeed,
                verticalSpeed,
                (towardPlayerZ / horiz) * horizontalSpeed
        );
    }

    /**
     * Computes a parametric 3D point along one of the curving purple tentacle arc strands during
     * the Abyssal Lash sweep ({@code t} in {@code [0, 1]}).
     */
    public static Vec3d sampleTentacleArcPoint(
            double startX,
            double startY,
            double startZ,
            double dirX,
            double dirY,
            double dirZ,
            double rightX,
            double rightZ,
            double reach,
            double strandOffset,
            double t
    ) {
        if (!Double.isFinite(t) || !Double.isFinite(reach)) {
            return Vec3d.ZERO;
        }
        double clampedT = clamp(t, 0.0, 1.0);
        double safeReach = clamp(reach, 0.5, LASH_CONE_RANGE);
        double forward = clampedT * safeReach;
        double archY = Math.sin(clampedT * Math.PI) * 0.55 - clampedT * 0.12;
        double whipWave = Math.sin(clampedT * Math.PI * 2.2 + strandOffset * 1.15) * (0.42 * clampedT);
        double lateral = strandOffset * clampedT * 1.65 + whipWave;
        return new Vec3d(
                startX + dirX * forward + rightX * lateral,
                startY + dirY * forward + archY,
                startZ + dirZ * forward + rightZ * lateral
        );
    }

    private static double clamp(double value, double min, double max) {
        return Math.max(min, Math.min(max, value));
    }
}
