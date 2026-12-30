package com.latexcraft.v2.relic;

/**
 * Pure-Java combat balance constants, Hadal Sonar Surge hydro-sonic cone, 3-arm Whirlpool
 * undertow pull, aquatic empowerment bonus, and scalar vector math for Boss 7 Signature Weapon:
 * {@code latexcraft:behemoth_abyssal_trident} ("Trench Behemoth's Abyssal Trident").
 *
 * <p>Intentionally free of Minecraft client or registry bootstrap calls so JUnit 5 tests can
 * directly verify every damage, attack speed, reach, durability, cooldown, whirlpool pull,
 * hydro-sonic cone, aquatic conduit burst, and NaN-safety invariant.
 */
public final class BehemothAbyssalTridentMath {

    public static final String ITEM_ID = "behemoth_abyssal_trident";
    public static final String SOURCE_TROPHY_ID = "behemoth_abyssal_fang";

    // Weapon melee combat stats: 12.0 total attack dmg, 1.4 total attack speed, +1.25 reach, 1750 durability
    public static final float PLAYER_BASE_ATTACK_DAMAGE = 1.0F;
    public static final float PLAYER_BASE_ATTACK_SPEED = 4.0F;

    public static final float ATTACK_DAMAGE_TOTAL = 12.0F;
    public static final float ATTACK_DAMAGE_MODIFIER = ATTACK_DAMAGE_TOTAL - PLAYER_BASE_ATTACK_DAMAGE; // +11.0
    public static final float ATTACK_SPEED_TOTAL = 1.4F;
    public static final float ATTACK_SPEED_MODIFIER = ATTACK_SPEED_TOTAL - PLAYER_BASE_ATTACK_SPEED; // -2.6
    public static final double REACH_BONUS = 1.25;
    public static final int DURABILITY = 1750;
    public static final float WET_MELEE_BONUS_DAMAGE = 2.0F;

    // Right-click Hadal Sonar Surge & Whirlpool Pull: 4.5s (90-tick) cooldown
    public static final int SURGE_COOLDOWN_TICKS = 90;
    public static final double SURGE_COOLDOWN_SECONDS = 4.5;
    public static final double WHIRLPOOL_RADIUS = 8.5;
    public static final double WHIRLPOOL_CORE_RADIUS = 5.5;
    public static final double SONAR_CONE_RANGE = 13.0;
    public static final double SONAR_CONE_HALF_ANGLE_DEGREES = 35.0;
    public static final double SONAR_CONE_HALF_ANGLE_COS = Math.cos(Math.toRadians(SONAR_CONE_HALF_ANGLE_DEGREES));
    public static final double MAX_VERTICAL_DELTA = 4.8;

    public static final float WHIRLPOOL_CORE_DAMAGE = 7.5F;
    public static final float WHIRLPOOL_RIM_DAMAGE = 5.5F;
    public static final float SONAR_NEAR_DAMAGE = 11.0F;
    public static final float SONAR_FAR_DAMAGE = 7.5F;
    public static final float AQUATIC_EMPOWERED_MULTIPLIER = 1.20F;

    // Whirlpool inward pull & swirl kinematics
    public static final double WHIRLPOOL_INWARD_PULL = 0.78;
    public static final double WHIRLPOOL_SWIRL_STRENGTH = 0.34;
    public static final double WHIRLPOOL_VERTICAL_LIFT = 0.24;
    public static final double AQUATIC_PROPULSION_IMPULSE = 0.85;

    // Status effect & durability tuning
    public static final int CONDUIT_DURATION_DRY_TICKS = 100;   // 5.0s
    public static final int CONDUIT_DURATION_WET_TICKS = 140;   // 7.0s
    public static final int DOLPHIN_DURATION_DRY_TICKS = 100;   // 5.0s
    public static final int DOLPHIN_DURATION_WET_TICKS = 140;   // 7.0s
    public static final int SPEED_DURATION_DRY_TICKS = 80;      // 4.0s Speed II
    public static final int SPEED_DURATION_WET_TICKS = 120;     // 6.0s Speed II
    public static final int SPEED_AMPLIFIER = 1;                // Speed II
    public static final int TARGET_SLOWNESS_TICKS = 70;         // 3.5s Slowness II
    public static final int TARGET_SLOWNESS_AMPLIFIER = 1;
    public static final int TARGET_GOO_COATING_TICKS = 80;      // 4.0s Black Goo Coating
    public static final int MELEE_GOO_COATING_TICKS = 50;       // 2.5s Black Goo Coating
    public static final int SURGE_DURABILITY_COST = 3;
    public static final int MAX_IMPACT_PARTICLE_TARGETS = 6;

    // Particle geometry counts (lightweight & TPS-safe)
    public static final int WHIRLPOOL_ARMS = 3;
    public static final int WHIRLPOOL_STEPS_PER_ARM = 8;
    public static final int SONAR_RING_COUNT = 4;
    public static final int SONAR_RING_POINTS = 10;

    // Bliss-calibrated Hadal palette constants (all RGB channels <= 232)
    public static final int ABYSSAL_INK_RGB = 0x161E34;
    public static final int BIOLUM_CYAN_RGB = 0x28D4E2;
    public static final int HADAL_VIOLET_RGB = 0x8E44DC;
    public static final int SONAR_CREST_RGB = 0x5CE0E8;

    // Precomputed trig lookup tables (zero trig allocation on cast)
    public static final double[] WHIRLPOOL_ARM_ANGLES = new double[WHIRLPOOL_ARMS];
    public static final double[] SONAR_RING_COS = new double[SONAR_RING_POINTS];
    public static final double[] SONAR_RING_SIN = new double[SONAR_RING_POINTS];

    static {
        for (int i = 0; i < WHIRLPOOL_ARMS; i++) {
            WHIRLPOOL_ARM_ANGLES[i] = (Math.PI * 2.0 * i) / WHIRLPOOL_ARMS;
        }
        for (int i = 0; i < SONAR_RING_POINTS; i++) {
            double theta = (Math.PI * 2.0 * i) / SONAR_RING_POINTS;
            SONAR_RING_COS[i] = Math.cos(theta);
            SONAR_RING_SIN[i] = Math.sin(theta);
        }
    }

    private BehemothAbyssalTridentMath() {}

    /**
     * Computes magic damage dealt to a hostile target at offset {@code (dx, dy, dz)} from the
     * wielder during Hadal Sonar Surge &amp; Whirlpool Pull.
     *
     * <p>Combines the 360-degree Whirlpool undertow envelope ({@code <= 8.5} blocks) with the
     * focused forward Hydro-Sonic Cone Blast ({@code <= 13.0} blocks within {@code +-35°} of the
     * wielder's look direction), applying the {@code +20%} Hadal Resonance bonus when
     * {@code aquaticEmpowered} is {@code true}. Returns {@code 0.0F} outside both envelopes or on
     * any non-finite input.
     */
    public static float computeSurgeDamage(
            double dx,
            double dy,
            double dz,
            double lookX,
            double lookY,
            double lookZ,
            boolean aquaticEmpowered
    ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dy) || !Double.isFinite(dz)
                || !Double.isFinite(lookX) || !Double.isFinite(lookY) || !Double.isFinite(lookZ)) {
            return 0.0F;
        }
        if (Math.abs(dy) > MAX_VERTICAL_DELTA) {
            return 0.0F;
        }

        double horizDist = Math.hypot(dx, dz);
        if (horizDist > SONAR_CONE_RANGE) {
            return 0.0F;
        }

        float whirlpoolDmg = 0.0F;
        if (horizDist <= WHIRLPOOL_CORE_RADIUS) {
            whirlpoolDmg = WHIRLPOOL_CORE_DAMAGE;
        } else if (horizDist <= WHIRLPOOL_RADIUS) {
            float t = (float) ((horizDist - WHIRLPOOL_CORE_RADIUS) / (WHIRLPOOL_RADIUS - WHIRLPOOL_CORE_RADIUS));
            whirlpoolDmg = WHIRLPOOL_CORE_DAMAGE + (WHIRLPOOL_RIM_DAMAGE - WHIRLPOOL_CORE_DAMAGE) * t;
        }

        float sonarDmg = 0.0F;
        double lookHoriz = Math.hypot(lookX, lookZ);
        if (horizDist >= 0.20 && lookHoriz > 1.0E-5) {
            double dot = (dx * lookX + dz * lookZ) / (horizDist * lookHoriz);
            if (dot >= SONAR_CONE_HALF_ANGLE_COS) {
                float t = (float) Math.clamp(horizDist / SONAR_CONE_RANGE, 0.0, 1.0);
                sonarDmg = SONAR_NEAR_DAMAGE + (SONAR_FAR_DAMAGE - SONAR_NEAR_DAMAGE) * t;
            }
        }

        float base = Math.max(whirlpoolDmg, sonarDmg);
        if (base <= 0.0F) {
            return 0.0F;
        }
        return aquaticEmpowered ? base * AQUATIC_EMPOWERED_MULTIPLIER : base;
    }

    /**
     * Scalar X component of the Hadal Whirlpool inward undertow + tangential swirl velocity pulling
     * a hostile at {@code (dx, dz)} relative to the vortex center inward. Zero heap allocation.
     */
    public static double computeWhirlpoolPullX(
            double dx,
            double dz,
            double knockbackResistance
    ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dz)) {
            return 0.0;
        }
        double dist = Math.hypot(dx, dz);
        if (dist < 0.35 || dist > SONAR_CONE_RANGE) {
            return 0.0;
        }
        double scale = computePullResistanceScale(dist, knockbackResistance);
        double inv = 1.0 / dist;
        double inwardX = -dx * inv;
        double swirlX = -dz * inv;
        return (inwardX * WHIRLPOOL_INWARD_PULL + swirlX * WHIRLPOOL_SWIRL_STRENGTH) * scale;
    }

    /**
     * Scalar Z component of the Hadal Whirlpool inward undertow + tangential swirl velocity.
     * Zero heap allocation.
     */
    public static double computeWhirlpoolPullZ(
            double dx,
            double dz,
            double knockbackResistance
    ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dz)) {
            return 0.0;
        }
        double dist = Math.hypot(dx, dz);
        if (dist < 0.35 || dist > SONAR_CONE_RANGE) {
            return 0.0;
        }
        double scale = computePullResistanceScale(dist, knockbackResistance);
        double inv = 1.0 / dist;
        double inwardZ = -dz * inv;
        double swirlZ = dx * inv;
        return (inwardZ * WHIRLPOOL_INWARD_PULL + swirlZ * WHIRLPOOL_SWIRL_STRENGTH) * scale;
    }

    /**
     * Scalar vertical lift applied during Whirlpool pull, damped by {@code knockbackResistance}.
     */
    public static double computeWhirlpoolLift(double knockbackResistance) {
        double kbRes = Math.clamp(
                Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0,
                0.0,
                1.0
        );
        return WHIRLPOOL_VERTICAL_LIFT * (1.0 - kbRes * 0.55);
    }

    private static double computePullResistanceScale(double dist, double knockbackResistance) {
        double kbRes = Math.clamp(
                Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0,
                0.0,
                1.0
        );
        double resistScale = 1.0 - kbRes * 0.65;
        double distFactor = Math.clamp(dist / WHIRLPOOL_RADIUS, 0.35, 1.0);
        return resistScale * distFactor;
    }

    /**
     * Computes world X along one of the 3 spiraling whirlpool vortex arms converging around the
     * wielder. Zero heap allocation.
     */
    public static double sampleWhirlpoolX(
            double originX,
            int armIndex,
            double frac,
            double baseYawRad
    ) {
        double f = Math.clamp(Double.isFinite(frac) ? frac : 0.0, 0.0, 1.0);
        int idx = Math.floorMod(armIndex, WHIRLPOOL_ARMS);
        double yaw = Double.isFinite(baseYawRad) ? baseYawRad : 0.0;
        double angle = yaw + WHIRLPOOL_ARM_ANGLES[idx] + f * 2.15;
        double radius = WHIRLPOOL_RADIUS - f * (WHIRLPOOL_RADIUS - 1.0);
        return originX + Math.cos(angle) * radius;
    }

    /**
     * Computes world Z along one of the 3 spiraling whirlpool vortex arms. Zero heap allocation.
     */
    public static double sampleWhirlpoolZ(
            double originZ,
            int armIndex,
            double frac,
            double baseYawRad
    ) {
        double f = Math.clamp(Double.isFinite(frac) ? frac : 0.0, 0.0, 1.0);
        int idx = Math.floorMod(armIndex, WHIRLPOOL_ARMS);
        double yaw = Double.isFinite(baseYawRad) ? baseYawRad : 0.0;
        double angle = yaw + WHIRLPOOL_ARM_ANGLES[idx] + f * 2.15;
        double radius = WHIRLPOOL_RADIUS - f * (WHIRLPOOL_RADIUS - 1.0);
        return originZ + Math.sin(angle) * radius;
    }

    /**
     * Computes the expanding hydro-sonic ring radius at ring index {@code [0 .. SONAR_RING_COUNT-1]}.
     */
    public static double computeSonarRingRadius(int ringIndex) {
        int clamped = Math.clamp(ringIndex, 0, SONAR_RING_COUNT - 1);
        return 0.75 + clamped * 0.65;
    }

    /**
     * Computes the forward distance along the look ray for sonar ring {@code ringIndex}.
     */
    public static double computeSonarRingDistance(int ringIndex) {
        int clamped = Math.clamp(ringIndex, 0, SONAR_RING_COUNT - 1);
        return 2.4 + clamped * 3.1;
    }

    /** Returns the aquatic conduit/dolphin buff duration in ticks for dry vs submerged cast. */
    public static int computeAquaticBuffTicks(boolean submerged) {
        return submerged ? CONDUIT_DURATION_WET_TICKS : CONDUIT_DURATION_DRY_TICKS;
    }

    /** Returns the aquatic speed burst duration in ticks for dry vs submerged cast. */
    public static int computeSpeedBurstTicks(boolean submerged) {
        return submerged ? SPEED_DURATION_WET_TICKS : SPEED_DURATION_DRY_TICKS;
    }
}
