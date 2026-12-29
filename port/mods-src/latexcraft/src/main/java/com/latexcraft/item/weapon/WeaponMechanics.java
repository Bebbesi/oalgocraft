package com.latexcraft.item.weapon;

/**
 * Pure-Java weapon balance constants and combat/physics formulas for LatexCraft.
 *
 * <p>Intentionally free of {@code net.minecraft.*} imports so JUnit 5 unit tests can verify every
 * reach, damage multiplier, shockwave knockback, ground slam bounce vector, parry reduction, and
 * sprayer spread invariant without bootstrapping Minecraft registries.
 */
public final class WeaponMechanics {
    // -------------------------------------------------------------------------
    // Rubber-Steel Material stats
    // -------------------------------------------------------------------------
    public static final int RUBBER_STEEL_DURABILITY = 1850;
    public static final float RUBBER_STEEL_MINING_SPEED = 8.5f;
    public static final float RUBBER_STEEL_ATTACK_DAMAGE_BONUS = 4.0f;
    public static final int RUBBER_STEEL_ENCHANTABILITY = 18;
    public static final String RUBBER_STEEL_REPAIR_ITEM_ID = "rubber_steel_ingot";

    // -------------------------------------------------------------------------
    // Rubber-Steel Baton (fast riot baton + charged shockwave stun)
    // -------------------------------------------------------------------------
    public static final float BATON_ATTACK_DAMAGE_MODIFIER = 4.5f; // +1 base = 5.5 total
    public static final float BATON_ATTACK_SPEED_MODIFIER = -1.9f; // 4.0 - 1.9 = 2.1 atk/s (11.55 DPS)
    public static final double BATON_ATTACK_KNOCKBACK_BONUS = 0.6;
    public static final double BATON_SHOCKWAVE_RADIUS = 4.5;
    public static final float BATON_SHOCKWAVE_DAMAGE = 4.0f;
    public static final double BATON_SHOCKWAVE_KNOCKBACK = 1.65;
    public static final double BATON_SHOCKWAVE_VERTICAL_BOOST = 0.42;
    public static final int BATON_STUN_DURATION_TICKS = 60;
    public static final int BATON_SLOWNESS_AMPLIFIER = 1; // Slowness II
    public static final int BATON_WEAKNESS_AMPLIFIER = 0; // Weakness I
    public static final int BATON_COOLDOWN_TICKS = 100;
    public static final int BATON_SHOCKWAVE_DURABILITY_COST = 3;

    // -------------------------------------------------------------------------
    // Rubber-Steel Maul (heavy hammer + AoE elastic ground slam, zero self-damage)
    // -------------------------------------------------------------------------
    public static final float MAUL_ATTACK_DAMAGE_MODIFIER = 9.0f; // +1 base = 10.0 total (= Netherite Axe)
    public static final float MAUL_ATTACK_SPEED_MODIFIER = -3.1f; // 4.0 - 3.1 = 0.9 atk/s
    public static final double MAUL_ATTACK_KNOCKBACK_BONUS = 1.5;
    public static final float MAUL_SHIELD_DISABLE_SECONDS = 5.0f;
    public static final double MAUL_AOE_RADIUS = 5.0;
    public static final double MAUL_FALL_THRESHOLD = 1.5;
    public static final float MAUL_SLAM_BASE_DAMAGE = 6.0f;
    public static final float MAUL_SLAM_MAX_DAMAGE = 16.0f;
    public static final float MAUL_FALL_DAMAGE_PER_BLOCK = 2.0f;
    public static final float MAUL_FALL_BONUS_CAP = 12.0f;
    public static final double MAUL_BOUNCE_HORIZONTAL_BASE = 0.95;
    public static final double MAUL_BOUNCE_VERTICAL_BASE = 0.78;
    public static final double MAUL_BOUNCE_VERTICAL_MAX = 1.35;
    public static final int MAUL_SLAM_COOLDOWN_TICKS = 140;
    public static final int MAUL_SLAM_DURABILITY_COST = 4;
    public static final int MAUL_FALL_SLAM_COOLDOWN_TICKS = 60;
    public static final int MAUL_FALL_SLAM_DURABILITY_COST = 2;

    // -------------------------------------------------------------------------
    // Latex Whip (5.5 block reach, crack pull, +50% bonus damage vs goo-snared)
    // -------------------------------------------------------------------------
    public static final int WHIP_DURABILITY = 1400;
    public static final float WHIP_ATTACK_DAMAGE_MODIFIER = 4.0f; // +1 base = 5.0 total
    public static final float WHIP_ATTACK_SPEED_MODIFIER = -2.2f; // 4.0 - 2.2 = 1.8 atk/s (9.0 base / 13.5 goo)
    public static final double VANILLA_ENTITY_REACH = 3.0;
    public static final double WHIP_REACH_BONUS = 2.5;
    public static final double WHIP_TOTAL_REACH = VANILLA_ENTITY_REACH + WHIP_REACH_BONUS; // 5.5 blocks
    public static final double WHIP_CRACK_RANGE = 6.5;
    public static final float WHIP_CRACK_BASE_DAMAGE = 4.0f;
    public static final float WHIP_GOO_BONUS_RATIO = 0.50f; // +50% bonus damage
    public static final float WHIP_GOO_DAMAGE_MULTIPLIER = 1.0f + WHIP_GOO_BONUS_RATIO; // 1.5x
    public static final double WHIP_PULL_STRENGTH = 0.72;
    public static final double WHIP_PULL_VERTICAL_LIFT = 0.24;
    public static final double WHIP_LIGHT_TARGET_MAX_KB_RES = 0.75;
    public static final double WHIP_LIGHT_TARGET_MAX_WIDTH = 1.45;
    public static final double WHIP_LIGHT_TARGET_MAX_HEIGHT = 2.35;
    public static final int WHIP_CRACK_HIT_COOLDOWN_TICKS = 22;
    public static final int WHIP_CRACK_MISS_COOLDOWN_TICKS = 14;

    // -------------------------------------------------------------------------
    // Rubber-Steel Blade (sleek glossy greatsword/katana + elastic parry/rebound)
    // -------------------------------------------------------------------------
    public static final float BLADE_ATTACK_DAMAGE_MODIFIER = 6.5f; // +1 base = 7.5 total
    public static final float BLADE_ATTACK_SPEED_MODIFIER = -2.3f; // 4.0 - 2.3 = 1.7 atk/s (12.75 DPS)
    public static final double BLADE_SWEEPING_RATIO_BONUS = 0.35;
    public static final int BLADE_PARRY_MAX_USE_TICKS = 40;
    public static final int BLADE_PERFECT_PARRY_WINDOW_TICKS = 10;
    public static final float BLADE_STANDARD_PARRY_REDUCTION = 0.60f; // 60% damage reduced
    public static final float BLADE_PERFECT_PARRY_REDUCTION = 0.80f;  // 80% damage reduced
    public static final float BLADE_PERFECT_PARRY_COUNTER_DAMAGE = 3.0f;
    public static final double BLADE_REBOUND_HORIZONTAL = 1.25;
    public static final double BLADE_PERFECT_REBOUND_HORIZONTAL = 1.75;
    public static final double BLADE_REBOUND_VERTICAL = 0.36;
    public static final int BLADE_PARRY_COOLDOWN_TICKS = 35;
    public static final int BLADE_PERFECT_PARRY_COOLDOWN_TICKS = 25;
    public static final int BLADE_PARRY_RECOVERY_COOLDOWN_TICKS = 15;

    // -------------------------------------------------------------------------
    // Pressurized Goo Sprayer & Latex Goo Projectile
    // -------------------------------------------------------------------------
    public static final int SPRAYER_DURABILITY = 640;
    public static final int SPRAYER_ENCHANTABILITY = 12;
    public static final int SPRAYER_COOLDOWN_TICKS = 18;
    public static final float SPRAYER_DEFAULT_SPEED = 1.45f;
    public static final float SPRAYER_MIN_SPEED = 0.60f;
    public static final float SPRAYER_MAX_SPEED = 2.50f;
    public static final float SPRAYER_DEFAULT_SPREAD = 2.50f;
    public static final float SPRAYER_MIN_SPREAD = 0.0f;
    public static final float SPRAYER_MAX_SPREAD = 8.0f;
    public static final double GOO_PROJECTILE_GRAVITY = 0.045;
    public static final int GOO_PROJECTILE_MAX_LIFETIME_TICKS = 160;
    public static final float GOO_PROJECTILE_IMPACT_DAMAGE = 2.5f;
    public static final int GOO_EFFECT_DURATION_TICKS = 120;
    public static final int GOO_SLOWNESS_AMPLIFIER = 2; // Slowness III
    public static final double GOO_VELOCITY_DAMPING = 0.35;
    public static final double GOO_SPLASH_RADIUS = 1.6;
    public static final int GOO_SPLASH_SLOWNESS_TICKS = 60;

    private WeaponMechanics() {}

    /** Simple immutable 3D vector for pure-Java physics calculations. */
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

    // -------------------------------------------------------------------------
    // Latex Whip formulas
    // -------------------------------------------------------------------------

    /** Returns the total entity attack reach for the Latex Whip in blocks ({@code 5.5}). */
    public static double getWhipTotalReach() {
        return WHIP_TOTAL_REACH;
    }

    /**
     * Computes bonus damage added by the Latex Whip when the target is stuck in goo (+50% of base).
     */
    public static float computeWhipGooBonusDamage(float baseDamage, boolean stuckInGoo) {
        if (!Float.isFinite(baseDamage) || baseDamage <= 0.0f || !stuckInGoo) {
            return 0.0f;
        }
        return baseDamage * WHIP_GOO_BONUS_RATIO;
    }

    /**
     * Computes total Latex Whip damage, applying the +50% goo-snared multiplier when active.
     */
    public static float computeWhipTotalDamage(float baseDamage, boolean stuckInGoo) {
        if (!Float.isFinite(baseDamage) || baseDamage <= 0.0f) {
            return 0.0f;
        }
        return stuckInGoo ? baseDamage * WHIP_GOO_DAMAGE_MULTIPLIER : baseDamage;
    }

    /**
     * Returns whether a target qualifies as a light/medium entity that can be pulled by a whip crack.
     */
    public static boolean isWhipPullableTarget(
            double knockbackResistance,
            double boundingWidth,
            double boundingHeight
    ) {
        if (!Double.isFinite(knockbackResistance)
                || !Double.isFinite(boundingWidth)
                || !Double.isFinite(boundingHeight)) {
            return false;
        }
        return knockbackResistance <= WHIP_LIGHT_TARGET_MAX_KB_RES
                && boundingWidth <= WHIP_LIGHT_TARGET_MAX_WIDTH
                && boundingHeight <= WHIP_LIGHT_TARGET_MAX_HEIGHT;
    }

    /**
     * Computes the inward pull velocity applied to a light target snapped by the Latex Whip.
     *
     * @param dx {@code playerX - targetX} (direction toward player)
     * @param dz {@code playerZ - targetZ} (direction toward player)
     * @param knockbackResistance target knockback resistance in {@code [0, 1]}
     */
    public static Vec3d computeWhipPullVector(double dx, double dz, double knockbackResistance) {
        if (!Double.isFinite(dx) || !Double.isFinite(dz)) {
            return Vec3d.ZERO;
        }
        double kbRes = clamp(Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0, 0.0, 1.0);
        double resistScale = 1.0 - kbRes;
        if (resistScale <= 0.0) {
            return Vec3d.ZERO;
        }
        double horiz = Math.hypot(dx, dz);
        if (horiz < 1.0e-5) {
            return new Vec3d(0.0, WHIP_PULL_VERTICAL_LIFT * resistScale, 0.0);
        }
        // Gentle pull so targets don't overshoot directly behind the player when very close.
        double distanceScale = clamp(horiz / 4.0, 0.35, 1.0);
        double strength = WHIP_PULL_STRENGTH * distanceScale * resistScale;
        return new Vec3d(
                (dx / horiz) * strength,
                WHIP_PULL_VERTICAL_LIFT * resistScale,
                (dz / horiz) * strength
        );
    }

    // -------------------------------------------------------------------------
    // Rubber-Steel Baton formulas
    // -------------------------------------------------------------------------

    /**
     * Computes distance falloff in {@code [0.35, 1.0]} for the Baton shockwave, or {@code 0.0}
     * outside {@link #BATON_SHOCKWAVE_RADIUS}.
     */
    public static double computeBatonShockwaveFalloff(double distance) {
        if (!Double.isFinite(distance) || distance < 0.0 || distance > BATON_SHOCKWAVE_RADIUS) {
            return 0.0;
        }
        double normalized = 1.0 - (distance / BATON_SHOCKWAVE_RADIUS);
        return 0.35 + 0.65 * normalized;
    }

    /**
     * Computes the radial shockwave knockback vector pushing a target away from the baton wielder.
     *
     * @param dx {@code targetX - playerX}
     * @param dz {@code targetZ - playerZ}
     * @param distance 3D distance between player and target
     * @param knockbackResistance target knockback resistance in {@code [0, 1]}
     */
    public static Vec3d computeBatonShockwaveVector(
            double dx,
            double dz,
            double distance,
            double knockbackResistance
    ) {
        double falloff = computeBatonShockwaveFalloff(distance);
        if (falloff <= 0.0 || !Double.isFinite(dx) || !Double.isFinite(dz)) {
            return Vec3d.ZERO;
        }
        double kbRes = clamp(Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0, 0.0, 1.0);
        double scale = falloff * (1.0 - kbRes * 0.75);
        double horiz = Math.hypot(dx, dz);
        double nx;
        double nz;
        if (horiz < 1.0e-5) {
            nx = 1.0;
            nz = 0.0;
        } else {
            nx = dx / horiz;
            nz = dz / horiz;
        }
        double push = BATON_SHOCKWAVE_KNOCKBACK * scale;
        double lift = BATON_SHOCKWAVE_VERTICAL_BOOST * (0.6 + 0.4 * falloff) * (1.0 - kbRes * 0.5);
        return new Vec3d(nx * push, lift, nz * push);
    }

    // -------------------------------------------------------------------------
    // Rubber-Steel Maul formulas
    // -------------------------------------------------------------------------

    /**
     * Computes bonus melee damage when striking with the Maul while falling past
     * {@link #MAUL_FALL_THRESHOLD}.
     */
    public static float computeMaulFallingBonusDamage(double fallDistance) {
        if (!Double.isFinite(fallDistance) || fallDistance < MAUL_FALL_THRESHOLD) {
            return 0.0f;
        }
        double extraFall = fallDistance - MAUL_FALL_THRESHOLD;
        return (float) Math.min(MAUL_FALL_BONUS_CAP, extraFall * MAUL_FALL_DAMAGE_PER_BLOCK);
    }

    /**
     * Computes AoE ground-slam damage for a target at {@code distance} given the wielder's
     * {@code fallDistance}. Returns {@code 0.0f} outside {@link #MAUL_AOE_RADIUS}.
     */
    public static float computeMaulSlamDamage(double fallDistance, double distance) {
        if (!Double.isFinite(distance) || distance < 0.0 || distance > MAUL_AOE_RADIUS) {
            return 0.0f;
        }
        double safeFall = Double.isFinite(fallDistance) ? Math.max(0.0, fallDistance) : 0.0;
        double raw = Math.min(
                MAUL_SLAM_MAX_DAMAGE,
                MAUL_SLAM_BASE_DAMAGE + computeMaulFallingBonusDamage(safeFall)
        );
        double falloff = 0.45 + 0.55 * (1.0 - distance / MAUL_AOE_RADIUS);
        return (float) (raw * falloff);
    }

    /**
     * Computes the upward elastic launch vector applied to nearby hostiles by the Maul ground slam.
     *
     * @param dx {@code targetX - centerX}
     * @param dz {@code targetZ - centerZ}
     * @param distance 3D distance from slam epicenter
     * @param fallDistance wielder fall distance at impact ({@code >= 0})
     */
    public static Vec3d computeMaulBounceVector(
            double dx,
            double dz,
            double distance,
            double fallDistance
    ) {
        if (!Double.isFinite(distance) || distance < 0.0 || distance > MAUL_AOE_RADIUS) {
            return Vec3d.ZERO;
        }
        if (!Double.isFinite(dx) || !Double.isFinite(dz)) {
            return Vec3d.ZERO;
        }
        double falloff = 0.45 + 0.55 * (1.0 - distance / MAUL_AOE_RADIUS);
        double safeFall = Double.isFinite(fallDistance) ? Math.max(0.0, fallDistance) : 0.0;
        double fallBoost = Math.min(0.45, Math.max(0.0, safeFall - MAUL_FALL_THRESHOLD) * 0.06);
        double vertical = Math.min(MAUL_BOUNCE_VERTICAL_MAX, (MAUL_BOUNCE_VERTICAL_BASE + fallBoost) * falloff);
        double horizDist = Math.hypot(dx, dz);
        double nx = horizDist < 1.0e-5 ? 0.0 : dx / horizDist;
        double nz = horizDist < 1.0e-5 ? 0.0 : dz / horizDist;
        double horizontal = MAUL_BOUNCE_HORIZONTAL_BASE * falloff;
        return new Vec3d(nx * horizontal, vertical, nz * horizontal);
    }

    // -------------------------------------------------------------------------
    // Rubber-Steel Blade parry & rebound formulas
    // -------------------------------------------------------------------------

    /**
     * Returns whether an elastic parry occurred inside the perfect-timing window.
     */
    public static boolean isPerfectParry(int elapsedGuardTicks) {
        return elapsedGuardTicks >= 0 && elapsedGuardTicks <= BLADE_PERFECT_PARRY_WINDOW_TICKS;
    }

    /**
     * Computes the remaining incoming damage after elastic parry mitigation.
     */
    public static float computeBladeParryDamage(float incomingDamage, boolean perfectParry) {
        if (!Float.isFinite(incomingDamage) || incomingDamage <= 0.0f) {
            return 0.0f;
        }
        float reduction = perfectParry ? BLADE_PERFECT_PARRY_REDUCTION : BLADE_STANDARD_PARRY_REDUCTION;
        return incomingDamage * (1.0f - reduction);
    }

    /**
     * Computes the elastic rebound knockback vector bouncing an attacker away from the parrying blade.
     *
     * @param dx {@code attackerX - defenderX}
     * @param dz {@code attackerZ - defenderZ}
     */
    public static Vec3d computeBladeReboundVector(double dx, double dz, boolean perfectParry) {
        if (!Double.isFinite(dx) || !Double.isFinite(dz)) {
            return Vec3d.ZERO;
        }
        double horiz = Math.hypot(dx, dz);
        double nx = horiz < 1.0e-5 ? 1.0 : dx / horiz;
        double nz = horiz < 1.0e-5 ? 0.0 : dz / horiz;
        double strength = perfectParry ? BLADE_PERFECT_REBOUND_HORIZONTAL : BLADE_REBOUND_HORIZONTAL;
        double lift = perfectParry ? BLADE_REBOUND_VERTICAL * 1.25 : BLADE_REBOUND_VERTICAL;
        return new Vec3d(nx * strength, lift, nz * strength);
    }

    // -------------------------------------------------------------------------
    // Pressurized Goo Sprayer bounds & helpers
    // -------------------------------------------------------------------------

    /** Clamps projectile spread (inaccuracy) to safe pressurized bounds {@code [0.0, 8.0]}. */
    public static float clampGooSprayerSpread(float spread) {
        if (!Float.isFinite(spread)) {
            return SPRAYER_DEFAULT_SPREAD;
        }
        return (float) clamp(spread, SPRAYER_MIN_SPREAD, SPRAYER_MAX_SPREAD);
    }

    /** Clamps projectile launch speed to safe pressurized bounds {@code [0.6, 2.5]}. */
    public static float clampGooSprayerSpeed(float speed) {
        if (!Float.isFinite(speed)) {
            return SPRAYER_DEFAULT_SPEED;
        }
        return (float) clamp(speed, SPRAYER_MIN_SPEED, SPRAYER_MAX_SPEED);
    }

    /** Checks whether a candidate item path matches the Rubber-Steel repair ingredient. */
    public static boolean isRubberSteelRepairItemPath(String itemPath) {
        return RUBBER_STEEL_REPAIR_ITEM_ID.equals(itemPath);
    }

    private static double clamp(double value, double min, double max) {
        return Math.max(min, Math.min(max, value));
    }
}
