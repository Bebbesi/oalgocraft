package com.latexcraft.v3.weapon.ranged;

/**
 * Pure-Java deterministic combat, ballistics, grapple physics, molten AoE, and bioluminescent
 * lightning math for all 5 Wave 2 Ranged, Grapple &amp; Aquatic Weapons.
 *
 * <p>Zero heap allocations and NaN/Infinity-safe throughout so hot combat paths stay 100% GC-free
 * and every constant/formula is directly verifiable by pure-Java JUnit 5 tests.
 */
public final class RangedWeaponsV3Math {

    // -------------------------------------------------------------------------
    // 1. Vulcanized Rail Harpoon (v3_vulcanized_rail_harpoon)
    // -------------------------------------------------------------------------
    public static final int HARPOON_DURABILITY = 1650;
    public static final int HARPOON_ENCHANTABILITY = 14;
    public static final int HARPOON_COOLDOWN_TICKS = 28;
    public static final float HARPOON_SPEED = 3.25F;
    public static final float HARPOON_INACCURACY = 0.45F;
    public static final double HARPOON_GRAVITY = 0.024;
    public static final double HARPOON_WATER_DRAG_COMPENSATION = 1.23; // Undoes vanilla 0.8 water drag -> ~0.984
    public static final int HARPOON_MAX_FLIGHT_TICKS = 90;
    public static final int HARPOON_MAX_PIERCE = 3;
    public static final float HARPOON_BASE_DAMAGE = 10.5F;
    public static final float HARPOON_AQUATIC_BONUS_MULT = 1.25F;
    public static final double HARPOON_REEL_HORIZ_IMPULSE = 1.28;
    public static final double HARPOON_REEL_UPWARD_LIFT = 0.34;
    public static final double HARPOON_REEL_MAX_SPEED = 1.65;
    public static final int HARPOON_GOO_COATING_TICKS = 100;
    public static final int HARPOON_SLOWNESS_TICKS = 60;
    public static final int HARPOON_COLOR_AMBER_RGB = 0xD97B29;
    public static final int HARPOON_COLOR_RUBBER_RGB = 0x20232B;

    // -------------------------------------------------------------------------
    // 2. Chrome-Polymer Repeating Crossbow (v3_chrome_polymer_crossbow)
    // -------------------------------------------------------------------------
    public static final int CROSSBOW_DURABILITY = 1500;
    public static final int CROSSBOW_ENCHANTABILITY = 16;
    public static final int CROSSBOW_BURST_COUNT = 3;
    public static final int CROSSBOW_BURST_INTERVAL_TICKS = 3;
    public static final int CROSSBOW_SWIFT_RELOAD_TICKS = 36; // 1.8s swift repeating reload
    public static final int CROSSBOW_HASTE_RELOAD_TICKS = 24; // 1.2s when Speed/Haste active
    public static final float CROSSBOW_BOLT_SPEED = 2.85F;
    public static final float CROSSBOW_BOLT_INACCURACY = 0.35F;
    public static final double CROSSBOW_BOLT_GRAVITY = 0.022;
    public static final int CROSSBOW_BOLT_MAX_FLIGHT_TICKS = 80;
    public static final float CROSSBOW_BOLT_DAMAGE = 5.5F;
    public static final float CROSSBOW_BURST_YAW_STEP_DEG = 1.4F;
    public static final int CROSSBOW_BOLT_GOO_TICKS = 60;
    public static final int CROSSBOW_BOLT_SLOWNESS_TICKS = 30;
    public static final int CROSSBOW_COLOR_CYAN_RGB = 0x3FD6E8;
    public static final int CROSSBOW_COLOR_CHROME_RGB = 0xC6D2E0;

    // -------------------------------------------------------------------------
    // 3. Elastic Tendril Grapple Whip (v3_tendril_grapple_whip)
    // -------------------------------------------------------------------------
    public static final int WHIP_DURABILITY = 1450;
    public static final float WHIP_ATTACK_DAMAGE_TOTAL = 8.5F;
    public static final float WHIP_ATTACK_DAMAGE_MODIFIER = 7.5F;
    public static final float WHIP_ATTACK_SPEED_TOTAL = 1.7F;
    public static final float WHIP_ATTACK_SPEED_MODIFIER = -2.3F;
    public static final double WHIP_BASE_PLAYER_REACH = 3.0;
    public static final double WHIP_REACH_BONUS = 4.0; // 3.0 + 4.0 = 7.0m exact reach!
    public static final double WHIP_LASH_REACH = 7.0;
    public static final float WHIP_LASH_DAMAGE = 8.0F;
    public static final int WHIP_LASH_COOLDOWN_TICKS = 22;
    public static final int WHIP_MELEE_GOO_TICKS = 120;
    public static final int WHIP_LASH_GOO_TICKS = 160;
    public static final int WHIP_LASH_SLOWNESS_TICKS = 60;
    public static final double WHIP_LASH_PULL_IMPULSE = 0.62;

    public static final double GRAPPLE_MAX_RANGE = 22.0;
    public static final float GRAPPLE_PROJECTILE_SPEED = 2.95F;
    public static final double GRAPPLE_PROJECTILE_GRAVITY = 0.018;
    public static final int GRAPPLE_PROJECTILE_MAX_TICKS = 24;
    public static final int GRAPPLE_COOLDOWN_TICKS = 36;
    public static final float GRAPPLE_MOB_IMPACT_DAMAGE = 5.0F;
    public static final int GRAPPLE_MOB_GOO_TICKS = 140;
    public static final double GRAPPLE_PLAYER_PULL_SPEED = 1.55;
    public static final double GRAPPLE_PLAYER_MIN_SPEED = 0.65;
    public static final double GRAPPLE_PLAYER_MAX_SPEED = 1.85;
    public static final double GRAPPLE_PLAYER_LIFT_BONUS = 0.36;
    public static final int GRAPPLE_SAFE_FALL_TICKS = 40;
    public static final int WHIP_COLOR_MAGENTA_RGB = 0xC43AD8;
    public static final int WHIP_COLOR_LATEX_RGB = 0x1A1822;

    // -------------------------------------------------------------------------
    // 4. Molten Core Conduit Staff (v3_molten_core_staff)
    // -------------------------------------------------------------------------
    public static final int STAFF_DURABILITY = 1600;
    public static final float STAFF_ATTACK_DAMAGE_TOTAL = 7.0F;
    public static final float STAFF_ATTACK_DAMAGE_MODIFIER = 6.0F;
    public static final float STAFF_ATTACK_SPEED_TOTAL = 1.4F;
    public static final float STAFF_ATTACK_SPEED_MODIFIER = -2.6F;
    public static final double STAFF_REACH_BONUS = 1.0;
    public static final int STAFF_COOLDOWN_TICKS = 50; // Exact 2.5s cooldown!
    public static final float MOLTEN_GLOB_SPEED = 1.75F;
    public static final float MOLTEN_GLOB_INACCURACY = 0.60F;
    public static final double MOLTEN_GLOB_GRAVITY = 0.036;
    public static final int MOLTEN_GLOB_MAX_FLIGHT_TICKS = 100;
    public static final float MOLTEN_GLOB_DIRECT_DAMAGE = 11.0F;
    public static final double MOLTEN_BLAST_RADIUS = 3.8;
    public static final float MOLTEN_BLAST_CORE_DAMAGE = 9.5F;
    public static final float MOLTEN_BLAST_RIM_DAMAGE = 4.5F;
    public static final float MOLTEN_SCORCH_SECONDS = 5.0F;
    public static final int MOLTEN_GOO_COATING_TICKS = 160;
    public static final int MOLTEN_GOO_AMPLIFIER = 1;
    public static final int MOLTEN_SLOWNESS_TICKS = 70;
    public static final int MOLTEN_COLOR_ORANGE_RGB = 0xE65C1C;
    public static final int MOLTEN_COLOR_EMBER_RGB = 0xE89B2D;
    public static final int MOLTEN_COLOR_OBSIDIAN_RGB = 0x1E1722;

    // -------------------------------------------------------------------------
    // 5. Abyssal Bioluminescent Trident (v3_abyssal_biolum_trident)
    // -------------------------------------------------------------------------
    public static final int TRIDENT_DURABILITY = 1800;
    public static final float TRIDENT_ATTACK_DAMAGE_TOTAL = 11.0F;
    public static final float TRIDENT_ATTACK_DAMAGE_MODIFIER = 10.0F;
    public static final float TRIDENT_ATTACK_SPEED_TOTAL = 1.45F;
    public static final float TRIDENT_ATTACK_SPEED_MODIFIER = -2.55F;
    public static final double TRIDENT_REACH_BONUS = 1.0;
    public static final int TRIDENT_THROW_COOLDOWN_TICKS = 44; // 2.2s throw + lightning recall
    public static final float TRIDENT_THROW_SPEED = 2.75F;
    public static final float TRIDENT_THROW_INACCURACY = 0.35F;
    public static final double TRIDENT_GRAVITY = 0.030;
    public static final double TRIDENT_WATER_DRAG_COMPENSATION = 1.24; // ~0.992 in water!
    public static final int TRIDENT_MAX_FLIGHT_TICKS = 80;
    public static final int TRIDENT_RECALL_TICKS = 12;
    public static final float TRIDENT_DIRECT_DAMAGE = 12.5F;
    public static final float TRIDENT_WET_MULTIPLIER = 1.25F;
    public static final double TRIDENT_LIGHTNING_RADIUS = 5.0;
    public static final int TRIDENT_LIGHTNING_MAX_TARGETS = 4;
    public static final float TRIDENT_LIGHTNING_CORE_DAMAGE = 7.5F;
    public static final float TRIDENT_LIGHTNING_RIM_DAMAGE = 4.0F;
    public static final int TRIDENT_GLOWING_TICKS = 160;
    public static final int TRIDENT_SLOWNESS_TICKS = 60;
    public static final int TRIDENT_GOO_TICKS = 100;
    public static final int TRIDENT_UNDERWATER_PASSIVE_INTERVAL = 15;
    public static final int TRIDENT_UNDERWATER_BUFF_TICKS = 60;
    public static final double TRIDENT_UNDERWATER_DASH_IMPULSE = 0.88;
    public static final int TRIDENT_COLOR_CYAN_RGB = 0x2CE0E8;
    public static final int TRIDENT_COLOR_VIOLET_RGB = 0x8F4AE6;
    public static final int TRIDENT_COLOR_SPARK_RGB = 0xB8F5FF;

    private RangedWeaponsV3Math() {}

    // -------------------------------------------------------------------------
    // Harpoon Math
    // -------------------------------------------------------------------------

    /** Computes piercing rail harpoon damage with +25% aquatic resonance when wet/submerged. */
    public static float computeHarpoonDamage(boolean aquaticBonus, int pierceIndex) {
        int clampedPierce = Math.clamp(pierceIndex, 0, HARPOON_MAX_PIERCE - 1);
        float pierceScale = 1.0F - clampedPierce * 0.12F;
        float wetScale = aquaticBonus ? HARPOON_AQUATIC_BONUS_MULT : 1.0F;
        return HARPOON_BASE_DAMAGE * pierceScale * wetScale;
    }

    /** Computes horizontal reel-in X velocity pulling target at {@code (target -> shooter) = (dx, dy, dz)}. */
    public static double computeHarpoonReelVelocityX(double dx, double dy, double dz, double knockbackResistance) {
        return computeReelComponent(dx, dy, dz, knockbackResistance, 0);
    }

    /** Computes upward reel-in Y velocity helping pulled enemies clear low terrain edges. */
    public static double computeHarpoonReelVelocityY(double dx, double dy, double dz, double knockbackResistance) {
        if (!Double.isFinite(dx) || !Double.isFinite(dy) || !Double.isFinite(dz) || !Double.isFinite(knockbackResistance)) {
            return 0.0;
        }
        double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (dist < 1.0E-4) {
            return 0.0;
        }
        double kbFactor = 1.0 - Math.clamp(knockbackResistance, 0.0, 0.95) * 0.72;
        double verticalAim = (dy / dist) * 0.55;
        double raw = (HARPOON_REEL_UPWARD_LIFT + Math.max(0.0, verticalAim)) * kbFactor;
        return Math.clamp(raw, 0.08, 0.85);
    }

    /** Computes horizontal reel-in Z velocity pulling target toward shooter. */
    public static double computeHarpoonReelVelocityZ(double dx, double dy, double dz, double knockbackResistance) {
        return computeReelComponent(dx, dy, dz, knockbackResistance, 2);
    }

    private static double computeReelComponent(double dx, double dy, double dz, double kbRes, int axis) {
        if (!Double.isFinite(dx) || !Double.isFinite(dy) || !Double.isFinite(dz) || !Double.isFinite(kbRes)) {
            return 0.0;
        }
        double horiz = Math.hypot(dx, dz);
        if (horiz < 0.75) {
            return 0.0;
        }
        double kbFactor = 1.0 - Math.clamp(kbRes, 0.0, 0.95) * 0.72;
        // Scale pull slightly with distance so mid-range enemies reel cleanly into melee reach without overshooting
        double distScale = Math.clamp(horiz / 7.0, 0.55, 1.25);
        double mag = Math.min(HARPOON_REEL_MAX_SPEED, HARPOON_REEL_HORIZ_IMPULSE * distScale * kbFactor);
        return (axis == 0 ? (dx / horiz) : (dz / horiz)) * mag;
    }

    // -------------------------------------------------------------------------
    // Chrome-Polymer Crossbow Math
    // -------------------------------------------------------------------------

    /** Returns deterministic yaw offset in degrees for shot {@code 0, 1, 2} of the 3-bolt burst. */
    public static float computeBurstYawOffset(int shotIndex) {
        return switch (shotIndex) {
            case 0 -> 0.0F;
            case 1 -> -CROSSBOW_BURST_YAW_STEP_DEG;
            case 2 -> CROSSBOW_BURST_YAW_STEP_DEG;
            default -> 0.0F;
        };
    }

    /** Returns swift reload cooldown in ticks, further accelerated under Speed/Haste buffs. */
    public static int computeSwiftReloadCooldown(boolean swiftnessActive) {
        return swiftnessActive ? CROSSBOW_HASTE_RELOAD_TICKS : CROSSBOW_SWIFT_RELOAD_TICKS;
    }

    // -------------------------------------------------------------------------
    // Elastic Tendril Grapple Whip Math
    // -------------------------------------------------------------------------

    /** Total player melee interaction reach when wielding the Tendril Grapple Whip ({@code 7.0}m). */
    public static double computeTotalWhipReach() {
        return WHIP_BASE_PLAYER_REACH + WHIP_REACH_BONUS;
    }

    /** Computes X launch velocity pulling player smoothly toward grapple anchor {@code (dx, dy, dz)}. */
    public static double computePlayerGrappleVelocityX(double dx, double dy, double dz) {
        return computeGrappleAxis(dx, dy, dz, 0);
    }

    /** Computes Y launch velocity with arc lift so players clear ledges safely without slamming. */
    public static double computePlayerGrappleVelocityY(double dx, double dy, double dz) {
        if (!Double.isFinite(dx) || !Double.isFinite(dy) || !Double.isFinite(dz)) {
            return 0.0;
        }
        double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (dist < 0.5) {
            return 0.0;
        }
        double speed = computeGrappleSpeed(dist);
        double vy = (dy / dist) * speed + GRAPPLE_PLAYER_LIFT_BONUS;
        return Math.clamp(vy, -0.45, 1.35);
    }

    /** Computes Z launch velocity pulling player smoothly toward grapple anchor. */
    public static double computePlayerGrappleVelocityZ(double dx, double dy, double dz) {
        return computeGrappleAxis(dx, dy, dz, 2);
    }

    private static double computeGrappleAxis(double dx, double dy, double dz, int axis) {
        if (!Double.isFinite(dx) || !Double.isFinite(dy) || !Double.isFinite(dz)) {
            return 0.0;
        }
        double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (dist < 0.5) {
            return 0.0;
        }
        double speed = computeGrappleSpeed(dist);
        return (axis == 0 ? (dx / dist) : (dz / dist)) * speed;
    }

    private static double computeGrappleSpeed(double dist) {
        double frac = Math.clamp(dist / GRAPPLE_MAX_RANGE, 0.0, 1.0);
        return Math.clamp(
                GRAPPLE_PLAYER_MIN_SPEED + (GRAPPLE_PLAYER_PULL_SPEED - GRAPPLE_PLAYER_MIN_SPEED) * Math.sqrt(frac),
                GRAPPLE_PLAYER_MIN_SPEED,
                GRAPPLE_PLAYER_MAX_SPEED
        );
    }

    // -------------------------------------------------------------------------
    // Molten Core Staff Math
    // -------------------------------------------------------------------------

    /** Computes distance-falloff explosive scorch damage inside the {@code 3.8}m blast radius. */
    public static float computeMoltenBlastDamage(double distance) {
        if (!Double.isFinite(distance) || distance < 0.0 || distance > MOLTEN_BLAST_RADIUS) {
            return 0.0F;
        }
        double t = distance / MOLTEN_BLAST_RADIUS;
        return (float) (MOLTEN_BLAST_CORE_DAMAGE + (MOLTEN_BLAST_RIM_DAMAGE - MOLTEN_BLAST_CORE_DAMAGE) * t);
    }

    // -------------------------------------------------------------------------
    // Abyssal Bioluminescent Trident Math
    // -------------------------------------------------------------------------

    /** Computes direct trident impact damage with +25% aquatic boost in water/rain/latex. */
    public static float computeTridentImpactDamage(boolean wetOrSubmerged) {
        return wetOrSubmerged ? TRIDENT_DIRECT_DAMAGE * TRIDENT_WET_MULTIPLIER : TRIDENT_DIRECT_DAMAGE;
    }

    /** Computes bioluminescent lightning burst damage with smooth falloff inside {@code 5.0}m. */
    public static float computeLightningBurstDamage(double distance, boolean wetOrSubmerged) {
        if (!Double.isFinite(distance) || distance < 0.0 || distance > TRIDENT_LIGHTNING_RADIUS) {
            return 0.0F;
        }
        double t = distance / TRIDENT_LIGHTNING_RADIUS;
        float base = (float) (TRIDENT_LIGHTNING_CORE_DAMAGE
                + (TRIDENT_LIGHTNING_RIM_DAMAGE - TRIDENT_LIGHTNING_CORE_DAMAGE) * t);
        return wetOrSubmerged ? base * TRIDENT_WET_MULTIPLIER : base;
    }

    /** Returns true on periodic 15-tick intervals staggered per entity ID for zero-GC passive refresh. */
    public static boolean shouldRefreshUnderwaterBoost(long gameTime, int entityId) {
        return Math.floorMod(gameTime + entityId, TRIDENT_UNDERWATER_PASSIVE_INTERVAL) == 0;
    }

    /** Returns forward underwater propulsion dash speed when throwing while submerged. */
    public static double computeUnderwaterDashSpeed(boolean submerged) {
        return submerged ? TRIDENT_UNDERWATER_DASH_IMPULSE : 0.0;
    }
}
