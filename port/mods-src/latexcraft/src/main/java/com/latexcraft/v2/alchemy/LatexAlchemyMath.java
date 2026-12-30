package com.latexcraft.v2.alchemy;

import com.latexcraft.v2.ModIdsV2;
import java.util.List;

/**
 * Pure-Java bootstrap-free math &amp; contract helpers for Wave v1.0.63 Latex Alchemy consumables.
 */
public final class LatexAlchemyMath {

    public static final int TICKS_PER_SECOND = 20;
    public static final float LOTUS_TEA_HEAL_HP = 6.0F;
    public static final int CANDIED_AMBER_NUTRITION = 6;
    public static final float CANDIED_AMBER_SATURATION_MOD = 0.8F;
    public static final float FAST_EAT_SECONDS = 0.8F;

    /** All LatexCraft custom debuff effect paths cured by {@code latexcraft:luminous_lotus_tea}. */
    public static final List<String> CURED_LATEX_EFFECT_IDS = List.of(
            ModIdsV2.GOO_COATED_BLACK,
            ModIdsV2.GOO_COATED_WHITE,
            ModIdsV2.RUBBERSCREEN,
            ModIdsV2.RUBBER_BOUND,
            ModIdsV2.RUBBER_CAGED
    );

    /** Vanilla negative debuff IDs cured by {@code latexcraft:luminous_lotus_tea}. */
    public static final List<String> CURED_VANILLA_EFFECT_IDS = List.of(
            "minecraft:slowness",
            "minecraft:poison",
            "minecraft:oozing",
            "minecraft:mining_fatigue",
            "minecraft:weakness",
            "minecraft:wither",
            "minecraft:blindness",
            "minecraft:darkness"
    );

    private LatexAlchemyMath() {}

    /**
     * Returns {@code true} if applying {@code (newAmplifier, newDurationTicks)} will genuinely
     * strengthen or extend the active effect without ever downgrading a stronger/longer buff.
     */
    public static boolean shouldApplyOrUpgradeEffect(
            int existingAmplifier,
            int existingDurationTicks,
            int newAmplifier,
            int newDurationTicks
    ) {
        if (newDurationTicks <= 0 || newAmplifier < 0) {
            return false;
        }
        if (existingAmplifier < 0 || existingDurationTicks <= 0) {
            return true;
        }
        if (newAmplifier > existingAmplifier) {
            return true;
        }
        return newAmplifier == existingAmplifier && newDurationTicks > existingDurationTicks;
    }

    /** Computes vanilla-equivalent raw food saturation points ({@code nutrition * mod * 2}). */
    public static float computeRawSaturation(int nutrition, float saturationModifier) {
        if (nutrition <= 0 || !Float.isFinite(saturationModifier) || saturationModifier <= 0.0F) {
            return 0.0F;
        }
        return nutrition * saturationModifier * 2.0F;
    }

    /** Clamps a positive heal amount against missing entity health (returns 0 if full/dead/NaN). */
    public static float computeEffectiveHeal(float currentHealth, float maxHealth, float requestedHeal) {
        if (!Float.isFinite(currentHealth) || !Float.isFinite(maxHealth) || !Float.isFinite(requestedHeal)) {
            return 0.0F;
        }
        if (currentHealth <= 0.0F || maxHealth <= 0.0F || requestedHeal <= 0.0F) {
            return 0.0F;
        }
        float missing = Math.max(0.0F, maxHealth - currentHealth);
        return Math.min(requestedHeal, missing);
    }
}
