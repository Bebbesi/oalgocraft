package com.oalgocraft.mind.autonomy;

import com.oalgocraft.mind.autonomy.SafeMinerTask.BlockClassifier;
import com.oalgocraft.mind.autonomy.SafeMinerTask.HazardReason;
import com.oalgocraft.mind.autonomy.SafeMinerTask.HazardReport;
import com.oalgocraft.mind.autonomy.SafeMinerTask.LongRingQueue;
import com.oalgocraft.mind.autonomy.SafeMinerTask.LookaheadReport;
import com.oalgocraft.mind.autonomy.SafeMinerTask.PackedPosSet;
import com.oalgocraft.mind.autonomy.SafeMinerTask.ToolCategory;
import com.oalgocraft.mind.autonomy.SafeMinerTask.ToolEnchantPreference;
import java.lang.management.ManagementFactory;
import java.util.HashSet;
import java.util.List;
import java.util.NoSuchElementException;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

/**
 * Unit &amp; zero-GC allocation tests for Wave 15 Track 6 ({@link SafeMinerTask}):
 * packed-long vein-grouping BFS + primitive ring queue, instant lava/gravel/void lookahead,
 * dark-tunnel automatic torch placement policy, and smart Fortune/Silk/durability tool selection.
 */
class SafeMinerTaskOptTest {

    // ------------------------------------------------------------------
    // 1. Primitive Ring Queue & Generation-Stamped PackedPosSet
    // ------------------------------------------------------------------

    @Test
    void longRingQueueHandlesWrapAroundGrowthAndClear() {
        LongRingQueue q = new LongRingQueue(16);
        assertTrue(q.isEmpty());
        assertThrows(NoSuchElementException.class, q::poll);

        // Advance head/tail past wrap-around before forcing growth
        for (int i = 0; i < 12; i++) {
            q.push(SafeMinerTask.packPos(i, 64, -i));
        }
        for (int i = 0; i < 10; i++) {
            long p = q.poll();
            assertEquals(i, SafeMinerTask.unpackX(p));
            assertEquals(64, SafeMinerTask.unpackY(p));
            assertEquals(-i, SafeMinerTask.unpackZ(p));
        }
        assertEquals(2, q.size());

        // Now head=10, tail=12; push 40 more entries to wrap AND grow twice while wrapped
        for (int i = 12; i < 52; i++) {
            q.push(SafeMinerTask.packPos(i, -32 + (i % 16), i * 2));
        }
        assertEquals(42, q.size());
        assertTrue(q.capacity() >= 64);

        for (int i = 10; i < 52; i++) {
            long p = q.poll();
            assertEquals(i, SafeMinerTask.unpackX(p));
            if (i < 12) {
                assertEquals(64, SafeMinerTask.unpackY(p));
                assertEquals(-i, SafeMinerTask.unpackZ(p));
            } else {
                assertEquals(-32 + (i % 16), SafeMinerTask.unpackY(p));
                assertEquals(i * 2, SafeMinerTask.unpackZ(p));
            }
        }
        assertTrue(q.isEmpty());

        q.push(SafeMinerTask.packPos(0, 0, 0));
        q.clear();
        assertTrue(q.isEmpty());
        assertEquals(0, q.size());
    }

    @Test
    void packedPosSetHandlesZeroOriginNegativesClearAndRehash() {
        PackedPosSet set = new PackedPosSet(16);
        long origin = SafeMinerTask.packPos(0, 0, 0);
        assertEquals(0L, origin, "BlockPos.asLong(0,0,0) must be 0L to exercise sentinel safety");

        assertTrue(set.add(origin));
        assertFalse(set.add(origin));
        assertTrue(set.contains(origin));

        long neg = SafeMinerTask.packPos(-123456, -64, -654321);
        assertTrue(set.add(neg));
        assertTrue(set.contains(neg));
        assertEquals(2, set.size());

        // O(1) generation-stamped clear must cleanly drop 0L and negative keys
        set.clear();
        assertEquals(0, set.size());
        assertFalse(set.contains(origin));
        assertFalse(set.contains(neg));

        // Force multiple rehashes with 2,500 distinct coordinates including (0,0,0)
        Set<Long> expected = new HashSet<>();
        for (int x = -25; x < 25; x++) {
            for (int z = -25; z < 25; z++) {
                long packed = SafeMinerTask.packPos(x, (x + z) & 63, z);
                assertTrue(set.add(packed));
                assertFalse(set.add(packed));
                expected.add(packed);
            }
        }
        assertEquals(expected.size(), set.size());
        for (long k : expected) {
            assertTrue(set.contains(k));
        }
    }

    // ------------------------------------------------------------------
    // 2. Fast Packed-Long Vein-Grouping BFS
    // ------------------------------------------------------------------

    @Test
    void packedVeinBfsSupportsDiagonalOrthogonalOreGroupingAndCapping() {
        // Ore vein straddling y=0 (stone diamond_ore + deepslate_diamond_ore), with diagonal bridge
        Set<Long> stoneOre = Set.of(
                SafeMinerTask.packPos(0, 0, 0),
                SafeMinerTask.packPos(1, 0, 0),
                SafeMinerTask.packPos(0, 1, 0)
        );
        Set<Long> deepslateOre = Set.of(
                SafeMinerTask.packPos(0, -1, 0),
                SafeMinerTask.packPos(2, -1, 1) // diagonal from (1,0,0)
        );
        BlockClassifier world = (x, y, z) -> {
            long p = SafeMinerTask.packPos(x, y, z);
            if (stoneOre.contains(p)) return "minecraft:diamond_ore";
            if (deepslateOre.contains(p)) return "minecraft:deepslate_diamond_ore";
            return y >= 0 ? "minecraft:stone" : "minecraft:deepslate";
        };

        // Diagonal BFS groups all 5 stone + deepslate diamond ore blocks
        long[] diagVein = SafeMinerTask.findVeinPacked(0, 0, 0, 64, true, -64, 320, world);
        assertEquals(5, diagVein.length);
        assertEquals(SafeMinerTask.packPos(0, 0, 0), diagVein[0], "Seed must be mined first (distSqr=0)");
        // At distSqr=1: (0,1,0), (1,0,0), (0,-1,0) -> top-down tie-break puts y=1 before y=0 before y=-1
        assertEquals(1, SafeMinerTask.unpackY(diagVein[1]));
        assertEquals(0, SafeMinerTask.unpackY(diagVein[2]));
        assertEquals(-1, SafeMinerTask.unpackY(diagVein[3]));
        assertEquals(SafeMinerTask.packPos(2, -1, 1), diagVein[4]);

        // Orthogonal BFS stops at the diagonal gap -> finds 4 blocks
        long[] orthoVein = SafeMinerTask.findVeinPacked(0, 0, 0, 64, false, -64, 320, world);
        assertEquals(4, orthoVein.length);

        // Capping at 3 blocks stays tightly clustered around seed
        long[] capped = SafeMinerTask.findVeinPacked(0, 0, 0, 3, true, -64, 320, world);
        assertEquals(3, capped.length);
        for (long p : capped) {
            int dx = SafeMinerTask.unpackX(p);
            int dy = SafeMinerTask.unpackY(p);
            int dz = SafeMinerTask.unpackZ(p);
            assertTrue(dx * dx + dy * dy + dz * dz <= 1, "Capped vein must prefer immediate neighbors");
        }

        // Plain stone and deepslate must NOT merge across vein boundary
        assertTrue(SafeMinerTask.areSameVeinId("minecraft:iron_ore", "minecraft:deepslate_iron_ore"));
        assertTrue(SafeMinerTask.areSameVeinId("mod:tin_ore", "mod:deepslate_tin_ore"));
        assertFalse(SafeMinerTask.areSameVeinId("minecraft:iron_ore", "minecraft:gold_ore"));
        assertFalse(SafeMinerTask.areSameVeinId("minecraft:stone", "minecraft:deepslate"));
    }

    @Test
    void groupConnectedVeinsPackedClustersSeparateVeins() {
        long[] candidates = {
                SafeMinerTask.packPos(0, 10, 0),
                SafeMinerTask.packPos(1, 10, 1),   // diagonal to (0,10,0)
                SafeMinerTask.packPos(10, 10, 10),
                SafeMinerTask.packPos(10, 11, 10), // face-adjacent to (10,10,10)
                SafeMinerTask.packPos(-5, -20, 4)  // isolated single block
        };

        List<long[]> diagGroups = SafeMinerTask.groupConnectedVeinsPacked(candidates, true);
        assertEquals(3, diagGroups.size());
        assertEquals(2, diagGroups.get(0).length);
        assertEquals(2, diagGroups.get(1).length);
        assertEquals(1, diagGroups.get(2).length);

        List<long[]> orthoGroups = SafeMinerTask.groupConnectedVeinsPacked(candidates, false);
        assertEquals(4, orthoGroups.size(), "Diagonal pair must split when diagonal=false");
    }

    @Test
    void packedVeinBfsAndSafetyLookaheadMeetZeroGcAllocationBudget() {
        java.lang.management.ThreadMXBean raw = ManagementFactory.getThreadMXBean();
        if (!(raw instanceof com.sun.management.ThreadMXBean sun) || !sun.isThreadAllocatedMemorySupported()) {
            return;
        }
        try {
            if (!sun.isThreadAllocatedMemoryEnabled()) {
                sun.setThreadAllocatedMemoryEnabled(true);
            }
        } catch (Throwable ignored) {
            return;
        }

        // 4x4x4 = 64-block solid ore cube at origin
        java.util.function.LongPredicate cube64 = p -> {
            int x = SafeMinerTask.unpackX(p);
            int y = SafeMinerTask.unpackY(p);
            int z = SafeMinerTask.unpackZ(p);
            return x >= 0 && x < 4 && y >= 0 && y < 4 && z >= 0 && z < 4;
        };
        long[] out = new long[SafeMinerTask.MAX_VEIN_BLOCKS];

        // Warmup JIT & thread-local scratch pools
        long sink = 0;
        for (int i = 0; i < 60; i++) {
            sink += SafeMinerTask.findVeinPacked(0, 0, 0, 64, true, -64, 320, cube64, out);
        }
        long v0 = sun.getCurrentThreadAllocatedBytes();
        for (int i = 0; i < 200; i++) {
            int found = SafeMinerTask.findVeinPacked(0, 0, 0, 64, true, -64, 320, cube64, out);
            assertEquals(64, found);
            sink += out[found - 1];
        }
        long veinBytes = sun.getCurrentThreadAllocatedBytes() - v0;
        assertTrue(veinBytes < 2048L,
                "Expected warmed packed vein BFS (200x64 blocks) near 0 B allocated, got " + veinBytes + " B");

        // Warmed safe block safety check + tunnel lookahead must also allocate ~0 B
        BlockClassifier safeStone = (x, y, z) -> "minecraft:stone";
        for (int i = 0; i < 100; i++) {
            sink += SafeMinerTask.evaluateSafetyMask(0, 32, 0, safeStone, -64, 320);
            sink += SafeMinerTask.evaluateSafetyAt(0, 32, 0, safeStone, -64, 320, false).dropDepth();
            sink += SafeMinerTask.evaluateTunnelLookahead(0, 32, 0, Direction.NORTH, 3, false, safeStone, -64, 320, false)
                    .clear() ? 1 : 0;
        }
        long s0 = sun.getCurrentThreadAllocatedBytes();
        for (int i = 0; i < 500; i++) {
            HazardReport rep = SafeMinerTask.evaluateSafetyAt(0, 32, 0, safeStone, -64, 320, false);
            LookaheadReport lr = SafeMinerTask.evaluateTunnelLookahead(
                    0, 32, 0, Direction.NORTH, 3, false, safeStone, -64, 320, false);
            if (rep.safe() && lr.clear()) {
                sink++;
            }
        }
        long safetyBytes = sun.getCurrentThreadAllocatedBytes() - s0;
        assertTrue(safetyBytes < 2048L,
                "Expected warmed safe check + 3-step lookahead (500x) near 0 B allocated, got " + safetyBytes + " B");
        assertTrue(sink != Long.MIN_VALUE);
    }

    // ------------------------------------------------------------------
    // 3. Instant Lava / Gravel / Void Lookahead
    // ------------------------------------------------------------------

    @Test
    void instantLookaheadDetectsLavaGravelAndVoidAcrossTunnelSlices() {
        // Clear 1x2 tunnel returns cached CLEAR singleton
        BlockClassifier solidStone = (x, y, z) -> "minecraft:stone";
        LookaheadReport clear = SafeMinerTask.evaluateTunnelLookahead(
                0, 20, 0, Direction.NORTH, 3, false, solidStone, -64, 320, false);
        assertSame(LookaheadReport.CLEAR, clear);
        assertTrue(clear.clear());

        // Lava behind step 3 (at z = -4, adjacent to step 3 z = -3)
        BlockClassifier lavaAhead = (x, y, z) -> (x == 0 && y == 21 && z == -4) ? "minecraft:lava" : "minecraft:stone";
        LookaheadReport lavaLr = SafeMinerTask.evaluateTunnelLookahead(
                0, 20, 0, Direction.NORTH, 3, false, lavaAhead, -64, 320, false);
        assertFalse(lavaLr.clear());
        assertEquals(3, lavaLr.hazardStep());
        assertTrue(lavaLr.hazard().hasReason(HazardReason.LAVA_ADJACENT));

        // Overhead gravel at step 2 ceiling (y = 23, two blocks above head y = 21)
        BlockClassifier gravelAhead = (x, y, z) -> (x == 0 && y == 23 && z == -2) ? "minecraft:gravel" : "minecraft:stone";
        LookaheadReport gravelLr = SafeMinerTask.evaluateTunnelLookahead(
                0, 20, 0, Direction.NORTH, 3, false, gravelAhead, -64, 320, false);
        assertFalse(gravelLr.clear());
        assertEquals(2, gravelLr.hazardStep());
        assertTrue(gravelLr.hazard().hasReason(HazardReason.OVERHEAD_GRAVEL));

        // 4-block open void pit under step 1 feet (z = -1, y = 19..16 air)
        BlockClassifier voidAhead = (x, y, z) ->
                (x == 0 && z == -1 && y <= 19 && y >= 16) ? "minecraft:air" : "minecraft:stone";
        LookaheadReport voidLr = SafeMinerTask.evaluateTunnelLookahead(
                0, 20, 0, Direction.NORTH, 3, false, voidAhead, -64, 320, false);
        assertFalse(voidLr.clear());
        assertEquals(1, voidLr.hazardStep());
        assertTrue(voidLr.hazard().hasReason(HazardReason.VOID_BELOW));

        // 3x3 tunnel detects side-wall lava at x = +2 (adjacent to side column x = +1)
        BlockClassifier sideLava3x3 = (x, y, z) ->
                (x == 2 && y == 22 && z == -2) ? "minecraft:flowing_lava" : "minecraft:stone";
        LookaheadReport lr3x3 = SafeMinerTask.evaluateTunnelLookahead(
                0, 20, 0, Direction.NORTH, 3, true, sideLava3x3, -64, 320, false);
        assertFalse(lr3x3.clear());
        assertEquals(2, lr3x3.hazardStep());
        assertTrue(lr3x3.hazard().hasReason(HazardReason.LAVA_ADJACENT));
    }

    @Test
    void safetyMaskMatchesFullHazardReportForAllHazardTypes() {
        BlockClassifier waterOnly = (x, y, z) -> (x == 1 && y == 10 && z == 0) ? "minecraft:water" : "minecraft:stone";
        int waterMask = SafeMinerTask.evaluateSafetyMask(0, 10, 0, waterOnly, -64, 320);
        assertEquals(SafeMinerTask.HAZARD_WATER_BREACH, waterMask);
        assertFalse(SafeMinerTask.isHazardMaskSafe(waterMask, false));
        assertTrue(SafeMinerTask.isHazardMaskSafe(waterMask, true));
        assertTrue(SafeMinerTask.evaluateSafetyAt(0, 10, 0, waterOnly, -64, 320, true).safe());
        assertFalse(SafeMinerTask.evaluateSafetyAt(0, 10, 0, waterOnly, -64, 320, false).safe());

        BlockClassifier fireBelowDrop = (x, y, z) -> {
            if (x == 0 && z == 0 && y == 9) return "minecraft:fire";
            if (x == 0 && z == 0 && y <= 8 && y >= 6) return "minecraft:air";
            return "minecraft:stone";
        };
        int fireMask = SafeMinerTask.evaluateSafetyMask(0, 10, 0, fireBelowDrop, -64, 320);
        assertTrue((fireMask & SafeMinerTask.HAZARD_FIRE_ADJACENT) != 0);
        assertTrue((fireMask & SafeMinerTask.HAZARD_VOID_BELOW) != 0,
                "Fire underfoot must not be treated as a solid floor stopping void-drop detection");

        BlockClassifier unbreakable = (x, y, z) -> (x == 0 && y == 10 && z == 0) ? "minecraft:bedrock" : "minecraft:stone";
        int unbMask = SafeMinerTask.evaluateSafetyMask(0, 10, 0, unbreakable, -64, 320);
        assertEquals(SafeMinerTask.HAZARD_UNBREAKABLE, unbMask);
        assertTrue(SafeMinerTask.evaluateSafetyAt(0, 10, 0, unbreakable).hasReason(HazardReason.UNBREAKABLE));
    }

    // ------------------------------------------------------------------
    // 4. Automatic Torch Placement Policy in Dark Tunnels
    // ------------------------------------------------------------------

    @Test
    void darkTunnelTorchPolicyHandlesAnchorsPitchDarkAndWellLitCases() {
        // Well-lit tunnel (>= 8) never wastes torches even on a scheduled anchor
        assertFalse(SafeMinerTask.shouldPlaceTorch(true, 8, true, 12, 8, true));
        assertFalse(SafeMinerTask.shouldPlaceTorch(true, 14, true, 20, 8, true));

        // Scheduled anchor in dim/dark tunnel triggers immediately
        assertTrue(SafeMinerTask.shouldPlaceTorch(true, 7, true, 1, 8, true));
        assertTrue(SafeMinerTask.shouldPlaceTorch(true, 0, true, 0, 8, true));

        // Pitch-dark tunnel (light <= 4) triggers early once minimal spacing is reached, without spamming back-to-back
        assertFalse(SafeMinerTask.shouldPlaceTorch(true, 0, false, 1, 8, true),
                "Must not spam torches 1 block apart while light updates");
        assertTrue(SafeMinerTask.shouldPlaceTorch(true, 0, false, 4, 8, true),
                "Pitch-dark tunnel must auto-place torch once spacing >= 4");
        assertTrue(SafeMinerTask.shouldPlaceTorch(true, 4, false, 4, 8, true));

        // Overdue fallback when an earlier scheduled anchor was air/skipped
        assertFalse(SafeMinerTask.shouldPlaceTorch(true, 6, false, 5, 8, true));
        assertTrue(SafeMinerTask.shouldPlaceTorch(true, 6, false, 8, 8, true));

        // Disabled or out of torches never triggers
        assertFalse(SafeMinerTask.shouldPlaceTorch(false, 0, true, 16, 8, true));
        assertFalse(SafeMinerTask.shouldPlaceTorch(true, 0, true, 16, 8, false));
    }

    // ------------------------------------------------------------------
    // 5. Smart Tool Selection (Fortune / Silk Touch / Efficiency / Durability Guard)
    // ------------------------------------------------------------------

    @Test
    void smartToolSelectionPrefersFortuneOnOresSilkOnFragileAndGuardsDurability() {
        // Hard durability guard rejects near-broken Fortune III diamond pickaxe (remaining 8 <= reserve 10)
        assertFalse(SafeMinerTask.isToolDurabilitySafe(true, 1561, 1553, 10));
        assertFalse(SafeMinerTask.isToolDurabilitySafe(true, 1561, 1551, 10));
        assertTrue(SafeMinerTask.isToolDurabilitySafe(true, 1561, 1550, 10));
        assertTrue(SafeMinerTask.isToolDurabilitySafe(false, 0, 0, 10));

        double guardedFortune = SafeMinerTask.computeToolScore(
                "minecraft:deepslate_diamond_ore", false, true, true, true, false,
                8.0f, 5, 3, 0, 3, true, true, 1561, 1555, 10, true, true, ToolEnchantPreference.AUTO);
        assertEquals(Double.NEGATIVE_INFINITY, guardedFortune,
                "Tool at/below durability reserve must be strictly excluded");

        // On diamond ore (AUTO): Fortune III > Fortune I > Plain Eff V > Silk Touch > Wrong Tier (Wood Fortune III)
        double diamondFortune3 = SafeMinerTask.computeToolScore(
                "minecraft:deepslate_diamond_ore", false, true, true, true, false,
                8.0f, 4, 3, 0, 3, true, true, 1561, 100, 10, true, false, ToolEnchantPreference.AUTO);
        double diamondFortune1 = SafeMinerTask.computeToolScore(
                "minecraft:deepslate_diamond_ore", false, true, true, true, false,
                8.0f, 4, 1, 0, 3, true, true, 1561, 100, 10, true, false, ToolEnchantPreference.AUTO);
        double diamondEff5Plain = SafeMinerTask.computeToolScore(
                "minecraft:deepslate_diamond_ore", false, true, true, true, false,
                8.0f, 5, 0, 0, 3, true, true, 1561, 100, 10, true, false, ToolEnchantPreference.AUTO);
        double diamondSilk = SafeMinerTask.computeToolScore(
                "minecraft:deepslate_diamond_ore", false, true, true, true, false,
                8.0f, 5, 0, 1, 3, true, true, 1561, 100, 10, true, false, ToolEnchantPreference.AUTO);
        double woodFortune3WrongTier = SafeMinerTask.computeToolScore(
                "minecraft:deepslate_diamond_ore", false, true, false, true, false,
                2.0f, 5, 3, 0, 3, true, true, 59, 0, 10, true, false, ToolEnchantPreference.AUTO);

        assertTrue(diamondFortune3 > diamondFortune1);
        assertTrue(diamondFortune1 > diamondEff5Plain, "Fortune pick must outscore plain Eff V pick on diamond ore");
        assertTrue(diamondEff5Plain > diamondSilk);
        assertTrue(diamondSilk > woodFortune3WrongTier, "Correct harvest tier must always beat wrong tier");

        // Explicit SILK_TOUCH override chooses Silk Touch even on diamond ore
        double diamondSilkExplicit = SafeMinerTask.computeToolScore(
                "minecraft:deepslate_diamond_ore", false, true, true, true, false,
                8.0f, 4, 0, 1, 3, true, true, 1561, 100, 10, true, false, ToolEnchantPreference.SILK_TOUCH);
        double diamondFortune3UnderSilkPref = SafeMinerTask.computeToolScore(
                "minecraft:deepslate_diamond_ore", false, true, true, true, false,
                8.0f, 4, 3, 0, 3, true, true, 1561, 100, 10, true, false, ToolEnchantPreference.SILK_TOUCH);
        assertTrue(diamondSilkExplicit > diamondFortune3UnderSilkPref);

        // On fragile/silk blocks (AUTO): Silk Touch beats Efficiency V and Fortune III
        for (String silkBlock : List.of("minecraft:glass", "minecraft:blue_ice", "minecraft:ender_chest",
                "minecraft:sea_lantern", "minecraft:sculk_catalyst", "minecraft:grass_block")) {
            assertTrue(SafeMinerTask.benefitsFromSilkTouch(silkBlock), "Expected silk benefit for " + silkBlock);
            assertFalse(SafeMinerTask.benefitsFromFortune(silkBlock), "Unexpected fortune overlap for " + silkBlock);
            double silkPick = SafeMinerTask.computeToolScore(
                    silkBlock, false, false, true, true, false,
                    8.0f, 3, 0, 1, 3, false, true, 1561, 200, 10, true, false, ToolEnchantPreference.AUTO);
            double eff5Pick = SafeMinerTask.computeToolScore(
                    silkBlock, false, false, true, true, false,
                    8.0f, 5, 0, 0, 3, false, true, 1561, 200, 10, true, false, ToolEnchantPreference.AUTO);
            assertTrue(silkPick > eff5Pick, "Silk Touch must beat plain Eff V on " + silkBlock);
        }

        // On mundane bulk stone (AUTO): plain workhorse conserves Silk Touch & Fortune tools
        double stoneWorkhorse = SafeMinerTask.computeToolScore(
                "minecraft:stone", false, true, true, true, false,
                8.0f, 4, 0, 0, 3, true, true, 1561, 100, 10, true, false, ToolEnchantPreference.AUTO);
        double stoneFortune3 = SafeMinerTask.computeToolScore(
                "minecraft:stone", false, true, true, true, false,
                8.0f, 4, 3, 0, 3, true, true, 1561, 100, 10, true, false, ToolEnchantPreference.AUTO);
        double stoneSilk = SafeMinerTask.computeToolScore(
                "minecraft:stone", false, true, true, true, false,
                8.0f, 4, 0, 1, 3, true, true, 1561, 100, 10, true, false, ToolEnchantPreference.AUTO);
        assertTrue(stoneWorkhorse > stoneFortune3 && stoneFortune3 > stoneSilk,
                "Bulk stone should conserve rare Fortune and Silk Touch pickaxes");

        // Soft durability warning + Unbreaking/Mending prefers healthy tool over near-reserve tool
        double healthyPick = SafeMinerTask.computeToolScore(
                "minecraft:stone", false, true, true, true, false,
                8.0f, 4, 0, 0, 3, true, true, 1561, 200, 10, true, false, ToolEnchantPreference.AUTO);
        double nearReservePick = SafeMinerTask.computeToolScore(
                "minecraft:stone", false, true, true, true, false,
                8.0f, 4, 0, 0, 0, false, true, 1561, 1549, 10, true, true, ToolEnchantPreference.AUTO);
        assertTrue(healthyPick > nearReservePick,
                "Healthy Unbreaking+Mending pickaxe must outscore near-reserve pickaxe");
    }

    // ------------------------------------------------------------------
    // 6. Geometry & Zero-Alloc ID Classifier Parity
    // ------------------------------------------------------------------

    @Test
    void packedTunnelAndQuarryGeometryMatchBlockPosOverloads() {
        BlockPos start = new BlockPos(10, -20, -5);
        for (Direction dir : List.of(Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST)) {
            for (boolean threeByThree : List.of(false, true)) {
                long[] packed = SafeMinerTask.computeTunnelPacked(start, dir, 6, threeByThree);
                List<BlockPos> boxed = SafeMinerTask.computeTunnelPositions(start, dir, 6, threeByThree);
                assertEquals(boxed.size(), packed.length);
                for (int i = 0; i < packed.length; i++) {
                    assertEquals(boxed.get(i), BlockPos.of(packed[i]));
                }
            }
        }

        BlockPos a = new BlockPos(-2, 10, -2);
        BlockPos b = new BlockPos(2, 12, 2);
        long[] qPacked = SafeMinerTask.computeQuarryPacked(a, b);
        List<BlockPos> qBoxed = SafeMinerTask.computeQuarryPositions(a, b);
        assertEquals(75, qPacked.length);
        assertEquals(qBoxed.size(), qPacked.length);
        for (int i = 0; i < qPacked.length; i++) {
            assertEquals(qBoxed.get(i), BlockPos.of(qPacked[i]));
        }
    }

    @Test
    void zeroAllocIdClassifiersHandleMixedCaseWhitespaceAndBlockStateSuffixes() {
        assertEquals("minecraft:lava", SafeMinerTask.normalizeId("  MINECRAFT:LAVA[level=0] "));
        assertEquals("minecraft:stone", SafeMinerTask.normalizeId("stone"));
        String alreadyNorm = "minecraft:deepslate_diamond_ore";
        assertSame(alreadyNorm, SafeMinerTask.normalizeId(alreadyNorm),
                "Already-normalized lowercase ID must hit zero-alloc fast path");

        assertTrue(SafeMinerTask.isLavaId("  MINECRAFT:FLOWING_LAVA[level=3] "));
        assertTrue(SafeMinerTask.isLavaId("mod:lava"));
        assertTrue(SafeMinerTask.isWaterId("WATER[level=0]"));
        assertTrue(SafeMinerTask.isFireId("minecraft:SOUL_FIRE"));
        assertFalse(SafeMinerTask.isFireId("othermod:fire"));
        assertTrue(SafeMinerTask.isFallingBlockId("minecraft:BLUE_CONCRETE_POWDER"));
        assertTrue(SafeMinerTask.isFallingBlockId("pointed_dripstone[thickness=tip]"));
        assertTrue(SafeMinerTask.isUnbreakableId("REINFORCED_DEEPSLATE"));
        assertTrue(SafeMinerTask.isAirOrPassableId(""));
        assertTrue(SafeMinerTask.isAirOrPassableId("minecraft:wall_torch[facing=north]"));
        assertEquals(ToolCategory.PICKAXE, SafeMinerTask.selectBestToolCategory("MINECRAFT:DEEPSLATE_IRON_ORE"));
        assertEquals(ToolCategory.SHOVEL, SafeMinerTask.selectBestToolCategory("minecraft:gravel"));
        assertEquals(ToolCategory.AXE, SafeMinerTask.selectBestToolCategory("minecraft:oak_log[axis=y]"));
        assertEquals(ToolCategory.SHEARS, SafeMinerTask.selectBestToolCategory("minecraft:oak_leaves"));
        assertEquals(ToolCategory.HOE, SafeMinerTask.selectBestToolCategory("minecraft:sculk_catalyst"));
    }
}
