package com.latexcraft.v3.weapon.melee;

/**
 * Pure-Java combat balance constants and deterministic formulas for all 5 Wave 2 heavy V3 melee
 * weapons.
 *
 * <p>Intentionally free of {@code net.minecraft.*} imports so {@code MeleeWeaponsV3Test} can
 * verify every cooldown, DPS profile, arc geometry check, armor-pierce scaling curve, seismic
 * launch vector, siphon cap, and overdrive rev multiplier without bootstrapping Minecraft.
 */
public final class MeleeWeaponsV3Math {

    public static final int TICKS_PER_SECOND = 20;

    // Gentle throttled combat SFX bounds & dedicated channel IDs
    public static final int SOUND_CHANNEL_MELEE_HIT = 201;
    public static final int SOUND_CHANNEL_MELEE_ABILITY = 202;
    public static final int SOUND_CHANNEL_SAWBLADE_REV = 203;
    public static final long MELEE_HIT_SFX_COOLDOWN_TICKS = 8L;
    public static final long MELEE_ABILITY_SFX_COOLDOWN_TICKS = 10L;
    public static final long SAWBLADE_REV_SFX_COOLDOWN_TICKS = 18L;
    public static final float MIN_COMBAT_SFX_VOLUME = 0.15F;
    public static final float MAX_COMBAT_SFX_VOLUME = 0.85F;

    // -------------------------------------------------------------------------
    // 1. Molten Latex Flail (v3_molten_latex_flail)
    // -------------------------------------------------------------------------
    public static final int FLAIL_DURABILITY = 2150;
    public static final float FLAIL_TOTAL_DAMAGE = 9.5F;
    public static final float FLAIL_ATTACK_DAMAGE_MODIFIER = FLAIL_TOTAL_DAMAGE - 1.0F;
    public static final float FLAIL_TOTAL_SPEED = 1.20F;
    public static final float FLAIL_ATTACK_SPEED_MODIFIER = FLAIL_TOTAL_SPEED - 4.0F;
    public static final double FLAIL_KNOCKBACK_BONUS = 0.90;
    public static final double FLAIL_REACH_BONUS = 0.75;
    public static final float FLAIL_SHIELD_DISABLE_SECONDS = 2.5F;
    public static final int FLAIL_COOLDOWN_TICKS = 5 * TICKS_PER_SECOND; // 5s
    public static final double FLAIL_SWEEP_RADIUS = 5.5;
    public static final double FLAIL_SWEEP_HALF_ARC_DEG = 70.0; // 140-degree sweep
    public static final float FLAIL_SWEEP_DAMAGE = 8.5F;
    public static final float FLAIL_SWEEP_IGNITE_SECONDS = 5.0F;
    public static final float FLAIL_MELEE_IGNITE_SECONDS = 2.0F;
    public static final int FLAIL_SWEEP_GOO_TICKS = 160;
    public static final int FLAIL_SWEEP_GOO_AMPLIFIER = 1;
    public static final int FLAIL_MELEE_GOO_TICKS = 80;
    public static final double FLAIL_SWEEP_KNOCKBACK = 0.62;
    public static final int FLAIL_ABILITY_DURABILITY_HIT = 2;
    public static final int FLAIL_ABILITY_DURABILITY_MISS = 1;
    public static final int FLAIL_MOLTEN_CRIMSON_RGB = 0xFF3A1A;
    public static final int FLAIL_MOLTEN_AMBER_RGB = 0xFF9422;
    public static final int FLAIL_OBSIDIAN_RGB = 0x221016;

    // -------------------------------------------------------------------------
    // 2. Rubber-Steel Greatsword (v3_rubber_steel_greatsword)
    // -------------------------------------------------------------------------
    public static final int GREATSWORD_DURABILITY = 2350;
    public static final float GREATSWORD_TOTAL_DAMAGE = 10.5F;
    public static final float GREATSWORD_ATTACK_DAMAGE_MODIFIER = GREATSWORD_TOTAL_DAMAGE - 1.0F;
    public static final float GREATSWORD_TOTAL_SPEED = 1.15F;
    public static final float GREATSWORD_ATTACK_SPEED_MODIFIER = GREATSWORD_TOTAL_SPEED - 4.0F;
    public static final double GREATSWORD_SWEEP_RATIO_BONUS = 0.45;
    public static final double GREATSWORD_KNOCKBACK_BONUS = 0.80;
    public static final double GREATSWORD_REACH_BONUS = 0.60;
    public static final float GREATSWORD_SHIELD_DISABLE_SECONDS = 3.0F;
    public static final int GREATSWORD_COOLDOWN_TICKS = 4 * TICKS_PER_SECOND; // 4s
    public static final double GREATSWORD_CLEAVE_RADIUS = 5.8;
    public static final double GREATSWORD_CLEAVE_HALF_ARC_DEG = 65.0; // 130-degree arc
    public static final float GREATSWORD_CLEAVE_BASE_DAMAGE = 9.5F;
    public static final double GREATSWORD_ARMOR_PIERCE_FRACTION = 0.55; // Ignores 55% armor & toughness
    public static final double GREATSWORD_MELEE_ARMOR_SHRED_FRACTION = 0.20;
    public static final float GREATSWORD_MAX_PIERCE_COMPENSATION_MULT = 2.0F;
    public static final double GREATSWORD_CLEAVE_KNOCKBACK = 1.55;
    public static final double GREATSWORD_CLEAVE_LIFT = 0.42;
    public static final int GREATSWORD_ABILITY_DURABILITY_HIT = 2;
    public static final int GREATSWORD_ABILITY_DURABILITY_MISS = 1;
    public static final int GREATSWORD_CHROME_RGB = 0xC6D4E4;
    public static final int GREATSWORD_RUBBER_RGB = 0x262C38;
    public static final int GREATSWORD_ENERGY_RGB = 0x5CE6FF;

    // -------------------------------------------------------------------------
    // 3. Fanatic Censer Scythe (v3_fanatic_censer_scythe)
    // -------------------------------------------------------------------------
    public static final int SCYTHE_DURABILITY = 2000;
    public static final float SCYTHE_TOTAL_DAMAGE = 9.0F;
    public static final float SCYTHE_ATTACK_DAMAGE_MODIFIER = SCYTHE_TOTAL_DAMAGE - 1.0F;
    public static final float SCYTHE_TOTAL_SPEED = 1.35F;
    public static final float SCYTHE_ATTACK_SPEED_MODIFIER = SCYTHE_TOTAL_SPEED - 4.0F;
    public static final double SCYTHE_REACH_BONUS = 1.00;
    public static final double SCYTHE_SWEEP_RATIO_BONUS = 0.30;
    public static final float SCYTHE_SHIELD_DISABLE_SECONDS = 0.0F;
    public static final int SCYTHE_COOLDOWN_TICKS = 6 * TICKS_PER_SECOND; // 6s
    public static final double SCYTHE_SIPHON_RADIUS = 6.0;
    public static final float SCYTHE_SIPHON_DAMAGE = 7.5F;
    public static final float SCYTHE_HEAL_PER_TARGET = 2.0F;
    public static final float SCYTHE_MAX_HEAL_PER_CAST = 8.0F;
    public static final float SCYTHE_MELEE_SIPHON_HEAL = 0.5F;
    public static final long SCYTHE_MELEE_SIPHON_COOLDOWN_TICKS = 14L;
    public static final int SCYTHE_MIST_GOO_TICKS = 140;
    public static final int SCYTHE_MIST_WEAKNESS_TICKS = 80;
    public static final int SCYTHE_MELEE_GOO_TICKS = 50;
    public static final int SCYTHE_ABILITY_DURABILITY_HIT = 2;
    public static final int SCYTHE_ABILITY_DURABILITY_MISS = 1;
    public static final int SCYTHE_CRIMSON_RGB = 0xD81E42;
    public static final int SCYTHE_MIST_DARK_RGB = 0x24101C;
    public static final int SCYTHE_BRASS_RGB = 0xE6B04E;

    // -------------------------------------------------------------------------
    // 4. Elastic Shock Hammer (v3_elastic_shock_hammer)
    // -------------------------------------------------------------------------
    public static final int HAMMER_DURABILITY = 2400;
    public static final float HAMMER_TOTAL_DAMAGE = 11.0F;
    public static final float HAMMER_ATTACK_DAMAGE_MODIFIER = HAMMER_TOTAL_DAMAGE - 1.0F;
    public static final float HAMMER_TOTAL_SPEED = 0.95F;
    public static final float HAMMER_ATTACK_SPEED_MODIFIER = HAMMER_TOTAL_SPEED - 4.0F;
    public static final double HAMMER_KNOCKBACK_BONUS = 1.40;
    public static final float HAMMER_SHIELD_DISABLE_SECONDS = 5.0F;
    public static final int HAMMER_COOLDOWN_TICKS = 5 * TICKS_PER_SECOND; // 5s
    public static final double HAMMER_SLAM_RADIUS = 5.8;
    public static final float HAMMER_SLAM_BASE_DAMAGE = 8.0F;
    public static final float HAMMER_SLAM_MAX_DAMAGE = 14.0F;
    public static final double HAMMER_FALL_THRESHOLD = 1.5;
    public static final double HAMMER_FALL_BONUS_PER_BLOCK = 1.35;
    public static final double HAMMER_FALL_BONUS_CAP = 6.0;
    public static final double HAMMER_LAUNCH_HORIZONTAL_BASE = 1.05;
    public static final double HAMMER_LAUNCH_VERTICAL_BASE = 0.88;
    public static final double HAMMER_LAUNCH_VERTICAL_MAX = 1.28;
    public static final int HAMMER_SLOWNESS_TICKS = 100; // 5s Slowness II
    public static final int HAMMER_SLOWNESS_AMPLIFIER = 1;
    public static final int HAMMER_MELEE_STAGGER_SLOWNESS_TICKS = 30;
    public static final int HAMMER_ABILITY_DURABILITY_HIT = 3;
    public static final int HAMMER_ABILITY_DURABILITY_MISS = 1;
    public static final int HAMMER_ELASTIUM_AMBER_RGB = 0xF2B22C;
    public static final int HAMMER_SHOCK_CYAN_RGB = 0x5CE0D8;
    public static final int HAMMER_STEEL_RGB = 0x3C4554;

    // -------------------------------------------------------------------------
    // 5. Pressurized Latex Sawblade (v3_pressurized_latex_sawblade)
    // -------------------------------------------------------------------------
    public static final int SAWBLADE_DURABILITY = 2100;
    public static final float SAWBLADE_TOTAL_DAMAGE = 8.5F;
    public static final float SAWBLADE_ATTACK_DAMAGE_MODIFIER = SAWBLADE_TOTAL_DAMAGE - 1.0F;
    public static final float SAWBLADE_TOTAL_SPEED = 1.55F;
    public static final float SAWBLADE_ATTACK_SPEED_MODIFIER = SAWBLADE_TOTAL_SPEED - 4.0F;
    public static final float SAWBLADE_SHIELD_DISABLE_SECONDS = 1.5F;
    public static final int SAWBLADE_OVERDRIVE_DURATION_TICKS = 4 * TICKS_PER_SECOND; // 4s
    public static final int SAWBLADE_COOLDOWN_TICKS = 8 * TICKS_PER_SECOND; // 8s
    public static final double SAWBLADE_OVERDRIVE_SPEED_BONUS = 0.85; // 1.55 -> 2.40 atk/s
    public static final float SAWBLADE_OVERDRIVE_SHRED_DAMAGE = 3.5F;
    public static final int SAWBLADE_OVERDRIVE_DURABILITY_COST = 3;
    public static final int SAWBLADE_OVERDRIVE_PARTICLE_INTERVAL_TICKS = 6;
    public static final int SAWBLADE_CHROME_SPARK_RGB = 0xDCE8F6;
    public static final int SAWBLADE_PRESSURE_CYAN_RGB = 0x2CE8F5;
    public static final int SAWBLADE_OVERDRIVE_AMBER_RGB = 0xFF8C24;

    private MeleeWeaponsV3Math() {}

    /** Simple immutable 3D vector for pure-Java launch/knockback unit tests. */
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

    /** Clamps combat SFX volume into the calibrated gentle OpenAL-safe range {@code [0.15, 0.85]}. */
    public static float clampCombatSfxVolume(float rawVolume) {
        if (!Float.isFinite(rawVolume)) {
            return 0.55F;
        }
        return (float) clamp(rawVolume, MIN_COMBAT_SFX_VOLUME, MAX_COMBAT_SFX_VOLUME);
    }

    /**
     * Checks whether a target at {@code (tx, ty, tz)} lies inside a horizontal forward arc
     * centered at {@code (ox, oy, oz)} pointing along normalized {@code (fwdX, fwdZ)}.
     */
    public static boolean isTargetInForwardArc(
            double ox,
            double oy,
            double oz,
            double fwdX,
            double fwdZ,
            double tx,
            double ty,
            double tz,
            double maxRadius,
            double halfArcDegrees
    ) {
        if (!Double.isFinite(ox) || !Double.isFinite(oy) || !Double.isFinite(oz)
                || !Double.isFinite(fwdX) || !Double.isFinite(fwdZ)
                || !Double.isFinite(tx) || !Double.isFinite(ty) || !Double.isFinite(tz)
                || maxRadius <= 0.0) {
            return false;
        }
        double dx = tx - ox;
        double dy = ty - oy;
        double dz = tz - oz;
        double dist3D = Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (dist3D > maxRadius || Math.abs(dy) > 3.2) {
            return false;
        }
        double horiz = Math.hypot(dx, dz);
        if (horiz < 0.75) {
            // Very close point-blank foes right against the wielder always connect
            return true;
        }
        double fLen = Math.hypot(fwdX, fwdZ);
        if (fLen < 1.0e-5) {
            return true;
        }
        double dot = (dx * fwdX + dz * fwdZ) / (horiz * fLen);
        double minCos = Math.cos(Math.toRadians(clamp(halfArcDegrees, 10.0, 180.0)));
        return dot >= minCos;
    }

    /**
     * Computes Minecraft vanilla post-armor damage given raw physical damage, armor points, and
     * armor toughness.
     */
    public static double computeVanillaPostArmorDamage(double rawDamage, double armor, double toughness) {
        if (!Double.isFinite(rawDamage) || rawDamage <= 0.0) {
            return 0.0;
        }
        double safeArmor = Double.isFinite(armor) ? Math.max(0.0, armor) : 0.0;
        double safeTough = Double.isFinite(toughness) ? Math.max(0.0, toughness) : 0.0;
        double effective = Math.max(safeArmor * 0.2, safeArmor - rawDamage / (2.0 + safeTough / 4.0));
        double clamped = Math.min(20.0, effective);
        return rawDamage * (1.0 - clamped / 25.0);
    }

    /**
     * Computes compensated pre-armor physical damage for an armor-piercing strike that ignores
     * {@code pierceFraction} of the target's armor and toughness, capped at
     * {@link #GREATSWORD_MAX_PIERCE_COMPENSATION_MULT} times {@code baseDamage}.
     */
    public static float computeArmorPiercingDamage(
            float baseDamage,
            double targetArmor,
            double targetToughness,
            double pierceFraction
    ) {
        if (!Float.isFinite(baseDamage) || baseDamage <= 0.0F) {
            return 0.0F;
        }
        double safeArmor = Double.isFinite(targetArmor) ? Math.max(0.0, targetArmor) : 0.0;
        if (safeArmor <= 0.01) {
            return baseDamage;
        }
        double safeTough = Double.isFinite(targetToughness) ? Math.max(0.0, targetToughness) : 0.0;
        double pierce = clamp(Double.isFinite(pierceFraction) ? pierceFraction : 0.0, 0.0, 0.90);
        double vanillaPost = computeVanillaPostArmorDamage(baseDamage, safeArmor, safeTough);
        double piercedPost = computeVanillaPostArmorDamage(
                baseDamage,
                safeArmor * (1.0 - pierce),
                safeTough * (1.0 - pierce)
        );
        if (vanillaPost <= 1.0e-5) {
            return baseDamage;
        }
        double mult = clamp(piercedPost / vanillaPost, 1.0, GREATSWORD_MAX_PIERCE_COMPENSATION_MULT);
        return (float) (baseDamage * mult);
    }

    /** Computes Elastic Shock-Cleave wide knockback vector scaled by distance and KB resistance. */
    public static Vec3d computeGreatswordCleaveKnockback(
            double dx,
            double dz,
            double distance,
            double knockbackResistance
    ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dz)
                || !Double.isFinite(distance) || distance < 0.0 || distance > GREATSWORD_CLEAVE_RADIUS) {
            return Vec3d.ZERO;
        }
        double kbRes = clamp(Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0, 0.0, 1.0);
        double falloff = 0.55 + 0.45 * (1.0 - distance / GREATSWORD_CLEAVE_RADIUS);
        double resistScale = 1.0 - kbRes * 0.72;
        double horiz = Math.hypot(dx, dz);
        double nx = horiz < 1.0e-5 ? 1.0 : dx / horiz;
        double nz = horiz < 1.0e-5 ? 0.0 : dz / horiz;
        double push = GREATSWORD_CLEAVE_KNOCKBACK * falloff * resistScale;
        double lift = GREATSWORD_CLEAVE_LIFT * (0.65 + 0.35 * falloff) * (1.0 - kbRes * 0.55);
        return new Vec3d(nx * push, lift, nz * push);
    }

    /** Computes Ritual Siphon total self-healing for {@code targetsHit}, capped cleanly. */
    public static float computeScytheSiphonHeal(int targetsHit) {
        if (targetsHit <= 0) {
            return 0.0F;
        }
        return Math.min(SCYTHE_MAX_HEAL_PER_CAST, targetsHit * SCYTHE_HEAL_PER_TARGET);
    }

    /** Computes Seismic Bounce Slam damage from wielder fall distance and target distance. */
    public static float computeHammerSlamDamage(double fallDistance, double distance) {
        if (!Double.isFinite(distance) || distance < 0.0 || distance > HAMMER_SLAM_RADIUS) {
            return 0.0F;
        }
        double safeFall = Double.isFinite(fallDistance) ? Math.max(0.0, fallDistance) : 0.0;
        double fallBonus = safeFall >= HAMMER_FALL_THRESHOLD
                ? Math.min(HAMMER_FALL_BONUS_CAP, (safeFall - HAMMER_FALL_THRESHOLD) * HAMMER_FALL_BONUS_PER_BLOCK)
                : 0.0;
        double raw = Math.min(HAMMER_SLAM_MAX_DAMAGE, HAMMER_SLAM_BASE_DAMAGE + fallBonus);
        double falloff = 0.50 + 0.50 * (1.0 - distance / HAMMER_SLAM_RADIUS);
        return (float) (raw * falloff);
    }

    /** Computes upward + radial launch velocity for Seismic Bounce Slam targets. */
    public static Vec3d computeHammerBounceVector(
            double dx,
            double dz,
            double distance,
            double fallDistance,
            double knockbackResistance
    ) {
        if (!Double.isFinite(dx) || !Double.isFinite(dz)
                || !Double.isFinite(distance) || distance < 0.0 || distance > HAMMER_SLAM_RADIUS) {
            return Vec3d.ZERO;
        }
        double kbRes = clamp(Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0, 0.0, 1.0);
        double falloff = 0.50 + 0.50 * (1.0 - distance / HAMMER_SLAM_RADIUS);
        double safeFall = Double.isFinite(fallDistance) ? Math.max(0.0, fallDistance) : 0.0;
        double fallBoost = safeFall >= HAMMER_FALL_THRESHOLD
                ? Math.min(0.36, (safeFall - HAMMER_FALL_THRESHOLD) * 0.05)
                : 0.0;
        double horizScale = (1.0 - kbRes * 0.72) * falloff;
        double vertScale = (1.0 - kbRes * 0.60) * falloff;
        double horiz = Math.hypot(dx, dz);
        double nx = horiz < 1.0e-5 ? 0.0 : dx / horiz;
        double nz = horiz < 1.0e-5 ? 0.0 : dz / horiz;
        double push = HAMMER_LAUNCH_HORIZONTAL_BASE * horizScale;
        double lift = Math.min(HAMMER_LAUNCH_VERTICAL_MAX, (HAMMER_LAUNCH_VERTICAL_BASE + fallBoost) * vertScale);
        return new Vec3d(nx * push, lift, nz * push);
    }

    /** Computes effective Sawblade attack speed (normal vs Overdrive Rev). */
    public static double computeSawbladeAttackSpeed(boolean overdriveActive) {
        return overdriveActive
                ? SAWBLADE_TOTAL_SPEED + SAWBLADE_OVERDRIVE_SPEED_BONUS
                : SAWBLADE_TOTAL_SPEED;
    }

    /** Computes bonus melee shred damage dealt by the Sawblade during Overdrive Rev. */
    public static float computeSawbladeShredBonus(boolean overdriveActive) {
        return overdriveActive ? SAWBLADE_OVERDRIVE_SHRED_DAMAGE : 0.0F;
    }

    /** Checks whether a stored overdrive expiry tick is currently active at {@code gameTime}. */
    public static boolean isOverdriveTickActive(long gameTime, long expiryTick) {
        return expiryTick > 0L
                && gameTime >= (expiryTick - SAWBLADE_OVERDRIVE_DURATION_TICKS)
                && gameTime < expiryTick;
    }

    private static double clamp(double value, double min, double max) {
        return Math.max(min, Math.min(max, value));
    }
}
