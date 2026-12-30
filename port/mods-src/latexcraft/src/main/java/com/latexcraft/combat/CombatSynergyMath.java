package com.latexcraft.combat;

import java.util.Locale;

/**
 * Pure-Java combat synergy constants, slot bitmask classification, and damage/mitigation formulas
 * for LatexCraft.
 *
 * <p>Intentionally free of {@code net.minecraft.*} and NeoForge imports so standalone JUnit 5 tests
 * can validate every synergy formula, boundary condition, and NaN/Inf guard without bootstrapping
 * Minecraft registries.
 */
public final class CombatSynergyMath {
    // -------------------------------------------------------------------------
    // Whip + Goo Synergy (+25% snap crit bonus vs Goo-slowed targets)
    // -------------------------------------------------------------------------
    public static final float WHIP_GOO_SYNERGY_BONUS = 0.25f;
    public static final float WHIP_GOO_SYNERGY_MULTIPLIER = 1.0f + WHIP_GOO_SYNERGY_BONUS;

    // -------------------------------------------------------------------------
    // Rubber Insulation Set Bonus (>=3 distinct latex/rubber-steel wearable pieces)
    // -------------------------------------------------------------------------
    public static final int RUBBER_INSULATION_MIN_PIECES = 3;
    public static final float RUBBER_INSULATION_LIGHTNING_REDUCTION = 0.40f;
    public static final float RUBBER_INSULATION_LIGHTNING_MULTIPLIER =
            1.0f - RUBBER_INSULATION_LIGHTNING_REDUCTION;
    public static final float RUBBER_INSULATION_POISON_REDUCTION = 0.40f;
    public static final float RUBBER_INSULATION_POISON_MULTIPLIER =
            1.0f - RUBBER_INSULATION_POISON_REDUCTION;
    /** Global safety floor so stacked insulation never reduces lightning to zero or negative. */
    public static final float MIN_COMBINED_LIGHTNING_MULTIPLIER = 0.10f;

    // Distinct wearable slot bits so equipping duplicate footwear/head gear never double-counts.
    public static final int SLOT_BIT_HEAD = 1 << 0;
    public static final int SLOT_BIT_CHEST = 1 << 1;
    public static final int SLOT_BIT_HARNESS = 1 << 2;
    public static final int SLOT_BIT_LEGS = 1 << 3;
    public static final int SLOT_BIT_FEET = 1 << 4;
    public static final int SLOT_BIT_HANDS = 1 << 5;
    public static final int SLOT_BIT_COLLAR = 1 << 6;

    // -------------------------------------------------------------------------
    // Boots Shock-Absorb (-35% fall damage + subtle heavy landing thump)
    // -------------------------------------------------------------------------
    public static final float BOOTS_SHOCK_ABSORB_REDUCTION = 0.35f;
    public static final float BOOTS_SHOCK_ABSORB_MULTIPLIER = 1.0f - BOOTS_SHOCK_ABSORB_REDUCTION;
    public static final double BOOTS_THUMP_MIN_FALL_DISTANCE = 3.0;
    public static final float BOOTS_THUMP_MIN_VOLUME = 0.25f;
    public static final float BOOTS_THUMP_MAX_VOLUME = 0.70f;

    // -------------------------------------------------------------------------
    // Heels Precision Crit (+15% piercing strike bonus on falling critical hits)
    // -------------------------------------------------------------------------
    public static final float HEELS_PRECISION_CRIT_BONUS = 0.15f;
    public static final float HEELS_PRECISION_CRIT_MULTIPLIER = 1.0f + HEELS_PRECISION_CRIT_BONUS;

    private CombatSynergyMath() {}

    // -------------------------------------------------------------------------
    // Whip + Goo Synergy formulas
    // -------------------------------------------------------------------------

    /**
     * Determines whether a target qualifies as Goo-slowed for Whip + Goo snap crit synergy.
     *
     * <p>Matches entities actively snared inside a LatexCraft goo block (without goo-immune
     * footwear), entities tagged by a Goo Sprayer ({@code Slowness + Oozing}), or entities bearing
     * lingering goo trap snare debuffs ({@code Slowness II+ + Mining Fatigue}). Ordinary vanilla
     * Slowness I potions without goo indicators do not trigger the synergy.
     */
    public static boolean isTargetGooSlowed(
            boolean inGooBlock,
            boolean gooImmune,
            boolean hasSlowness,
            int slownessAmplifier,
            boolean hasOozing,
            boolean hasMiningFatigue
    ) {
        if (inGooBlock && !gooImmune) {
            return true;
        }
        if (!hasSlowness) {
            return false;
        }
        if (hasOozing) {
            return true;
        }
        return hasMiningFatigue && slownessAmplifier >= 1;
    }

    /**
     * Computes the extra {@code +25%} snap crit damage added when striking a Goo-slowed target
     * with {@code latex_whip}.
     */
    public static float computeWhipGooSnapBonus(float baseDamage, boolean gooSlowed) {
        if (!Float.isFinite(baseDamage) || baseDamage <= 0.0f || !gooSlowed) {
            return 0.0f;
        }
        return baseDamage * WHIP_GOO_SYNERGY_BONUS;
    }

    /**
     * Computes total incoming damage after applying the {@code +25%} Whip + Goo snap crit bonus.
     */
    public static float computeWhipGooSynergyDamage(float baseDamage, boolean gooSlowed) {
        if (!Float.isFinite(baseDamage) || baseDamage <= 0.0f) {
            return 0.0f;
        }
        return gooSlowed ? baseDamage * WHIP_GOO_SYNERGY_MULTIPLIER : baseDamage;
    }

    // -------------------------------------------------------------------------
    // Rubber Insulation Set Bonus formulas
    // -------------------------------------------------------------------------

    /**
     * Maps a LatexCraft wearable item ID (bare path or {@code latexcraft:<path>}) to its canonical
     * insulation slot bit, or {@code 0} if the item is not an insulating latex/rubber-steel piece.
     */
    public static int slotBitForInsulatingItemId(String itemId) {
        if (itemId == null || itemId.isBlank()) {
            return 0;
        }
        String normalized = itemId.trim().toLowerCase(Locale.ROOT);
        int colon = normalized.indexOf(':');
        if (colon >= 0) {
            String namespace = normalized.substring(0, colon);
            if (!"latexcraft".equals(namespace)) {
                return 0;
            }
            normalized = normalized.substring(colon + 1);
        }
        return switch (normalized) {
            case "gas_mask", "tactical_gas_mask", "rubber_steel_helmet", "sovereign_abyssal_helmet" -> SLOT_BIT_HEAD;
            case "latex_catsuit_chest", "rubber_steel_chestplate", "sovereign_abyssal_chestplate" -> SLOT_BIT_CHEST;
            case "latex_harness" -> SLOT_BIT_HARNESS;
            case "latex_catsuit_leggings", "rubber_steel_leggings", "sovereign_abyssal_leggings" -> SLOT_BIT_LEGS;
            case "latex_boots", "latex_heels", "rubber_steel_boots", "sovereign_abyssal_boots" -> SLOT_BIT_FEET;
            case "latex_gloves" -> SLOT_BIT_HANDS;
            case "latex_collar", "reinforced_collar" -> SLOT_BIT_COLLAR;
            default -> 0;
        };
    }

    /** Returns {@code true} if {@code itemId} counts toward the Rubber Insulation set bonus. */
    public static boolean isInsulatingPieceId(String itemId) {
        return slotBitForInsulatingItemId(itemId) != 0;
    }

    /**
     * Counts distinct insulating latex/rubber-steel wearable slot categories represented in
     * {@code itemIds} (deduplicating repeated pieces in the same category).
     */
    public static int countInsulatingPieces(Iterable<String> itemIds) {
        if (itemIds == null) {
            return 0;
        }
        int mask = 0;
        for (String id : itemIds) {
            mask |= slotBitForInsulatingItemId(id);
        }
        return Integer.bitCount(mask);
    }

    /** Returns {@code true} when at least {@link #RUBBER_INSULATION_MIN_PIECES} pieces are worn. */
    public static boolean hasRubberInsulationSetBonus(int insulatingPieceCount) {
        return insulatingPieceCount >= RUBBER_INSULATION_MIN_PIECES;
    }

    /**
     * Recognizes electrical/lightning/shock damage type paths (vanilla and modded) for insulation.
     */
    public static boolean isElectricShockDamagePath(String damageTypePath) {
        if (damageTypePath == null || damageTypePath.isBlank()) {
            return false;
        }
        String lower = damageTypePath.trim().toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        if (colon >= 0) {
            lower = lower.substring(colon + 1);
        }
        return lower.contains("lightning")
                || lower.contains("shock")
                || lower.contains("electric")
                || lower.contains("tesla")
                || lower.contains("voltage");
    }

    /** Returns {@code 0.60f} ({@code -40%}) when wearing {@code >= 3} pieces, else {@code 1.0f}. */
    public static float computeRubberInsulationLightningMultiplier(int insulatingPieceCount) {
        return hasRubberInsulationSetBonus(insulatingPieceCount)
                ? RUBBER_INSULATION_LIGHTNING_MULTIPLIER
                : 1.0f;
    }

    /** Computes lightning/shock damage after applying the {@code -40%} Rubber Insulation bonus. */
    public static float computeRubberInsulationLightningDamage(
            float incomingDamage,
            int insulatingPieceCount
    ) {
        if (!Float.isFinite(incomingDamage) || incomingDamage <= 0.0f) {
            return 0.0f;
        }
        return incomingDamage * computeRubberInsulationLightningMultiplier(insulatingPieceCount);
    }

    /**
     * Applies the {@code -40%} Rubber Insulation set bonus to already-processed lightning damage
     * while enforcing a safe {@link #MIN_COMBINED_LIGHTNING_MULTIPLIER} floor relative to
     * {@code originalDamage} so stacked armor resistances never reduce lightning to zero.
     */
    public static float computeClampedInsulatedLightningDamage(
            float currentDamage,
            float originalDamage,
            int insulatingPieceCount
    ) {
        if (!Float.isFinite(currentDamage) || currentDamage <= 0.0f) {
            return 0.0f;
        }
        if (!hasRubberInsulationSetBonus(insulatingPieceCount)) {
            return currentDamage;
        }
        float reduced = currentDamage * RUBBER_INSULATION_LIGHTNING_MULTIPLIER;
        if (Float.isFinite(originalDamage) && originalDamage > 0.0f) {
            float floor = originalDamage * MIN_COMBINED_LIGHTNING_MULTIPLIER;
            if (currentDamage > floor) {
                return Math.max(floor, reduced);
            }
            return currentDamage;
        }
        return reduced;
    }

    /** Returns {@code 0.60f} ({@code -40%}) poison tick multiplier at {@code >= 3} pieces. */
    public static float computeRubberInsulationPoisonMultiplier(int insulatingPieceCount) {
        return hasRubberInsulationSetBonus(insulatingPieceCount)
                ? RUBBER_INSULATION_POISON_MULTIPLIER
                : 1.0f;
    }

    /** Computes dampened poison tick damage when wearing {@code >= 3} insulating pieces. */
    public static float computeRubberInsulationPoisonDamage(
            float incomingPoisonDamage,
            int insulatingPieceCount
    ) {
        if (!Float.isFinite(incomingPoisonDamage) || incomingPoisonDamage <= 0.0f) {
            return 0.0f;
        }
        return incomingPoisonDamage * computeRubberInsulationPoisonMultiplier(insulatingPieceCount);
    }

    // -------------------------------------------------------------------------
    // Boots Shock-Absorb formulas (-35% fall damage + heavy landing thump)
    // -------------------------------------------------------------------------

    /**
     * Multiplies a fall damage multiplier by {@code 0.65f} ({@code -35%}) when wearing
     * {@code latex_boots}.
     */
    public static float computeBootsShockAbsorbMultiplier(
            float currentFallMultiplier,
            boolean wearingLatexBoots
    ) {
        if (!Float.isFinite(currentFallMultiplier) || currentFallMultiplier <= 0.0f) {
            return 0.0f;
        }
        return wearingLatexBoots
                ? currentFallMultiplier * BOOTS_SHOCK_ABSORB_MULTIPLIER
                : currentFallMultiplier;
    }

    /** Computes fall damage after applying the {@code -35%} Latex Boots shock-absorb bonus. */
    public static float computeBootsShockAbsorbFallDamage(
            float rawFallDamage,
            boolean wearingLatexBoots
    ) {
        if (!Float.isFinite(rawFallDamage) || rawFallDamage <= 0.0f) {
            return 0.0f;
        }
        return wearingLatexBoots ? rawFallDamage * BOOTS_SHOCK_ABSORB_MULTIPLIER : rawFallDamage;
    }

    /**
     * Returns {@code true} when a heavy landing thump sound should play on fall impact with
     * {@code latex_boots} (fall >= 3 blocks and landing surface does not fully negate fall damage).
     */
    public static boolean shouldPlayBootsLandingThump(
            double fallDistance,
            float currentDamageMultiplier,
            boolean wearingLatexBoots
    ) {
        return wearingLatexBoots
                && Double.isFinite(fallDistance)
                && fallDistance >= BOOTS_THUMP_MIN_FALL_DISTANCE
                && Float.isFinite(currentDamageMultiplier)
                && currentDamageMultiplier > 0.0f;
    }

    /** Computes subtle heavy landing thump volume scaled smoothly with fall distance. */
    public static float computeBootsThumpVolume(double fallDistance) {
        if (!Double.isFinite(fallDistance) || fallDistance <= BOOTS_THUMP_MIN_FALL_DISTANCE) {
            return BOOTS_THUMP_MIN_VOLUME;
        }
        float scaled = BOOTS_THUMP_MIN_VOLUME
                + (float) ((fallDistance - BOOTS_THUMP_MIN_FALL_DISTANCE) * 0.03);
        return Math.min(BOOTS_THUMP_MAX_VOLUME, Math.max(BOOTS_THUMP_MIN_VOLUME, scaled));
    }

    // -------------------------------------------------------------------------
    // Heels Precision Crit formulas (+15% piercing strike on falling crits)
    // -------------------------------------------------------------------------

    /**
     * Determines whether a critical hit qualifies as a falling critical hit for Heels Precision
     * Crit synergy.
     */
    public static boolean isFallingCriticalHit(
            boolean criticalHit,
            boolean vanillaCritical,
            double fallDistance,
            boolean onGround
    ) {
        if (!criticalHit) {
            return false;
        }
        if (vanillaCritical) {
            return true;
        }
        return Double.isFinite(fallDistance) && fallDistance > 0.0 && !onGround;
    }

    /**
     * Applies the {@code +15%} Heels Precision Crit piercing strike multiplier to a critical hit
     * multiplier when wearing {@code latex_heels} on a falling critical hit.
     */
    public static float computeHeelsPrecisionCritMultiplier(
            float currentCritMultiplier,
            boolean wearingLatexHeels,
            boolean fallingCrit
    ) {
        if (!Float.isFinite(currentCritMultiplier) || currentCritMultiplier <= 0.0f) {
            return 0.0f;
        }
        return (wearingLatexHeels && fallingCrit)
                ? currentCritMultiplier * HEELS_PRECISION_CRIT_MULTIPLIER
                : currentCritMultiplier;
    }

    /**
     * Computes bonus piercing damage ({@code +15%}) added by Heels Precision Crit on a falling
     * critical strike.
     */
    public static float computeHeelsPiercingBonusDamage(
            float critDamage,
            boolean wearingLatexHeels,
            boolean fallingCrit
    ) {
        if (!Float.isFinite(critDamage) || critDamage <= 0.0f || !wearingLatexHeels || !fallingCrit) {
            return 0.0f;
        }
        return critDamage * HEELS_PRECISION_CRIT_BONUS;
    }

    /**
     * Computes total critical strike damage after applying Heels Precision Crit ({@code 1.15x}).
     */
    public static float computeHeelsPrecisionTotalDamage(
            float critDamage,
            boolean wearingLatexHeels,
            boolean fallingCrit
    ) {
        if (!Float.isFinite(critDamage) || critDamage <= 0.0f) {
            return 0.0f;
        }
        return (wearingLatexHeels && fallingCrit)
                ? critDamage * HEELS_PRECISION_CRIT_MULTIPLIER
                : critDamage;
    }
}
