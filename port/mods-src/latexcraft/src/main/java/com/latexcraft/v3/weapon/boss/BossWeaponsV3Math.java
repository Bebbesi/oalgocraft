package com.latexcraft.v3.weapon.boss;

/**
 * Pure-Java combat math, spatial geometry, damage falloff, lifesteal, armor-shatter, and
 * kinematics for all 6 LatexCraft V3 Endgame Giant-Boss Signature Weapons.
 *
 * <p>Deliberately free of Minecraft registry or client imports so every combat formula, clamping
 * boundary, NaN guard, and spatial corridor test runs deterministically in JUnit 5.
 */
public final class BossWeaponsV3Math {

    /** Lightweight immutable 3D vector for pure-Java velocity and pull math. */
    public record MotionVec(double x, double y, double z) {
        public static final MotionVec ZERO = new MotionVec(0.0, 0.0, 0.0);

        public double horizontalLength() {
            return Math.hypot(x, z);
        }

        public boolean isFinite() {
            return Double.isFinite(x) && Double.isFinite(y) && Double.isFinite(z);
        }
    }

    // =========================================================================
    // 1. Leviathan Magma Cleaver (v3_leviathan_magma_cleaver)
    // =========================================================================
    public static final int LEVIATHAN_DURABILITY = 2_250;
    public static final float LEVIATHAN_ATTACK_DAMAGE_MOD = 13.0F; // 14.0 total
    public static final float LEVIATHAN_ATTACK_SPEED_MOD = -2.85F; // 1.15 speed
    public static final double LEVIATHAN_REACH_BONUS = 0.75;
    public static final double LEVIATHAN_KNOCKBACK_BONUS = 1.20;
    public static final float LEVIATHAN_SHIELD_DISABLE_SECONDS = 3.0F;
    public static final int LEVIATHAN_MELEE_IGNITE_SECONDS = 4;
    public static final int LEVIATHAN_MELEE_GOO_TICKS = 120;
    public static final int LEVIATHAN_MELEE_GOO_AMP = 1;

    public static final int LEVIATHAN_COOLDOWN_TICKS = 110; // 5.5s
    public static final double LEVIATHAN_FISSURE_LENGTH = 14.0;
    public static final double LEVIATHAN_FISSURE_HALF_WIDTH = 1.85;
    public static final double LEVIATHAN_FISSURE_MAX_VERT_DELTA = 3.2;
    public static final float LEVIATHAN_FISSURE_BASE_DAMAGE = 15.5F;
    public static final float LEVIATHAN_FISSURE_TIP_DAMAGE = 11.0F;
    public static final int LEVIATHAN_FISSURE_IGNITE_SECONDS = 5;
    public static final int LEVIATHAN_FISSURE_GOO_TICKS = 180;
    public static final int LEVIATHAN_FISSURE_GOO_AMP = 2;
    public static final int LEVIATHAN_FISSURE_SLOWNESS_TICKS = 80;
    public static final int LEVIATHAN_FISSURE_VENT_COUNT = 10;
    public static final int LEVIATHAN_DURABILITY_COST = 3;

    public static final int LEVIATHAN_MAGMA_RGB = 0xE64217;
    public static final int LEVIATHAN_EMBER_RGB = 0xE69524;
    public static final int LEVIATHAN_OBSIDIAN_RGB = 0x261B29;

    // =========================================================================
    // 2. Inquisitor Judgment Halberd (v3_inquisitor_judgment_halberd)
    // =========================================================================
    public static final int INQUISITOR_DURABILITY = 2_200;
    public static final float INQUISITOR_ATTACK_DAMAGE_MOD = 12.5F; // 13.5 total
    public static final float INQUISITOR_ATTACK_SPEED_MOD = -2.70F; // 1.30 speed
    public static final double INQUISITOR_REACH_BONUS = 1.50;
    public static final double INQUISITOR_SWEEP_BONUS = 0.40;
    public static final float INQUISITOR_SHIELD_DISABLE_SECONDS = 2.0F;
    public static final int INQUISITOR_MELEE_WEAKNESS_TICKS = 80;
    public static final int INQUISITOR_MELEE_SLOWNESS_TICKS = 50;

    public static final int INQUISITOR_COOLDOWN_TICKS = 120; // 6.0s
    public static final int INQUISITOR_STAKE_COUNT = 6;
    public static final double INQUISITOR_STAKE_RING_RADIUS = 5.4;
    public static final double INQUISITOR_HALO_BURST_RADIUS = 7.0;
    public static final float INQUISITOR_HALO_INNER_DAMAGE = 14.0F;
    public static final float INQUISITOR_HALO_OUTER_DAMAGE = 9.0F;
    public static final int INQUISITOR_BOUND_TICKS = 90;
    public static final int INQUISITOR_BOUND_AMP = 1;
    public static final int INQUISITOR_SLOWNESS_TICKS = 70;
    public static final int INQUISITOR_GLOWING_TICKS = 100;
    public static final int INQUISITOR_DURABILITY_COST = 3;

    public static final int INQUISITOR_CRIMSON_RGB = 0xD91E3C;
    public static final int INQUISITOR_GOLD_RGB = 0xE0AE38;
    public static final int INQUISITOR_STEEL_RUBBER_RGB = 0x302938;

    // =========================================================================
    // 3. Kraken Abyssal Scepter (v3_kraken_abyssal_scepter)
    // =========================================================================
    public static final int KRAKEN_DURABILITY = 2_200;
    public static final float KRAKEN_ATTACK_DAMAGE_MOD = 10.5F; // 11.5 total
    public static final float KRAKEN_ATTACK_SPEED_MOD = -2.50F; // 1.50 speed
    public static final double KRAKEN_REACH_BONUS = 1.25;
    public static final int KRAKEN_MELEE_GOO_TICKS = 140;
    public static final int KRAKEN_MELEE_GOO_AMP = 1;
    public static final int KRAKEN_MELEE_GLOWING_TICKS = 100;
    public static final float KRAKEN_WET_MELEE_BONUS_DAMAGE = 3.0F;

    public static final int KRAKEN_COOLDOWN_TICKS = 100; // 5.0s
    public static final double KRAKEN_CAST_RANGE = 15.0;
    public static final double KRAKEN_VORTEX_RADIUS = 6.8;
    public static final float KRAKEN_VORTEX_BASE_DAMAGE = 13.5F;
    public static final float KRAKEN_SUBMERGED_DAMAGE_MULT = 1.22F;
    public static final int KRAKEN_VORTEX_GOO_TICKS = 180;
    public static final int KRAKEN_VORTEX_GOO_AMP = 2;
    public static final int KRAKEN_VORTEX_GLOWING_TICKS = 120;
    public static final int KRAKEN_VORTEX_SLOWNESS_TICKS = 80;
    public static final int KRAKEN_CONDUIT_DRY_TICKS = 160; // 8s
    public static final int KRAKEN_CONDUIT_SUBMERGED_TICKS = 240; // 12s
    public static final int KRAKEN_SPEED_BURST_TICKS = 100; // 5s
    public static final double KRAKEN_SWIM_SURGE_IMPULSE = 1.25;
    public static final int KRAKEN_VORTEX_ARMS = 4;
    public static final int KRAKEN_VORTEX_STEPS_PER_ARM = 6;
    public static final int KRAKEN_DURABILITY_COST = 3;

    public static final int KRAKEN_BIOLUM_CYAN_RGB = 0x1BD4DF;
    public static final int KRAKEN_DEEP_VIOLET_RGB = 0x6F3CE0;
    public static final int KRAKEN_ABYSSAL_INK_RGB = 0x18233B;

    // =========================================================================
    // 4. Juggernaut Pilebunker Gauntlet (v3_juggernaut_pilebunker_gauntlet)
    // =========================================================================
    public static final int JUGGERNAUT_DURABILITY = 2_400;
    public static final float JUGGERNAUT_ATTACK_DAMAGE_MOD = 14.0F; // 15.0 total
    public static final float JUGGERNAUT_ATTACK_SPEED_MOD = -2.95F; // 1.05 speed
    public static final double JUGGERNAUT_KNOCKBACK_BONUS = 2.00;
    public static final double JUGGERNAUT_ARMOR_BONUS = 2.00;
    public static final float JUGGERNAUT_SHIELD_DISABLE_SECONDS = 5.0F;
    public static final float JUGGERNAUT_MELEE_SHATTER_CAP = 5.0F;

    public static final int JUGGERNAUT_COOLDOWN_TICKS = 110; // 5.5s
    public static final double JUGGERNAUT_LUNGE_DISTANCE = 4.2;
    public static final double JUGGERNAUT_CONE_RANGE = 6.5;
    public static final double JUGGERNAUT_CONE_HALF_COS = Math.cos(Math.toRadians(37.5)); // 75 deg cone
    public static final double JUGGERNAUT_IMPACT_RADIUS = 3.8;
    public static final float JUGGERNAUT_SHOCKWAVE_BASE_DAMAGE = 14.5F;
    public static final float JUGGERNAUT_ABILITY_SHATTER_CAP = 9.0F;
    public static final int JUGGERNAUT_WEAKNESS_TICKS = 100;
    public static final int JUGGERNAUT_SLOWNESS_TICKS = 60;
    public static final int JUGGERNAUT_FATIGUE_TICKS = 100;
    public static final int JUGGERNAUT_DURABILITY_COST = 3;

    public static final int JUGGERNAUT_FURNACE_AMBER_RGB = 0xE58E22;
    public static final int JUGGERNAUT_GUNMETAL_RGB = 0x5A6470;
    public static final int JUGGERNAUT_SPARK_GOLD_RGB = 0xE6C647;

    // =========================================================================
    // 5. Seraph Prismatic Lance (v3_seraph_prismatic_lance)
    // =========================================================================
    public static final int SERAPH_DURABILITY = 2_200;
    public static final float SERAPH_ATTACK_DAMAGE_MOD = 12.0F; // 13.0 total
    public static final float SERAPH_ATTACK_SPEED_MOD = -2.55F; // 1.45 speed
    public static final double SERAPH_REACH_BONUS = 1.75;
    public static final float SERAPH_SHIELD_DISABLE_SECONDS = 1.5F;
    public static final int SERAPH_MELEE_GLOWING_TICKS = 100;
    public static final float SERAPH_AIRBORNE_MELEE_BONUS = 2.5F;

    public static final int SERAPH_COOLDOWN_TICKS = 90; // 4.5s
    public static final double SERAPH_LUNGE_HORIZ_SPEED = 1.55;
    public static final double SERAPH_LUNGE_VERT_MIN = 0.34;
    public static final double SERAPH_LUNGE_VERT_MAX = 0.82;
    public static final int SERAPH_SLOW_FALL_TICKS = 70; // 3.5s
    public static final double SERAPH_SHARD_RANGE = 13.5;
    public static final double SERAPH_SHARD_HALF_WIDTH = 0.85;
    public static final double[] SERAPH_SHARD_FAN_ANGLES_RAD = {
            Math.toRadians(-32.0),
            Math.toRadians(-16.0),
            0.0,
            Math.toRadians(16.0),
            Math.toRadians(32.0)
    };
    public static final float SERAPH_SHARD_FIRST_HIT_DAMAGE = 9.5F;
    public static final float SERAPH_SHARD_EXTRA_HIT_DAMAGE = 2.25F;
    public static final float SERAPH_SHARD_MAX_DAMAGE = 18.5F;
    public static final int SERAPH_SHARD_GLOWING_TICKS = 120;
    public static final int SERAPH_SHARD_SLOWNESS_TICKS = 50;
    public static final int SERAPH_DURABILITY_COST = 3;

    public static final int SERAPH_PRISM_CYAN_RGB = 0x3AD6E5;
    public static final int SERAPH_PRISM_ROSE_RGB = 0xE550A4;
    public static final int SERAPH_PRISM_GOLD_RGB = 0xE5C34B;
    public static final int SERAPH_PRISM_VIOLET_RGB = 0x9F5BE5;

    // =========================================================================
    // 6. Goo-Mother Hive Blade (v3_goomother_hive_blade)
    // =========================================================================
    public static final int GOOMOTHER_DURABILITY = 2_350;
    public static final float GOOMOTHER_ATTACK_DAMAGE_MOD = 12.5F; // 13.5 total
    public static final float GOOMOTHER_ATTACK_SPEED_MOD = -2.60F; // 1.40 speed
    public static final double GOOMOTHER_REACH_BONUS = 1.00;
    public static final double GOOMOTHER_SWEEP_BONUS = 0.45;
    public static final int GOOMOTHER_MELEE_GOO_TICKS = 180;
    public static final int GOOMOTHER_MELEE_GOO_AMP = 2;
    public static final float GOOMOTHER_MELEE_LIFESTEAL_HP = 1.5F;

    public static final int GOOMOTHER_COOLDOWN_TICKS = 110; // 5.5s
    public static final double GOOMOTHER_ERUPTION_RADIUS = 7.2;
    public static final int GOOMOTHER_TENDRIL_COUNT = 8;
    public static final float GOOMOTHER_ERUPTION_DAMAGE = 13.0F;
    /** Maximum-tier goo coating amplifier (Tier V = amplifier 4, matching EffectMathV2 cap). */
    public static final int GOOMOTHER_MAX_GOO_AMPLIFIER = 4;
    public static final int GOOMOTHER_ERUPTION_GOO_TICKS = 260;
    public static final int GOOMOTHER_ERUPTION_SLOWNESS_TICKS = 90;
    public static final int GOOMOTHER_ERUPTION_POISON_TICKS = 80;
    public static final float GOOMOTHER_ERUPTION_LIFESTEAL_BASE = 2.0F;
    public static final float GOOMOTHER_ERUPTION_LIFESTEAL_PER_HIT = 1.5F;
    public static final float GOOMOTHER_ERUPTION_LIFESTEAL_CAP = 8.0F;
    public static final int GOOMOTHER_ABSORPTION_TICKS = 100;
    public static final int GOOMOTHER_DURABILITY_COST = 3;

    public static final int GOOMOTHER_HIVE_MAGENTA_RGB = 0xD42A9E;
    public static final int GOOMOTHER_BROOD_CYAN_RGB = 0x26C4B8;
    public static final int GOOMOTHER_OBSIDIAN_GOO_RGB = 0x1D1624;

    private BossWeaponsV3Math() {}

    // -------------------------------------------------------------------------
    // 1. Leviathan Magma Cleaver Math
    // -------------------------------------------------------------------------

    /**
     * Returns whether a target sits within the forward volcanic molten-latex fissure corridor.
     */
    public static boolean isTargetInMoltenFissure(
            double ox,
            double oy,
            double oz,
            double fwdX,
            double fwdZ,
            double clippedLength,
            double tx,
            double ty,
            double tz,
            double targetHalfWidth
    ) {
        if (!allFinite(ox, oy, oz, fwdX, fwdZ, clippedLength, tx, ty, tz, targetHalfWidth)
                || clippedLength <= 0.0) {
            return false;
        }
        double dx = tx - ox;
        double dz = tz - oz;
        double dy = Math.abs(ty - oy);
        if (dy > LEVIATHAN_FISSURE_MAX_VERT_DELTA) {
            return false;
        }
        double along = dx * fwdX + dz * fwdZ;
        if (along < 0.25 || along > clippedLength + Math.max(0.0, targetHalfWidth)) {
            return false;
        }
        double perp = Math.abs(-dx * fwdZ + dz * fwdX);
        return perp <= (LEVIATHAN_FISSURE_HALF_WIDTH + Math.max(0.0, targetHalfWidth));
    }

    /**
     * Computes fissure line damage smoothly decaying from {@link #LEVIATHAN_FISSURE_BASE_DAMAGE}
     * near the wielder to {@link #LEVIATHAN_FISSURE_TIP_DAMAGE} at the fissure tip.
     */
    public static float computeMoltenFissureDamage(double alongDist, double maxLength) {
        if (!Double.isFinite(alongDist) || !Double.isFinite(maxLength) || maxLength <= 0.0) {
            return 0.0F;
        }
        if (alongDist < 0.0 || alongDist > maxLength + 1.25) {
            return 0.0F;
        }
        double frac = Math.clamp(alongDist / maxLength, 0.0, 1.0);
        return (float) (LEVIATHAN_FISSURE_BASE_DAMAGE
                - (LEVIATHAN_FISSURE_BASE_DAMAGE - LEVIATHAN_FISSURE_TIP_DAMAGE) * frac);
    }

    // -------------------------------------------------------------------------
    // 2. Inquisitor Judgment Halberd Math
    // -------------------------------------------------------------------------

    /** Computes the X coordinate of binding stake {@code index} on the circular judgment perimeter. */
    public static double computeStakeX(double cx, int index, double baseYawRad) {
        double angle = baseYawRad + (Math.PI * 2.0 * index) / INQUISITOR_STAKE_COUNT;
        return cx + Math.cos(angle) * INQUISITOR_STAKE_RING_RADIUS;
    }

    /** Computes the Z coordinate of binding stake {@code index} on the circular judgment perimeter. */
    public static double computeStakeZ(double cz, int index, double baseYawRad) {
        double angle = baseYawRad + (Math.PI * 2.0 * index) / INQUISITOR_STAKE_COUNT;
        return cz + Math.sin(angle) * INQUISITOR_STAKE_RING_RADIUS;
    }

    /**
     * Computes the Crimson Judgment Halo radial burst damage (inner core -> outer edge).
     */
    public static float computeJudgmentHaloDamage(double distHoriz) {
        if (!Double.isFinite(distHoriz) || distHoriz < 0.0 || distHoriz > INQUISITOR_HALO_BURST_RADIUS) {
            return 0.0F;
        }
        double frac = Math.clamp(distHoriz / INQUISITOR_HALO_BURST_RADIUS, 0.0, 1.0);
        return (float) (INQUISITOR_HALO_INNER_DAMAGE
                - (INQUISITOR_HALO_INNER_DAMAGE - INQUISITOR_HALO_OUTER_DAMAGE) * frac);
    }

    // -------------------------------------------------------------------------
    // 3. Kraken Abyssal Scepter Math
    // -------------------------------------------------------------------------

    /** Computes abyssal vortex magic damage with Hadal Resonance bonus when submerged/wet. */
    public static float computeAbyssalVortexDamage(double distToCenter, boolean aquaticEmpowered) {
        if (!Double.isFinite(distToCenter) || distToCenter < 0.0 || distToCenter > KRAKEN_VORTEX_RADIUS) {
            return 0.0F;
        }
        double falloff = 1.0 - 0.30 * Math.clamp(distToCenter / KRAKEN_VORTEX_RADIUS, 0.0, 1.0);
        float base = (float) (KRAKEN_VORTEX_BASE_DAMAGE * falloff);
        return aquaticEmpowered ? base * KRAKEN_SUBMERGED_DAMAGE_MULT : base;
    }

    /**
     * Computes the combined radial inward suction + tangential swirl pull vector toward the
     * vortex eye, damped cleanly by {@code knockbackResistance}.
     */
    public static MotionVec computeAbyssalVortexPull(
            double relX,
            double relZ,
            double knockbackResistance
    ) {
        if (!allFinite(relX, relZ, knockbackResistance)) {
            return MotionVec.ZERO;
        }
        double dist = Math.hypot(relX, relZ);
        if (dist < 0.25 || dist > KRAKEN_VORTEX_RADIUS) {
            return MotionVec.ZERO;
        }
        double kbRes = Math.clamp(knockbackResistance, 0.0, 1.0);
        double scale = 1.0 - kbRes * 0.70;
        double nx = relX / dist;
        double nz = relZ / dist;
        // Inward pull (-nx, -nz) + counterclockwise swirl (-nz, nx)
        double radialSpeed = Math.min(0.88, 0.36 + dist * 0.08) * scale;
        double swirlSpeed = 0.28 * scale;
        double vx = (-nx * radialSpeed) + (-nz * swirlSpeed);
        double vz = (-nz * radialSpeed) + (nx * swirlSpeed);
        double vy = 0.22 * scale;
        return new MotionVec(vx, vy, vz);
    }

    public static int computeKrakenConduitTicks(boolean submerged) {
        return submerged ? KRAKEN_CONDUIT_SUBMERGED_TICKS : KRAKEN_CONDUIT_DRY_TICKS;
    }

    // -------------------------------------------------------------------------
    // 4. Juggernaut Pilebunker Gauntlet Math
    // -------------------------------------------------------------------------

    /**
     * Computes hydraulic armor-shatter bonus damage scaling cleanly with target armor and
     * armor toughness, capped at {@code maxBonus}.
     */
    public static float computeArmorShatterBonus(
            double targetArmor,
            double targetToughness,
            float maxBonus
    ) {
        if (!Double.isFinite(targetArmor) || !Double.isFinite(targetToughness) || maxBonus <= 0.0F) {
            return 0.0F;
        }
        double safeArmor = Math.max(0.0, targetArmor);
        double safeTough = Math.max(0.0, targetToughness);
        double raw = safeArmor * 0.32 + safeTough * 0.24;
        return (float) Math.clamp(raw, 0.0, maxBonus);
    }

    /**
     * Returns whether a target lies within the hydraulic rocket-punch shockwave cone or point-blank
     * impact zone.
     */
    public static boolean isTargetInPilebunkerShockwave(
            double ox,
            double oy,
            double oz,
            double fwdX,
            double fwdZ,
            double tx,
            double ty,
            double tz
    ) {
        if (!allFinite(ox, oy, oz, fwdX, fwdZ, tx, ty, tz)) {
            return false;
        }
        double dx = tx - ox;
        double dy = Math.abs(ty - oy);
        double dz = tz - oz;
        if (dy > 3.2) {
            return false;
        }
        double hDist = Math.hypot(dx, dz);
        if (hDist <= JUGGERNAUT_IMPACT_RADIUS) {
            return true;
        }
        if (hDist > JUGGERNAUT_CONE_RANGE) {
            return false;
        }
        double dot = (dx * fwdX + dz * fwdZ) / hDist;
        return dot >= JUGGERNAUT_CONE_HALF_COS;
    }

    /** Computes explosive outward hydraulic knockback impulse scaled by knockback resistance. */
    public static MotionVec computePilebunkerKnockback(
            double dx,
            double dz,
            double fwdX,
            double fwdZ,
            double knockbackResistance
    ) {
        if (!allFinite(dx, dz, fwdX, fwdZ, knockbackResistance)) {
            return MotionVec.ZERO;
        }
        double kbRes = Math.clamp(knockbackResistance, 0.0, 1.0);
        double scale = Math.max(0.20, 1.0 - kbRes * 0.72);
        double hDist = Math.hypot(dx, dz);
        double nx = hDist > 1.0E-4 ? dx / hDist : fwdX;
        double nz = hDist > 1.0E-4 ? dz / hDist : fwdZ;
        double horiz = 1.45 * scale;
        double lift = 0.48 * scale;
        return new MotionVec(nx * horiz, lift, nz * horiz);
    }

    // -------------------------------------------------------------------------
    // 5. Seraph Prismatic Lance Math
    // -------------------------------------------------------------------------

    /**
     * Computes graceful forward aerial lunge velocity from look direction with safe vertical lift
     * clamping and NaN/zero-vector protection.
     */
    public static MotionVec computeSeraphAerialLunge(double lookX, double lookY, double lookZ) {
        double lx = Double.isFinite(lookX) ? lookX : 0.0;
        double ly = Double.isFinite(lookY) ? lookY : 0.0;
        double lz = Double.isFinite(lookZ) ? lookZ : 1.0;
        double hLen = Math.hypot(lx, lz);
        double dirX = hLen > 1.0E-5 ? lx / hLen : 0.0;
        double dirZ = hLen > 1.0E-5 ? lz / hLen : 1.0;
        double vy = Math.clamp(ly * 0.70 + 0.46, SERAPH_LUNGE_VERT_MIN, SERAPH_LUNGE_VERT_MAX);
        return new MotionVec(dirX * SERAPH_LUNGE_HORIZ_SPEED, vy, dirZ * SERAPH_LUNGE_HORIZ_SPEED);
    }

    /** Returns whether a target intersects a single prismatic shard ray corridor. */
    public static boolean isTargetInShardRay(
            double ox,
            double oy,
            double oz,
            double dx,
            double dy,
            double dz,
            double maxLen,
            double tx,
            double ty,
            double tz,
            double targetHalfWidth
    ) {
        if (!allFinite(ox, oy, oz, dx, dy, dz, maxLen, tx, ty, tz, targetHalfWidth)
                || maxLen <= 0.0) {
            return false;
        }
        double rx = tx - ox;
        double ry = ty - oy;
        double rz = tz - oz;
        double proj = rx * dx + ry * dy + rz * dz;
        if (proj < 0.0 || proj > maxLen + Math.max(0.0, targetHalfWidth)) {
            return false;
        }
        double px = rx - dx * proj;
        double py = ry - dy * proj;
        double pz = rz - dz * proj;
        double radius = SERAPH_SHARD_HALF_WIDTH + Math.max(0.0, targetHalfWidth);
        return (px * px + py * py + pz * pz) <= radius * radius;
    }

    /** Computes stacking prismatic shard fan damage for {@code hitShards} intersecting rays. */
    public static float computePrismaticShardDamage(int hitShards) {
        if (hitShards <= 0) {
            return 0.0F;
        }
        float raw = SERAPH_SHARD_FIRST_HIT_DAMAGE + (hitShards - 1) * SERAPH_SHARD_EXTRA_HIT_DAMAGE;
        return Math.min(SERAPH_SHARD_MAX_DAMAGE, raw);
    }

    // -------------------------------------------------------------------------
    // 6. Goo-Mother Hive Blade Math
    // -------------------------------------------------------------------------

    /** Computes total hive lifesteal HP granted on tendril eruption (strictly bounded). */
    public static float computeHiveEruptionLifesteal(int struckTargets) {
        if (struckTargets <= 0) {
            return 0.0F;
        }
        float raw = GOOMOTHER_ERUPTION_LIFESTEAL_BASE
                + struckTargets * GOOMOTHER_ERUPTION_LIFESTEAL_PER_HIT;
        return Math.min(GOOMOTHER_ERUPTION_LIFESTEAL_CAP, raw);
    }

    /** Computes radial ground tendril column X coordinate around the eruption center. */
    public static double computeHiveTendrilX(double cx, int index, double radius) {
        double angle = (Math.PI * 2.0 * index) / GOOMOTHER_TENDRIL_COUNT;
        return cx + Math.cos(angle) * radius;
    }

    /** Computes radial ground tendril column Z coordinate around the eruption center. */
    public static double computeHiveTendrilZ(double cz, int index, double radius) {
        double angle = (Math.PI * 2.0 * index) / GOOMOTHER_TENDRIL_COUNT;
        return cz + Math.sin(angle) * radius;
    }

    /** Clamps any weapon sound volume cleanly to the gentle non-fatiguing ceiling. */
    public static float clampWeaponSoundVolume(float rawVolume) {
        if (!Float.isFinite(rawVolume)) {
            return 0.65F;
        }
        return Math.clamp(rawVolume, 0.15F, BossWeaponIdsV3.MAX_WEAPON_SFX_VOLUME);
    }

    private static boolean allFinite(double... values) {
        for (double v : values) {
            if (!Double.isFinite(v)) {
                return false;
            }
        }
        return true;
    }
}
