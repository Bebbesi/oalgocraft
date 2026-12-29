package com.latexcraft.v2.weapon.bolas;

/**
 * Pure-Java math and balance helpers for the Chain Bolas ({@code chain_bolas}),
 * Rubber Prison Cage ({@code rubber_cage_entity}), and Cult Goo Glaive ({@code cult_goo_glaive}).
 *
 * <p>Kept completely free of Minecraft registry static initialization so JUnit unit tests can
 * validate cage scaling around arbitrary target dimensions, throw arc velocities, spin angles,
 * duration clamps, and rescue break thresholds directly.
 */
public final class BolasCageMath {

    // -------------------------------------------------------------------------
    // Chain Bolas Projectile & Cage Constants
    // -------------------------------------------------------------------------
    public static final float BOLAS_IMPACT_DAMAGE = 5.0f;
    public static final float BOLAS_THROW_SPEED = 1.65f;
    public static final float BOLAS_MIN_THROW_SPEED = 0.50f;
    public static final float BOLAS_MAX_THROW_SPEED = 3.20f;
    public static final float BOLAS_THROW_INACCURACY = 0.85f;
    public static final double BOLAS_GRAVITY = 0.038;
    public static final int BOLAS_COOLDOWN_TICKS = 30;
    public static final int BOLAS_MAX_FLIGHT_TICKS = 120;
    public static final float BOLAS_SPIN_SPEED_RAD_PER_TICK = 0.62f;

    /** Canonical 5-second cage &amp; {@code rubber_caged} duration (100 ticks). */
    public static final int DEFAULT_CAGE_DURATION_TICKS = 100;
    public static final int MIN_CAGE_DURATION_TICKS = 20;
    public static final int MAX_CAGE_DURATION_TICKS = 240;

    /** Rescue health of a spawned {@code rubber_cage_entity} when attacked to free a trapped ally. */
    public static final float DEFAULT_CAGE_MAX_HEALTH = 14.0f;
    public static final float MIN_CAGE_HEALTH = 4.0f;

    // Cage bounding box padding & clamping around target bounding box
    public static final float CAGE_WIDTH_PADDING = 0.42f;
    public static final float CAGE_HEIGHT_PADDING = 0.34f;
    public static final float MIN_CAGE_WIDTH = 0.95f;
    public static final float MAX_CAGE_WIDTH = 4.50f;
    public static final float MIN_CAGE_HEIGHT = 1.10f;
    public static final float MAX_CAGE_HEIGHT = 5.20f;
    public static final float BASE_MODEL_SPAN = 1.0f;

    // Slam-in & break animation tuning
    public static final int SLAM_PULSE_TICKS = 8;
    public static final double ESCAPE_SNAP_DISTANCE_SQ = 0.09;

    // -------------------------------------------------------------------------
    // Cult Goo Glaive Constants
    // -------------------------------------------------------------------------
    /** Total melee damage of the Cult Goo Glaive ({@code 1.0} player base + {@code 6.5} modifier = {@code 7.5F}). */
    public static final float GLAIVE_TOTAL_ATTACK_DAMAGE = 7.5f;
    public static final float GLAIVE_ATTACK_DAMAGE_MODIFIER = 6.5f;
    public static final float GLAIVE_ATTACK_SPEED_MODIFIER = -2.55f;
    public static final float GLAIVE_REACH_BONUS = 0.75f;
    public static final float GLAIVE_SWEEPING_RATIO_BONUS = 0.35f;
    public static final int GLAIVE_DURABILITY = 1280;
    public static final int GLAIVE_GOO_COATING_TICKS = 80;
    public static final int GLAIVE_SLOWNESS_TICKS = 50;
    public static final int GLAIVE_SLOWNESS_AMPLIFIER = 0;

    private BolasCageMath() {}

    /**
     * Computed physical &amp; render dimensions of a {@code rubber_cage_entity} enclosing a target.
     */
    public record CageDimensions(
            float width,
            float height,
            float scaleX,
            float scaleY,
            float scaleZ
    ) {}

    /**
     * Pure-Java 3D velocity/offset vector for arc trajectory tests.
     */
    public record Vec3d(double x, double y, double z) {
        public double length() {
            return Math.sqrt(x * x + y * y + z * z);
        }
    }

    /**
     * Computes the enclosed cage width for a target of {@code targetBbWidth}, adding clean rubber
     * wall padding and clamping into [{@link #MIN_CAGE_WIDTH}, {@link #MAX_CAGE_WIDTH}].
     */
    public static float computeCageWidth(float targetBbWidth) {
        float safeWidth = Float.isFinite(targetBbWidth) && targetBbWidth > 0.0f ? targetBbWidth : 0.6f;
        return clamp(safeWidth + CAGE_WIDTH_PADDING, MIN_CAGE_WIDTH, MAX_CAGE_WIDTH);
    }

    /**
     * Computes the enclosed cage height for a target of {@code targetBbHeight}, adding clean head
     * clearance and clamping into [{@link #MIN_CAGE_HEIGHT}, {@link #MAX_CAGE_HEIGHT}].
     */
    public static float computeCageHeight(float targetBbHeight) {
        float safeHeight = Float.isFinite(targetBbHeight) && targetBbHeight > 0.0f ? targetBbHeight : 1.8f;
        return clamp(safeHeight + CAGE_HEIGHT_PADDING, MIN_CAGE_HEIGHT, MAX_CAGE_HEIGHT);
    }

    /**
     * Computes the full {@link CageDimensions} (bounding box + uniform XZ / Y render scales) around
     * arbitrary target dimensions.
     */
    public static CageDimensions computeCageDimensions(float targetBbWidth, float targetBbHeight) {
        float width = computeCageWidth(targetBbWidth);
        float height = computeCageHeight(targetBbHeight);
        float scaleXZ = width / BASE_MODEL_SPAN;
        float scaleY = height / BASE_MODEL_SPAN;
        return new CageDimensions(width, height, scaleXZ, scaleY, scaleXZ);
    }

    /**
     * Clamps thrown bolas launch speed into a safe, playable range.
     */
    public static float clampThrowSpeed(float speed) {
        if (!Float.isFinite(speed)) {
            return BOLAS_THROW_SPEED;
        }
        return clamp(speed, BOLAS_MIN_THROW_SPEED, BOLAS_MAX_THROW_SPEED);
    }

    /**
     * Computes the initial 3D arc velocity vector from Minecraft pitch (XRot) and yaw (YRot) in
     * degrees, plus an optional upward loft bias for crisp bolas trajectories.
     */
    public static Vec3d computeArcVelocity(float pitchDeg, float yawDeg, float speed, float upwardLoft) {
        float clampedSpeed = clampThrowSpeed(speed);
        double pitchRad = Math.toRadians(Float.isFinite(pitchDeg) ? pitchDeg : 0.0f);
        double yawRad = Math.toRadians(Float.isFinite(yawDeg) ? yawDeg : 0.0f);
        double cosPitch = Math.cos(pitchRad);

        double dirX = -Math.sin(yawRad) * cosPitch;
        double dirY = -Math.sin(pitchRad);
        double dirZ = Math.cos(yawRad) * cosPitch;

        double vx = dirX * clampedSpeed;
        double vy = dirY * clampedSpeed + (Float.isFinite(upwardLoft) ? upwardLoft : 0.0f);
        double vz = dirZ * clampedSpeed;
        return new Vec3d(vx, vy, vz);
    }

    /**
     * Computes the position along a ballistic arc after {@code ticks} of flight under
     * {@link #BOLAS_GRAVITY}.
     */
    public static Vec3d sampleArcPosition(Vec3d initialVelocity, int ticks) {
        if (initialVelocity == null || ticks <= 0) {
            return new Vec3d(0.0, 0.0, 0.0);
        }
        double t = ticks;
        double x = initialVelocity.x() * t;
        double y = initialVelocity.y() * t - 0.5 * BOLAS_GRAVITY * t * t;
        double z = initialVelocity.z() * t;
        return new Vec3d(x, y, z);
    }

    /**
     * Clamps cage entrapment duration into [{@link #MIN_CAGE_DURATION_TICKS}, {@link #MAX_CAGE_DURATION_TICKS}].
     */
    public static int clampCageDurationTicks(int durationTicks) {
        if (durationTicks <= 0) {
            return DEFAULT_CAGE_DURATION_TICKS;
        }
        return Math.max(MIN_CAGE_DURATION_TICKS, Math.min(MAX_CAGE_DURATION_TICKS, durationTicks));
    }

    /**
     * Computes the remaining life fraction in {@code [0.0, 1.0]} for a cage.
     */
    public static float computeRemainingFraction(int ageTicks, int maxDurationTicks) {
        int safeMax = Math.max(1, maxDurationTicks);
        int safeAge = Math.max(0, ageTicks);
        return clamp(1.0f - (safeAge / (float) safeMax), 0.0f, 1.0f);
    }

    /**
     * Computes the brief elastic slam-in scale pulse when a cage first clamps around a target:
     * starts slightly oversized ({@code 1.18x}) and snaps cleanly to {@code 1.0x} over
     * {@link #SLAM_PULSE_TICKS}.
     */
    public static float computeSlamScalePulse(float ageTicksWithPartial) {
        if (!Float.isFinite(ageTicksWithPartial) || ageTicksWithPartial <= 0.0f) {
            return 1.18f;
        }
        if (ageTicksWithPartial >= SLAM_PULSE_TICKS) {
            return 1.0f;
        }
        float t = ageTicksWithPartial / (float) SLAM_PULSE_TICKS;
        float inv = 1.0f - t;
        return 1.0f + 0.18f * inv * inv;
    }

    /**
     * Computes the rapid spinning rotation angle (in radians) for the thrown Chain Bolas.
     */
    public static float computeSpinAngleRad(float ageTicksWithPartial) {
        if (!Float.isFinite(ageTicksWithPartial) || ageTicksWithPartial <= 0.0f) {
            return 0.0f;
        }
        return ageTicksWithPartial * BOLAS_SPIN_SPEED_RAD_PER_TICK;
    }

    /**
     * Applies rescue attack damage to a cage's health pool and returns the clamped remaining health.
     */
    public static float applyCageRescueDamage(float currentHealth, float incomingDamage) {
        float safeHealth = Float.isFinite(currentHealth) ? Math.max(0.0f, currentHealth) : 0.0f;
        float safeDamage = Float.isFinite(incomingDamage) ? Math.max(0.0f, incomingDamage) : 0.0f;
        return Math.max(0.0f, safeHealth - safeDamage);
    }

    /**
     * Returns {@code true} if the cage should snap open after taking {@code incomingDamage}.
     */
    public static boolean shouldSnapOnDamage(float currentHealth, float incomingDamage) {
        return applyCageRescueDamage(currentHealth, incomingDamage) <= 0.0f;
    }

    /**
     * Computes normalized damage progress in {@code [0.0, 1.0]} (0 = intact, 1 = shattered).
     */
    public static float computeCageDamageFraction(float currentHealth, float maxHealth) {
        float safeMax = Math.max(1.0f, Float.isFinite(maxHealth) ? maxHealth : DEFAULT_CAGE_MAX_HEALTH);
        float safeCur = clamp(Float.isFinite(currentHealth) ? currentHealth : 0.0f, 0.0f, safeMax);
        return 1.0f - (safeCur / safeMax);
    }

    private static float clamp(float value, float min, float max) {
        return Math.max(min, Math.min(max, value));
    }
}
