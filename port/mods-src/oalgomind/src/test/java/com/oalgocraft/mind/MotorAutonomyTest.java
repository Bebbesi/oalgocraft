package com.oalgocraft.mind;

import com.oalgocraft.mind.api.MovementGoal;
import com.oalgocraft.mind.autonomy.CombatWeaponController;
import com.oalgocraft.mind.autonomy.CombatWeaponController.WeaponType;
import com.oalgocraft.mind.autonomy.CraftingEngine;
import com.oalgocraft.mind.autonomy.CraftingEngine.CraftPlan;
import com.oalgocraft.mind.autonomy.CraftingEngine.CraftStep;
import com.oalgocraft.mind.autonomy.CraftingEngine.Recipe;
import com.oalgocraft.mind.autonomy.PathNode;
import com.oalgocraft.mind.autonomy.PathNode.Action;
import com.oalgocraft.mind.autonomy.PathNode.BlockPos3;
import com.oalgocraft.mind.autonomy.Pathfinder3D;
import com.oalgocraft.mind.autonomy.Pathfinder3D.PlanOptions;
import com.oalgocraft.mind.autonomy.Pathfinder3D.PlanResult;
import com.oalgocraft.mind.autonomy.Pathfinder3D.VoxelWorldView;
import com.oalgocraft.mind.autonomy.SafeMinerTask;
import com.oalgocraft.mind.autonomy.SafeMinerTask.BlockClassifier;
import com.oalgocraft.mind.autonomy.SafeMinerTask.HazardReason;
import com.oalgocraft.mind.autonomy.SafeMinerTask.HazardReport;
import com.oalgocraft.mind.autonomy.SurvivalReflexEngine;
import com.oalgocraft.mind.motor.AimController;
import com.oalgocraft.mind.motor.BlockInteractionEngine;
import com.oalgocraft.mind.motor.VirtualInputController;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.world.phys.Vec2;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

/**
 * Unit tests for Thread 3 (t-motor) autonomous movement, pathfinding, safe mining,
 * survival reflexes, combat weapons/ballistics, crafting planner, and motor helpers.
 */
class MotorAutonomyTest {

    // ------------------------------------------------------------------
    // Synthetic in-memory voxel world for Pathfinder3D
    // ------------------------------------------------------------------

    private static final class SyntheticWorld implements VoxelWorldView {
        private final int minX, maxX, minY, maxY, minZ, maxZ;
        private final Set<BlockPos3> solid = new HashSet<>();
        private final Set<BlockPos3> lava = new HashSet<>();
        private final Set<BlockPos3> fire = new HashSet<>();
        private final Set<BlockPos3> water = new HashSet<>();
        private final Set<BlockPos3> magma = new HashSet<>();
        private final Set<BlockPos3> cactus = new HashSet<>();
        private final Set<BlockPos3> falling = new HashSet<>();
        private final Set<BlockPos3> unbreakable = new HashSet<>();

        SyntheticWorld(int minX, int maxX, int minY, int maxY, int minZ, int maxZ) {
            this.minX = minX;
            this.maxX = maxX;
            this.minY = minY;
            this.maxY = maxY;
            this.minZ = minZ;
            this.maxZ = maxZ;
        }

        SyntheticWorld fillFloor(int y) {
            for (int x = minX; x <= maxX; x++) {
                for (int z = minZ; z <= maxZ; z++) {
                    solid.add(new BlockPos3(x, y, z));
                }
            }
            return this;
        }

        SyntheticWorld setSolid(int x, int y, int z) {
            solid.add(new BlockPos3(x, y, z));
            return this;
        }

        SyntheticWorld clear(int x, int y, int z) {
            BlockPos3 p = new BlockPos3(x, y, z);
            solid.remove(p);
            lava.remove(p);
            fire.remove(p);
            water.remove(p);
            magma.remove(p);
            cactus.remove(p);
            falling.remove(p);
            return this;
        }

        SyntheticWorld setLava(int x, int y, int z) {
            BlockPos3 p = new BlockPos3(x, y, z);
            solid.remove(p);
            lava.add(p);
            return this;
        }

        SyntheticWorld setFire(int x, int y, int z) {
            BlockPos3 p = new BlockPos3(x, y, z);
            solid.remove(p);
            fire.add(p);
            return this;
        }

        SyntheticWorld setFalling(int x, int y, int z) {
            BlockPos3 p = new BlockPos3(x, y, z);
            solid.add(p);
            falling.add(p);
            return this;
        }

        SyntheticWorld setUnbreakable(int x, int y, int z) {
            BlockPos3 p = new BlockPos3(x, y, z);
            solid.add(p);
            unbreakable.add(p);
            return this;
        }

        @Override
        public boolean isLoaded(int x, int y, int z) {
            return x >= minX && x <= maxX && y >= minY && y <= maxY && z >= minZ && z <= maxZ;
        }

        @Override
        public boolean isSolid(int x, int y, int z) {
            return solid.contains(new BlockPos3(x, y, z));
        }

        @Override
        public boolean isPassable(int x, int y, int z) {
            BlockPos3 p = new BlockPos3(x, y, z);
            return !solid.contains(p);
        }

        @Override
        public boolean isLava(int x, int y, int z) {
            return lava.contains(new BlockPos3(x, y, z));
        }

        @Override
        public boolean isFire(int x, int y, int z) {
            return fire.contains(new BlockPos3(x, y, z));
        }

        @Override
        public boolean isWater(int x, int y, int z) {
            return water.contains(new BlockPos3(x, y, z));
        }

        @Override
        public boolean isMagma(int x, int y, int z) {
            return magma.contains(new BlockPos3(x, y, z));
        }

        @Override
        public boolean isCactus(int x, int y, int z) {
            return cactus.contains(new BlockPos3(x, y, z));
        }

        @Override
        public boolean isFallingBlock(int x, int y, int z) {
            return falling.contains(new BlockPos3(x, y, z));
        }

        @Override
        public boolean isUnbreakable(int x, int y, int z) {
            return unbreakable.contains(new BlockPos3(x, y, z));
        }

        @Override
        public int getMinY() {
            return minY;
        }

        @Override
        public int getMaxY() {
            return maxY;
        }
    }

    // ------------------------------------------------------------------
    // Pathfinder3D tests
    // ------------------------------------------------------------------

    @Test
    void pathfinderDetoursAroundObstacleWall() {
        SyntheticWorld w = new SyntheticWorld(-5, 12, 0, 12, -5, 5).fillFloor(0);
        // Solid wall at x=4 blocking direct line from (0,1,0) to (8,1,0), gap at z=3..5
        for (int z = -2; z <= 2; z++) {
            w.setSolid(4, 1, z);
            w.setSolid(4, 2, z);
        }

        MovementGoal goal = new MovementGoal(8, 1, 0, 0.5, false, false, false, false, true, 600);
        PlanResult res = Pathfinder3D.findPath(w, 0, 1, 0, goal);

        assertTrue(res.reached(), "Should reach goal by detouring around wall");
        assertFalse(res.partial());
        assertTrue(res.totalCost() > 8.0, "Detour path must cost more than straight line");
        for (PathNode n : res.waypoints()) {
            assertFalse(n.x() == 4 && n.z() >= -2 && n.z() <= 2,
                    "Path must not pass through solid wall at " + n);
        }
        assertTrue(res.waypoints().stream().anyMatch(n -> Math.abs(n.z()) >= 3),
                "Path should route around the wall edge");
        assertEquals("START", res.waypoints().getFirst().action().name());
        assertTrue(res.toJson().get("reached").getAsBoolean());
    }

    @Test
    void pathfinderClimbsStairs() {
        SyntheticWorld w = new SyntheticWorld(-2, 10, 0, 10, -2, 2).fillFloor(0);
        // Ascending staircase: x=2 -> y=1, x=3 -> y=2, x=4 -> y=3, landing x=5..7 at y=3
        for (int step = 1; step <= 3; step++) {
            for (int y = 1; y <= step; y++) {
                w.setSolid(step + 1, y, 0);
            }
        }
        for (int x = 5; x <= 7; x++) {
            for (int y = 1; y <= 3; y++) {
                w.setSolid(x, y, 0);
            }
        }

        MovementGoal goal = new MovementGoal(6, 4, 0, 0.5, false, false, false, false, true, 600);
        PlanResult res = Pathfinder3D.findPath(w, 0, 1, 0, goal);

        assertTrue(res.reached(), "Should climb staircase to elevated landing");
        long jumpUps = res.waypoints().stream().filter(n -> n.action() == Action.JUMP_UP).count();
        assertEquals(3, jumpUps, "Three 1-block stair steps require 3 JUMP_UP actions");
        PathNode last = res.waypoints().getLast();
        assertEquals(6, last.x());
        assertEquals(4, last.y());
        assertEquals(0, last.z());
    }

    @Test
    void pathfinderJumpsParkourGap() {
        SyntheticWorld w = new SyntheticWorld(-1, 10, 0, 8, -1, 1);
        // Narrow 1-wide bridge at z=0 with a 2-block gap at x=3,4
        for (int x = -1; x <= 10; x++) {
            if (x == 3 || x == 4) {
                continue;
            }
            w.setSolid(x, 0, 0);
        }

        MovementGoal noParkour = new MovementGoal(7, 1, 0, 0.5, false, false, false, false, true, 600);
        PlanResult blocked = Pathfinder3D.findPath(w, 0, 1, 0, noParkour);
        assertFalse(blocked.reached(), "Without allowParkour, 2-block void gap should block path");

        MovementGoal withParkour = new MovementGoal(7, 1, 0, 0.5, false, false, false, true, true, 600);
        PlanResult res = Pathfinder3D.findPath(w, 0, 1, 0, withParkour);
        assertTrue(res.reached(), "With allowParkour, should jump across 2-block gap");
        assertTrue(res.waypoints().stream().anyMatch(n -> n.action() == Action.PARKOUR),
                "Path should contain a PARKOUR action");
    }

    @Test
    void pathfinderHardAvoidsLavaFireAndVoid() {
        // 1. Lava + fire trench crossing direct path, safe detour at z=3
        SyntheticWorld w = new SyntheticWorld(-1, 9, 0, 8, -4, 4).fillFloor(0);
        for (int z = -3; z <= 2; z++) {
            w.setLava(4, 1, z);
            w.setFire(5, 1, z);
        }
        MovementGoal goal = new MovementGoal(8, 1, 0, 0.5, false, false, false, false, true, 600);
        PlanResult detour = Pathfinder3D.findPath(w, 0, 1, 0, goal);

        assertTrue(detour.reached(), "Should detour safely around lava and fire");
        for (PathNode n : detour.waypoints()) {
            assertFalse(w.isLava(n.x(), n.y(), n.z()), "Must never enter lava at " + n);
            assertFalse(w.isFire(n.x(), n.y(), n.z()), "Must never enter fire at " + n);
            assertFalse(w.isLava(n.x(), n.y() - 1, n.z()), "Must never stand on lava at " + n);
        }

        // 2. Goal directly inside lava must never be reached when avoidHazards=true
        SyntheticWorld lavaGoalWorld = new SyntheticWorld(-2, 6, 0, 6, -2, 2).fillFloor(0);
        lavaGoalWorld.setLava(4, 1, 0);
        PlanResult lavaGoalRes = Pathfinder3D.findPath(
                lavaGoalWorld, 0, 1, 0,
                new MovementGoal(4, 1, 0, 1.0, false, false, false, false, true, 600));
        assertFalse(lavaGoalRes.reached(), "Goal inside lava must not be marked reached");
        for (PathNode n : lavaGoalRes.waypoints()) {
            assertFalse(lavaGoalWorld.isLava(n.x(), n.y(), n.z()));
        }

        // 3. Void cliff drop >= 4 blocks must be strictly refused
        SyntheticWorld cliff = new SyntheticWorld(-1, 8, 0, 10, -2, 2);
        for (int x = -1; x <= 2; x++) {
            for (int z = -2; z <= 2; z++) {
                cliff.setSolid(x, 6, z);
            }
        }
        for (int x = 3; x <= 8; x++) {
            for (int z = -2; z <= 2; z++) {
                cliff.setSolid(x, 0, z); // 6-block drop from y=7 to y=1
            }
        }
        PlanResult cliffRes = Pathfinder3D.findPath(
                cliff, 0, 7, 0,
                new MovementGoal(6, 1, 0, 0.5, false, false, false, false, true, 600));
        assertFalse(cliffRes.reached(), "6-block drop (>=4) must be avoided when avoidHazards=true");
        assertTrue(cliffRes.partial(), "Unreachable cliff goal should return partial path");
    }

    @Test
    void pathfinderReturnsPartialPathWhenUnreachable() {
        SyntheticWorld w = new SyntheticWorld(-2, 12, 0, 8, -3, 3).fillFloor(0);
        // Fully enclose the goal (8, 1, 0) in unbreakable walls + roof
        for (int x = 7; x <= 9; x++) {
            for (int z = -1; z <= 1; z++) {
                for (int y = 1; y <= 3; y++) {
                    if (!(x == 8 && z == 0 && (y == 1 || y == 2))) {
                        w.setUnbreakable(x, y, z);
                    }
                }
            }
        }

        MovementGoal goal = new MovementGoal(8, 1, 0, 0.5, true, false, false, false, true, 600);
        PlanResult res = Pathfinder3D.findPath(w, 0, 1, 0, goal, new PlanOptions(250, true));

        assertFalse(res.reached());
        assertTrue(res.partial());
        assertFalse(res.waypoints().isEmpty());
        assertTrue(res.nodesExpanded() <= 250);
        assertTrue(res.bestEnd().x() > 0, "Partial path should make progress toward the goal");
    }

    @Test
    void pathfinderTunnelsWhenAllowDigEnabledAndRefusesHazardDig() {
        SyntheticWorld w = new SyntheticWorld(-1, 8, 0, 6, -1, 1).fillFloor(0);
        // Solid stone wall completely across the world at x=3
        for (int z = -1; z <= 1; z++) {
            for (int y = 1; y <= 6; y++) {
                w.setSolid(3, y, z);
            }
        }

        MovementGoal noDig = new MovementGoal(6, 1, 0, 0.5, false, false, false, false, true, 600);
        assertFalse(Pathfinder3D.findPath(w, 0, 1, 0, noDig).reached(),
                "Solid wall must block when allowDig=false");

        MovementGoal allowDig = new MovementGoal(6, 1, 0, 0.5, true, false, false, false, true, 600);
        PlanResult res = Pathfinder3D.findPath(w, 0, 1, 0, allowDig);
        assertTrue(res.reached(), "allowDig=true should tunnel through solid wall");
        assertTrue(res.waypoints().stream().anyMatch(n -> n.action() == Action.DIG && !n.breakBlocks().isEmpty()),
                "Tunneling path must record DIG waypoints with breakBlocks");

        // Refuse digging through a wall that has lava directly behind it
        SyntheticWorld lavaBehind = new SyntheticWorld(-1, 8, 0, 6, -1, 1).fillFloor(0);
        for (int z = -1; z <= 1; z++) {
            for (int y = 1; y <= 6; y++) {
                lavaBehind.setSolid(3, y, z);
                lavaBehind.setLava(4, y, z);
            }
        }
        PlanResult unsafeDig = Pathfinder3D.findPath(lavaBehind, 0, 1, 0, allowDig);
        assertFalse(unsafeDig.reached(), "Must refuse digging directly into lava");
        assertTrue(unsafeDig.waypoints().stream().noneMatch(n ->
                n.breakBlocks().contains(new BlockPos3(3, 1, 0)) || n.breakBlocks().contains(new BlockPos3(3, 2, 0))));
    }

    // ------------------------------------------------------------------
    // SafeMinerTask tests
    // ------------------------------------------------------------------

    @Test
    void safeMinerRefusesAdjacentLavaOverheadGravelAndVoidDrop() {
        // Adjacent lava on +X face
        BlockClassifier lavaAdj = (x, y, z) -> {
            if (x == 1 && y == 10 && z == 0) return "minecraft:lava";
            return "minecraft:stone";
        };
        HazardReport lavaReport = SafeMinerTask.evaluateSafetyAt(0, 10, 0, lavaAdj);
        assertFalse(lavaReport.safe());
        assertFalse(SafeMinerTask.isSafeToBreak(lavaReport));
        assertTrue(lavaReport.hasReason(HazardReason.LAVA_ADJACENT));

        // Overhead gravel at y+2 (within 3-block overhead check)
        BlockClassifier gravelAbove = (x, y, z) -> {
            if (x == 0 && y == 12 && z == 0) return "minecraft:gravel";
            return "minecraft:stone";
        };
        HazardReport gravelReport = SafeMinerTask.evaluateSafetyAt(0, 10, 0, gravelAbove);
        assertFalse(gravelReport.safe());
        assertFalse(SafeMinerTask.isSafeToBreak(gravelReport));
        assertTrue(gravelReport.hasReason(HazardReason.OVERHEAD_GRAVEL));

        // 4-block open void drop directly below target block
        BlockClassifier voidBelow = (x, y, z) -> {
            if (x == 0 && z == 0 && y <= 9 && y >= 6) return "minecraft:air";
            return "minecraft:stone";
        };
        HazardReport voidReport = SafeMinerTask.evaluateSafetyAt(0, 10, 0, voidBelow);
        assertFalse(voidReport.safe());
        assertFalse(SafeMinerTask.isSafeToBreak(voidReport));
        assertTrue(voidReport.hasReason(HazardReason.VOID_BELOW));
        assertTrue(voidReport.dropDepth() >= 4);

        // Even with allowWater=true, lava/gravel/void must still be refused
        assertFalse(SafeMinerTask.evaluateSafetyAt(0, 10, 0, lavaAdj, -64, 320, true).safe());
        assertFalse(SafeMinerTask.evaluateSafetyAt(0, 10, 0, gravelAbove, -64, 320, true).safe());
    }

    @Test
    void safeMinerApprovesSafeStoneAndOre() {
        BlockClassifier stoneWorld = (x, y, z) -> "minecraft:stone";
        HazardReport stone = SafeMinerTask.evaluateSafetyAt(5, 32, -8, stoneWorld);
        assertTrue(stone.safe());
        assertTrue(SafeMinerTask.isSafeToBreak(stone));
        assertTrue(stone.reasons().isEmpty());

        BlockClassifier oreWorld = (x, y, z) -> {
            if (x == 5 && y == 32 && z == -8) return "minecraft:deepslate_diamond_ore";
            return "minecraft:deepslate";
        };
        HazardReport ore = SafeMinerTask.evaluateSafetyAt(5, 32, -8, oreWorld);
        assertTrue(ore.safe());
        assertTrue(SafeMinerTask.isSafeToBreak(ore));
        assertTrue(ore.reasons().isEmpty());
    }

    // ------------------------------------------------------------------
    // SurvivalReflexEngine tests
    // ------------------------------------------------------------------

    @Test
    void survivalReflexShouldEatPolicy() {
        assertTrue(SurvivalReflexEngine.shouldEat(14, 20.0f, 20.0f, 14),
                "At hunger threshold 14, should eat");
        assertTrue(SurvivalReflexEngine.shouldEat(18, 12.0f, 20.0f, 14),
                "HP below 70% (12/20) with hunger < 20 should eat to regenerate");
        assertFalse(SurvivalReflexEngine.shouldEat(18, 18.0f, 20.0f, 14),
                "Healthy and above threshold should not eat");
        assertFalse(SurvivalReflexEngine.shouldEat(20, 10.0f, 20.0f, 14, 0.7f, true, false),
                "Full food bar (20) cannot eat regular food");
        assertFalse(SurvivalReflexEngine.shouldEat(6, 6.0f, 20.0f, 14, 0.7f, false, false),
                "No food available returns false");
        assertFalse(SurvivalReflexEngine.shouldEat(6, 6.0f, 20.0f, 14, 0.7f, true, true),
                "Cooldown blocks eating");
    }

    @Test
    void survivalReflexShouldWaterMlgPolicy() {
        assertTrue(SurvivalReflexEngine.shouldWaterMlg(6.5, 3.0, false, false, true, true),
                "Survival fall >4 blocks near ground with bucket should trigger MLG");
        assertFalse(SurvivalReflexEngine.shouldWaterMlg(3.5, 2.0, false, false, true, true),
                "Short fall <=4 blocks should not trigger MLG");
        assertFalse(SurvivalReflexEngine.shouldWaterMlg(10.0, 2.0, true, false, true, true),
                "Already in water should not trigger MLG");
        assertFalse(SurvivalReflexEngine.shouldWaterMlg(10.0, 0.0, false, true, true, true),
                "On ground should not trigger MLG");
        assertFalse(SurvivalReflexEngine.shouldWaterMlg(10.0, 2.0, false, false, false, true),
                "Creative/non-survival should not trigger MLG");
        assertFalse(SurvivalReflexEngine.shouldWaterMlg(10.0, 2.0, false, false, true, false),
                "Without rescue item should not trigger MLG");
        assertFalse(SurvivalReflexEngine.shouldWaterMlg(10.0, 7.5, false, false, true, true),
                "Too far above ground (>5m) should wait before placing water");
    }

    @Test
    void survivalReflexFoodScoringPrefersSafeHighValueAndConservesGapples() {
        double goldenCarrot = SurvivalReflexEngine.chooseBestFoodScore("minecraft:golden_carrot", 6, 14.4f, false, false);
        double steak = SurvivalReflexEngine.chooseBestFoodScore("minecraft:cooked_beef", 8, 12.8f, false, false);
        double bread = SurvivalReflexEngine.chooseBestFoodScore("minecraft:bread", 5, 6.0f, false, false);
        double rottenFlesh = SurvivalReflexEngine.chooseBestFoodScore("minecraft:rotten_flesh", 4, 0.8f, false, false);
        double gappleNormal = SurvivalReflexEngine.chooseBestFoodScore("minecraft:golden_apple", 4, 9.6f, false, false);
        double gappleLowHp = SurvivalReflexEngine.chooseBestFoodScore("minecraft:golden_apple", 4, 9.6f, false, true);

        assertTrue(goldenCarrot > steak && steak > bread, "High-nutrition/saturation foods must outrank bread");
        assertTrue(bread > rottenFlesh && rottenFlesh < 0.0, "Harmful foods must score strongly negative");
        assertTrue(goldenCarrot > gappleNormal, "Conserve golden apples when HP is healthy");
        assertTrue(gappleLowHp > goldenCarrot, "Prioritize golden apples when HP is critically low");
    }

    // ------------------------------------------------------------------
    // CombatWeaponController & AimController tests
    // ------------------------------------------------------------------

    @Test
    void combatDetectsVanillaAndModdedFirearms() {
        assertEquals(WeaponType.MELEE, CombatWeaponController.detectWeaponType("minecraft:netherite_sword"));
        assertEquals(WeaponType.MELEE, CombatWeaponController.detectWeaponType("minecraft:diamond_axe"));
        assertEquals(WeaponType.BOW, CombatWeaponController.detectWeaponType("minecraft:bow"));
        assertEquals(WeaponType.CROSSBOW, CombatWeaponController.detectWeaponType("minecraft:crossbow"));
        assertEquals(WeaponType.SHIELD, CombatWeaponController.detectWeaponType("minecraft:shield"));

        assertEquals(WeaponType.TACZ_FIREARM, CombatWeaponController.detectWeaponType("tacz:ak47"));
        assertEquals(WeaponType.TACZ_FIREARM, CombatWeaponController.detectWeaponType("tacz:modern_kinetic_gun"));
        assertEquals(WeaponType.POINTBLANK_FIREARM, CombatWeaponController.detectWeaponType("pointblank:m4a1"));
        assertEquals(WeaponType.JEG_FIREARM, CombatWeaponController.detectWeaponType("jeg:assault_rifle"));
        assertEquals(WeaponType.NTGL_FIREARM, CombatWeaponController.detectWeaponType("ntgl:minigun"));

        // Non-weapon items (ammo/parts/blocks) must not be misclassified as guns
        assertEquals(WeaponType.OTHER, CombatWeaponController.detectWeaponType("tacz:ammo"));
        assertEquals(WeaponType.OTHER, CombatWeaponController.detectWeaponType("pointblank:ammo_556"));
        assertEquals(WeaponType.OTHER, CombatWeaponController.detectWeaponType("minecraft:cobblestone"));
    }

    @Test
    void ballisticLeadPitchAndAimMath() {
        // Level shot with gravity must aim slightly upward (negative MC pitch)
        float flatArrowPitch = CombatWeaponController.computeBallisticLeadPitch(
                0, 0, 0, 20, 0, 0, 0, 0, 0, 3.0, 0.05);
        assertTrue(flatArrowPitch < 0.0f && flatArrowPitch > -15.0f,
                "Level 20-block arrow shot should arc slightly upward, got " + flatArrowPitch);

        // Consistency check against AimController.computeBallisticPitch
        double aimPitch = AimController.computeBallisticPitch(20, 0, 0, 3.0, 0.05);
        assertEquals(aimPitch, flatArrowPitch, 0.05);

        // Target farther away requires higher upward compensation (more negative pitch)
        float farArrowPitch = CombatWeaponController.computeBallisticLeadPitch(
                0, 0, 0, 40, 0, 0, 0, 0, 0, 3.0, 0.05);
        assertTrue(farArrowPitch < flatArrowPitch,
                "Farther target must aim higher (more negative pitch): far=" + farArrowPitch + " near=" + flatArrowPitch);

        // Zero-gravity shot aims straight at elevated target
        float zeroGravUp = CombatWeaponController.computeBallisticLeadPitch(
                0, 0, 0, 10, 10, 0, 0, 0, 0, 10.0, 0.0);
        assertEquals(-45.0f, zeroGravUp, 0.05f);

        // Out-of-range shot in AimController returns NaN
        assertTrue(Double.isNaN(AimController.computeBallisticPitch(500, 0, 0, 3.0, 0.05)));

        // Moving target lead predicts forward along velocity vector
        double[] lead = AimController.predictLeadPosition(0, 0, 0, 0, 0, 30, 0.2, 0, 0, 3.0, 0.05);
        assertTrue(lead[0] > 1.5 && lead[3] > 9.0, "Lead should shift X forward with target vx and tof");

        // Recoil compensation is positive (downward MC pitch), reduced while ADS
        float hip = CombatWeaponController.computeRecoilCompensationPitch(WeaponType.TACZ_FIREARM, 1, false, 0.45f);
        float ads = CombatWeaponController.computeRecoilCompensationPitch(WeaponType.TACZ_FIREARM, 1, true, 0.45f);
        assertTrue(hip > ads && ads > 0.0f);
        assertEquals(0.0f, CombatWeaponController.computeRecoilCompensationPitch(WeaponType.MELEE, 1, false, 0.45f));
    }

    // ------------------------------------------------------------------
    // CraftingEngine tests
    // ------------------------------------------------------------------

    @Test
    void craftingPlannerMultiStepLogsToWoodenPickaxe() {
        List<Recipe> recipes = CraftingEngine.defaultVanillaRecipes();
        // 2 oak_logs -> 8 planks (3 used for pickaxe, 2 used for 4 sticks, 3 left over)
        CraftPlan plan = CraftingEngine.planCrafting(
                "minecraft:wooden_pickaxe",
                1,
                Map.of("minecraft:oak_log", 2),
                recipes
        );

        assertTrue(plan.feasible(), "2 oak logs must suffice for 1 wooden_pickaxe: " + plan.notes());
        assertFalse(plan.cycleDetected());
        assertTrue(plan.missingRawMaterials().isEmpty());

        List<String> order = plan.steps().stream().map(CraftStep::outputItem).toList();
        int planksIdx = order.indexOf("minecraft:oak_planks");
        int stickIdx = order.indexOf("minecraft:stick");
        int pickIdx = order.indexOf("minecraft:wooden_pickaxe");
        assertTrue(planksIdx >= 0 && stickIdx >= 0 && pickIdx >= 0, "Expected planks, stick, and pickaxe steps: " + order);
        assertTrue(planksIdx < stickIdx && stickIdx < pickIdx,
                "Steps must be bottom-up ordered (planks -> sticks -> pickaxe): " + order);
        assertEquals(3, plan.remainingInventory().getOrDefault("minecraft:oak_planks", 0));
        assertEquals(2, plan.remainingInventory().getOrDefault("minecraft:stick", 0));
    }

    @Test
    void craftingPlannerHandlesCyclesSafely() {
        List<Recipe> cyclic = List.of(
                Recipe.shapeless("test:alpha", 1, Map.of("test:beta", 1)),
                Recipe.shapeless("test:beta", 1, Map.of("test:alpha", 1))
        );
        CraftPlan plan = CraftingEngine.planCrafting("test:alpha", 1, Map.of(), cyclic);

        assertFalse(plan.feasible());
        assertTrue(plan.cycleDetected(), "Mutual A <-> B cycle must be detected without StackOverflowError");
        assertFalse(plan.missingRawMaterials().isEmpty());

        // Acyclic alternative must win over cyclic candidate without poisoning cycleDetected
        List<Recipe> withFallback = List.of(
                Recipe.shapeless("test:alpha", 1, Map.of("test:beta", 1)),
                Recipe.shapeless("test:beta", 1, Map.of("test:alpha", 1)),
                Recipe.shapeless("test:alpha", 1, Map.of("minecraft:cobblestone", 2))
        );
        CraftPlan fallback = CraftingEngine.planCrafting(
                "test:alpha", 1, Map.of("minecraft:cobblestone", 2), withFallback);
        assertTrue(fallback.feasible());
        assertFalse(fallback.cycleDetected());
    }

    @Test
    void craftingPlannerDetectsMissingMaterials() {
        List<Recipe> recipes = CraftingEngine.defaultVanillaRecipes();
        CraftPlan plan = CraftingEngine.planCrafting(
                "minecraft:wooden_pickaxe",
                1,
                Map.of("minecraft:oak_planks", 2), // insufficient (need 3 for head + 2 for sticks)
                recipes
        );

        assertFalse(plan.feasible());
        assertFalse(plan.cycleDetected());
        assertFalse(plan.missingRawMaterials().isEmpty(), "Should report missing raw materials");
        assertTrue(plan.missingRawMaterials().values().stream().allMatch(v -> v > 0));

        // Slot mapping sanity for 3x3 crafting table
        Recipe pick = recipes.stream()
                .filter(r -> r.outputItem().equals("minecraft:wooden_pickaxe"))
                .findFirst().orElseThrow();
        Map<Integer, String> slots = CraftingEngine.mapRecipeToMenuSlots(pick, 3, 3);
        assertEquals("minecraft:oak_planks", slots.get(1));
        assertEquals("minecraft:oak_planks", slots.get(2));
        assertEquals("minecraft:oak_planks", slots.get(3));
        assertEquals("minecraft:stick", slots.get(5));
        assertEquals("minecraft:stick", slots.get(8));
        assertEquals(5, slots.size());
    }

    // ------------------------------------------------------------------
    // VirtualInputController & BlockInteractionEngine helper tests
    // ------------------------------------------------------------------

    @Test
    void virtualInputAndBlockInteractionHelpers() {
        assertEquals(1.0f, VirtualInputController.calculateImpulse(true, false));
        assertEquals(-1.0f, VirtualInputController.calculateImpulse(false, true));
        assertEquals(0.0f, VirtualInputController.calculateImpulse(true, true));
        Vec2 diag = VirtualInputController.computeMoveVector(true, false, true, false);
        assertEquals(1.0, Math.hypot(diag.x, diag.y), 1e-4);

        assertTrue(BlockInteractionEngine.isWithinReach(0, 0, 0, 3, 0, 0, 4.5));
        assertFalse(BlockInteractionEngine.isWithinReach(0, 0, 0, 6, 0, 0, 4.5));
        double[] cam = BlockInteractionEngine.computeFloorSafeCameraPos(10, 64, 20, 1, 0, 0, 1.5, 64.2);
        assertTrue(cam[1] >= 64.2, "Floor-safe camera Y must stay >= ty + 0.2");
    }
}
