package com.latexcraft.v2.weapon.rope;

import com.latexcraft.v2.LatexV2Contracts;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * Pure-Java deterministic math helper for the Rubber Rope Launcher ({@code rubber_rope_launcher})
 * and its radial steel ground-anchor stakes ({@code rubber_stake_entity}).
 *
 * <p>Free of Minecraft registry or client dependencies so JUnit tests can exercise every
 * calculation directly.
 */
public final class RopeStakeMath {

    /** Default number of steel stakes spawned in a radial ring around a hit target (in [4..6]). */
    public static final int DEFAULT_STAKE_COUNT = 5;

    /** Default radial distance (in blocks) from target center to each planted steel stake. */
    public static final double DEFAULT_RING_RADIUS = LatexV2Contracts.ROPE_STAKE_RING_RADIUS;

    /** Direct impact damage dealt when {@code rubber_rope_projectile} hits a {@code LivingEntity}. */
    public static final float DEFAULT_IMPACT_DAMAGE = 6.0f;

    /** Default {@code rubber_bound} restraint duration in ticks (6 seconds). */
    public static final int DEFAULT_BOUND_DURATION_TICKS = 6 * LatexV2Contracts.TICKS_PER_SECOND;

    /** Launcher durability, cooldown, and projectile ballistics. */
    public static final int LAUNCHER_DURABILITY = 256;
    public static final int LAUNCHER_COOLDOWN_TICKS = 22;
    public static final float PROJECTILE_SPEED = 2.65f;
    public static final float PROJECTILE_INACCURACY = 0.6f;
    public static final double PROJECTILE_GRAVITY = 0.025;
    public static final int PROJECTILE_MAX_LIFETIME_TICKS = 100;

    /** Periodic tension damage interval & amount while bound by active stakes. */
    public static final int TENSION_DAMAGE_INTERVAL_TICKS = 25;
    public static final float TENSION_DAMAGE_AMOUNT = 1.0f;

    /** Maximum distance target can stray before elastic cord snaps or pulls back hard. */
    public static final double MAX_TETHER_BREAK_DISTANCE = 9.5;
    public static final double MAX_TETHER_BREAK_DISTANCE_SQ = MAX_TETHER_BREAK_DISTANCE * MAX_TETHER_BREAK_DISTANCE;
    public static final double PIN_PULL_RADIUS = 1.35;

    /** Alternating chest / waist / upper torso / lower torso / shoulder attachment height fractions. */
    private static final double[] TARGET_ATTACH_HEIGHT_BANDS = {0.66, 0.48, 0.74, 0.36, 0.58, 0.42};

    /** Default vertical ground scan bounds when planting stakes onto uneven terrain. */
    public static final int DEFAULT_GROUND_SCAN_UP = 2;
    public static final int DEFAULT_GROUND_SCAN_DOWN = 4;

    /** Visual stake geometry offsets (blocks) for renderer cord attachment & outward angle. */
    public static final double STAKE_EYE_HEIGHT_OFFSET = 0.54;
    public static final float STAKE_OUTWARD_TILT_DEGREES = 22.0f;

    private RopeStakeMath() {}

    /**
     * Deterministic radial placement descriptor for one steel ground-anchor stake.
     *
     * @param index          0-based ring index
     * @param x              world X coordinate
     * @param z              world Z coordinate
     * @param angleRad       radial angle from center in radians
     * @param yawDeg         horizontal yaw facing inward toward the bound target
     * @param outwardTiltDeg outward lean angle in degrees (angled away from target like a tent peg)
     */
    public record StakePlacement(
            int index,
            double x,
            double z,
            double angleRad,
            float yawDeg,
            float outwardTiltDeg
    ) {}

    /**
     * Clamps a requested stake count into the canonical {@code [4..6]} ring range.
     */
    public static int clampStakeCount(int requestedCount) {
        return LatexV2Contracts.clampRopeStakeCount(requestedCount);
    }

    /**
     * Computes deterministic radial positions for {@code [4..6]} steel stakes evenly distributed
     * around {@code (centerX, centerZ)} at {@code radius}.
     */
    public static List<StakePlacement> computeStakeRing(
            double centerX,
            double centerZ,
            int requestedCount,
            double radius,
            double startAngleRad
    ) {
        int count = clampStakeCount(requestedCount);
        double safeRadius = (Double.isFinite(radius) && radius > 0.5) ? radius : DEFAULT_RING_RADIUS;
        double baseAngle = Double.isFinite(startAngleRad) ? startAngleRad : 0.0;
        double cx = Double.isFinite(centerX) ? centerX : 0.0;
        double cz = Double.isFinite(centerZ) ? centerZ : 0.0;

        List<StakePlacement> placements = new ArrayList<>(count);
        double step = (Math.PI * 2.0) / count;
        for (int i = 0; i < count; i++) {
            double angle = baseAngle + i * step;
            double sx = cx + Math.cos(angle) * safeRadius;
            double sz = cz + Math.sin(angle) * safeRadius;

            // Yaw pointing from stake inward toward center (Minecraft convention: +Z = 0 deg, -X = 90 deg)
            double toCenterX = cx - sx;
            double toCenterZ = cz - sz;
            float yawDeg = (float) Math.toDegrees(Math.atan2(-toCenterX, toCenterZ));

            placements.add(new StakePlacement(
                    i,
                    sx,
                    sz,
                    angle,
                    yawDeg,
                    STAKE_OUTWARD_TILT_DEGREES
            ));
        }
        return Collections.unmodifiableList(placements);
    }

    /**
     * Convenience overload using {@link #DEFAULT_STAKE_COUNT} (5) and {@link #DEFAULT_RING_RADIUS}.
     */
    public static List<StakePlacement> computeStakeRing(double centerX, double centerZ, double startAngleRad) {
        return computeStakeRing(centerX, centerZ, DEFAULT_STAKE_COUNT, DEFAULT_RING_RADIUS, startAngleRad);
    }

    /**
     * Generates a deterministic closest-first sequence of vertical Y offsets for ground height
     * scanning: {@code [0, +1, -1, +2, -2, -3, -4, ...]}.
     */
    public static int[] groundScanDeltas(int maxUp, int maxDown) {
        int up = Math.max(0, maxUp);
        int down = Math.max(0, maxDown);
        int[] deltas = new int[1 + up + down];
        int cursor = 0;
        deltas[cursor++] = 0;
        int limit = Math.max(up, down);
        for (int d = 1; d <= limit; d++) {
            if (d <= up) {
                deltas[cursor++] = d;
            }
            if (d <= down) {
                deltas[cursor++] = -d;
            }
        }
        return deltas;
    }

    /**
     * Returns a normalized attachment height fraction along the bound entity's torso/limbs for a
     * given stake index so cords visibly strap across chest, waist, shoulders, and knees.
     */
    public static double resolveTargetAttachHeightFraction(int stakeIndex, int totalStakes) {
        int count = Math.max(1, totalStakes);
        int idx = Math.floorMod(stakeIndex, count);
        return TARGET_ATTACH_HEIGHT_BANDS[idx % TARGET_ATTACH_HEIGHT_BANDS.length];
    }

    /**
     * Computes local {@code [dx, dy, dz]} offset on the bound entity's torso/limbs where stake
     * {@code stakeIndex}'s taut latex cord attaches.
     */
    public static double[] computeTargetAttachOffset(
            int stakeIndex,
            int totalStakes,
            double bbWidth,
            double bbHeight
    ) {
        double[] out = new double[3];
        computeTargetAttachOffsetInto(stakeIndex, totalStakes, bbWidth, bbHeight, out);
        return out;
    }

    /**
     * Zero-allocation variant of {@link #computeTargetAttachOffset(int, int, double, double)}
     * writing {@code [dx, dy, dz]} directly into caller-provided {@code out} (length &gt;= 3).
     */
    public static void computeTargetAttachOffsetInto(
            int stakeIndex,
            int totalStakes,
            double bbWidth,
            double bbHeight,
            double[] out
    ) {
        double safeW = (Double.isFinite(bbWidth) && bbWidth > 0.1) ? bbWidth : 0.6;
        double safeH = (Double.isFinite(bbHeight) && bbHeight > 0.2) ? bbHeight : 1.8;
        int count = Math.max(1, totalStakes);
        int idx = Math.floorMod(stakeIndex, count);

        double angle = (Math.PI * 2.0 * idx) / count;
        double radial = safeW * 0.34;
        out[0] = Math.cos(angle) * radial;
        out[1] = safeH * resolveTargetAttachHeightFraction(idx, count);
        out[2] = Math.sin(angle) * radial;
    }

    /**
     * Computes taut catenary sag (in blocks) for a stretched rubber rope cord.
     * Much tighter than a slack leash: stays between {@code 0.012} and {@code 0.11} blocks.
     */
    public static double computeTautCordSag(double distance, double nominalLength) {
        if (!Double.isFinite(distance) || distance <= 1.0e-4) {
            return 0.0;
        }
        double safeNominal = (Double.isFinite(nominalLength) && nominalLength > 0.5)
                ? nominalLength
                : DEFAULT_RING_RADIUS;
        double tension = Math.min(1.5, distance / safeNominal);
        // Tighter as tension rises; still keeps a subtle realistic elastic curve
        double sag = 0.095 * Math.max(0.15, 1.15 - 0.65 * tension);
        return Math.max(0.012, Math.min(0.11, sag));
    }

    /**
     * Computes high-tension elastic cord quiver amplitude (in blocks) based on normalized tension.
     */
    public static double computeQuiverAmplitude(double tensionRatio) {
        if (!Double.isFinite(tensionRatio) || tensionRatio <= 0.0) {
            return 0.004;
        }
        double clamped = Math.max(0.0, Math.min(2.0, tensionRatio));
        return 0.005 + 0.014 * Math.min(1.0, clamped * 0.75);
    }

    /**
     * Samples the Y coordinate along a taut, vibrating rubber cord at {@code t in [0, 1]}.
     * Guarantees exact endpoint attachment at {@code t = 0} and {@code t = 1}.
     */
    public static double sampleTautCordY(
            double startY,
            double endY,
            double t,
            double sagAmount,
            double quiverPhase,
            double quiverAmplitude
    ) {
        double clampedT = Double.isFinite(t) ? Math.max(0.0, Math.min(1.0, t)) : 0.0;
        double linear = startY + (endY - startY) * clampedT;
        double envelope = 4.0 * clampedT * (1.0 - clampedT); // 0 at endpoints, 1 at midpoint
        double safeSag = (Double.isFinite(sagAmount) && sagAmount > 0.0) ? sagAmount : 0.0;
        double safeAmp = (Double.isFinite(quiverAmplitude) && quiverAmplitude > 0.0) ? quiverAmplitude : 0.0;
        double phase = Double.isFinite(quiverPhase) ? quiverPhase : 0.0;
        double quiver = Math.sin(phase + clampedT * Math.PI * 2.0) * safeAmp * envelope;
        return linear - (envelope * safeSag) + quiver;
    }

    /**
     * Computes inward elastic pull vector {@code [vx, vy, vz]} to pin a bound entity near its
     * anchor point. Returns {@code [0, 0, 0]} when already inside {@code pinRadius}.
     */
    public static double[] computePinPullVector(
            double targetX,
            double targetY,
            double targetZ,
            double anchorX,
            double anchorY,
            double anchorZ,
            double pinRadius
    ) {
        double[] out = new double[3];
        computePinPullVectorInto(targetX, targetY, targetZ, anchorX, anchorY, anchorZ, pinRadius, out);
        return out;
    }

    /**
     * Zero-allocation variant of {@link #computePinPullVector} writing {@code [vx, vy, vz]} into
     * {@code out} (length &gt;= 3) and returning {@code true} iff a non-zero inward pull applies.
     */
    public static boolean computePinPullVectorInto(
            double targetX,
            double targetY,
            double targetZ,
            double anchorX,
            double anchorY,
            double anchorZ,
            double pinRadius,
            double[] out
    ) {
        double dx = anchorX - targetX;
        double dy = anchorY - targetY;
        double dz = anchorZ - targetZ;
        double horizDist = Math.hypot(dx, dz);
        double safePin = (Double.isFinite(pinRadius) && pinRadius >= 0.0) ? pinRadius : PIN_PULL_RADIUS;
        if (!Double.isFinite(horizDist) || horizDist <= safePin || horizDist < 1.0e-5) {
            out[0] = 0.0;
            out[1] = 0.0;
            out[2] = 0.0;
            return false;
        }
        double excess = horizDist - safePin;
        double strength = Math.min(0.42, 0.10 + excess * 0.14);
        double inv = 1.0 / horizDist;
        double vy = Math.max(-0.12, Math.min(0.18, dy * 0.08));
        out[0] = dx * inv * strength;
        out[1] = vy;
        out[2] = dz * inv * strength;
        return out[0] != 0.0 || out[1] != 0.0 || out[2] != 0.0;
    }
}
