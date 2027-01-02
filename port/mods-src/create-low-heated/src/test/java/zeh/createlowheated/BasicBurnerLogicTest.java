package zeh.createlowheated;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.simibubi.create.content.kinetics.mechanicalArm.AllArmInteractionPointTypes;
import com.simibubi.create.content.kinetics.mechanicalArm.ArmInteractionPoint;
import net.minecraft.core.BlockPos;
import net.minecraft.world.phys.Vec3;
import org.junit.jupiter.api.Test;

class BasicBurnerLogicTest {
    @Test
    void starterActionDistinguishesDamageableToolsFromConsumableFireCharge() {
        assertEquals(BurnerLogic.StarterAction.DAMAGE_FLINT_AND_STEEL, BurnerLogic.starterAction(true));
        assertEquals(BurnerLogic.StarterAction.CONSUME_FIRE_CHARGE, BurnerLogic.starterAction(false));
    }

    @Test
    void inventoryExtractionBlocksUnburnedFuelButAllowsEmptyBucketRemainder() {
        assertTrue(BurnerLogic.shouldBlockExtraction(true, true));
        assertTrue(BurnerLogic.shouldBlockExtraction(true, false));
        assertTrue(BurnerLogic.shouldBlockExtraction(false, true));
        // Only non-fuel remainders (e.g. empty bucket) may be extracted by hoppers/funnels.
        assertFalse(BurnerLogic.shouldBlockExtraction(false, false));
    }

    @Test
    void mechanicalArmPointIsDepositOnly() {
        BasicBurnerArmPoint type = new BasicBurnerArmPoint();
        ArmInteractionPoint point = type.createPoint(null, BlockPos.ZERO, null);
        assertInstanceOf(AllArmInteractionPointTypes.DepositOnlyArmInteractionPoint.class, point);
        point.cycleMode();
        assertEquals(0, point.getSlotCount(null));
    }

    @Test
    void remainderDropPosAvoidsBasinAboveAndPrefersOpenHorizontalSide() {
        BlockPos burnerPos = new BlockPos(10, 64, 20);

        // North is blocked, east is open -> must drop at east neighbor center, never y+1.
        BlockPos east = burnerPos.east();
        Vec3 openSide = BurnerLogic.remainderDropPos(burnerPos, pos -> pos.equals(east));
        assertEquals(Vec3.atCenterOf(east), openSide);
        assertEquals(burnerPos.getY() + 0.5, openSide.y);

        // All four horizontal neighbors blocked -> falls back to burner center, still never y+1 inside Basin/Boiler.
        Vec3 boxedIn = BurnerLogic.remainderDropPos(burnerPos, pos -> false);
        assertEquals(Vec3.atCenterOf(burnerPos), boxedIn);
        assertEquals(burnerPos.getY() + 0.5, boxedIn.y);
    }

    @Test
    void canAddFuelAllowsEmptyAndNonFuelRemainderSwapAndRejectsFullOrMismatched() {
        // Empty burner accepts any non-empty fuel.
        assertTrue(BurnerLogic.canAddFuel(true, false, false, 0, 64, false));
        // Non-fuel remainder (empty bucket) in slot 0 can be swapped out for new fuel.
        assertTrue(BurnerLogic.canAddFuel(false, false, false, 1, 1, false));
        // Matching partial fuel stack can top up.
        assertTrue(BurnerLogic.canAddFuel(false, true, true, 32, 64, false));
        // Full stack returns false so useItemOn returns PASS.
        assertFalse(BurnerLogic.canAddFuel(false, true, true, 64, 64, false));
        // Full unstackable fuel (e.g. Lava Bucket) returns false.
        assertFalse(BurnerLogic.canAddFuel(false, true, true, 1, 1, false));
        // Different fuel type returns false.
        assertFalse(BurnerLogic.canAddFuel(false, true, false, 16, 64, false));
        // Empty incoming stack always returns false.
        assertFalse(BurnerLogic.canAddFuel(true, false, false, 0, 64, true));
    }

    @Test
    void computeMovedCountAndRedstoneSignalHandleAllBoundaryCases() {
        assertEquals(16, BurnerLogic.computeMovedCount(0, 16, 64));
        assertEquals(10, BurnerLogic.computeMovedCount(54, 32, 64));
        assertEquals(0, BurnerLogic.computeMovedCount(64, 16, 64));
        assertEquals(1, BurnerLogic.computeMovedCount(0, 1, 1));
        assertEquals(0, BurnerLogic.computeMovedCount(1, 1, 1));
        assertEquals(0, BurnerLogic.computeMovedCount(0, 0, 64));

        assertEquals(0, BurnerLogic.redstoneSignal(0, 64));
        assertEquals(1, BurnerLogic.redstoneSignal(1, 64));
        assertEquals(8, BurnerLogic.redstoneSignal(32, 64));
        assertEquals(15, BurnerLogic.redstoneSignal(64, 64));
        // Unstackable fuel such as a Lava Bucket (1/1) emits full comparator signal 15.
        assertEquals(15, BurnerLogic.redstoneSignal(1, 1));
        assertEquals(15, BurnerLogic.redstoneSignal(99, 64));
    }

    @Test
    void goggleTooltipDoesNotClaimHeatedWhenBlockIsUnlit() {
        assertTrue(BurnerLogic.isHeatedForTooltip(true, true));
        assertFalse(BurnerLogic.isHeatedForTooltip(false, true));
        assertFalse(BurnerLogic.isHeatedForTooltip(true, false));
        assertFalse(BurnerLogic.isHeatedForTooltip(false, false));
    }
}
