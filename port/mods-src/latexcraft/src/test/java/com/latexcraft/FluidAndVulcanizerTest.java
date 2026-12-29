package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.fluid.FluidMath;
import com.latexcraft.machine.VulcanizerLogic;
import java.util.Optional;
import org.junit.jupiter.api.Test;

/**
 * Unit tests for Liquid Latex tapping, vat storage clamping (0..4000 mB), viscous motion physics,
 * Vulcanizer recipe resolution &amp; power/output logic, and Industrial Foregoing optional compat
 * guards ({@code c:latex} tag mapping).
 */
class FluidAndVulcanizerTest {

    @Test
    void logTapFillMathAndStageProgression() {
        // Complete drip count and tick remainder
        assertEquals(0, FluidMath.computeTapDripCount(0, 100));
        assertEquals(0, FluidMath.computeTapDripCount(-50, 100));
        assertEquals(0, FluidMath.computeTapDripCount(99, 100));
        assertEquals(1, FluidMath.computeTapDripCount(100, 100));
        assertEquals(3, FluidMath.computeTapDripCount(350, 100));
        assertEquals(50, FluidMath.computeTapRemainderTicks(350, 100));
        assertEquals(0, FluidMath.computeTapRemainderTicks(-10, 100));

        // Guard against 0 or negative drip interval (clamped to MIN_TAP_INTERVAL_TICKS=1)
        assertEquals(10, FluidMath.computeTapDripCount(10, 0));
        assertEquals(10, FluidMath.computeTapDripCount(10, -5));

        // Total mB production over elapsed ticks
        assertEquals(150, FluidMath.computeTapProductionMb(350, 100, 50));
        assertEquals(0, FluidMath.computeTapProductionMb(350, 100, 0));
        assertEquals(0, FluidMath.computeTapProductionMb(350, 100, -25));

        // Tap internal buffer accumulation clamps to [0, 250]
        assertEquals(50, FluidMath.computeTapAccumulation(0, 50, FluidMath.TAP_INTERNAL_BUFFER_MB));
        assertEquals(250, FluidMath.computeTapAccumulation(220, 50, FluidMath.TAP_INTERNAL_BUFFER_MB));
        assertEquals(100, FluidMath.computeTapAccumulation(100, -10, FluidMath.TAP_INTERNAL_BUFFER_MB));

        // Visual fill stage maps 0..3 cleanly
        assertEquals(0, FluidMath.computeTapFillStage(0, 250));
        assertEquals(1, FluidMath.computeTapFillStage(50, 250));
        assertEquals(2, FluidMath.computeTapFillStage(150, 250));
        assertEquals(3, FluidMath.computeTapFillStage(250, 250));
        assertEquals(3, FluidMath.computeTapFillStage(300, 250));

        // Corrupt NBT tick-counter clamping guards against overflow/bursts
        assertEquals(0, FluidMath.clampTapTickCounter(-50, 100));
        assertEquals(42, FluidMath.clampTapTickCounter(42, 100));
        assertEquals(100, FluidMath.clampTapTickCounter(Integer.MAX_VALUE, 100));
        assertEquals(1, FluidMath.clampTapTickCounter(999, 0));
    }

    @Test
    void vatCapacityClampingAndBottleBucketIoInvariants() {
        assertEquals(4000, FluidMath.DEFAULT_VAT_CAPACITY_MB);
        assertEquals(250, FluidMath.BOTTLE_VOLUME_MB);
        assertEquals(1000, FluidMath.BUCKET_VOLUME_MB);

        // Strict clamping to [0..4000 mB]
        assertEquals(0, FluidMath.clampVatAmount(-500));
        assertEquals(0, FluidMath.clampVatAmount(0));
        assertEquals(1750, FluidMath.clampVatAmount(1750));
        assertEquals(4000, FluidMath.clampVatAmount(4000));
        assertEquals(4000, FluidMath.clampVatAmount(99999));
        assertEquals(0, FluidMath.clampVatAmount(500, -10));

        // Overflow-safe fill/drain delta clamping
        assertEquals(4000, FluidMath.computeVatFill(3500, 1000, 4000));
        assertEquals(4000, FluidMath.computeVatFill(3500, Integer.MAX_VALUE, 4000));
        assertEquals(0, FluidMath.computeVatFill(250, -1000, 4000));
        assertEquals(0, FluidMath.computeVatFill(250, Integer.MIN_VALUE, 4000));

        // Accepted insert and extracted amounts
        assertEquals(500, FluidMath.computeAcceptedInsert(3500, 1000, 4000));
        assertEquals(0, FluidMath.computeAcceptedInsert(4000, 1000, 4000));
        assertEquals(0, FluidMath.computeAcceptedInsert(1000, -100, 4000));
        assertEquals(250, FluidMath.computeExtractedAmount(250, 1000));
        assertEquals(0, FluidMath.computeExtractedAmount(0, 250));

        // Bottle/bucket predicates
        assertFalse(FluidMath.canFillBottle(249));
        assertTrue(FluidMath.canFillBottle(250));
        assertFalse(FluidMath.canFillBucket(999));
        assertTrue(FluidMath.canFillBucket(1000));
        assertTrue(FluidMath.canAcceptBottle(3750, 4000));
        assertFalse(FluidMath.canAcceptBottle(3751, 4000));
        assertTrue(FluidMath.canAcceptBucket(3000, 4000));
        assertFalse(FluidMath.canAcceptBucket(3001, 4000));

        // Vat fill stage (0..4) & comparator output (0..15)
        assertEquals(0, FluidMath.computeVatFillStage(0, 4000));
        assertEquals(1, FluidMath.computeVatFillStage(500, 4000));
        assertEquals(3, FluidMath.computeVatFillStage(3999, 4000));
        assertEquals(4, FluidMath.computeVatFillStage(4000, 4000));
        assertEquals(0, FluidMath.computeComparatorSignal(0, 4000));
        assertEquals(1, FluidMath.computeComparatorSignal(1, 4000));
        assertEquals(15, FluidMath.computeComparatorSignal(4000, 4000));

        // Throttled vat sync gate prevents BE packet spam while catching threshold crossings
        assertFalse(FluidMath.shouldSyncVat(500, 550, 4000, false, 5L));
        assertTrue(FluidMath.shouldSyncVat(500, 550, 4000, true, 1L));
        assertTrue(FluidMath.shouldSyncVat(500, 750, 4000, false, 1L));
        assertTrue(FluidMath.shouldSyncVat(500, 550, 4000, false, 20L));
        assertTrue(FluidMath.shouldSyncVat(200, 250, 4000, false, 1L));
        assertTrue(FluidMath.shouldSyncVat(950, 1000, 4000, false, 1L));
        assertTrue(FluidMath.shouldSyncVat(3950, 4000, 4000, false, 1L));
    }

    @Test
    void liquidLatexViscousMotionIsDampedBuoyantAndFinite() {
        double[] neutral = FluidMath.computeViscousMotion(1.0, 0.0, -1.0, 0.08, false, false);
        assertTrue(Math.abs(neutral[0]) < 1.0 && neutral[0] > 0.0);
        assertTrue(Math.abs(neutral[2]) < 1.0 && neutral[2] < 0.0);
        assertTrue(neutral[1] >= -0.18 && neutral[1] <= 0.22);

        double[] jumping = FluidMath.computeViscousMotion(0.0, 0.0, 0.0, 0.08, true, false);
        double[] sneaking = FluidMath.computeViscousMotion(0.0, 0.0, 0.0, 0.08, false, true);
        assertTrue(jumping[1] > neutral[1], "Jumping in liquid latex must rise faster than neutral");
        assertTrue(sneaking[1] < neutral[1], "Sneaking in liquid latex must sink faster than neutral");

        // Non-finite velocities produce finite damped output
        double[] nanSafe = FluidMath.computeViscousMotion(Double.NaN, Double.POSITIVE_INFINITY, Double.NEGATIVE_INFINITY, Double.NaN, false, false);
        for (double v : nanSafe) {
            assertTrue(Double.isFinite(v));
        }
    }

    @Test
    void vulcanizerResolvesStandaloneFluidBottleSolidAndIfRecipes() {
        assertFalse(VulcanizerLogic.getBuiltinRecipes().isEmpty());

        // 1) Fluid-only curing -> latex_sheet x2 (250 mB)
        Optional<VulcanizerLogic.RecipeSpec> fluidSheet =
                VulcanizerLogic.resolveBuiltinRecipe(null, null, 250, false);
        assertTrue(fluidSheet.isPresent());
        assertEquals(ModIds.full(ModIds.LATEX_SHEET), fluidSheet.get().outputId());
        assertEquals(2, fluidSheet.get().outputCount());
        assertEquals(250, fluidSheet.get().fluidCostMb());

        // Insufficient fluid (<250 mB) does not match
        assertTrue(VulcanizerLogic.resolveBuiltinRecipe(null, null, 249, false).isEmpty());

        // 2) Fluid + iron ingot -> rubber_steel_ingot (500 mB)
        Optional<VulcanizerLogic.RecipeSpec> fluidSteel =
                VulcanizerLogic.resolveBuiltinRecipe(null, "minecraft:iron_ingot", 500, false);
        assertTrue(fluidSteel.isPresent());
        assertEquals(ModIds.full(ModIds.RUBBER_STEEL_INGOT), fluidSteel.get().outputId());

        // 3) Fluid + charcoal -> vulcanized_rubber x2 (500 mB)
        Optional<VulcanizerLogic.RecipeSpec> fluidRubber =
                VulcanizerLogic.resolveBuiltinRecipe(null, "minecraft:charcoal", 500, false);
        assertTrue(fluidRubber.isPresent());
        assertEquals(ModIds.full(ModIds.VULCANIZED_RUBBER), fluidRubber.get().outputId());
        assertEquals(2, fluidRubber.get().outputCount());

        // 4) Fluid + slime_ball -> latex_goo_ball x2 (500 mB)
        Optional<VulcanizerLogic.RecipeSpec> fluidGoo =
                VulcanizerLogic.resolveBuiltinRecipe(null, "minecraft:slime_ball", 500, false);
        assertTrue(fluidGoo.isPresent());
        assertEquals(ModIds.full(ModIds.LATEX_GOO_BALL), fluidGoo.get().outputId());

        // 5) Standalone bottle workflows (0 fluid needed in tank)
        Optional<VulcanizerLogic.RecipeSpec> bottleSheet =
                VulcanizerLogic.resolveBuiltinRecipe(ModIds.full(ModIds.RAW_LATEX_BOTTLE), null, 0, false);
        assertTrue(bottleSheet.isPresent());
        assertEquals(ModIds.full(ModIds.LATEX_SHEET), bottleSheet.get().outputId());

        Optional<VulcanizerLogic.RecipeSpec> bottleSteel =
                VulcanizerLogic.resolveBuiltinRecipe(
                        ModIds.full(ModIds.RAW_LATEX_BOTTLE), "minecraft:iron_ingot", 0, false);
        assertTrue(bottleSteel.isPresent());
        assertEquals(ModIds.full(ModIds.RUBBER_STEEL_INGOT), bottleSteel.get().outputId());

        // 6) Solid upgrade chains (sheet -> rubber -> rubber_steel_ingot)
        Optional<VulcanizerLogic.RecipeSpec> sheetToRubber =
                VulcanizerLogic.resolveBuiltinRecipe(
                        ModIds.full(ModIds.LATEX_SHEET), "minecraft:coal", 0, false);
        assertTrue(sheetToRubber.isPresent());
        assertEquals(ModIds.full(ModIds.VULCANIZED_RUBBER), sheetToRubber.get().outputId());

        Optional<VulcanizerLogic.RecipeSpec> rubberToSteel =
                VulcanizerLogic.resolveBuiltinRecipe(
                        ModIds.full(ModIds.VULCANIZED_RUBBER), "minecraft:iron_ingot", 0, false);
        assertTrue(rubberToSteel.isPresent());
        assertEquals(ModIds.full(ModIds.RUBBER_STEEL_INGOT), rubberToSteel.get().outputId());

        // 7) IF compat recipes blocked when IF compat disabled, unlocked when enabled
        assertTrue(VulcanizerLogic.resolveBuiltinRecipe(
                IndustrialForegoingCompat.IF_DRY_RUBBER_NAME, null, 0, false).isEmpty());
        Optional<VulcanizerLogic.RecipeSpec> ifDryRubber = VulcanizerLogic.resolveBuiltinRecipe(
                IndustrialForegoingCompat.IF_DRY_RUBBER_NAME, null, 0, true);
        assertTrue(ifDryRubber.isPresent());
        assertEquals(ModIds.full(ModIds.LATEX_SHEET), ifDryRubber.get().outputId());

        assertTrue(VulcanizerLogic.resolveBuiltinRecipe(
                IndustrialForegoingCompat.IF_PLASTIC_NAME, "minecraft:charcoal", 0, false).isEmpty());
        Optional<VulcanizerLogic.RecipeSpec> ifPlastic = VulcanizerLogic.resolveBuiltinRecipe(
                IndustrialForegoingCompat.IF_PLASTIC_NAME, "minecraft:charcoal", 0, true);
        assertTrue(ifPlastic.isPresent());
        assertEquals(ModIds.full(ModIds.VULCANIZED_RUBBER), ifPlastic.get().outputId());
    }

    @Test
    void vulcanizerClampingPowerAndOutputAcceptance() {
        assertEquals(4000, VulcanizerLogic.TANK_CAPACITY_MB);
        assertEquals(0, VulcanizerLogic.clampFluid(-10, 4000));
        assertEquals(4000, VulcanizerLogic.clampFluid(5000, 4000));
        assertEquals(0, VulcanizerLogic.clampEnergy(-100, 20000));
        assertEquals(20000, VulcanizerLogic.clampEnergy(99999, 20000));

        assertEquals(0.0F, VulcanizerLogic.computeProgressRatio(0, 200), 1.0e-6F);
        assertEquals(0.5F, VulcanizerLogic.computeProgressRatio(100, 200), 1.0e-6F);
        assertEquals(1.0F, VulcanizerLogic.computeProgressRatio(300, 200), 1.0e-6F);

        assertEquals(0, VulcanizerLogic.computeScaledPixels(0, 4000, 52));
        assertEquals(52, VulcanizerLogic.computeScaledPixels(4000, 4000, 52));
        assertTrue(VulcanizerLogic.computeScaledPixels(1, 4000, 52) >= 1);

        // Output stacking rules
        assertTrue(VulcanizerLogic.canAcceptOutput(null, 0, 64, "latexcraft:latex_sheet", 2));
        assertTrue(VulcanizerLogic.canAcceptOutput("latexcraft:latex_sheet", 62, 64, "latexcraft:latex_sheet", 2));
        assertFalse(VulcanizerLogic.canAcceptOutput("latexcraft:latex_sheet", 63, 64, "latexcraft:latex_sheet", 2));
        assertFalse(VulcanizerLogic.canAcceptOutput("latexcraft:vulcanized_rubber", 1, 64, "latexcraft:latex_sheet", 2));

        // Optional FE consumption only triggers when furnace burnTime == 0 and enough FE stored
        assertTrue(VulcanizerLogic.shouldConsumeFe(0, 20, 20));
        assertFalse(VulcanizerLogic.shouldConsumeFe(10, 1000, 20));
        assertFalse(VulcanizerLogic.shouldConsumeFe(0, 19, 20));
        assertFalse(VulcanizerLogic.shouldConsumeFe(0, 1000, 0));

        assertEquals(ModConfig.DEFAULT_VULCANIZER_BASE_TICKS, VulcanizerLogic.computeEffectiveCookTime(0));
        assertEquals(120, VulcanizerLogic.computeEffectiveCookTime(120));
        assertEquals(32767, VulcanizerLogic.computeEffectiveCookTime(999_999));

        // 16-bit ContainerData clamping and NaN/Inf experience sanitization
        assertEquals(VulcanizerLogic.DEFAULT_COOK_TIME, VulcanizerLogic.clampCookTime(0));
        assertEquals(32767, VulcanizerLogic.clampCookTime(Integer.MAX_VALUE));
        assertEquals(0, VulcanizerLogic.clampProgress(-10, 200));
        assertEquals(200, VulcanizerLogic.clampProgress(500, 200));
        assertEquals(0, VulcanizerLogic.clampBurnTime(-5));
        assertEquals(32767, VulcanizerLogic.clampBurnTime(100_000));
        assertEquals(200, VulcanizerLogic.clampBurnDuration(50, 200));
        assertEquals(0.0F, VulcanizerLogic.sanitizeExperience(Float.NaN), 1.0e-6F);
        assertEquals(0.0F, VulcanizerLogic.sanitizeExperience(Float.POSITIVE_INFINITY), 1.0e-6F);
        assertEquals(0.0F, VulcanizerLogic.sanitizeExperience(-2.5F), 1.0e-6F);
        assertEquals(0.75F, VulcanizerLogic.sanitizeExperience(0.75F), 1.0e-6F);
    }

    @Test
    void industrialForegoingOptionalCompatGuardAndCLatexTagMapping() {
        // Canonical c:latex tag mapping
        assertEquals("c:latex", IndustrialForegoingCompat.LATEX_FLUID_TAG_NAME);
        assertEquals("c", IndustrialForegoingCompat.latexFluidTag().location().getNamespace());
        assertEquals("latex", IndustrialForegoingCompat.latexFluidTag().location().getPath());
        assertEquals("industrialforegoing:latex", IndustrialForegoingCompat.IF_LATEX_FLUID_NAME);

        // Enablement guard requires BOTH modLoaded and configEnabled
        assertTrue(IndustrialForegoingCompat.isEnabled(true, true));
        assertFalse(IndustrialForegoingCompat.isEnabled(true, false));
        assertFalse(IndustrialForegoingCompat.isEnabled(false, true));
        assertFalse(IndustrialForegoingCompat.isEnabled(false, false));

        // Headless test environment (no FML ModList) must safely return false without throwing
        assertFalse(IndustrialForegoingCompat.isModPresent());
        assertFalse(IndustrialForegoingCompat.isLoaded());

        // Own liquid_latex always accepted; IF latex accepted ONLY when ifCompatEnabled=true
        assertTrue(IndustrialForegoingCompat.isAcceptedLatexFluidId("latexcraft:liquid_latex", false));
        assertTrue(IndustrialForegoingCompat.isAcceptedLatexFluidId("latexcraft:liquid_latex_flowing", false));
        assertFalse(IndustrialForegoingCompat.isAcceptedLatexFluidId("industrialforegoing:latex", false));
        assertTrue(IndustrialForegoingCompat.isAcceptedLatexFluidId("industrialforegoing:latex", true));
        assertFalse(IndustrialForegoingCompat.isAcceptedLatexFluidId("minecraft:water", true));
        assertFalse(IndustrialForegoingCompat.isAcceptedLatexFluidId((String) null, true));

        // IF item & bucket matching + fluid contribution mB
        assertFalse(IndustrialForegoingCompat.isIfRubberOrPlasticId("industrialforegoing:dryrubber", false));
        assertTrue(IndustrialForegoingCompat.isIfRubberOrPlasticId("industrialforegoing:dryrubber", true));
        assertTrue(IndustrialForegoingCompat.isIfRubberOrPlasticId("industrialforegoing:plastic", true));
        assertFalse(IndustrialForegoingCompat.isIfLatexBucketId("industrialforegoing:latex_bucket", false));
        assertTrue(IndustrialForegoingCompat.isIfLatexBucketId("industrialforegoing:latex_bucket", true));

        assertEquals(250, IndustrialForegoingCompat.getFluidContributionMb("latexcraft:raw_latex_bottle", false));
        assertEquals(1000, IndustrialForegoingCompat.getFluidContributionMb("latexcraft:liquid_latex_bucket", false));
        assertEquals(0, IndustrialForegoingCompat.getFluidContributionMb("industrialforegoing:latex_bucket", false));
        assertEquals(1000, IndustrialForegoingCompat.getFluidContributionMb("industrialforegoing:latex_bucket", true));

        // Shift-click preferred input routing respects IF compat flag
        assertTrue(VulcanizerLogic.isPreferredLatexInputId("latexcraft:raw_latex_bottle", false));
        assertFalse(VulcanizerLogic.isPreferredLatexInputId("industrialforegoing:dryrubber", false));
        assertTrue(VulcanizerLogic.isPreferredLatexInputId("industrialforegoing:dryrubber", true));
    }
}
