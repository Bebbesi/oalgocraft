package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.block.GooImmunityHelper;
import com.latexcraft.compat.curios.CuriosCompat;
import com.latexcraft.item.armor.GasMaskItem;
import com.latexcraft.item.armor.TacticalGasMaskItem;
import com.latexcraft.item.armor.WearableHelper;
import com.latexcraft.item.armor.WearableLogic;
import java.util.Set;
import org.junit.jupiter.api.Test;

/**
 * Unit tests for LatexCraft wearables, armor, and optional Curios integration:
 * {@link GasMaskItem} immunity list &amp; filter durability math, {@code hasGooImmunity} rules
 * (boots/heels/rubber-steel boots), dye tint ARGB helpers, stiletto heel-click surface gating,
 * armor damage/rebound formulas, and Curios optional-absent fallback.
 */
class WearableAndArmorTest {

    @Test
    void gasMaskImmunityListBlocksAllFiveToxicGasDebuffsOnly() {
        Set<String> expected = Set.of(
                "minecraft:poison",
                "minecraft:wither",
                "minecraft:nausea",
                "minecraft:blindness",
                "minecraft:darkness"
        );
        assertEquals(expected, GasMaskItem.IMMUNE_EFFECT_IDS);
        assertEquals(expected, GasMaskItem.getImmuneEffectIds());

        // Matches both namespaced and bare lowercase/mixed-case effect IDs
        assertTrue(GasMaskItem.isBlockedEffectId("minecraft:poison"));
        assertTrue(GasMaskItem.isBlockedEffectId("poison"));
        assertTrue(GasMaskItem.isBlockedEffectId("WITHER"));
        assertTrue(GasMaskItem.isBlockedEffectId("minecraft:nausea"));
        assertTrue(GasMaskItem.isBlockedEffectId("blindness"));
        assertTrue(GasMaskItem.isBlockedEffectId("minecraft:darkness"));

        // Does NOT block unrelated effects or invalid inputs
        assertFalse(GasMaskItem.isBlockedEffectId("minecraft:slowness"));
        assertFalse(GasMaskItem.isBlockedEffectId("minecraft:regeneration"));
        assertFalse(GasMaskItem.isBlockedEffectId("minecraft:night_vision"));
        assertFalse(GasMaskItem.isBlockedEffectId("latexcraft:poison"));
        assertFalse(GasMaskItem.isBlockedEffectId(null));
        assertFalse(GasMaskItem.isBlockedEffectId("   "));
    }

    @Test
    void gasMaskFilterDurabilityDrainRechargeBarAndTacticalCapacityMath() {
        int max = 6000;
        assertEquals(2, TacticalGasMaskItem.FILTER_CAPACITY_MULTIPLIER);

        // Drain clamps cleanly to 0 and ignores non-positive drains
        assertEquals(5980, GasMaskItem.computeRemainingCharge(max, GasMaskItem.DEBUFF_CLEANSE_DRAIN));
        assertEquals(0, GasMaskItem.computeRemainingCharge(10, 50));
        assertEquals(500, GasMaskItem.computeRemainingCharge(500, 0));
        assertEquals(500, GasMaskItem.computeRemainingCharge(500, -10));
        assertEquals(0, GasMaskItem.computeRemainingCharge(-5, 0));

        // Active check
        assertTrue(GasMaskItem.isFilterActive(1));
        assertFalse(GasMaskItem.isFilterActive(0));
        assertFalse(GasMaskItem.isFilterActive(-1));

        // Recharge clamps to [0, max] and avoids 32-bit integer overflow
        assertEquals(4500, GasMaskItem.computeRechargedAmount(1500, max, 3000));
        assertEquals(max, GasMaskItem.computeRechargedAmount(5000, max, 3000));
        assertEquals(max, GasMaskItem.computeRechargedAmount(5000, max, Integer.MAX_VALUE));
        assertEquals(1500, GasMaskItem.computeRechargedAmount(1500, max, -100));
        assertEquals(0, GasMaskItem.computeRechargedAmount(100, 0, 50));

        // Normalized ratio & vanilla 0..13 durability bar width
        assertEquals(0.0f, GasMaskItem.computeChargeRatio(0, max), 1.0e-6f);
        assertEquals(0.5f, GasMaskItem.computeChargeRatio(3000, max), 1.0e-6f);
        assertEquals(1.0f, GasMaskItem.computeChargeRatio(max, max), 1.0e-6f);
        assertEquals(1.0f, GasMaskItem.computeChargeRatio(9999, max), 1.0e-6f);
        assertEquals(0, GasMaskItem.computeBarWidth(0, max));
        assertEquals(13, GasMaskItem.computeBarWidth(max, max));

        // Color thresholds: cyan (>50%), amber (20%..50%], red (<=20%)
        assertEquals(0x2CE6C8, GasMaskItem.computeBarColor(4000, max));
        assertEquals(0xF5B82E, GasMaskItem.computeBarColor(2000, max));
        assertEquals(0xE63946, GasMaskItem.computeBarColor(600, max));
        assertEquals(0xE63946, GasMaskItem.computeBarColor(0, max));
    }

    @Test
    void gooImmunityRulesMatchBootsHeelsAndRubberSteelBootsOnly() {
        Set<String> expectedFootwear = Set.of(
                ModIds.LATEX_BOOTS,
                ModIds.LATEX_HEELS,
                ModIds.RUBBER_STEEL_BOOTS
        );
        assertEquals(expectedFootwear, WearableHelper.GOO_IMMUNE_ITEM_IDS);
        assertEquals(expectedFootwear, GooImmunityHelper.IMMUNE_FOOTWEAR_PATHS);

        assertTrue(WearableHelper.isGooImmuneItemId("latex_boots"));
        assertTrue(WearableHelper.isGooImmuneItemId("latexcraft:latex_boots"));
        assertTrue(WearableHelper.isGooImmuneItemId("latex_heels"));
        assertTrue(WearableHelper.isGooImmuneItemId("latexcraft:latex_heels"));
        assertTrue(WearableHelper.isGooImmuneItemId("rubber_steel_boots"));
        assertTrue(WearableHelper.isGooImmuneItemId("latexcraft:rubber_steel_boots"));

        // Non-footwear or other-namespace items do not grant goo immunity
        assertFalse(WearableHelper.isGooImmuneItemId("latex_gloves"));
        assertFalse(WearableHelper.isGooImmuneItemId("latex_catsuit_leggings"));
        assertFalse(WearableHelper.isGooImmuneItemId("rubber_steel_leggings"));
        assertFalse(WearableHelper.isGooImmuneItemId("minecraft:netherite_boots"));
        assertFalse(WearableHelper.isGooImmuneItemId("other:latex_boots"));
        assertFalse(WearableHelper.isGooImmuneItemId(null));
        assertFalse(WearableHelper.isGooImmuneItemId(""));

        // Null entity safety
        assertFalse(WearableHelper.hasGooImmunity(null));
        assertFalse(WearableHelper.isGooImmuneStack(null));
    }

    @Test
    void dyeTintArgbHelpersNormalizeExtractPackAndBlendCleanly() {
        assertEquals(ModDataComponents.DEFAULT_LATEX_COLOR, WearableLogic.DEFAULT_LATEX_COLOR);
        assertEquals(WearableLogic.DEFAULT_LATEX_COLOR, WearableHelper.getEquippedColor(null));

        assertEquals(0xFFAA22CC, WearableHelper.normalizeArgb(0x00AA22CC));
        assertEquals(0x80AA22CC, WearableHelper.normalizeArgb(0x80AA22CC));
        assertEquals(0x00AA22CC, WearableHelper.extractRgb(0xFFAA22CC));

        assertEquals(0xFFFF0080, WearableHelper.rgbToArgb(255, 0, 128));
        assertEquals(0xFF00FF00, WearableHelper.rgbToArgb(-40, 999, 0));

        // Linear blend endpoints, midpoint, clamping, and NaN guard
        assertEquals(0xFF000000, WearableHelper.blendArgb(0x000000, 0xFFFFFF, 0.0f));
        assertEquals(0xFFFFFFFF, WearableHelper.blendArgb(0x000000, 0xFFFFFF, 1.0f));
        assertEquals(0xFF808080, WearableHelper.blendArgb(0x000000, 0xFFFFFF, 0.5f));
        assertEquals(0xFF000000, WearableHelper.blendArgb(0x000000, 0xFFFFFF, -2.0f));
        assertEquals(0xFFFFFFFF, WearableHelper.blendArgb(0x000000, 0xFFFFFF, 5.0f));
        assertEquals(0xFF112233, WearableHelper.blendArgb(0x112233, 0xAABBCC, Float.NaN));
    }

    @Test
    void heelClickBlockGatingDistinguishesHardVsSoftSurfaces() {
        // Hard surfaces trigger crisp stiletto heel clicks
        for (String hard : new String[]{
                "minecraft:stone",
                "metal",
                "glass",
                "wood",
                "deepslate_bricks",
                "copper_grate",
                "polished_andesite",
                "latexcraft:latex_tiles",
                "latexcraft:latex_panel",
                "latexcraft:rubber_steel_block",
                "latexcraft:black_latex_block"
        }) {
            assertTrue(WearableLogic.isHardSurfaceSoundId(hard), "Expected hard surface: " + hard);
        }

        // Soft / muffled surfaces suppress heel clicks
        for (String soft : new String[]{
                "minecraft:grass",
                "wool",
                "carpet",
                "sand",
                "snow",
                "mud",
                "moss",
                "dirt",
                "slime_block",
                "latexcraft:padded_latex_block",
                "latexcraft:solid_goo_block",
                "latexcraft:latex_goo_trap",
                "latexcraft:rubber_block",
                "latexcraft:pressure_goo_mine"
        }) {
            assertFalse(WearableLogic.isHardSurfaceSoundId(soft), "Expected soft surface: " + soft);
        }

        assertFalse(WearableLogic.isHardSurfaceSoundId(null));
        assertFalse(WearableLogic.isHardSurfaceSoundId(""));
    }

    @Test
    void armorFallLightningReboundAndStompFormulas() {
        // Fall damage multipliers
        assertEquals(0.50f, WearableHelper.computeFallDamageMultiplier(true, false), 1.0e-6f);
        assertEquals(0.85f, WearableHelper.computeFallDamageMultiplier(false, true), 1.0e-6f);
        assertEquals(1.00f, WearableHelper.computeFallDamageMultiplier(false, false), 1.0e-6f);

        // Lightning/electricity insulation (-35%/catsuit, -20%/rubber-steel, floored at 0.15)
        assertEquals(1.00f, WearableHelper.computeLightningDamageMultiplier(0, 0), 1.0e-5f);
        assertEquals(0.65f, WearableHelper.computeLightningDamageMultiplier(1, 0), 1.0e-5f);
        assertEquals(0.30f, WearableHelper.computeLightningDamageMultiplier(2, 0), 1.0e-5f);
        assertEquals(0.20f, WearableLogic.computeRubberSteelElectricityMultiplier(4), 1.0e-5f);
        assertEquals(0.15f, WearableHelper.computeLightningDamageMultiplier(2, 4), 1.0e-5f);

        // Rubber-Steel melee knockback rebound activates at >= 2 pieces
        assertEquals(0.0, WearableLogic.computeRubberSteelReboundStrength(0), 1.0e-6);
        assertEquals(0.0, WearableLogic.computeRubberSteelReboundStrength(1), 1.0e-6);
        assertTrue(WearableLogic.computeRubberSteelReboundStrength(2) > 0.0);
        assertTrue(WearableLogic.computeRubberSteelReboundStrength(4)
                > WearableLogic.computeRubberSteelReboundStrength(2));

        // Heels stomp crit multiplier adds +0.15x on top of base crit multiplier
        assertEquals(1.65f, WearableLogic.computeStompCritMultiplier(1.5f), 1.0e-5f);
        assertEquals(1.15f, WearableLogic.computeStompCritMultiplier(0.5f), 1.0e-5f);
    }

    @Test
    void curiosOptionalAbsentFallbackDegradesGracefullyWithoutThrowing() {
        // Without FML ModList / Curios jar at runtime, CuriosCompat must cleanly report unloaded
        assertFalse(CuriosCompat.isCuriosLoaded());

        // All optional query methods safely return empty/false without ClassNotFoundException
        assertTrue(CuriosCompat.findEquippedWearables(null).isEmpty());
        assertTrue(CuriosCompat.findCurioStacks(null, CuriosCompat.SLOT_BODY, CuriosCompat.SLOT_HANDS).isEmpty());
        assertTrue(CuriosCompat.findFirstCurioInSlot(null, CuriosCompat.SLOT_HEAD, s -> true).isEmpty());
        assertFalse(CuriosCompat.hasCurioInSlot(null, CuriosCompat.SLOT_FEET, s -> true));
        assertTrue(CuriosCompat.findFirstEquipped(null, s -> true).isEmpty());
        assertFalse(CuriosCompat.hasEquipped(null, s -> true));
        assertFalse(CuriosCompat.isWearableOffhandFallback(null));

        // Registration hook with null bus / absent Curios must be a clean no-op
        CuriosCompat.registerCurios(null);

        // WearableHelper null-entity fallbacks remain clean when Curios is absent
        assertTrue(WearableHelper.findEquippedWearables(null).isEmpty());
        assertFalse(WearableHelper.isWearingGasMask(null));
        assertFalse(WearableHelper.isWearingTacticalGasMask(null));
        assertFalse(WearableHelper.isWearingHarness(null));
        assertFalse(WearableHelper.isWearingGloves(null));
        assertFalse(WearableHelper.isWearingLatexBoots(null));
        assertFalse(WearableHelper.isWearingLatexHeels(null));
        assertFalse(WearableHelper.isWearingCollar(null));
        assertFalse(WearableHelper.hasHarnessCollarSynergy(null));
        assertEquals(0, WearableHelper.countCatsuitPieces(null));
        assertEquals(0, WearableHelper.countRubberSteelPieces(null));
    }
}
