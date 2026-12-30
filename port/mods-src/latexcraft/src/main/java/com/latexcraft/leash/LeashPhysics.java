package com.latexcraft.leash;

import net.minecraft.core.BlockPos;
import net.minecraft.world.phys.Vec3;

/**
 * Pure Java elastic leash physics and distance-clamping math.
 * <p>
 * Designed to run on the server tick with zero client dependencies and to be directly
 * unit-testable without bootstrapping Minecraft registries.
 */
public final class LeashPhysics {

    /** Default slack length in blocks for a standard latex collar or direct mob leash. */
    public static final double DEFAULT_MAX_LENGTH = 6.0;

    /** Extended slack length in blocks granted by a reinforced latex collar. */
    public static final double REINFORCED_MAX_LENGTH = 8.0;

    /** Minimum allowed configurable max length in blocks. */
    public static final double MIN_CONFIGURABLE_LENGTH = 2.0;

    /** Maximum allowed configurable max length in blocks. */
    public static final double MAX_CONFIGURABLE_LENGTH = 20.0;

    /** Hard snap distance guard in blocks (e.g., teleports / knockback launch). */
    public static final double HARD_SNAP_DISTANCE = 24.0;

    /** Default Hooke's-law spring stiffness (blocks/tick^2 per block of stretch). */
    public static final double DEFAULT_SPRING_STIFFNESS = 0.085;

    /** Default radial velocity damping factor applied when moving away from anchor. */
    public static final double DEFAULT_RADIAL_DAMPING = 0.30;

    /** Maximum impulse added in a single tick so elastic pulls remain smooth and safe. */
    public static final double MAX_PULL_IMPULSE = 0.85;

    /** Soft cap on resulting entity velocity magnitude after leash impulse. */
    public static final double MAX_RESULT_SPEED = 2.0;

    /** Vertical offset above a tether post or fence block base for its top D-ring anchor (14.5/16, matching TetherPostBlock). */
    public static final double TETHER_ANCHOR_Y_OFFSET = 0.90625;

    private static final double EPSILON = 1.0e-6;

    private LeashPhysics() {
    }

    /**
     * Immutable result of a single elastic leash physics evaluation step.
     */
    public record PullResult(
            double vx,
            double vy,
            double vz,
            boolean pullApplied,
            boolean shouldSnap,
            double distance,
            double stretch
    ) {
        public Vec3 velocity() {
            return new Vec3(vx, vy, vz);
        }
    }

    /**
     * Clamps a configured base leash length to safe playable bounds.
     */
    public static double clampMaxLength(double configuredLength) {
        if (!Double.isFinite(configuredLength)) {
            return DEFAULT_MAX_LENGTH;
        }
        return Math.max(MIN_CONFIGURABLE_LENGTH, Math.min(MAX_CONFIGURABLE_LENGTH, configuredLength));
    }

    /**
     * Computes effective slack length given base config length and whether the target wears
     * a reinforced collar.
     */
    public static double effectiveMaxLength(double configuredBaseLength, boolean reinforced) {
        double base = clampMaxLength(configuredBaseLength);
        if (!reinforced) {
            return base;
        }
        return clampMaxLength(Math.max(REINFORCED_MAX_LENGTH, base + 2.0));
    }

    /**
     * Returns true if the leash must hard-snap due to excessive distance (> 24 blocks) or NaN/Inf.
     */
    public static boolean shouldSnap(double distance) {
        return shouldSnap(distance, HARD_SNAP_DISTANCE);
    }

    /**
     * Returns true if the leash must hard-snap for the given snap threshold.
     */
    public static boolean shouldSnap(double distance, double hardSnapDistance) {
        if (!Double.isFinite(distance) || !Double.isFinite(hardSnapDistance)) {
            return true;
        }
        return distance > hardSnapDistance;
    }

    /**
     * Computes Euclidean 3D distance between two points.
     */
    public static double distance(double ax, double ay, double az, double bx, double by, double bz) {
        double dx = bx - ax;
        double dy = by - ay;
        double dz = bz - az;
        return Math.sqrt(dx * dx + dy * dy + dz * dz);
    }

    /**
     * Computes the world-space top D-ring anchor point for a tether post or fence block.
     */
    public static Vec3 computeTetherAnchor(BlockPos tetherPos) {
        return new Vec3(
                tetherPos.getX() + 0.5,
                tetherPos.getY() + TETHER_ANCHOR_Y_OFFSET,
                tetherPos.getZ() + 0.5
        );
    }

    /**
     * Clamps a radial tether distance cleanly to {@code [0, clampMaxLength(maxLength)]}.
     */
    public static double clampTetherDistance(double distance, double maxLength) {
        double bound = clampMaxLength(maxLength);
        if (!Double.isFinite(distance) || distance <= 0.0) {
            return 0.0;
        }
        return Math.min(distance, bound);
    }

    /**
     * Clamps a target position onto the sphere of radius {@code maxLength} around {@code anchorPos}.
     * Returns {@code entityPos} unchanged if already within slack range.
     */
    public static Vec3 clampPositionToTether(Vec3 entityPos, Vec3 anchorPos, double maxLength) {
        double bound = Math.max(0.5, clampMaxLength(maxLength));
        double dx = entityPos.x - anchorPos.x;
        double dy = entityPos.y - anchorPos.y;
        double dz = entityPos.z - anchorPos.z;
        double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (!Double.isFinite(dist) || dist <= bound || dist < EPSILON) {
            return entityPos;
        }
        double scale = bound / dist;
        return new Vec3(
                anchorPos.x + dx * scale,
                anchorPos.y + dy * scale,
                anchorPos.z + dz * scale
        );
    }

    /**
     * Evaluates damped Hooke's-law elastic spring pull using default stiffness, damping, and snap guard.
     */
    public static PullResult computeElasticPull(
            Vec3 targetPos,
            Vec3 anchorPos,
            Vec3 currentVelocity,
            double maxLength
    ) {
        return computeElasticPull(
                targetPos.x, targetPos.y, targetPos.z,
                anchorPos.x, anchorPos.y, anchorPos.z,
                currentVelocity.x, currentVelocity.y, currentVelocity.z,
                maxLength, HARD_SNAP_DISTANCE, DEFAULT_SPRING_STIFFNESS, DEFAULT_RADIAL_DAMPING
        );
    }

    /**
     * Evaluates damped Hooke's-law elastic spring pull using raw coordinates and defaults.
     */
    public static PullResult computeElasticPull(
            double tx, double ty, double tz,
            double ax, double ay, double az,
            double vx, double vy, double vz,
            double maxLength
    ) {
        return computeElasticPull(
                tx, ty, tz, ax, ay, az, vx, vy, vz,
                maxLength, HARD_SNAP_DISTANCE, DEFAULT_SPRING_STIFFNESS, DEFAULT_RADIAL_DAMPING
        );
    }

    /** Reusable zero-allocation output container for hot-path elastic pull evaluation. */
    public static final class PullScratch {
        public double vx;
        public double vy;
        public double vz;
        public boolean pullApplied;
        public boolean shouldSnap;
        public double distance;
        public double stretch;
    }

    /**
     * Zero-allocation elastic spring pull evaluation writing results into {@code out}.
     */
    public static void computeElasticPullInto(
            double tx, double ty, double tz,
            double ax, double ay, double az,
            double vx, double vy, double vz,
            double maxLength,
            double hardSnapDistance,
            double springK,
            double damping,
            PullScratch out
    ) {
        if (!Double.isFinite(tx) || !Double.isFinite(ty) || !Double.isFinite(tz)
                || !Double.isFinite(ax) || !Double.isFinite(ay) || !Double.isFinite(az)
                || !Double.isFinite(vx) || !Double.isFinite(vy) || !Double.isFinite(vz)
                || !Double.isFinite(maxLength) || !Double.isFinite(hardSnapDistance)
                || !Double.isFinite(springK) || !Double.isFinite(damping)) {
            out.vx = 0.0;
            out.vy = 0.0;
            out.vz = 0.0;
            out.pullApplied = false;
            out.shouldSnap = true;
            out.distance = Double.NaN;
            out.stretch = 0.0;
            return;
        }

        double dx = ax - tx;
        double dy = ay - ty;
        double dz = az - tz;
        double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);

        double slack = Math.max(0.5, maxLength);
        if (shouldSnap(dist, hardSnapDistance)) {
            out.vx = vx;
            out.vy = vy;
            out.vz = vz;
            out.pullApplied = false;
            out.shouldSnap = true;
            out.distance = dist;
            out.stretch = Math.max(0.0, dist - slack);
            return;
        }

        if (dist <= slack || dist < EPSILON) {
            out.vx = vx;
            out.vy = vy;
            out.vz = vz;
            out.pullApplied = false;
            out.shouldSnap = false;
            out.distance = dist;
            out.stretch = 0.0;
            return;
        }

        double nx = dx / dist;
        double ny = dy / dist;
        double nz = dz / dist;
        double stretch = dist - slack;

        double safeK = Math.max(0.0, springK);
        double safeDamping = Math.max(0.0, Math.min(1.0, damping));

        double springMag = stretch * safeK;
        double vRadial = vx * nx + vy * ny + vz * nz;
        double dampMag = vRadial < 0.0 ? (-vRadial) * safeDamping : 0.0;

        double impulse = Math.min(springMag + dampMag, MAX_PULL_IMPULSE);
        double nvx = vx + nx * impulse;
        double nvy = vy + ny * impulse;
        double nvz = vz + nz * impulse;

        double speedSq = nvx * nvx + nvy * nvy + nvz * nvz;
        if (speedSq > MAX_RESULT_SPEED * MAX_RESULT_SPEED) {
            double scale = MAX_RESULT_SPEED / Math.sqrt(speedSq);
            nvx *= scale;
            nvy *= scale;
            nvz *= scale;
        }

        out.vx = nvx;
        out.vy = nvy;
        out.vz = nvz;
        out.pullApplied = true;
        out.shouldSnap = false;
        out.distance = dist;
        out.stretch = stretch;
    }

    /**
     * Evaluates damped Hooke's-law elastic spring pull with full parameter control.
     *
     * @param tx,ty,tz         leashed entity position
     * @param ax,ay,az         holder or tether anchor position
     * @param vx,vy,vz         current leashed entity velocity
     * @param maxLength        slack length before elastic tension engages
     * @param hardSnapDistance distance beyond which the leash immediately snaps
     * @param springK          Hooke's-law spring constant
     * @param damping          outward radial velocity damping coefficient in [0, 1]
     */
    public static PullResult computeElasticPull(
            double tx, double ty, double tz,
            double ax, double ay, double az,
            double vx, double vy, double vz,
            double maxLength,
            double hardSnapDistance,
            double springK,
            double damping
    ) {
        PullScratch scratch = new PullScratch();
        computeElasticPullInto(
                tx, ty, tz, ax, ay, az, vx, vy, vz,
                maxLength, hardSnapDistance, springK, damping, scratch
        );
        return new PullResult(
                scratch.vx, scratch.vy, scratch.vz,
                scratch.pullApplied, scratch.shouldSnap, scratch.distance, scratch.stretch
        );
    }
}
