package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.block.BlockTrapMath;
import com.latexcraft.block.GooImmunityHelper;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.junit.jupiter.api.Test;

/**
 * Unit tests for LatexCraft blocks and traps:
 * BounceRubberBlock rebound velocity & zero fall damage, PaddedLatexBlock cushioning,
 * LatexGooTrapBlock snare damping vs immune footwear, PressureGooMineBlock 3x3 splat coordinates,
 * SolidGooBlock sink factor & jump escape, and TetherPostBlock anchor coordinates.
 */
class BlocksAndTrapsTest {

    @Test
    void blockSuiteIdsCoverAll17NonMachineBlocksWithoutDuplicates() {
        assertEquals(17, BlockTrapMath.BLOCK_SUITE_IDS.size());
        Set<String> unique = new HashSet<>(BlockTrapMath.BLOCK_SUITE_IDS);
        assertEquals(17, unique.size());
        assertFalse(unique.contains(ModIds.LATEX_TAP));
        assertFalse(unique.contains(ModIds.LATEX_VAT));
        assertFalse(unique.contains(ModIds.VULCANIZER));
        assertTrue(ModIds.BLOCK_IDS.containsAll(unique));
    }

    @Test
    void bounceRubberReboundVelocityAndZeroFallDamage() {
        // Fall damage on BounceRubberBlock is strictly zero for any drop height
        assertEquals(0.0, BlockTrapMath.computeBounceFallDamage(0.0));
        assertEquals(0.0, BlockTrapMath.computeBounceFallDamage(12.5));
        assertEquals(0.0, BlockTrapMath.computeBounceFallDamage(500.0));
        assertEquals(0.0F, BlockTrapMath.BOUNCE_FALL_DAMAGE_MULTIPLIER);

        // Super-elastic upward rebound when not sneaking
        double normalRebound = BlockTrapMath.computeBounceReboundVelocity(1.0, false);
        assertEquals(BlockTrapMath.BOUNCE_RESTITUTION, normalRebound, 1.0e-6);
        assertTrue(normalRebound > 1.0, "Super-elastic rubber must rebound above 1.0x impact");

        // Small non-negligible impact still gets minimum rebound velocity
        assertEquals(BlockTrapMath.MIN_REBOUND_VELOCITY,
                BlockTrapMath.computeBounceReboundVelocity(0.10, false), 1.0e-6);

        // Extreme impact caps cleanly at MAX_REBOUND_VELOCITY
        assertEquals(BlockTrapMath.MAX_REBOUND_VELOCITY,
                BlockTrapMath.computeBounceReboundVelocity(10.0, false), 1.0e-6);

        // Sneaking or negligible/NaN impact cancels bounce cleanly
        assertEquals(0.0, BlockTrapMath.computeBounceReboundVelocity(1.5, true));
        assertEquals(0.0, BlockTrapMath.computeBounceReboundVelocity(0.02, false));
        assertEquals(0.0, BlockTrapMath.computeBounceReboundVelocity(Double.NaN, false));
    }

    @Test
    void paddedLatexCushionAbsorbsEightyPercentFallDamage() {
        assertEquals(0.8F, BlockTrapMath.PADDED_FALL_DAMAGE_ABSORPTION, 1.0e-6F);
        assertEquals(2.0, BlockTrapMath.computeCushionedFallDamage(10.0), 1.0e-6);
        assertEquals(0.0, BlockTrapMath.computeCushionedFallDamage(0.0));
        assertEquals(0.0, BlockTrapMath.computeCushionedFallDamage(-4.0));
        assertEquals(0.0, BlockTrapMath.computeCushionedFallDamage(Double.NaN));
    }

    @Test
    void gooTrapSnareDampingVsImmuneFootwear() {
        // Non-immune entities receive strong horizontal/vertical snare damping and effects
        assertEquals(0.25, BlockTrapMath.getGooHorizontalDamping(false), 1.0e-6);
        assertEquals(0.55, BlockTrapMath.getGooVerticalDamping(false), 1.0e-6);
        assertEquals(0.25, BlockTrapMath.applyGooSnareVelocity(1.0, false), 1.0e-6);
        assertTrue(BlockTrapMath.shouldApplyGooSnareEffects(false));

        // Immune footwear completely bypasses snare damping and status effects
        assertEquals(1.0, BlockTrapMath.getGooHorizontalDamping(true), 1.0e-6);
        assertEquals(1.0, BlockTrapMath.getGooVerticalDamping(true), 1.0e-6);
        assertEquals(1.0, BlockTrapMath.applyGooSnareVelocity(1.0, true), 1.0e-6);
        assertFalse(BlockTrapMath.shouldApplyGooSnareEffects(true));

        // Canonical footwear immunity ID matching
        assertEquals(Set.of(ModIds.LATEX_BOOTS, ModIds.LATEX_HEELS, ModIds.RUBBER_STEEL_BOOTS),
                GooImmunityHelper.IMMUNE_FOOTWEAR_PATHS);
        assertTrue(GooImmunityHelper.isImmuneFootwearId("latex_boots"));
        assertTrue(GooImmunityHelper.isImmuneFootwearId("latexcraft:latex_heels"));
        assertTrue(GooImmunityHelper.isImmuneFootwearId("latexcraft:rubber_steel_boots"));
        assertFalse(GooImmunityHelper.isImmuneFootwearId("minecraft:diamond_boots"));
        assertFalse(GooImmunityHelper.isImmuneFootwearId("other:latex_boots"));
        assertFalse(GooImmunityHelper.isImmuneFootwearId("latex_gloves"));
        assertFalse(GooImmunityHelper.isImmuneFootwearId(null));
        assertFalse(GooImmunityHelper.isImmuneFootwearId(""));
    }

    @Test
    void pressureGooMineProducesExact3x3CoordinatesAndRespectsSneakTrigger() {
        List<int[]> offsets = BlockTrapMath.getPressureMineSplatOffsets();
        assertEquals(9, offsets.size(), "3x3 pressure mine splat must have exactly 9 cells");

        Set<String> offsetKeys = new HashSet<>();
        for (int[] off : offsets) {
            assertEquals(2, off.length);
            assertTrue(off[0] >= -1 && off[0] <= 1);
            assertTrue(off[1] >= -1 && off[1] <= 1);
            assertTrue(offsetKeys.add(off[0] + "," + off[1]), "Duplicate 3x3 offset");
        }
        assertEquals(9, offsetKeys.size());

        List<int[]> coords = BlockTrapMath.getPressureMineSplatCoordinates(10, 64, -5);
        assertEquals(9, coords.size());
        Set<String> worldKeys = new HashSet<>();
        for (int[] c : coords) {
            assertEquals(3, c.length);
            assertTrue(c[0] >= 9 && c[0] <= 11);
            assertEquals(64, c[1], "All 3x3 splat cells must lie on mine Y plane");
            assertTrue(c[2] >= -6 && c[2] <= -4);
            worldKeys.add(c[0] + "," + c[1] + "," + c[2]);
        }
        assertEquals(9, worldKeys.size());
        assertTrue(worldKeys.contains("10,64,-5"), "Center cell must be included");
        assertTrue(worldKeys.contains("9,64,-6"), "Min corner must be included");
        assertTrue(worldKeys.contains("11,64,-4"), "Max corner must be included");

        // Trigger gating: only non-sneaking living entities detonate
        assertTrue(BlockTrapMath.shouldPressureMineTrigger(true, false));
        assertFalse(BlockTrapMath.shouldPressureMineTrigger(true, true));
        assertFalse(BlockTrapMath.shouldPressureMineTrigger(false, false));
        assertFalse(BlockTrapMath.shouldPressureMineTrigger(false, true));
    }

    @Test
    void solidGooSinkFactorImmunityAndJumpEscape() {
        // Non-immune sink factors
        assertEquals(0.35, BlockTrapMath.getSolidGooHorizontalFactor(false), 1.0e-6);
        assertEquals(0.25, BlockTrapMath.getSolidGooVerticalFactor(false), 1.0e-6);
        assertEquals(1.0, BlockTrapMath.getSolidGooHorizontalFactor(true), 1.0e-6);
        assertEquals(1.0, BlockTrapMath.getSolidGooVerticalFactor(true), 1.0e-6);

        // Immune footwear walks on top unless descending intentionally
        assertTrue(BlockTrapMath.canWalkOnSolidGoo(true, false));
        assertFalse(BlockTrapMath.canWalkOnSolidGoo(true, true));
        assertFalse(BlockTrapMath.canWalkOnSolidGoo(false, false));

        // Non-immune stationary entity sinks downward clamped between MAX_SINK_SPEED and DOWNWARD_PULL
        double sinkVy = BlockTrapMath.computeSolidGooVerticalVelocity(0.0, false, false);
        assertEquals(BlockTrapMath.SOLID_GOO_DOWNWARD_PULL, sinkVy, 1.0e-6);
        assertTrue(sinkVy < 0.0);

        double fastFallVy = BlockTrapMath.computeSolidGooVerticalVelocity(-2.0, false, false);
        assertEquals(BlockTrapMath.SOLID_GOO_MAX_SINK_SPEED, fastFallVy, 1.0e-6);

        // Jumping provides upward escape boost; immune preserves current velocity untouched
        double jumpVy = BlockTrapMath.computeSolidGooVerticalVelocity(-0.05, false, true);
        assertEquals(BlockTrapMath.SOLID_GOO_JUMP_ESCAPE_BOOST_Y, jumpVy, 1.0e-6);
        assertEquals(-0.42, BlockTrapMath.computeSolidGooVerticalVelocity(-0.42, true, false), 1.0e-6);
    }

    @Test
    void tetherPostAnchorCoordinatesCenterOnTopDRing() {
        double[] anchor = BlockTrapMath.getTetherAnchorCoordinates(12, 70, -8);
        assertArrayEquals(new double[]{12.5, 70.90625, -7.5}, anchor, 1.0e-6);
    }
}
