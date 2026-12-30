package com.latexcraft.v2.relic;

/**
 * Pure-Java Netherite+ tool tier and crystal-bow balance constants for Wave v1.0.64:
 * {@code Sovereign Abyssal Toolset} ({@link ModSovereignToolsV6}).
 *
 * <p>Kept strictly free of Minecraft client or registry bootstrap calls so JUnit 5 tests can
 * validate all tool stats, draw thresholds, and velocity curves directly.
 */
public final class SovereignToolsMath {

    public static final String PICKAXE_ID = "sovereign_abyssal_pickaxe";
    public static final String AXE_ID = "sovereign_abyssal_axe";
    public static final String SHOVEL_ID = "sovereign_abyssal_shovel";
    public static final String HOE_ID = "sovereign_abyssal_hoe";
    public static final String BOW_ID = "sovereign_crystal_bow";

    // Netherite+ ToolMaterial tier (vanilla Netherite: 2031 dur, 9.0F speed, 4.0F dmg bonus, 15 ench)
    public static final int TOOL_DURABILITY = 2650;
    public static final float TOOL_MINING_SPEED = 11.0F;
    public static final float TOOL_ATTACK_DAMAGE_BONUS = 5.0F;
    public static final int TOOL_ENCHANTABILITY = 22;

    // Per-tool damage/speed offsets (matching vanilla Netherite ergonomics at Netherite+ tier)
    public static final float PICKAXE_DAMAGE_OFFSET = 1.0F;
    public static final float PICKAXE_ATTACK_SPEED = -2.8F;

    public static final float AXE_DAMAGE_OFFSET = 5.0F;
    public static final float AXE_ATTACK_SPEED = -2.9F;

    public static final float SHOVEL_DAMAGE_OFFSET = 1.5F;
    public static final float SHOVEL_ATTACK_SPEED = -3.0F;

    public static final float HOE_DAMAGE_OFFSET = -4.0F;
    public static final float HOE_ATTACK_SPEED = 0.0F;

    // Sovereign Crystal Bow stats
    public static final int BOW_DURABILITY = 1600;
    public static final int BOW_ENCHANTABILITY = 22;
    public static final float BOW_VELOCITY_MULTIPLIER = 1.18F;
    public static final float BOW_INACCURACY_SCALE = 0.75F;
    public static final int BOW_DEFAULT_RANGE = 20;

    // Pulling stage thresholds matching MC 26.4 range_dispatch (scale = 0.05 -> 20 ticks = 1.0)
    public static final float BOW_PULL_STAGE_1_THRESHOLD = 0.65F;
    public static final float BOW_PULL_STAGE_2_THRESHOLD = 0.90F;

    private SovereignToolsMath() {}

    /** Computes total melee damage ({@code 1.0} player base + tool tier bonus + tool offset). */
    public static float computeTotalMeleeDamage(float toolDamageOffset) {
        return 1.0F + TOOL_ATTACK_DAMAGE_BONUS + toolDamageOffset;
    }

    /** Computes sovereign crystal arrow launch velocity with NaN/Inf safety guards. */
    public static float computeBowArrowVelocity(float baseVelocity) {
        if (!Float.isFinite(baseVelocity) || baseVelocity <= 0.0F) {
            return 0.0F;
        }
        return Math.clamp(baseVelocity * BOW_VELOCITY_MULTIPLIER, 0.0F, 4.5F);
    }

    /** Computes tightened sovereign crystal bow inaccuracy spread with NaN/Inf guards. */
    public static float computeBowInaccuracy(float baseInaccuracy) {
        if (!Float.isFinite(baseInaccuracy) || baseInaccuracy <= 0.0F) {
            return 0.0F;
        }
        return Math.clamp(baseInaccuracy * BOW_INACCURACY_SCALE, 0.0F, 4.0F);
    }

    /** Returns pulling stage index {@code 0..2} for normalized pull progress {@code [0..1]}. */
    public static int resolvePullStage(float pullProgress) {
        if (!Float.isFinite(pullProgress) || pullProgress < BOW_PULL_STAGE_1_THRESHOLD) {
            return 0;
        }
        return pullProgress >= BOW_PULL_STAGE_2_THRESHOLD ? 2 : 1;
    }
}
