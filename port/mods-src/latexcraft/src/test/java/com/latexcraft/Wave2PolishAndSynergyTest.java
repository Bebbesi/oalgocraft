package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.client.fbx.polish.FbxMaterialPolisher;
import com.latexcraft.combat.CombatSynergyMath;
import com.latexcraft.config.LatexClientConfig;
import com.latexcraft.item.dye.GlossTier;
import com.latexcraft.item.dye.LatexDyeMath;
import java.util.List;
import org.junit.jupiter.api.Test;

/**
 * Unit tests covering Wave-2 pure-logic modules:
 * {@link CombatSynergyMath} (Whip+Goo, Rubber Insulation set bonus, Boots shock-absorb,
 * Heels precision crit), {@link GlossTier} &amp; {@link LatexDyeMath} (16-dye blending, 4-tier
 * polish cycling, cauldron wash, tooltip readability), and {@link LatexClientConfig} &amp;
 * {@link FbxMaterialPolisher} (per-draw ARGB tinting, translucent visor preservation, shadow-pass
 * guard).
 */
class Wave2PolishAndSynergyTest {

    @Test
    void whipGooSynergyTriggersOnGooSlowedTargetsOnly() {
        assertTrue(CombatSynergyMath.isTargetGooSlowed(true, false, false, 0, false, false));
        assertFalse(CombatSynergyMath.isTargetGooSlowed(true, true, false, 0, false, false));
        assertTrue(CombatSynergyMath.isTargetGooSlowed(false, false, true, 0, true, false));
        assertTrue(CombatSynergyMath.isTargetGooSlowed(false, false, true, 1, false, true));
        // Plain vanilla Slowness I without goo indicators must not trigger
        assertFalse(CombatSynergyMath.isTargetGooSlowed(false, false, true, 0, false, false));

        assertEquals(2.5f, CombatSynergyMath.computeWhipGooSnapBonus(10.0f, true), 1.0e-5f);
        assertEquals(0.0f, CombatSynergyMath.computeWhipGooSnapBonus(10.0f, false), 1.0e-5f);
        assertEquals(12.5f, CombatSynergyMath.computeWhipGooSynergyDamage(10.0f, true), 1.0e-5f);
        assertEquals(10.0f, CombatSynergyMath.computeWhipGooSynergyDamage(10.0f, false), 1.0e-5f);
        assertEquals(0.0f, CombatSynergyMath.computeWhipGooSynergyDamage(Float.NaN, true));
    }

    @Test
    void rubberInsulationSetBonusDeduplicatesSlotsAndRespectsFloor() {
        // Duplicate pieces in same slot category (e.g. boots + heels = both FEET) count once
        assertEquals(1, CombatSynergyMath.countInsulatingPieces(
                List.of("latexcraft:latex_boots", "latexcraft:latex_heels", "latexcraft:rubber_steel_boots")));
        assertEquals(3, CombatSynergyMath.countInsulatingPieces(
                List.of("gas_mask", "latex_catsuit_chest", "latex_boots")));
        assertFalse(CombatSynergyMath.hasRubberInsulationSetBonus(2));
        assertTrue(CombatSynergyMath.hasRubberInsulationSetBonus(3));

        // -40% lightning and poison multipliers at >=3 pieces
        assertEquals(1.0f, CombatSynergyMath.computeRubberInsulationLightningMultiplier(2), 1.0e-5f);
        assertEquals(0.60f, CombatSynergyMath.computeRubberInsulationLightningMultiplier(3), 1.0e-5f);
        assertEquals(6.0f, CombatSynergyMath.computeRubberInsulationLightningDamage(10.0f, 3), 1.0e-5f);
        assertEquals(0.60f, CombatSynergyMath.computeRubberInsulationPoisonMultiplier(4), 1.0e-5f);
        assertEquals(1.2f, CombatSynergyMath.computeRubberInsulationPoisonDamage(2.0f, 3), 1.0e-5f);

        // Safety floor guarantees stacked resistance never drops lightning below 10% of original
        assertEquals(1.0f, CombatSynergyMath.computeClampedInsulatedLightningDamage(1.5f, 10.0f, 4), 1.0e-5f);
        assertTrue(CombatSynergyMath.isElectricShockDamagePath("minecraft:lightning_bolt"));
        assertTrue(CombatSynergyMath.isElectricShockDamagePath("mod:tesla_shock"));
        assertFalse(CombatSynergyMath.isElectricShockDamagePath("minecraft:fall"));
    }

    @Test
    void bootsShockAbsorbAndHeelsPrecisionCritFormulas() {
        // Boots shock-absorb: -35% fall damage (0.65x) & thump >= 3 blocks
        assertEquals(0.65f, CombatSynergyMath.computeBootsShockAbsorbMultiplier(1.0f, true), 1.0e-5f);
        assertEquals(1.00f, CombatSynergyMath.computeBootsShockAbsorbMultiplier(1.0f, false), 1.0e-5f);
        assertEquals(6.5f, CombatSynergyMath.computeBootsShockAbsorbFallDamage(10.0f, true), 1.0e-5f);
        assertTrue(CombatSynergyMath.shouldPlayBootsLandingThump(3.0, 0.5f, true));
        assertFalse(CombatSynergyMath.shouldPlayBootsLandingThump(2.9, 0.5f, true));
        assertFalse(CombatSynergyMath.shouldPlayBootsLandingThump(5.0, 0.0f, true));
        assertTrue(CombatSynergyMath.computeBootsThumpVolume(10.0)
                > CombatSynergyMath.computeBootsThumpVolume(3.0));

        // Heels precision crit: +15% piercing strike on falling crits
        assertTrue(CombatSynergyMath.isFallingCriticalHit(true, true, 0.0, true));
        assertTrue(CombatSynergyMath.isFallingCriticalHit(true, false, 1.2, false));
        assertFalse(CombatSynergyMath.isFallingCriticalHit(false, true, 2.0, false));
        assertEquals(1.725f, CombatSynergyMath.computeHeelsPrecisionCritMultiplier(1.5f, true, true), 1.0e-5f);
        assertEquals(1.5f, CombatSynergyMath.computeHeelsPiercingBonusDamage(10.0f, true, true), 1.0e-5f);
        assertEquals(11.5f, CombatSynergyMath.computeHeelsPrecisionTotalDamage(10.0f, true, true), 1.0e-5f);
    }

    @Test
    void glossTierCycleMultiDyeBlendingAndCauldronWashRules() {
        // Default 0.92f maps to HIGH_GLOSS so +1 polish yields MIRROR_WET (1.00f) and wraps to MATTE
        assertEquals(GlossTier.HIGH_GLOSS, GlossTier.fromGloss(LatexDyeMath.DEFAULT_LATEX_GLOSS));
        assertEquals(GlossTier.MIRROR_WET, LatexDyeMath.resolveNextGlossTier(0.92f, 1));
        assertEquals(GlossTier.MATTE, LatexDyeMath.resolveNextGlossTier(0.92f, 2));
        assertEquals(GlossTier.GLOSSY, LatexDyeMath.resolveNextGlossTier(0.92f, 3));
        assertEquals(GlossTier.HIGH_GLOSS, GlossTier.fromGloss(Float.NaN));
        assertTrue(LatexDyeMath.isValidPolishAgentCount(1));
        assertTrue(LatexDyeMath.isValidPolishAgentCount(3));
        assertFalse(LatexDyeMath.isValidPolishAgentCount(0));
        assertFalse(LatexDyeMath.isValidPolishAgentCount(4));

        // Wearable / Curios / FBX table sizes
        assertEquals(11, LatexDyeMath.DYEABLE_WEARABLE_IDS.size());
        assertEquals(14, LatexDyeMath.INSULATION_SET_IDS.size());
        assertEquals(10, LatexDyeMath.FBX_3D_WEARABLE_IDS.size());
        assertEquals("head", LatexDyeMath.getCuriosSlotForItemId("latexcraft:gas_mask"));
        assertEquals("necklace", LatexDyeMath.getCuriosSlotForItemId("latex_collar"));
        assertTrue(LatexDyeMath.isPolishAgentId("minecraft:honeycomb"));
        assertTrue(LatexDyeMath.isPolishAgentId("latexcraft:raw_latex_bottle"));

        // Single dye on undyed item produces vibrant target dye hue; zero-intensity black is safe
        int redRgb = LatexDyeMath.getVanillaDyeRgb("red");
        assertEquals(0xFF000000 | redRgb, LatexDyeMath.blendDyeColors(null, redRgb));
        assertEquals(0xFF000000, LatexDyeMath.blendDyeColors(0x000000, 0x000000));
        assertEquals("jet_black", LatexDyeMath.resolveColorNameId(LatexDyeMath.DEFAULT_LATEX_COLOR));
        assertEquals("red", LatexDyeMath.resolveColorNameId(redRgb));

        // Cauldron wash triggers only when color or gloss deviates from defaults
        assertFalse(LatexDyeMath.needsCauldronWash(LatexDyeMath.DEFAULT_LATEX_COLOR, false, 0.92f));
        assertTrue(LatexDyeMath.needsCauldronWash(0xFFFF2244, true, 0.92f));
        assertTrue(LatexDyeMath.needsCauldronWash(LatexDyeMath.DEFAULT_LATEX_COLOR, false, 0.25f));

        // Dark jet-black tooltip RGB is lifted for readability while bright red stays exact
        assertTrue(LatexDyeMath.computeReadableTooltipRgb(LatexDyeMath.DEFAULT_LATEX_COLOR)
                > LatexDyeMath.DEFAULT_LATEX_RGB);
        assertEquals(redRgb, LatexDyeMath.computeReadableTooltipRgb(redRgb));
    }

    @Test
    void fbxClientConfigAndMaterialPolisherPreserveVisorsAndShadowPassSafety() {
        assertEquals(13, LatexClientConfig.PieceKey.all().length);
        assertEquals(LatexClientConfig.PieceKey.TACTICAL_GAS_MASK, LatexClientConfig.PieceKey.parse("latexcraft:tactical_gas_mask"));
        assertEquals(LatexClientConfig.PieceKey.CATSUIT, LatexClientConfig.PieceKey.parse("latex_catsuit_chest"));
        assertEquals(LatexClientConfig.PieceKey.REINFORCED_COLLAR, LatexClientConfig.PieceKey.parse("reinforced_collar"));
        assertNull(LatexClientConfig.PieceKey.parse("unknown_piece"));

        // Safe defaults when unloaded
        assertTrue(LatexClientConfig.enableFbxWearables());
        assertTrue(LatexClientConfig.firstPersonHideHeadWearables());
        assertTrue(LatexClientConfig.irisSafeShadowPass());
        assertEquals(1.0f, LatexClientConfig.glossSpecularBoost(), 1.0e-5f);

        // Per-draw ARGB multiply & default obsidian -> UNTINTED_WHITE
        assertEquals(FbxMaterialPolisher.UNTINTED_WHITE,
                FbxMaterialPolisher.normalizeDrawTintArgb(ModDataComponents.DEFAULT_LATEX_COLOR));
        assertEquals(0xFF804020, FbxMaterialPolisher.multiplyArgb(0xFFFF8040, 0xFF808080));

        // Shadow pass skips specular (effective gloss == 0.0f) and returns dye tint untouched
        assertEquals(0.0f, FbxMaterialPolisher.computeEffectiveGloss(0.95f, 1.5f, true), 1.0e-6f);
        assertTrue(FbxMaterialPolisher.computeEffectiveGloss(0.95f, 1.5f, false) > 1.0f);
        assertEquals(0xFFCC1144, FbxMaterialPolisher.computePolishedTintArgb(0xFFCC1144, 1.0f, 1.5f, true, false));

        // Translucent visor lens part is NEVER tinted by wearable dye
        assertEquals(0x80203040, FbxMaterialPolisher.computePerPartDrawColor(
                0x80203040, true, 0xFFFF0088, 1.0f, 1.5f, false, false));

        // Headless Iris/Oculus guard returns false without throwing and honors test override cleanly
        assertFalse(FbxMaterialPolisher.isIrisOrOculusPresent());
        assertFalse(FbxMaterialPolisher.shouldSkipShadowPass());
        try {
            FbxMaterialPolisher.setOverridesForTesting(Boolean.TRUE, Boolean.TRUE);
            assertTrue(FbxMaterialPolisher.isShaderPackInUse());
            assertTrue(FbxMaterialPolisher.isShadowPassRendering());
            assertTrue(FbxMaterialPolisher.shouldSkipShadowPass());
        } finally {
            FbxMaterialPolisher.setOverridesForTesting(null, null);
        }
        assertFalse(FbxMaterialPolisher.shouldSkipShadowPass());
    }
}
