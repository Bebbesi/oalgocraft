package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.MovementGoal;
import com.oalgocraft.mind.autonomy.CombatWeaponController;
import com.oalgocraft.mind.autonomy.CombatWeaponController.WeaponType;
import com.oalgocraft.mind.autonomy.NavigationTask;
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
import com.oalgocraft.mind.autonomy.SafeMinerTask.ToolCategory;
import com.oalgocraft.mind.autonomy.SurvivalReflexEngine;
import com.oalgocraft.mind.companion.ai.CompanionMeleeCombat;
import com.oalgocraft.mind.companion.ai.CompanionMeleeCombat.MeleeWeaponClass;
import com.oalgocraft.mind.companion.ai.CompanionMeleeCombat.ThreatFactors;
import com.oalgocraft.mind.companion.ai.CompanionPathNavigator;
import com.oalgocraft.mind.companion.ai.CompanionPathNavigator.RecoveryAction;
import com.oalgocraft.mind.companion.ai.CompanionRangedCombat;
import com.oalgocraft.mind.companion.ai.CompanionRangedCombat.BallisticAim;
import com.oalgocraft.mind.companion.ai.CompanionRangedCombat.CombatDecision;
import com.oalgocraft.mind.companion.ai.CompanionRangedCombat.RangedWeaponKind;
import com.oalgocraft.mind.companion.ai.TaczCompanionBridge;
import com.oalgocraft.mind.motor.AimController;
import com.oalgocraft.mind.motor.BlockInteractionEngine;
import com.oalgocraft.mind.motor.VirtualInputController;
import com.sun.management.ThreadMXBean;
import java.io.InputStream;
import java.lang.management.ManagementFactory;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.phys.Vec2;
import net.minecraft.world.phys.Vec3;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

/**
 * Comprehensive Wave 15 JUnit 5 verification &amp; micro-benchmark suite for OalgoMind v6 autonomy
 * optimizations across:
 * <ul>
 *   <li>{@link Pathfinder3D} &amp; {@link CompanionPathNavigator}: path geometric validity,
 *       bounded expansion, detour/stair/door/climb/swim/bridge/pillar/dig/parkour correctness,
 *       hazard exclusion, reusable-pool thread isolation, and time-slice budget safety.</li>
 *   <li>{@link CompanionRangedCombat}, {@link CombatWeaponController} &amp;
 *       {@link TaczCompanionBridge}: discrete-physics ballistic lead accuracy across bows,
 *       crossbows, tridents, and firearms; strict friendly-fire LOS corridor &amp; undead-potion
 *       rejection; combat mode hysteresis; and zero-TaCZ reflection safety.</li>
 *   <li>{@link SurvivalReflexEngine}: fall/MLG, lava/drowning, food conservation vs low-HP
 *       priority, shield/retreat/projectile/armor/torch invariants, and {@code < 1 tick} reflex
 *       evaluation bounds.</li>
 *   <li>{@link CompanionMeleeCombat}, {@link SafeMinerTask} &amp; {@link AimController}:
 *       threat priority ordering, weapon/shield selection, cooldown/combo/crit/strafe invariants,
 *       6-face/overhead/underfoot mining safety gates, tunnel/quarry geometry, wrapped-angle aim
 *       convergence, and dedicated-server bytecode isolation.</li>
 * </ul>
 *
 * <p>Designed to pass both standalone on {@code feat/oalgomind-v6-ultra-opt} and after merging
 * all sibling Wave 15 optimization tracks without relying on private internals or Minecraft
 * client bootstrap.</p>
 */
class AutonomyV6OptimizationTest {

    private static final double ONE_TICK_MS = 50.0;
    private static volatile long BENCH_SINK = 0L;

    @BeforeEach
    void setUp() {
        CompanionMeleeCombat.clearAllStates();
    }

    @AfterEach
    void tearDown() {
        CompanionMeleeCombat.clearAllStates();
    }

    // =========================================================================
    // Fast flat byte[] VoxelWorldView for deterministic tests & benchmarks
    // =========================================================================

    private static final class FlatVoxelWorld implements VoxelWorldView {
        static final byte AIR = 0;
        static final byte SOLID = 1;
        static final byte LAVA = 2;
        static final byte WATER = 3;
        static final byte FIRE = 4;
        static final byte MAGMA = 5;
        static final byte CACTUS = 6;
        static final byte POWDER_SNOW = 7;
        static final byte LADDER = 8;
        static final byte DOOR_CLOSED = 9;
        static final byte DOOR_OPEN = 10;
        static final byte FALLING = 11;
        static final byte UNBREAKABLE = 12;

        private final int sx;
        private final int sy;
        private final int sz;
        private final byte[] cells;

        FlatVoxelWorld(int sx, int sy, int sz) {
            this.sx = sx;
            this.sy = sy;
            this.sz = sz;
            this.cells = new byte[sx * sy * sz];
        }

        FlatVoxelWorld fillFloor(int y) {
            return fillFloor(y, SOLID);
        }

        FlatVoxelWorld fillFloor(int y, byte cell) {
            for (int x = 0; x < sx; x++) {
                for (int z = 0; z < sz; z++) {
                    set(x, y, z, cell);
                }
            }
            return this;
        }

        FlatVoxelWorld set(int x, int y, int z, byte v) {
            if (x >= 0 && x < sx && y >= 0 && y < sy && z >= 0 && z < sz) {
                cells[(y * sz + z) * sx + x] = v;
            }
            return this;
        }

        byte get(int x, int y, int z) {
            if (x < 0 || x >= sx || y < 0 || y >= sy || z < 0 || z >= sz) {
                return UNBREAKABLE;
            }
            return cells[(y * sz + z) * sx + x];
        }

        @Override
        public boolean isLoaded(int x, int y, int z) {
            return x >= 0 && x < sx && y >= 0 && y < sy && z >= 0 && z < sz;
        }

        @Override
        public boolean isSolid(int x, int y, int z) {
            byte v = get(x, y, z);
            return v == SOLID || v == MAGMA || v == CACTUS || v == DOOR_CLOSED
                    || v == FALLING || v == UNBREAKABLE;
        }

        @Override
        public boolean isPassable(int x, int y, int z) {
            byte v = get(x, y, z);
            return v == AIR || v == LAVA || v == WATER || v == FIRE
                    || v == POWDER_SNOW || v == LADDER || v == DOOR_OPEN;
        }

        @Override
        public boolean isWater(int x, int y, int z) {
            return get(x, y, z) == WATER;
        }

        @Override
        public boolean isLava(int x, int y, int z) {
            return get(x, y, z) == LAVA;
        }

        @Override
        public boolean isFire(int x, int y, int z) {
            return get(x, y, z) == FIRE;
        }

        @Override
        public boolean isMagma(int x, int y, int z) {
            return get(x, y, z) == MAGMA;
        }

        @Override
        public boolean isCactus(int x, int y, int z) {
            return get(x, y, z) == CACTUS;
        }

        @Override
        public boolean isPowderSnow(int x, int y, int z) {
            return get(x, y, z) == POWDER_SNOW;
        }

        @Override
        public boolean isClimbable(int x, int y, int z) {
            return get(x, y, z) == LADDER;
        }

        @Override
        public boolean isDoor(int x, int y, int z) {
            byte v = get(x, y, z);
            return v == DOOR_CLOSED || v == DOOR_OPEN;
        }

        @Override
        public boolean isDoorOpen(int x, int y, int z) {
            return get(x, y, z) == DOOR_OPEN;
        }

        @Override
        public boolean isFallingBlock(int x, int y, int z) {
            return get(x, y, z) == FALLING;
        }

        @Override
        public boolean isUnbreakable(int x, int y, int z) {
            return get(x, y, z) == UNBREAKABLE;
        }

        @Override
        public int getMinY() {
            return 0;
        }

        @Override
        public int getMaxY() {
            return sy - 1;
        }
    }

    /** Builds the realistic 48x20x48 dual-wall + lava-moat + staircase arena matching the Wave 6 bench. */
    private static FlatVoxelWorld buildDetourMazeArena() {
        FlatVoxelWorld w = new FlatVoxelWorld(48, 20, 48);
        w.fillFloor(0).fillFloor(1);

        // Two overlapping walls forcing an S-curve detour.
        for (int z = 2; z <= 34; z++) {
            for (int y = 2; y <= 6; y++) {
                w.set(12, y, z, FlatVoxelWorld.SOLID);
            }
        }
        for (int z = 12; z <= 45; z++) {
            for (int y = 2; y <= 6; y++) {
                w.set(24, y, z, FlatVoxelWorld.SOLID);
            }
        }
        // Lava moat forcing hazard detour around x=17..18, z=10..30.
        for (int z = 10; z <= 30; z++) {
            w.set(17, 1, z, FlatVoxelWorld.LAVA);
            w.set(18, 1, z, FlatVoxelWorld.LAVA);
        }
        // Elevated platform at x=30..44, z=2..20 (top solid y=4, stand at y=5) with 3-step staircase.
        for (int x = 30; x <= 44; x++) {
            for (int z = 2; z <= 20; z++) {
                for (int y = 2; y <= 4; y++) {
                    w.set(x, y, z, FlatVoxelWorld.SOLID);
                }
            }
        }
        for (int z = 10; z <= 12; z++) {
            w.set(27, 2, z, FlatVoxelWorld.SOLID);
            w.set(28, 2, z, FlatVoxelWorld.SOLID);
            w.set(28, 3, z, FlatVoxelWorld.SOLID);
            w.set(29, 2, z, FlatVoxelWorld.SOLID);
            w.set(29, 3, z, FlatVoxelWorld.SOLID);
            w.set(29, 4, z, FlatVoxelWorld.SOLID);
        }
        // Water channel near z=37.
        for (int x = 6; x <= 20; x++) {
            w.set(x, 1, 37, FlatVoxelWorld.WATER);
        }
        return w;
    }

    /**
     * Authoritative geometric, cost, hazard, and action-transition validator for any
     * {@link PlanResult}. Simulates virtual placed/broken blocks step-by-step.
     */
    private static void assertValidPath(VoxelWorldView world, PlanResult res, MovementGoal goal) {
        assertNotNull(res, "PlanResult must not be null");
        assertNotNull(res.waypoints(), "Waypoints list must not be null");
        assertFalse(res.waypoints().isEmpty(), "Path must contain at least START waypoint");
        assertEquals(res.reached(), !res.partial(), "reached and partial must be exact opposites");
        assertTrue(res.nodesExpanded() >= 1, "At least 1 node must be expanded");
        assertTrue(Double.isFinite(res.elapsedMs()) && res.elapsedMs() >= 0.0,
                "elapsedMs must be finite and non-negative: " + res.elapsedMs());
        assertTrue(Double.isFinite(res.totalCost()) && res.totalCost() >= 0.0,
                "totalCost must be finite and non-negative: " + res.totalCost());

        List<PathNode> wps = res.waypoints();
        PathNode first = wps.get(0);
        assertEquals(Action.START, first.action(), "First waypoint must be START");
        assertEquals(res.start().x(), first.x());
        assertEquals(res.start().y(), first.y());
        assertEquals(res.start().z(), first.z());
        assertEquals(0.0, first.gCost(), 1e-4);
        assertEquals(0.0, first.stepCost(), 1e-4);

        PathNode last = wps.get(wps.size() - 1);
        assertEquals(new BlockPos3(last.x(), last.y(), last.z()), res.bestEnd(),
                "bestEnd must match last waypoint");
        assertEquals(last.gCost(), res.totalCost(), 1e-2,
                "totalCost must match terminal waypoint gCost");

        if (res.reached()) {
            int gx = (int) Math.floor(goal.x());
            int gy = (int) Math.floor(goal.y());
            int gz = (int) Math.floor(goal.z());
            double tol = Math.max(0.0, goal.tolerance());
            double dSq = distSq(last.x(), last.y(), last.z(), gx, gy, gz);
            assertTrue(dSq <= Math.max(1e-6, tol * tol) + 1e-6,
                    "Reached path end " + last + " outside goal (" + gx + "," + gy + "," + gz + ") tol=" + tol);
        }

        boolean avoidHazards = goal.avoidHazards();
        Set<BlockPos3> virtualBroken = new HashSet<>();
        Set<BlockPos3> virtualPlaced = new HashSet<>();

        for (int i = 1; i < wps.size(); i++) {
            PathNode prev = wps.get(i - 1);
            PathNode cur = wps.get(i);

            assertTrue(Double.isFinite(cur.gCost()) && Double.isFinite(cur.stepCost()) && cur.stepCost() >= 0.0,
                    "Step costs must be finite and non-negative at " + cur);
            assertTrue(cur.gCost() >= prev.gCost() - 1e-3,
                    "gCost must be non-decreasing: prev=" + prev.gCost() + " cur=" + cur.gCost());
            assertEquals(prev.gCost() + cur.stepCost(), cur.gCost(), 1e-2,
                    "gCost must equal prev.gCost + stepCost at " + cur);

            assertTrue(world.isLoaded(cur.x(), cur.y(), cur.z())
                            && world.isLoaded(cur.x(), cur.y() + 1, cur.z()),
                    "Waypoint out of loaded bounds: " + cur);

            virtualBroken.addAll(cur.breakBlocks());
            virtualPlaced.addAll(cur.placeBlocks());

            if (avoidHazards) {
                assertFalse(isAnyHazard(world, cur.x(), cur.y(), cur.z()),
                        "Feet entered hazard at " + cur);
                assertFalse(isAnyHazard(world, cur.x(), cur.y() + 1, cur.z()),
                        "Head entered hazard at " + cur);
                if (world.isLoaded(cur.x(), cur.y() - 1, cur.z())
                        && !virtualPlaced.contains(new BlockPos3(cur.x(), cur.y() - 1, cur.z()))) {
                    assertFalse(isAnyHazard(world, cur.x(), cur.y() - 1, cur.z()),
                            "Standing on hazard floor at " + cur);
                }
            }

            // Cannot walk into solid non-door block unless it was broken.
            if (cur.action() != Action.DOOR && cur.action() != Action.DIG) {
                BlockPos3 feet = new BlockPos3(cur.x(), cur.y(), cur.z());
                BlockPos3 head = new BlockPos3(cur.x(), cur.y() + 1, cur.z());
                assertTrue(world.isPassable(cur.x(), cur.y(), cur.z()) || virtualBroken.contains(feet),
                        "Feet clipped solid block at " + cur);
                assertTrue(world.isPassable(cur.x(), cur.y() + 1, cur.z()) || virtualBroken.contains(head),
                        "Head clipped solid block at " + cur);
            }

            int dx = cur.x() - prev.x();
            int dy = cur.y() - prev.y();
            int dz = cur.z() - prev.z();
            int absDx = Math.abs(dx);
            int absDz = Math.abs(dz);
            int manhattanXZ = absDx + absDz;

            switch (cur.action()) {
                case WALK, SPRINT -> {
                    assertEquals(0, dy, "WALK/SPRINT must keep Y constant: " + prev + " -> " + cur);
                    assertTrue(absDx <= 1 && absDz <= 1 && manhattanXZ >= 1,
                            "Invalid WALK/SPRINT delta: " + prev + " -> " + cur);
                    if (absDx == 1 && absDz == 1 && avoidHazards) {
                        assertFalse(isAnyHazard(world, prev.x() + dx, cur.y() - 1, prev.z()),
                                "Diagonal step clipped corner hazard floor (dx): " + prev + " -> " + cur);
                        assertFalse(isAnyHazard(world, prev.x(), cur.y() - 1, prev.z() + dz),
                                "Diagonal step clipped corner hazard floor (dz): " + prev + " -> " + cur);
                    }
                }
                case JUMP_UP -> {
                    assertEquals(1, dy, "JUMP_UP must ascend +1 Y: " + prev + " -> " + cur);
                    assertTrue(absDx <= 1 && absDz <= 1 && manhattanXZ >= 1,
                            "Invalid JUMP_UP horizontal delta: " + prev + " -> " + cur);
                }
                case DROP -> {
                    assertTrue(dy < 0, "DROP must descend: " + prev + " -> " + cur);
                    assertTrue(absDx <= 1 && absDz <= 1 && manhattanXZ >= 1,
                            "Invalid DROP horizontal delta: " + prev + " -> " + cur);
                    if (avoidHazards && !world.isWater(cur.x(), cur.y(), cur.z())) {
                        assertTrue(-dy <= Pathfinder3D.SAFE_DROP_MAX,
                                "DROP exceeded SAFE_DROP_MAX with avoidHazards=true: dy=" + dy);
                    }
                }
                case PARKOUR -> {
                    assertTrue(Math.abs(dy) <= 1, "PARKOUR vertical delta out of bounds: dy=" + dy);
                    assertTrue(dx == 0 || dz == 0, "PARKOUR must align along a cardinal axis: " + prev + " -> " + cur);
                    int span = Math.max(absDx, absDz);
                    assertTrue(span >= 2 && span <= Pathfinder3D.PARKOUR_MAX_GAP + 1,
                            "PARKOUR span out of legal gap bounds: span=" + span);
                }
                case CLIMB -> {
                    assertTrue(absDx <= 1 && absDz <= 1 && Math.abs(dy) <= 1 && (manhattanXZ + Math.abs(dy) >= 1),
                            "Invalid CLIMB delta: " + prev + " -> " + cur);
                }
                case SWIM -> {
                    assertTrue(absDx <= 1 && absDz <= 1 && Math.abs(dy) <= 1 && (manhattanXZ + Math.abs(dy) >= 1),
                            "Invalid SWIM delta: " + prev + " -> " + cur);
                }
                case DOOR -> {
                    assertEquals(0, dy, "DOOR must stay level");
                    assertEquals(1, manhattanXZ, "DOOR must step 1 cardinal block");
                    assertFalse(cur.interactBlocks().isEmpty(), "DOOR must record interactBlocks");
                }
                case BRIDGE -> {
                    assertEquals(0, dy, "BRIDGE must stay level");
                    assertEquals(1, manhattanXZ, "BRIDGE must step 1 cardinal block");
                    assertFalse(cur.placeBlocks().isEmpty(), "BRIDGE must record placeBlocks");
                }
                case PILLAR -> {
                    assertEquals(0, manhattanXZ, "PILLAR must stay in column");
                    assertEquals(1, dy, "PILLAR must ascend +1 Y");
                    assertFalse(cur.placeBlocks().isEmpty(), "PILLAR must record placeBlocks");
                }
                case DIG -> {
                    assertFalse(cur.breakBlocks().isEmpty(), "DIG must record breakBlocks");
                    for (BlockPos3 broken : cur.breakBlocks()) {
                        assertFalse(world.isUnbreakable(broken.x(), broken.y(), broken.z()),
                                "DIG broke unbreakable block at " + broken);
                        if (avoidHazards && world.isLoaded(broken.x(), broken.y() + 1, broken.z())) {
                            assertFalse(world.isFallingBlock(broken.x(), broken.y() + 1, broken.z()),
                                    "DIG broke block under falling block at " + broken);
                            assertFalse(world.isLava(broken.x(), broken.y() + 1, broken.z()),
                                    "DIG broke block under lava at " + broken);
                        }
                    }
                }
                case FLY -> {
                    assertTrue(absDx <= 1 && absDz <= 1 && Math.abs(dy) <= 1 && (manhattanXZ + Math.abs(dy) >= 1),
                            "Invalid FLY delta: " + prev + " -> " + cur);
                }
                default -> {
                    // Forward-compatible bound for any future sibling Wave 15 navigation primitive.
                    assertTrue(absDx <= Pathfinder3D.PARKOUR_MAX_GAP + 1
                                    && absDz <= Pathfinder3D.PARKOUR_MAX_GAP + 1
                                    && Math.abs(dy) <= Pathfinder3D.UNSAFE_DROP_MAX,
                            "Step delta implausibly large: " + prev + " -> " + cur);
                }
            }
        }

        // JSON export integrity check.
        JsonObject json = res.toJson();
        assertTrue(json.get("ok").getAsBoolean());
        assertEquals(res.reached(), json.get("reached").getAsBoolean());
        assertEquals(res.partial(), json.get("partial").getAsBoolean());
        assertEquals(res.nodesExpanded(), json.get("nodesExpanded").getAsInt());
        assertEquals(wps.size(), json.get("waypointCount").getAsInt());
    }

    private static boolean isAnyHazard(VoxelWorldView w, int x, int y, int z) {
        return w.isLava(x, y, z)
                || w.isFire(x, y, z)
                || w.isMagma(x, y, z)
                || w.isCactus(x, y, z)
                || w.isPowderSnow(x, y, z)
                || w.isHazard(x, y, z);
    }

    private static double distSq(int x1, int y1, int z1, int x2, int y2, int z2) {
        double dx = x1 - x2;
        double dy = y1 - y2;
        double dz = z1 - z2;
        return dx * dx + dy * dy + dz * dz;
    }

    // =========================================================================
    // 1. Pathfinder3D: Validity, Detours, Doors, Climb, Swim, Dig/Place
    // =========================================================================

    @Test
    void pathfinder3dDetourMazeDoorsClimbSwimBridgePillarAndDigValidity() {
        // 1a. Full 48x20x48 detour maze with dual walls, lava moat, and 3-step staircase.
        FlatVoxelWorld arena = buildDetourMazeArena();
        MovementGoal mazeGoal = new MovementGoal(40, 5, 10, 0.5, false, false, false, true, true, 600);
        PlanResult mazeRes = Pathfinder3D.findPath(arena, 3, 2, 10, mazeGoal, new PlanOptions(4000, true));
        assertTrue(mazeRes.reached(), "Must reach elevated platform across dual walls and lava moat");
        assertValidPath(arena, mazeRes, mazeGoal);
        assertTrue(mazeRes.waypoints().stream().filter(n -> n.action() == Action.JUMP_UP).count() >= 3,
                "3-block elevation gain requires at least 3 JUMP_UP steps");

        // 1b. Closed hand-openable wooden door inside sealed corridor.
        FlatVoxelWorld doorWorld = new FlatVoxelWorld(10, 6, 5).fillFloor(0);
        for (int z = 0; z < 5; z++) {
            for (int y = 1; y <= 4; y++) {
                doorWorld.set(4, y, z, FlatVoxelWorld.UNBREAKABLE);
            }
        }
        doorWorld.set(4, 1, 2, FlatVoxelWorld.DOOR_CLOSED);
        doorWorld.set(4, 2, 2, FlatVoxelWorld.DOOR_CLOSED);
        MovementGoal doorGoal = new MovementGoal(8, 1, 2, 0.5, false, false, false, false, true, 400);
        PlanResult doorRes = Pathfinder3D.findPath(doorWorld, 1, 1, 2, doorGoal);
        assertTrue(doorRes.reached(), "Must traverse closed openable door");
        assertValidPath(doorWorld, doorRes, doorGoal);
        assertTrue(doorRes.waypoints().stream().anyMatch(n -> n.action() == Action.DOOR && !n.interactBlocks().isEmpty()),
                "Door traversal must record DOOR action with interactBlocks");

        // 1c. Vertical ladder climb (up and back down).
        FlatVoxelWorld climbWorld = new FlatVoxelWorld(8, 10, 5).fillFloor(0);
        for (int x = 3; x <= 6; x++) {
            for (int y = 1; y <= 4; y++) {
                climbWorld.set(x, y, 2, FlatVoxelWorld.SOLID);
            }
        }
        for (int y = 1; y <= 5; y++) {
            climbWorld.set(2, y, 2, FlatVoxelWorld.LADDER);
        }
        MovementGoal climbUpGoal = new MovementGoal(5, 5, 2, 0.5, false, false, false, false, true, 400);
        PlanResult climbUp = Pathfinder3D.findPath(climbWorld, 1, 1, 2, climbUpGoal);
        assertTrue(climbUp.reached(), "Must climb ladder shaft to y=5 ledge");
        assertValidPath(climbWorld, climbUp, climbUpGoal);
        assertTrue(climbUp.waypoints().stream().anyMatch(n -> n.action() == Action.CLIMB));

        MovementGoal climbDownGoal = new MovementGoal(1, 1, 2, 0.5, false, false, false, false, true, 400);
        PlanResult climbDown = Pathfinder3D.findPath(climbWorld, 2, 5, 2, climbDownGoal);
        assertTrue(climbDown.reached(), "Must descend ladder safely from top of ladder shaft");
        assertValidPath(climbWorld, climbDown, climbDownGoal);
        assertTrue(climbDown.waypoints().stream().anyMatch(n -> n.action() == Action.CLIMB));

        // 1d. Water canal swim & bank exit.
        FlatVoxelWorld swimWorld = new FlatVoxelWorld(12, 8, 5).fillFloor(0);
        for (int x = 0; x < 12; x++) {
            for (int z = 0; z < 5; z++) {
                if (x >= 3 && x <= 7) {
                    swimWorld.set(x, 1, z, FlatVoxelWorld.WATER);
                } else {
                    swimWorld.set(x, 1, z, FlatVoxelWorld.SOLID);
                }
            }
        }
        MovementGoal swimGoal = new MovementGoal(10, 2, 2, 0.5, false, false, false, false, true, 400);
        PlanResult swimRes = Pathfinder3D.findPath(swimWorld, 1, 2, 2, swimGoal);
        assertTrue(swimRes.reached(), "Must swim across water canal and exit onto far bank");
        assertValidPath(swimWorld, swimRes, swimGoal);
        assertTrue(swimRes.waypoints().stream().anyMatch(n -> n.action() == Action.SWIM));

        // 1e. Bridging across 5-block void chasm (allowPlace=true, allowParkour=false).
        FlatVoxelWorld bridgeWorld = new FlatVoxelWorld(12, 8, 5);
        for (int x = 0; x < 12; x++) {
            if (x <= 2 || x >= 8) {
                bridgeWorld.set(x, 2, 2, FlatVoxelWorld.SOLID);
            }
        }
        MovementGoal bridgeGoal = new MovementGoal(10, 3, 2, 0.5, false, true, false, false, true, 400);
        PlanResult bridgeRes = Pathfinder3D.findPath(bridgeWorld, 1, 3, 2, bridgeGoal);
        assertTrue(bridgeRes.reached(), "allowPlace=true must bridge 5-block chasm");
        assertValidPath(bridgeWorld, bridgeRes, bridgeGoal);
        assertTrue(bridgeRes.waypoints().stream().anyMatch(n -> n.action() == Action.BRIDGE));

        // 1f. Pillaring up a 3-block sheer ledge (allowPlace=true, allowFly=false).
        FlatVoxelWorld pillarWorld = new FlatVoxelWorld(8, 10, 5).fillFloor(0);
        for (int x = 4; x < 8; x++) {
            for (int z = 0; z < 5; z++) {
                for (int y = 1; y <= 3; y++) {
                    pillarWorld.set(x, y, z, FlatVoxelWorld.SOLID);
                }
            }
        }
        MovementGoal pillarGoal = new MovementGoal(6, 4, 2, 0.5, false, true, false, false, true, 400);
        PlanResult pillarRes = Pathfinder3D.findPath(pillarWorld, 1, 1, 2, pillarGoal);
        assertTrue(pillarRes.reached(), "allowPlace=true must pillar onto 3-block sheer cliff");
        assertValidPath(pillarWorld, pillarRes, pillarGoal);
        assertTrue(pillarRes.waypoints().stream().anyMatch(n -> n.action() == Action.PILLAR));

        // 1g. Safe dig passes through solid stone, but refuses falling gravel overhead and unbreakable walls.
        FlatVoxelWorld digWorld = new FlatVoxelWorld(10, 8, 3).fillFloor(0);
        for (int z = 0; z < 3; z++) {
            for (int y = 1; y <= 6; y++) {
                digWorld.set(4, y, z, FlatVoxelWorld.SOLID);
            }
        }
        MovementGoal digGoal = new MovementGoal(7, 1, 1, 0.5, true, false, false, false, true, 400);
        PlanResult digOk = Pathfinder3D.findPath(digWorld, 1, 1, 1, digGoal);
        assertTrue(digOk.reached(), "allowDig=true must tunnel through safe solid stone wall");
        assertValidPath(digWorld, digOk, digGoal);
        assertTrue(digOk.waypoints().stream().anyMatch(n -> n.action() == Action.DIG));

        // Placing falling gravel directly above the diggable head blocks must block hazard-safe digging.
        for (int z = 0; z < 3; z++) {
            digWorld.set(4, 3, z, FlatVoxelWorld.FALLING);
        }
        PlanResult digGravel = Pathfinder3D.findPath(digWorld, 1, 1, 1, digGoal);
        assertFalse(digGravel.reached(), "Must refuse digging directly beneath falling gravel");
        assertValidPath(digWorld, digGravel, digGoal);
    }

    // =========================================================================
    // 2. Pathfinder3D: Parkour Gaps, Drop Limits & Hazard Rejection
    // =========================================================================

    @Test
    void pathfinder3dParkourGapsSafeDropsAndHazardGapRejection() {
        // Gaps of size 1, 2, and PARKOUR_MAX_GAP (3) must succeed with allowParkour=true and fail when false.
        for (int gap = 1; gap <= Pathfinder3D.PARKOUR_MAX_GAP; gap++) {
            FlatVoxelWorld w = new FlatVoxelWorld(14, 10, 3);
            for (int x = 0; x < 14; x++) {
                if (x >= 4 && x < 4 + gap) {
                    continue;
                }
                w.set(x, 3, 1, FlatVoxelWorld.SOLID);
            }
            MovementGoal noParkour = new MovementGoal(10, 4, 1, 0.5, false, false, false, false, true, 400);
            PlanResult blocked = Pathfinder3D.findPath(w, 1, 4, 1, noParkour);
            assertFalse(blocked.reached(), "Gap=" + gap + " must block when allowParkour=false");

            MovementGoal withParkour = new MovementGoal(10, 4, 1, 0.5, false, false, false, true, true, 400);
            PlanResult res = Pathfinder3D.findPath(w, 1, 4, 1, withParkour);
            assertTrue(res.reached(), "Gap=" + gap + " must succeed when allowParkour=true");
            assertValidPath(w, res, withParkour);
            assertTrue(res.waypoints().stream().anyMatch(n -> n.action() == Action.PARKOUR),
                    "Gap=" + gap + " must emit a PARKOUR step");
        }

        // Gap of PARKOUR_MAX_GAP + 1 (4 blocks) must NOT be jumped.
        int impossibleGap = Pathfinder3D.PARKOUR_MAX_GAP + 1;
        FlatVoxelWorld tooWide = new FlatVoxelWorld(16, 10, 3);
        for (int x = 0; x < 16; x++) {
            if (x >= 4 && x < 4 + impossibleGap) {
                continue;
            }
            tooWide.set(x, 3, 1, FlatVoxelWorld.SOLID);
        }
        MovementGoal wideGoal = new MovementGoal(12, 4, 1, 0.5, false, false, false, true, true, 400);
        PlanResult wideRes = Pathfinder3D.findPath(tooWide, 1, 4, 1, wideGoal);
        assertFalse(wideRes.reached(), "Gap=" + impossibleGap + " exceeds PARKOUR_MAX_GAP and must be rejected");
        assertValidPath(tooWide, wideRes, wideGoal);

        // Low ceiling at y+2 over takeoff/gap blocks parkour jump cleanly.
        FlatVoxelWorld lowCeiling = new FlatVoxelWorld(12, 10, 3);
        for (int x = 0; x < 12; x++) {
            if (x != 4 && x != 5) {
                lowCeiling.set(x, 3, 1, FlatVoxelWorld.SOLID);
            }
            lowCeiling.set(x, 6, 1, FlatVoxelWorld.SOLID); // headroom at y=4,5 only; y=6 blocked
        }
        MovementGoal lowGoal = new MovementGoal(9, 4, 1, 0.5, false, false, false, true, true, 400);
        assertFalse(Pathfinder3D.findPath(lowCeiling, 1, 4, 1, lowGoal).reached(),
                "2-high ceiling must prevent parkour jump");

        // Recessed hazards (lava, fire, magma, cactus, powder snow) inside gap column block parkour.
        byte[] gapHazards = {
                FlatVoxelWorld.LAVA, FlatVoxelWorld.FIRE, FlatVoxelWorld.MAGMA,
                FlatVoxelWorld.CACTUS, FlatVoxelWorld.POWDER_SNOW
        };
        for (byte hz : gapHazards) {
            FlatVoxelWorld hzWorld = new FlatVoxelWorld(12, 10, 3);
            for (int x = 0; x < 12; x++) {
                if (x == 4 || x == 5) {
                    hzWorld.set(x, 1, 1, hz); // recessed 2 blocks below floor (y=3)
                } else {
                    hzWorld.set(x, 3, 1, FlatVoxelWorld.SOLID);
                }
            }
            MovementGoal hzGoal = new MovementGoal(9, 4, 1, 0.5, false, false, false, true, true, 400);
            PlanResult hzRes = Pathfinder3D.findPath(hzWorld, 1, 4, 1, hzGoal);
            assertFalse(hzRes.reached(), "Must refuse parkour over recessed hazard code=" + hz);
            assertValidPath(hzWorld, hzRes, hzGoal);
        }

        // Exact SAFE_DROP_MAX (3 blocks) succeeds; SAFE_DROP_MAX + 1 (4 blocks) is refused when avoidHazards=true.
        FlatVoxelWorld drop3 = new FlatVoxelWorld(10, 12, 3);
        for (int x = 0; x <= 3; x++) {
            drop3.set(x, 5, 1, FlatVoxelWorld.SOLID); // stand at y=6
        }
        for (int x = 4; x < 10; x++) {
            drop3.set(x, 2, 1, FlatVoxelWorld.SOLID); // stand at y=3 (drop = 3)
        }
        MovementGoal drop3Goal = new MovementGoal(7, 3, 1, 0.5, false, false, false, false, true, 400);
        PlanResult drop3Res = Pathfinder3D.findPath(drop3, 1, 6, 1, drop3Goal);
        assertTrue(drop3Res.reached(), "3-block drop (== SAFE_DROP_MAX) must be allowed");
        assertValidPath(drop3, drop3Res, drop3Goal);
        assertTrue(drop3Res.waypoints().stream().anyMatch(n -> n.action() == Action.DROP));

        FlatVoxelWorld drop4 = new FlatVoxelWorld(10, 12, 3);
        for (int x = 0; x <= 3; x++) {
            drop4.set(x, 5, 1, FlatVoxelWorld.SOLID); // stand at y=6
        }
        for (int x = 4; x < 10; x++) {
            drop4.set(x, 1, 1, FlatVoxelWorld.SOLID); // stand at y=2 (drop = 4 > SAFE_DROP_MAX)
        }
        MovementGoal drop4Goal = new MovementGoal(7, 2, 1, 0.5, false, false, false, false, true, 400);
        PlanResult drop4Res = Pathfinder3D.findPath(drop4, 1, 6, 1, drop4Goal);
        assertFalse(drop4Res.reached(), "4-block drop (> SAFE_DROP_MAX) must be rejected when avoidHazards=true");
        assertValidPath(drop4, drop4Res, drop4Goal);
    }

    // =========================================================================
    // 3. Pathfinder3D: Bounded Expansion, PlanOptions Clamping & Edge Guards
    // =========================================================================

    @Test
    void pathfinder3dBoundedExpansionPlanOptionsClampingAndEdgeSafety() {
        // PlanOptions clamps non-positive and oversized maxExpansions safely.
        assertEquals(1, new PlanOptions(0, true).maxExpansions());
        assertEquals(1, new PlanOptions(-500, false).maxExpansions());
        assertEquals(Pathfinder3D.MAX_ALLOWED_EXPANSIONS,
                new PlanOptions(Pathfinder3D.MAX_ALLOWED_EXPANSIONS + 50_000, true).maxExpansions());

        // Null world / null goal guards.
        MovementGoal dummy = MovementGoal.of(5, 2, 5);
        FlatVoxelWorld tiny = new FlatVoxelWorld(8, 6, 8).fillFloor(0);
        assertThrows(IllegalArgumentException.class, () -> Pathfinder3D.findPath((VoxelWorldView) null, 1, 1, 1, dummy));
        assertThrows(IllegalArgumentException.class, () -> Pathfinder3D.findPath(tiny, 1, 1, 1, null));

        // Same-block trivial start == goal short-circuits with 1 expansion and 0 cost.
        PlanResult trivial = Pathfinder3D.findPath(tiny, 2, 1, 2, MovementGoal.of(2, 1, 2));
        assertTrue(trivial.reached());
        assertFalse(trivial.partial());
        assertEquals(1, trivial.nodesExpanded());
        assertEquals(0.0, trivial.totalCost(), 1e-6);
        assertEquals(1, trivial.waypoints().size());
        assertValidPath(tiny, trivial, MovementGoal.of(2, 1, 2));

        // Enclosed unreachable target across increasing caps: strictly respects cap & returns valid partial progress.
        FlatVoxelWorld walled = buildDetourMazeArena();
        for (int x = 38; x <= 42; x++) {
            for (int z = 8; z <= 12; z++) {
                for (int y = 5; y <= 8; y++) {
                    if (x == 38 || x == 42 || z == 8 || z == 12 || y == 8) {
                        walled.set(x, y, z, FlatVoxelWorld.UNBREAKABLE);
                    }
                }
            }
        }
        MovementGoal unreachable = new MovementGoal(40, 5, 10, 0.5, true, true, false, true, true, 600);
        double startDistSq = distSq(3, 2, 10, 40, 5, 10);

        int[] caps = {10, 50, 200, 1000};
        for (int cap : caps) {
            PlanResult r = Pathfinder3D.findPath(walled, 3, 2, 10, unreachable, new PlanOptions(cap, true));
            assertFalse(r.reached(), "Sealed unbreakable vault must remain unreachable (cap=" + cap + ")");
            assertTrue(r.partial(), "Unreachable search must return partial=true (cap=" + cap + ")");
            assertTrue(r.nodesExpanded() >= 1 && r.nodesExpanded() <= cap,
                    "nodesExpanded=" + r.nodesExpanded() + " must stay in [1, " + cap + "]");
            assertValidPath(walled, r, unreachable);
            double endDistSq = distSq(r.bestEnd().x(), r.bestEnd().y(), r.bestEnd().z(), 40, 5, 10);
            assertTrue(endDistSq <= startDistSq + 1e-6,
                    "Partial bestEnd must be at least as close to goal as start (cap=" + cap + ")");
        }
    }

    // =========================================================================
    // 4. Pathfinder3D: 80-Block Path, Pool Isolation, Concurrency & Benchmark
    // =========================================================================

    @Test
    void pathfinder3dLong80BlockPathPoolReuseConcurrencyAndTimeSliceBudgetBenchmark() throws Exception {
        // Long 80-block corridor with staggered obstacle baffles & mini-stairs (96 x 14 x 18).
        FlatVoxelWorld longCorridor = new FlatVoxelWorld(96, 14, 18);
        longCorridor.fillFloor(0).fillFloor(1);
        for (int bx = 14; bx <= 74; bx += 15) {
            boolean leaveNorth = ((bx / 15) & 1) == 0;
            int zStart = leaveNorth ? 6 : 2;
            int zEnd = leaveNorth ? 15 : 11;
            for (int z = zStart; z <= zEnd; z++) {
                for (int y = 2; y <= 5; y++) {
                    longCorridor.set(bx, y, z, FlatVoxelWorld.SOLID);
                }
            }
        }
        MovementGoal goal80 = new MovementGoal(84, 2, 9, 0.5, false, false, false, true, true, 1200);
        PlanOptions opts4k = new PlanOptions(4000, true);
        PlanResult res80 = Pathfinder3D.findPath(longCorridor, 4, 2, 9, goal80, opts4k);
        assertTrue(res80.reached(), "80-block baffled corridor must reach cleanly");
        assertValidPath(longCorridor, res80, goal80);
        assertTrue(res80.waypoints().size() >= 60, "80-block path should contain realistic waypoints");

        // Sequential pool-reuse / determinism check across diverse alternating queries.
        FlatVoxelWorld maze = buildDetourMazeArena();
        MovementGoal mazeGoal = new MovementGoal(40, 5, 10, 0.5, false, false, false, true, true, 600);
        MovementGoal digPlaceGoal = new MovementGoal(40, 5, 10, 0.5, true, true, false, true, true, 600);
        MovementGoal flyGoal = new MovementGoal(40, 8, 10, 0.5, false, false, true, false, true, 600);

        PlanResult refMaze = Pathfinder3D.findPath(maze, 3, 2, 10, mazeGoal, opts4k);
        PlanResult ref80 = Pathfinder3D.findPath(longCorridor, 4, 2, 9, goal80, opts4k);
        assertTrue(refMaze.reached() && ref80.reached());

        for (int i = 0; i < 16; i++) {
            PlanResult rDig = Pathfinder3D.findPath(maze, 3, 2, 10, digPlaceGoal, opts4k);
            PlanResult rFly = Pathfinder3D.findPath(maze, 3, 2, 10, flyGoal, opts4k);
            PlanResult rCap = Pathfinder3D.findPath(maze, 3, 2, 10, mazeGoal, new PlanOptions(25, true));
            PlanResult rMazeAgain = Pathfinder3D.findPath(maze, 3, 2, 10, mazeGoal, opts4k);
            PlanResult r80Again = Pathfinder3D.findPath(longCorridor, 4, 2, 9, goal80, opts4k);

            assertTrue(rDig.reached() && rFly.reached() && rMazeAgain.reached() && r80Again.reached());
            assertTrue(rCap.nodesExpanded() <= 25);
            assertEquals(refMaze.totalCost(), rMazeAgain.totalCost(), 1e-2,
                    "Repeated maze query must be deterministic across pool reuse");
            assertEquals(ref80.totalCost(), r80Again.totalCost(), 1e-2,
                    "Repeated 80-block query must be deterministic across pool reuse");
        }

        // Concurrent 4-thread isolation stress (catches unsynchronized/shared pool corruption).
        ExecutorService pool = Executors.newFixedThreadPool(4);
        try {
            CountDownLatch start = new CountDownLatch(1);
            List<Future<Integer>> futures = new ArrayList<>();
            for (int t = 0; t < 4; t++) {
                final int tid = t;
                futures.add(pool.submit((Callable<Integer>) () -> {
                    start.await(5, TimeUnit.SECONDS);
                    int okCount = 0;
                    for (int iter = 0; iter < 25; iter++) {
                        if ((tid + iter) % 3 == 0) {
                            PlanResult r = Pathfinder3D.findPath(maze, 3, 2, 10, mazeGoal, opts4k);
                            assertTrue(r.reached());
                            assertValidPath(maze, r, mazeGoal);
                        } else if ((tid + iter) % 3 == 1) {
                            PlanResult r = Pathfinder3D.findPath(longCorridor, 4, 2, 9, goal80, opts4k);
                            assertTrue(r.reached());
                            assertValidPath(longCorridor, r, goal80);
                        } else {
                            PlanResult r = Pathfinder3D.findPath(maze, 3, 2, 10, mazeGoal, new PlanOptions(80, true));
                            assertTrue(r.nodesExpanded() <= 80);
                            assertValidPath(maze, r, mazeGoal);
                        }
                        okCount++;
                    }
                    return okCount;
                }));
            }
            start.countDown();
            for (Future<Integer> f : futures) {
                assertEquals(25, f.get(30, TimeUnit.SECONDS));
            }
        } finally {
            pool.shutdownNow();
        }

        // Micro-benchmark & tick-budget safety check (safe on both baseline and Track 1 optimized).
        BenchStats mazeBench = benchmark("Pathfinder3D.detour_maze_48x20x48", 15, 40, () -> {
            PlanResult r = Pathfinder3D.findPath(maze, 3, 2, 10, mazeGoal, opts4k);
            return r.nodesExpanded() * 31L + r.waypoints().size();
        });
        BenchStats longBench = benchmark("Pathfinder3D.corridor_80_blocks", 10, 30, () -> {
            PlanResult r = Pathfinder3D.findPath(longCorridor, 4, 2, 9, goal80, opts4k);
            return r.nodesExpanded() * 31L + r.waypoints().size();
        });
        assertTrue(mazeBench.p95Ms < ONE_TICK_MS,
                "Pathfinder3D detour maze p95 exceeded 1 server tick (50 ms): " + mazeBench);
        assertTrue(longBench.p95Ms < ONE_TICK_MS,
                "Pathfinder3D 80-block corridor p95 exceeded 1 server tick (50 ms): " + longBench);
    }

    @Test
    void companionPathNavigatorPureNavigationAndStuckRecoveryInvariants() {
        assertEquals(25.0, CompanionPathNavigator.distanceSq3D(1, 2, 3, 4, 6, 3), 1e-6);
        assertTrue(CompanionPathNavigator.shouldTeleportFollow(5.0, 48.0, false),
                "Cross-dimension follow must allow teleport");
        assertTrue(CompanionPathNavigator.shouldTeleportFollow(60.0, 48.0, true));
        assertFalse(CompanionPathNavigator.shouldTeleportFollow(20.0, 48.0, true));
        assertFalse(CompanionPathNavigator.shouldTeleportFollow(Double.NaN, 48.0, true));

        assertTrue(CompanionPathNavigator.isTargetChanged(0, 0, 0, 2.0, 0, 0, 1.5));
        assertFalse(CompanionPathNavigator.isTargetChanged(0, 0, 0, 1.0, 0, 0, 1.5));

        // Multi-tier stuck recovery progression -> GIVE_UP only after MAX_RECOVERY_CYCLES.
        assertEquals(RecoveryAction.NONE, CompanionPathNavigator.evaluateStuckRecovery(0, 0));
        assertEquals(RecoveryAction.JUMP_AND_CLEAR_FOLIAGE,
                CompanionPathNavigator.evaluateStuckRecovery(CompanionPathNavigator.STUCK_TIER1_TICKS, 0));
        assertEquals(RecoveryAction.STRAFE_AND_REPATH,
                CompanionPathNavigator.evaluateStuckRecovery(CompanionPathNavigator.STUCK_TIER2_TICKS, 0));
        assertEquals(RecoveryAction.FLANK_WAYPOINT,
                CompanionPathNavigator.evaluateStuckRecovery(CompanionPathNavigator.STUCK_TIER3_TICKS, 0));
        assertEquals(RecoveryAction.NEXT_CYCLE_FLANK,
                CompanionPathNavigator.evaluateStuckRecovery(CompanionPathNavigator.STUCK_CYCLE_LIMIT_TICKS, 0));
        assertEquals(RecoveryAction.GIVE_UP,
                CompanionPathNavigator.evaluateStuckRecovery(
                        CompanionPathNavigator.STUCK_CYCLE_LIMIT_TICKS,
                        CompanionPathNavigator.MAX_RECOVERY_CYCLES - 1));

        // Stepped intermediate waypoint projects accurately along straight and rotated headings.
        double[] straight = CompanionPathNavigator.computeSteppedWaypoint(0, 64, 0, 0, 74, 20, 10.0, 0.0);
        assertEquals(0.0, straight[0], 1e-4);
        assertEquals(69.0, straight[1], 1e-4);
        assertEquals(10.0, straight[2], 1e-4);

        double[] flank90 = CompanionPathNavigator.computeSteppedWaypoint(0, 64, 0, 0, 64, 20, 10.0, 90.0);
        assertEquals(10.0, Math.hypot(flank90[0], flank90[2]), 1e-4);
        assertEquals(0.0, flank90[2], 1e-4);
    }

    // =========================================================================
    // 5. CompanionRangedCombat: Ballistic Lead, Physics Fidelity & TaCZ Safety
    // =========================================================================

    @Test
    void rangedCombatBallisticLeadAcrossAllWeaponClassesAndDiscreteTrajectoryAccuracy() {
        double[][] weaponProfiles = {
                {CompanionRangedCombat.BOW_PROJECTILE_SPEED, CompanionRangedCombat.ARROW_GRAVITY},
                {CompanionRangedCombat.CROSSBOW_PROJECTILE_SPEED, CompanionRangedCombat.ARROW_GRAVITY},
                {CompanionRangedCombat.TRIDENT_PROJECTILE_SPEED, CompanionRangedCombat.TRIDENT_GRAVITY},
                {TaczCompanionBridge.DEFAULT_BULLET_SPEED_BLOCKS_PER_TICK, TaczCompanionBridge.DEFAULT_BULLET_GRAVITY_PER_TICK_SQ}
        };
        double[] ranges = {10.0, 20.0, 30.0};
        double[] elevs = {-4.0, 0.0, 4.0};

        // 5a. Stationary targets across ranges, elevations, and all 4 weapon classes.
        for (double[] wp : weaponProfiles) {
            double speed = wp[0];
            double gravity = wp[1];
            double drag = speed >= 6.0 ? 0.995 : 0.99;

            float prevFlatPitch = Float.POSITIVE_INFINITY;
            for (double range : ranges) {
                BallisticAim flat = CompanionRangedCombat.computeBallisticAim(
                        0.0, 65.62, 0.0,
                        0.0, 65.62, range,
                        0.0, 0.0, 0.0,
                        speed, gravity);
                assertTrue(flat.valid(), "Ballistic aim must be valid for speed=" + speed + " range=" + range);
                assertTrue(Float.isFinite(flat.yawDeg()) && Float.isFinite(flat.pitchDeg()));
                if (range > speed * 1.1) {
                    assertTrue(flat.pitchDeg() < 0.0F,
                            "Gravity-compensated flat shot (t > 1 tick) must pitch upward (< 0 deg), got " + flat.pitchDeg());
                } else {
                    assertTrue(Math.abs(flat.pitchDeg()) < 0.5F,
                            "Sub-tick flat shot must aim nearly horizontal, got " + flat.pitchDeg());
                }
                assertTrue(flat.pitchDeg() < prevFlatPitch,
                        "Longer range must pitch higher (more negative): prev=" + prevFlatPitch + " cur=" + flat.pitchDeg());
                prevFlatPitch = flat.pitchDeg();

                for (double dy : elevs) {
                    BallisticAim aim = CompanionRangedCombat.computeBallisticAim(
                            0.0, 65.62, 0.0,
                            0.0, 65.62 + dy, range,
                            0.0, 0.0, 0.0,
                            speed, gravity);
                    assertTrue(aim.valid());
                    double miss = simulateDiscreteProjectileMiss(
                            0.0, 65.62, 0.0,
                            aim.directionVector(), speed, drag, gravity,
                            0.0, 65.62 + dy, range,
                            0.0, 0.0, 0.0, 60);
                    assertTrue(miss < 1.0,
                            String.format(Locale.ROOT,
                                    "Stationary discrete trajectory miss=%.3f too large (speed=%.2f range=%.1f dy=%.1f)",
                                    miss, speed, range, dy));
                }
            }
        }

        // 5b. Faster projectiles require strictly less drop compensation at 25m.
        BallisticAim rifle = CompanionRangedCombat.computeBallisticAim(
                0, 65, 0, 0, 65, 25, 0, 0, 0,
                RangedWeaponKind.TACZ_GUN.defaultSpeed(), RangedWeaponKind.TACZ_GUN.defaultGravity());
        BallisticAim crossbow = CompanionRangedCombat.computeBallisticAim(
                0, 65, 0, 0, 65, 25, 0, 0, 0,
                RangedWeaponKind.CROSSBOW.defaultSpeed(), RangedWeaponKind.CROSSBOW.defaultGravity());
        BallisticAim bow = CompanionRangedCombat.computeBallisticAim(
                0, 65, 0, 0, 65, 25, 0, 0, 0,
                RangedWeaponKind.BOW.defaultSpeed(), RangedWeaponKind.BOW.defaultGravity());
        BallisticAim trident = CompanionRangedCombat.computeBallisticAim(
                0, 65, 0, 0, 65, 25, 0, 0, 0,
                RangedWeaponKind.TRIDENT.defaultSpeed(), RangedWeaponKind.TRIDENT.defaultGravity());
        assertTrue(Math.abs(rifle.pitchDeg()) < Math.abs(crossbow.pitchDeg())
                        && Math.abs(crossbow.pitchDeg()) <= Math.abs(bow.pitchDeg()) + 0.05F
                        && Math.abs(bow.pitchDeg()) < Math.abs(trident.pitchDeg()),
                "Expected |rifle| < |crossbow| <= |bow| < |trident| drop pitch");

        // 5c. Moving target lead across cardinal & diagonal velocities beats un-led aiming!
        double[][] moveCases = {
                {0.22, 0.0, 0.0},
                {-0.22, 0.0, 0.0},
                {0.16, 0.0, -0.14},
                {-0.15, 0.0, 0.15}
        };
        for (double[] vel : moveCases) {
            BallisticAim led = CompanionRangedCombat.computeBallisticAim(
                    0.0, 65.62, 0.0,
                    0.0, 65.62, 20.0,
                    vel[0], vel[1], vel[2],
                    CompanionRangedCombat.BOW_PROJECTILE_SPEED,
                    CompanionRangedCombat.ARROW_GRAVITY);
            BallisticAim unled = CompanionRangedCombat.computeBallisticAim(
                    0.0, 65.62, 0.0,
                    0.0, 65.62, 20.0,
                    0.0, 0.0, 0.0,
                    CompanionRangedCombat.BOW_PROJECTILE_SPEED,
                    CompanionRangedCombat.ARROW_GRAVITY);
            assertTrue(led.valid() && unled.valid());
            if (vel[0] > 0) {
                assertTrue(led.predictedX() > 0.5 && led.yawDeg() < -1.0F,
                        "+X moving target must lead +X (yaw < 0): " + led);
            } else {
                assertTrue(led.predictedX() < -0.5 && led.yawDeg() > 1.0F,
                        "-X moving target must lead -X (yaw > 0): " + led);
            }
            double ledMiss = simulateDiscreteProjectileMiss(
                    0.0, 65.62, 0.0,
                    led.directionVector(), CompanionRangedCombat.BOW_PROJECTILE_SPEED, 0.99,
                    CompanionRangedCombat.ARROW_GRAVITY,
                    0.0, 65.62, 20.0,
                    vel[0], vel[1], vel[2], 45);
            double unledMiss = simulateDiscreteProjectileMiss(
                    0.0, 65.62, 0.0,
                    unled.directionVector(), CompanionRangedCombat.BOW_PROJECTILE_SPEED, 0.99,
                    CompanionRangedCombat.ARROW_GRAVITY,
                    0.0, 65.62, 20.0,
                    vel[0], vel[1], vel[2], 45);
            assertTrue(ledMiss < 1.25 && ledMiss < unledMiss,
                    String.format(Locale.ROOT,
                            "Led aim (miss=%.3f) must hit accurately and beat unled (miss=%.3f) for vel=(%.2f,%.2f)",
                            ledMiss, unledMiss, vel[0], vel[2]));
        }

        // 5d. Adversarial / non-finite / unreachable / clamped-velocity edge cases never return NaN.
        assertFalse(CompanionRangedCombat.computeBallisticAim(
                Double.NaN, 0, 0, 10, 0, 0, 0, 0, 0, 3.0, 0.05).valid());
        assertFalse(CompanionRangedCombat.computeBallisticAim(
                0, 0, 0, Double.POSITIVE_INFINITY, 0, 0, 0, 0, 0, 3.0, 0.05).valid());
        assertFalse(CompanionRangedCombat.computeBallisticAim(
                3, 64, 3, 3, 64, 3, 0, 0, 0, 3.0, 0.05).valid());
        BallisticAim extremeRange = CompanionRangedCombat.computeBallisticAim(
                0, 65, 0, 0, 65, 300, 100.0, 50.0, -100.0, 3.0, 0.05);
        assertTrue(extremeRange.valid());
        assertTrue(Float.isFinite(extremeRange.yawDeg()) && Float.isFinite(extremeRange.pitchDeg()));
        assertTrue(extremeRange.pitchDeg() >= -89.0F && extremeRange.pitchDeg() <= 89.0F);

        // 5e. CombatWeaponController + TaczCompanionBridge pure contracts & zero-TaCZ safety.
        assertEquals(WeaponType.TACZ_FIREARM, CombatWeaponController.detectWeaponType("tacz:modern_kinetic_gun"));
        assertEquals(WeaponType.POINTBLANK_FIREARM, CombatWeaponController.detectWeaponType("pointblank:m4a1"));
        assertEquals(WeaponType.JEG_FIREARM, CombatWeaponController.detectWeaponType("jeg:assault_rifle"));
        assertEquals(WeaponType.NTGL_FIREARM, CombatWeaponController.detectWeaponType("ntgl:minigun"));
        assertEquals(WeaponType.BOW, CombatWeaponController.detectWeaponType("minecraft:bow"));
        assertEquals(WeaponType.CROSSBOW, CombatWeaponController.detectWeaponType("minecraft:crossbow"));
        assertEquals(WeaponType.OTHER, CombatWeaponController.detectWeaponType("tacz:ammo"));

        float hipRecoil = CombatWeaponController.computeRecoilCompensationPitch(WeaponType.TACZ_FIREARM, 2, false, 0.5f);
        float adsRecoil = CombatWeaponController.computeRecoilCompensationPitch(WeaponType.TACZ_FIREARM, 2, true, 0.5f);
        assertTrue(hipRecoil > adsRecoil && adsRecoil > 0.0f);
        assertEquals(0.0f, CombatWeaponController.computeRecoilCompensationPitch(WeaponType.MELEE, 2, false, 0.5f));
        assertTrue(CombatWeaponController.computeShotIntervalMs(600.0) == 100L);
        assertTrue(CombatWeaponController.computeShotIntervalTicks(600.0) == 2);
        assertEquals("auto", CombatWeaponController.normalizeFireMode("FULL_AUTO"));
        assertEquals("burst", CombatWeaponController.normalizeFireMode("BURST"));
        assertEquals("semi", CombatWeaponController.normalizeFireMode("SEMI"));
        assertFalse(CombatWeaponController.matchesModKeyMapping("key.pointblack.scope_switch", "pointblank", "pointblank", "scope"));
        assertTrue(CombatWeaponController.matchesModKeyMapping("key.tacz.reload", "key.category.tacz", "tacz", "reload"));

        assertFalse(TaczCompanionBridge.isTaczLoaded());
        assertTrue(TaczCompanionBridge.isTaczGunId("tacz:modern_kinetic_gun"));
        assertFalse(TaczCompanionBridge.isTaczGunId("tacz:ammo_box"));
        assertEquals(TaczCompanionBridge.ANIM_PISTOL_ADS, TaczCompanionBridge.adsAnimationFor("pistol"));
        assertEquals(TaczCompanionBridge.ANIM_PISTOL_RECOIL, TaczCompanionBridge.recoilAnimationFor("tacz:glock_17"));
        assertEquals(TaczCompanionBridge.ANIM_RIFLE_ADS, TaczCompanionBridge.adsAnimationFor("rifle"));
        assertEquals(TaczCompanionBridge.ANIM_RIFLE_RECOIL, TaczCompanionBridge.recoilAnimationFor("tacz:ak47"));
        assertEquals(TaczCompanionBridge.ANIM_GUN_RELOAD, TaczCompanionBridge.reloadAnimation());
        assertTrue(TaczCompanionBridge.scoreTaczGunCandidate(true, true, false, 30, 60, "rifle")
                > TaczCompanionBridge.scoreTaczGunCandidate(false, true, false, 0, 60, "rifle"));
        assertEquals(0.0, TaczCompanionBridge.scoreTaczGunCandidate(true, true, true, 30, 60, "rifle"), 1e-6);
    }

    private static double simulateDiscreteProjectileMiss(
            double sx, double sy, double sz,
            Vec3 launchDir,
            double speed,
            double drag,
            double gravity,
            double tx0, double ty0, double tz0,
            double tvx, double tvy, double tvz,
            int maxTicks
    ) {
        double px = sx;
        double py = sy;
        double pz = sz;
        double vx = launchDir.x * speed;
        double vy = launchDir.y * speed;
        double vz = launchDir.z * speed;
        double minDist = Double.MAX_VALUE;
        for (int t = 1; t <= maxTicks; t++) {
            double prevPx = px;
            double prevPy = py;
            double prevPz = pz;
            px += vx;
            py += vy;
            pz += vz;
            vx *= drag;
            vy = vy * drag - gravity;
            vz *= drag;

            double tx = tx0 + tvx * t;
            double ty = ty0 + tvy * t;
            double tz = tz0 + tvz * t;
            double segDistSq = CompanionRangedCombat.pointToSegmentDistanceSq(
                    tx, ty, tz, prevPx, prevPy, prevPz, px, py, pz);
            minDist = Math.min(minDist, Math.sqrt(segDistSq));
        }
        return minDist;
    }

    // =========================================================================
    // 6. CompanionRangedCombat: Friendly-Fire LOS Rejection & Mode Hysteresis
    // =========================================================================

    @Test
    void rangedCombatFriendlyFireLosRejectionHysteresisAndBenchmark() {
        // 6a. Ally standing at 25%, 50%, 75% along firing axis MUST reject fire.
        for (double frac : new double[]{0.25, 0.50, 0.75}) {
            double az = 20.0 * frac;
            assertTrue(CompanionRangedCombat.isFriendlyInLineOfFire(
                            0.0, 65.6, 0.0, 0.0, 65.6, 20.0,
                            0.0, 64.0, az, 0.3, 1.8),
                    "Ally directly in firing lane at z=" + az + " must block shot");
        }

        // 6b. Ally grazing within safety corridor margin (0.3 + 0.55 = 0.85m XZ) MUST reject fire.
        assertTrue(CompanionRangedCombat.isFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 65.6, 20.0,
                0.70, 64.0, 10.0, 0.3, 1.8),
                "Ally inside horizontal friendly-fire margin must block shot");
        assertTrue(CompanionRangedCombat.isFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 65.6, 20.0,
                -0.70, 64.0, 10.0, 0.3, 1.8));

        // 6c. 3D sloped firing line crossing elevated ally MUST reject fire.
        assertTrue(CompanionRangedCombat.isFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 75.6, 20.0,
                0.0, 69.5, 10.0, 0.3, 1.8),
                "Ally intercepting sloped 3D firing line must block shot");

        // 6d. Ally safely off-axis, behind shooter, far above, or well beyond target MUST allow fire.
        assertFalse(CompanionRangedCombat.isFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 65.6, 20.0,
                3.0, 64.0, 10.0, 0.3, 1.8));
        assertFalse(CompanionRangedCombat.isFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 65.6, 20.0,
                0.0, 64.0, -3.0, 0.3, 1.8));
        assertFalse(CompanionRangedCombat.isFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 65.6, 20.0,
                0.0, 70.0, 10.0, 0.3, 1.8));
        assertFalse(CompanionRangedCombat.isFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 65.6, 12.0,
                0.0, 64.0, 18.0, 0.3, 1.8));

        // 6e. Exact 3D slab intersection & point-to-segment distance edge cases.
        assertTrue(CompanionRangedCombat.segmentIntersectsBox(
                0, 0.5, 0.5, 5, 0.5, 0.5, 2, 0, 0, 3, 1, 1), "Axis-parallel +X hit");
        assertFalse(CompanionRangedCombat.segmentIntersectsBox(
                0, 2.5, 0.5, 5, 2.5, 0.5, 2, 0, 0, 3, 1, 1), "Axis-parallel +X miss");
        assertTrue(CompanionRangedCombat.segmentIntersectsBox(
                2.5, 0.5, 0.5, 2.6, 0.5, 0.5, 2, 0, 0, 3, 1, 1), "Segment entirely inside box");
        assertFalse(CompanionRangedCombat.segmentIntersectsBox(
                4, 0.5, 0.5, 8, 0.5, 0.5, 2, 0, 0, 3, 1, 1), "Segment starts past box");
        assertEquals(0.0, CompanionRangedCombat.pointToSegmentDistanceSq(5, 0, 0, 0, 0, 0, 10, 0, 0), 1e-6);
        assertEquals(4.0, CompanionRangedCombat.pointToSegmentDistanceSq(5, 2, 0, 0, 0, 0, 10, 0, 0), 1e-6);
        assertEquals(9.0, CompanionRangedCombat.pointToSegmentDistanceSq(-3, 0, 0, 0, 0, 0, 10, 0, 0), 1e-6);
        assertEquals(25.0, CompanionRangedCombat.pointToSegmentDistanceSq(3, 4, 0, 0, 0, 0, 0, 0, 0), 1e-6);

        // 6f. Fail-safe protected target & undead splash potion rejection.
        assertTrue(CompanionRangedCombat.isProtectedTarget(null, null));
        assertFalse(CompanionRangedCombat.isEffectUsefulAgainstTarget("minecraft:instant_damage", true, true));
        assertFalse(CompanionRangedCombat.isEffectUsefulAgainstTarget("minecraft:poison", true, true));
        assertFalse(CompanionRangedCombat.isEffectUsefulAgainstTarget("minecraft:regeneration", false, false));
        assertTrue(CompanionRangedCombat.isEffectUsefulAgainstTarget("minecraft:instant_damage", true, false));
        assertTrue(CompanionRangedCombat.isEffectUsefulAgainstTarget("minecraft:weakness", true, true));

        // 6g. Combat mode selector & anti-oscillation hysteresis matrix.
        assertEquals(CombatDecision.NONE, CompanionRangedCombat.decideCombatMode("passive", 12.0, true, true, false));
        assertEquals(CombatDecision.MELEE, CompanionRangedCombat.decideCombatMode("melee", 12.0, true, true, true));
        assertEquals(CombatDecision.RANGED, CompanionRangedCombat.decideCombatMode("ranged", 3.0, true, true, false));
        assertEquals(CombatDecision.HOLD_FIRE, CompanionRangedCombat.decideCombatMode("ranged", 10.0, true, false, false));
        assertEquals(CombatDecision.MELEE, CompanionRangedCombat.decideCombatMode("ranged", 10.0, false, true, false));
        assertEquals(CombatDecision.RANGED, CompanionRangedCombat.decideCombatMode("auto", 6.0, true, true, false));
        assertEquals(CombatDecision.MELEE, CompanionRangedCombat.decideCombatMode("auto", 4.0, true, true, true));
        assertEquals(CombatDecision.RANGED, CompanionRangedCombat.decideCombatMode("auto", 5.0, true, true, true),
                "Hysteresis [4.5, 5.5) keeps RANGED active when already ranged with LOS");
        assertEquals(CombatDecision.MELEE, CompanionRangedCombat.decideCombatMode("auto", 5.0, true, true, false),
                "Hysteresis [4.5, 5.5) stays MELEE when not yet ranged");
        assertEquals(CombatDecision.MELEE, CompanionRangedCombat.decideCombatMode("auto", 5.0, true, false, true),
                "Blocked LOS in hysteresis zone drops back to MELEE");
        assertEquals(CombatDecision.MELEE, CompanionRangedCombat.decideCombatMode("auto", 55.0, true, true, true),
                "Beyond MAX_RANGED_DISTANCE falls back to MELEE approach");
        assertEquals(CombatDecision.NONE, CompanionRangedCombat.decideCombatMode("auto", Double.NaN, true, true, false));
        assertEquals(CombatDecision.NONE, CompanionRangedCombat.decideCombatMode("auto", -1.0, true, true, false));

        // 6h. Throughput benchmark: 10,000 ballistic + friendly-fire checks must finish well within 1 tick.
        BenchStats rangedBench = benchmark("CompanionRangedCombat.ballistic_and_los_10k", 5, 15, () -> {
            long acc = 0L;
            for (int i = 0; i < 10_000; i++) {
                double z = 8.0 + (i & 31);
                BallisticAim a = CompanionRangedCombat.computeBallisticAim(
                        0.0, 65.62, 0.0, (i & 7) - 3.5, 65.62, z,
                        0.15, 0.0, -0.05,
                        CompanionRangedCombat.BOW_PROJECTILE_SPEED,
                        CompanionRangedCombat.ARROW_GRAVITY);
                if (a.valid()) {
                    acc += Float.floatToRawIntBits(a.pitchDeg());
                }
                if (CompanionRangedCombat.isFriendlyInLineOfFire(
                        0.0, 65.62, 0.0, 0.0, 65.62, z,
                        (i & 3) * 0.6, 64.0, z * 0.5, 0.3, 1.8)) {
                    acc++;
                }
            }
            return acc;
        });
        assertTrue(rangedBench.p95Ms < ONE_TICK_MS,
                "10k ranged ballistic + LOS checks exceeded 1 tick (50 ms): " + rangedBench);
    }

    // =========================================================================
    // 7. SurvivalReflexEngine: Fall / Lava / Food Priority & <1 Tick Bounds
    // =========================================================================

    @Test
    void survivalReflexFallLavaFoodShieldAndEquipmentPriorities() {
        // 7a. Fall / MLG rescue priority gates.
        assertTrue(SurvivalReflexEngine.shouldWaterMlg(5.0, 2.5, false, false, true, true));
        assertTrue(SurvivalReflexEngine.shouldWaterMlg(12.0, 4.9, false, false, true, true));
        assertFalse(SurvivalReflexEngine.shouldWaterMlg(4.0, 2.0, false, false, true, true),
                "Exact threshold (<= 4.0) should not trigger MLG");
        assertFalse(SurvivalReflexEngine.shouldWaterMlg(10.0, 5.5, false, false, true, true),
                "Ground > 5m below should wait before deploying water");
        assertFalse(SurvivalReflexEngine.shouldWaterMlg(10.0, -1.0, false, false, true, true));
        assertFalse(SurvivalReflexEngine.shouldWaterMlg(10.0, 2.0, true, false, true, true));
        assertFalse(SurvivalReflexEngine.shouldWaterMlg(10.0, 0.0, false, true, true, true));
        assertFalse(SurvivalReflexEngine.shouldWaterMlg(10.0, 2.0, false, false, false, true));
        assertFalse(SurvivalReflexEngine.shouldWaterMlg(10.0, 2.0, false, false, true, false));
        assertTrue(SurvivalReflexEngine.shouldWaterMlg(3.5, 2.0, false, false, true, true, 3.0),
                "Custom MLG fall threshold must be respected");

        // 7b. Drowning rescue & low-HP retreat gates.
        assertTrue(SurvivalReflexEngine.shouldRescueDrowning(40, 80, true, false));
        assertFalse(SurvivalReflexEngine.shouldRescueDrowning(80, 80, true, false));
        assertFalse(SurvivalReflexEngine.shouldRescueDrowning(40, 80, false, false));
        assertFalse(SurvivalReflexEngine.shouldRescueDrowning(10, 80, true, true));

        assertTrue(SurvivalReflexEngine.shouldRetreat(5.0f, 6.0f, true));
        assertFalse(SurvivalReflexEngine.shouldRetreat(5.0f, 6.0f, false));
        assertFalse(SurvivalReflexEngine.shouldRetreat(12.0f, 6.0f, true));

        // 7c. Smart food & drink priority (conserve golden apples on healthy/minor scrapes, boost when low HP).
        assertTrue(SurvivalReflexEngine.shouldEat(6, 20.0f, 20.0f, 14), "Starvation <= 6 always eats");
        assertTrue(SurvivalReflexEngine.shouldEat(14, 20.0f, 20.0f, 14));
        assertTrue(SurvivalReflexEngine.shouldEat(18, 12.0f, 20.0f, 14), "Low HP eats to regen when food < 20");
        assertFalse(SurvivalReflexEngine.shouldEat(18, 18.0f, 20.0f, 14));
        assertFalse(SurvivalReflexEngine.shouldEat(20, 8.0f, 20.0f, 14));
        assertFalse(SurvivalReflexEngine.shouldEat(10, 10.0f, 20.0f, 14, 0.7f, false, false));
        assertFalse(SurvivalReflexEngine.shouldEat(10, 10.0f, 20.0f, 14, 0.7f, true, true));

        assertTrue(SurvivalReflexEngine.shouldDrink(10, 12, true, false));
        assertFalse(SurvivalReflexEngine.shouldDrink(15, 12, true, false));
        assertFalse(SurvivalReflexEngine.shouldDrink(-1, 12, true, false));
        assertFalse(SurvivalReflexEngine.shouldDrink(5, 12, false, false));
        assertFalse(SurvivalReflexEngine.shouldDrink(5, 12, true, true));

        double carrot = SurvivalReflexEngine.chooseBestFoodScore("minecraft:golden_carrot", 6, 14.4f, false, false);
        double steak = SurvivalReflexEngine.chooseBestFoodScore("minecraft:cooked_beef", 8, 12.8f, false, false);
        double bread = SurvivalReflexEngine.chooseBestFoodScore("minecraft:bread", 5, 6.0f, false, false);
        double gappleNormal = SurvivalReflexEngine.chooseBestFoodScore("minecraft:golden_apple", 4, 9.6f, false, false);
        double eGappleNormal = SurvivalReflexEngine.chooseBestFoodScore("minecraft:enchanted_golden_apple", 4, 9.6f, false, false);
        double gappleLow = SurvivalReflexEngine.chooseBestFoodScore("minecraft:golden_apple", 4, 9.6f, false, true);
        double eGappleLow = SurvivalReflexEngine.chooseBestFoodScore("minecraft:enchanted_golden_apple", 4, 9.6f, false, true);
        double rotten = SurvivalReflexEngine.chooseBestFoodScore("minecraft:rotten_flesh", 4, 0.8f, false, false);
        double puffer = SurvivalReflexEngine.chooseBestFoodScore("minecraft:pufferfish", 1, 0.2f, false, true);

        assertTrue(carrot > steak && steak > bread, "High-value safe food ordering");
        assertTrue(carrot > gappleNormal && steak > gappleNormal && carrot > eGappleNormal,
                "Conserve golden apples when HP is not critically low");
        assertTrue(eGappleLow > gappleLow && gappleLow > carrot,
                "Prioritize enchanted & regular golden apples during critical low HP");
        assertTrue(bread > rotten && rotten < 0.0 && puffer < 0.0,
                "Harmful foods must always score strongly negative");
        assertTrue(SurvivalReflexEngine.isHarmfulFoodId("minecraft:spider_eye"));
        assertTrue(SurvivalReflexEngine.isHarmfulFoodId("minecraft:chorus_fruit"));
        assertFalse(SurvivalReflexEngine.isHarmfulFoodId("minecraft:cooked_beef"));
        assertTrue(SurvivalReflexEngine.isDrinkItemId("toughasnails:purified_water_bottle"));
        assertTrue(SurvivalReflexEngine.isDrinkItemId("minecraft:water_bottle"));
        assertFalse(SurvivalReflexEngine.isDrinkItemId("minecraft:lava_bucket"));

        // 7d. Shield, projectile, danger audio, torch, and armor invariants.
        assertTrue(SurvivalReflexEngine.shouldRaiseShield("minecraft:creeper", 5.5, 8.0, true, false));
        assertTrue(SurvivalReflexEngine.shouldRaiseShield("minecraft:tnt", 7.0, 8.0, false, false));
        assertTrue(SurvivalReflexEngine.shouldRaiseShield("minecraft:skeleton", 7.5, 8.0, false, false));
        assertTrue(SurvivalReflexEngine.shouldRaiseShield("unknown", 9.0, 8.0, false, true));
        assertFalse(SurvivalReflexEngine.shouldRaiseShield("minecraft:zombie", 7.0, 8.0, false, false));

        assertTrue(SurvivalReflexEngine.isIncomingProjectile(0, 65, 0, 0, 65, 8, 0, 0, -1.5, 1.0),
                "Arrow flying straight at player must trigger incoming-projectile reflex");
        assertFalse(SurvivalReflexEngine.isIncomingProjectile(0, 65, 0, 0, 65, 8, 0, 0, 1.5, 1.0),
                "Arrow flying away must not trigger shield");
        assertFalse(SurvivalReflexEngine.isIncomingProjectile(0, 65, 0, 0, 65, 8, 1.5, 0, 0, 1.0),
                "Perpendicular arrow must not trigger shield");
        assertFalse(SurvivalReflexEngine.isIncomingProjectile(0, 65, 0, 0, 65, 20, 0, 0, -1.5, 1.0),
                "Out-of-range projectile (> 12m) ignored");

        assertTrue(SurvivalReflexEngine.isDangerAudioSound("minecraft:entity.creeper.primed", "DANGER"));
        assertTrue(SurvivalReflexEngine.isDangerAudioSound("minecraft:entity.warden.sonic_boom", "DANGER"));
        assertFalse(SurvivalReflexEngine.isDangerAudioSound("minecraft:entity.creeper.primed", "AMBIENT"));
        assertFalse(SurvivalReflexEngine.isDangerAudioSound("minecraft:block.stone.step", "DANGER"));

        // Never place torches in lava or water; reject redstone torches.
        assertTrue(SurvivalReflexEngine.shouldPlaceTorch(0, true, true, false, false));
        assertFalse(SurvivalReflexEngine.shouldPlaceTorch(0, true, true, false, true), "Never place torch in lava");
        assertFalse(SurvivalReflexEngine.shouldPlaceTorch(0, true, true, true, false), "Never place torch in water");
        assertFalse(SurvivalReflexEngine.shouldPlaceTorch(4, true, true, false, false));
        assertTrue(SurvivalReflexEngine.isTorchItemId("minecraft:torch"));
        assertTrue(SurvivalReflexEngine.isTorchItemId("minecraft:soul_torch"));
        assertFalse(SurvivalReflexEngine.isTorchItemId("minecraft:redstone_torch"));

        // Armor scoring protects nearly-broken mending gear & respects tiers without replacing elytra.
        double healthyNetherite = SurvivalReflexEngine.computeArmorScore(8.0, 3.0, 4, 0.90);
        double nearlyBrokenNetherite = SurvivalReflexEngine.computeArmorScore(8.0, 3.0, 4, 0.02);
        double healthyIron = SurvivalReflexEngine.computeArmorScore(6.0, 0.0, 0, 0.90);
        assertTrue(healthyNetherite > healthyIron && healthyIron > nearlyBrokenNetherite);
        assertEquals(0.0, SurvivalReflexEngine.estimateArmorFromId("minecraft:elytra", "chest"), 1e-6);
        assertTrue(SurvivalReflexEngine.estimateArmorFromId("minecraft:netherite_chestplate", "chest")
                > SurvivalReflexEngine.estimateArmorFromId("minecraft:diamond_chestplate", "chest"));

        // Slot mapping & angle math.
        assertEquals(36, SurvivalReflexEngine.toInventoryMenuSlot(0));
        assertEquals(44, SurvivalReflexEngine.toInventoryMenuSlot(8));
        assertEquals(9, SurvivalReflexEngine.toInventoryMenuSlot(9));
        assertEquals(45, SurvivalReflexEngine.toInventoryMenuSlot(40));
        assertEquals(5, SurvivalReflexEngine.armorMenuSlotForName("helmet"));
        assertEquals(45, SurvivalReflexEngine.armorMenuSlotForName("offhand"));
        assertEquals(-90.0f, SurvivalReflexEngine.yawToDirectionDeg(1.0, 0.0), 1e-3f);
        assertEquals(0.0f, SurvivalReflexEngine.yawToDirectionDeg(0.0, 1.0), 1e-3f);

        // Lifecycle safety outside Minecraft runtime.
        SurvivalReflexEngine engine = new SurvivalReflexEngine();
        assertFalse(engine.isEnabled());
        engine.setEnabled(true);
        assertTrue(engine.isEnabled());
        engine.setEnabled(false);
        assertFalse(engine.isEnabled());
        assertDoesNotThrow(engine::shutdown);
    }

    @Test
    void survivalReflexFullCycleCompletesStrictlyUnderOneTick() {
        String[] foods = {
                "minecraft:golden_carrot", "minecraft:cooked_beef", "minecraft:bread",
                "minecraft:golden_apple", "minecraft:enchanted_golden_apple", "minecraft:rotten_flesh"
        };
        int[] nutr = {6, 8, 5, 4, 4, 4};
        float[] sat = {14.4f, 12.8f, 6.0f, 9.6f, 9.6f, 0.8f};

        // Measure 1,000 complete multi-reflex evaluation cycles -> each individual cycle must be << 1 tick!
        BenchStats reflexBench = benchmark("SurvivalReflexEngine.full_cycle_x1000", 10, 30, () -> {
            long acc = 0L;
            for (int i = 0; i < 1_000; i++) {
                boolean lowHp = (i & 3) == 0;
                if (SurvivalReflexEngine.shouldWaterMlg(6.5, 2.8, false, false, true, true)) acc++;
                if (SurvivalReflexEngine.shouldRescueDrowning(50, 80, true, false)) acc++;
                if (SurvivalReflexEngine.isIncomingProjectile(0, 65, 0, 1, 65, 7, -0.1, 0, -1.4, 1.0)) acc++;
                if (SurvivalReflexEngine.shouldRaiseShield("minecraft:creeper", 5.0, 8.0, lowHp, false)) acc++;
                if (SurvivalReflexEngine.shouldRetreat(lowHp ? 5.0f : 18.0f, 6.0f, true)) acc++;
                if (SurvivalReflexEngine.shouldEat(lowHp ? 14 : 18, lowHp ? 8.0f : 19.0f, 20.0f, 14)) {
                    double best = Double.NEGATIVE_INFINITY;
                    for (int f = 0; f < foods.length; f++) {
                        double sc = SurvivalReflexEngine.chooseBestFoodScore(foods[f], nutr[f], sat[f], false, lowHp);
                        if (sc > best) best = sc;
                    }
                    acc += Double.doubleToRawLongBits(best) & 0xFFL;
                }
                double armor = SurvivalReflexEngine.computeArmorScore(8.0, 3.0, 4, 0.85);
                if (SurvivalReflexEngine.shouldPlaceTorch(0, true, true, false, false)) acc++;
                if (SurvivalReflexEngine.isDangerAudioSound("minecraft:entity.creeper.primed", "DANGER")) acc++;
                acc += (long) armor;
            }
            return acc;
        });

        double perTickMs = reflexBench.p95Ms / 1_000.0;
        assertTrue(perTickMs < 1.0,
                "Single SurvivalReflexEngine evaluation cycle must be << 1 tick (< 1.0 ms), got "
                        + String.format(Locale.ROOT, "%.4f ms", perTickMs));
        assertTrue(reflexBench.p95Ms < ONE_TICK_MS,
                "1,000 SurvivalReflexEngine cycles exceeded 1 server tick (50 ms): " + reflexBench);
    }

    // =========================================================================
    // 8. CompanionMeleeCombat Invariants & Throughput
    // =========================================================================

    @Test
    void meleeCombatThreatWeaponCooldownShieldCritStrafeInvariants() {
        // 8a. Threat scoring priority invariants & non-finite safety.
        assertEquals(0.0, CompanionMeleeCombat.scoreThreat(null), 1e-6);
        ThreatFactors peaceful = new ThreatFactors("minecraft:sheep", false, false, false, false,
                false, false, false, false, false, 1.5, 1.5, 1.0, true);
        assertEquals(0.0, CompanionMeleeCombat.scoreThreat(peaceful), 1e-6);

        ThreatFactors swellingCreeperNearOwner = new ThreatFactors("minecraft:creeper", true, true, false, false,
                true, true, false, false, false, 3.0, 5.0, 1.0, true);
        ThreatFactors calmCreeper = new ThreatFactors("minecraft:creeper", true, false, false, false,
                true, false, false, false, false, 8.0, 8.0, 1.0, true);
        ThreatFactors hurtOwnerZombie = new ThreatFactors("minecraft:zombie", true, true, true, false,
                false, false, false, false, false, 4.0, 6.0, 1.0, true);
        ThreatFactors compAttacker = new ThreatFactors("minecraft:zombie", true, false, false, true,
                false, false, false, false, false, 12.0, 3.0, 1.0, true);
        ThreatFactors witch = new ThreatFactors("minecraft:witch", true, false, false, false,
                false, false, true, true, false, 8.0, 8.0, 1.0, true);
        ThreatFactors nearZombie = new ThreatFactors("minecraft:zombie", true, false, false, false,
                false, false, false, false, false, 8.0, 4.0, 1.0, true);
        ThreatFactors farZombie = new ThreatFactors("minecraft:zombie", true, false, false, false,
                false, false, false, false, false, 20.0, 18.0, 1.0, true);
        ThreatFactors lowHpZombie = new ThreatFactors("minecraft:zombie", true, false, false, false,
                false, false, false, false, false, 8.0, 4.0, 0.15, true);
        ThreatFactors noLosZombie = new ThreatFactors("minecraft:zombie", true, false, false, false,
                false, false, false, false, false, 8.0, 4.0, 1.0, false);

        double sSwell = CompanionMeleeCombat.scoreThreat(swellingCreeperNearOwner);
        double sCalmC = CompanionMeleeCombat.scoreThreat(calmCreeper);
        double sOwner = CompanionMeleeCombat.scoreThreat(hurtOwnerZombie);
        double sComp = CompanionMeleeCombat.scoreThreat(compAttacker);
        double sWitch = CompanionMeleeCombat.scoreThreat(witch);
        double sNear = CompanionMeleeCombat.scoreThreat(nearZombie);
        double sFar = CompanionMeleeCombat.scoreThreat(farZombie);
        double sLowHp = CompanionMeleeCombat.scoreThreat(lowHpZombie);
        double sNoLos = CompanionMeleeCombat.scoreThreat(noLosZombie);

        assertTrue(sSwell > sCalmC && sCalmC > sFar && sFar > 0.0);
        assertTrue(sOwner > sComp && sComp > sFar, "Owner defense must outrank self-defense & distant mobs");
        assertTrue(sWitch > sFar, "Witch must outscore distant generic hostile");
        assertTrue(sNear > sFar, "Closer hostile must outscore farther identical hostile");
        assertTrue(sLowHp >= sNear, "Low-HP finish-off target must score >= full-HP target");
        assertTrue(sNear >= sNoLos, "Target with LOS must score >= target without LOS");

        ThreatFactors nanThreat = new ThreatFactors("minecraft:zombie", true, false, false, true,
                false, false, false, false, false, Double.NaN, Double.POSITIVE_INFINITY, Double.NaN, true);
        double sNan = CompanionMeleeCombat.scoreThreat(nanThreat);
        assertTrue(Double.isFinite(sNan) && sNan > 0.0, "Non-finite ThreatFactors must produce finite score");
        assertTrue(CompanionMeleeCombat.isProtectedTarget(null, null));

        // 8b. Weapon classification, DPS, loadout selection & cooldown bounds.
        assertEquals(MeleeWeaponClass.SWORD, CompanionMeleeCombat.classifyMeleeWeaponId("minecraft:netherite_sword"));
        assertEquals(MeleeWeaponClass.AXE, CompanionMeleeCombat.classifyMeleeWeaponId("minecraft:diamond_axe"));
        assertEquals(MeleeWeaponClass.HAMMER, CompanionMeleeCombat.classifyMeleeWeaponId("minecraft:mace"));
        assertEquals(MeleeWeaponClass.TRIDENT, CompanionMeleeCombat.classifyMeleeWeaponId("minecraft:trident"));
        assertEquals(MeleeWeaponClass.UNARMED, CompanionMeleeCombat.classifyMeleeWeaponId("tacz:modern_kinetic_gun"));
        assertEquals(MeleeWeaponClass.UNARMED, CompanionMeleeCombat.classifyMeleeWeaponId("minecraft:bow"));
        assertEquals(MeleeWeaponClass.UNARMED, CompanionMeleeCombat.classifyMeleeWeaponId("minecraft:shield"));
        assertEquals(MeleeWeaponClass.UNARMED, CompanionMeleeCombat.classifyMeleeWeaponId("minecraft:diamond_pickaxe"));
        assertTrue(CompanionMeleeCombat.isShieldItemId("minecraft:shield"));
        assertFalse(CompanionMeleeCombat.isShieldItemId("mod:shield_generator"));
        assertFalse(CompanionMeleeCombat.isRangedOrFirearmId("minecraft:bowl"));

        assertTrue(CompanionMeleeCombat.computeHeuristicMeleeDps("minecraft:netherite_sword")
                > CompanionMeleeCombat.computeHeuristicMeleeDps("minecraft:iron_sword"));
        assertTrue(CompanionMeleeCombat.computeMeleeDps(8.0, 1.6, 2.0, 1.0)
                > CompanionMeleeCombat.computeMeleeDps(8.0, 1.6, 0.0, 0.2));
        assertEquals(0.0, CompanionMeleeCombat.computeMeleeDps(Double.NaN, 1.6, 0.0, 1.0), 1e-6);

        assertEquals(2, CompanionMeleeCombat.selectBestMeleeWeaponIndex(
                List.of("tacz:modern_kinetic_gun", "minecraft:iron_sword", "minecraft:diamond_sword", "minecraft:shield"),
                new double[]{30.0, 6.0, 7.0, 0.0},
                new double[]{4.0, 1.6, 1.6, 1.0},
                new double[]{1.0, 1.0, 0.9, 1.0}));
        assertEquals(-1, CompanionMeleeCombat.selectBestMeleeWeaponIndex(List.of(), null, null, null));
        assertEquals(1, CompanionMeleeCombat.selectBestShieldIndex(
                List.of("minecraft:diamond_sword", "minecraft:shield"),
                new int[]{1561, 336}, new double[]{1.0, 0.8}));

        // Cooldown strictly clamped in [MIN_ATTACK_COOLDOWN_TICKS, MAX_ATTACK_COOLDOWN_TICKS].
        double[] speeds = {-2.0, 0.0, 0.2, 0.8, 1.0, 1.6, 4.0, 100.0, Double.NaN};
        for (double spd : speeds) {
            for (MeleeWeaponClass cls : MeleeWeaponClass.values()) {
                int cd = CompanionMeleeCombat.computeAttackCooldownTicks(spd, cls);
                assertTrue(cd >= CompanionMeleeCombat.MIN_ATTACK_COOLDOWN_TICKS
                                && cd <= CompanionMeleeCombat.MAX_ATTACK_COOLDOWN_TICKS,
                        "Cooldown out of [12, 20]: spd=" + spd + " cls=" + cls + " cd=" + cd);
            }
        }

        // 8c. Combo cycling, shield raise, crit jump, Levitation apex cap & strafe geometry.
        assertEquals(CompanionMeleeCombat.ANIM_SWORD_SLASH_1,
                CompanionMeleeCombat.selectComboAnimation(MeleeWeaponClass.SWORD, 0));
        assertEquals(CompanionMeleeCombat.ANIM_SWORD_SLASH_2,
                CompanionMeleeCombat.selectComboAnimation(MeleeWeaponClass.SWORD, 1));
        assertEquals(CompanionMeleeCombat.ANIM_SWORD_CLEAVE_3,
                CompanionMeleeCombat.selectComboAnimation(MeleeWeaponClass.SWORD, 2));
        assertEquals(CompanionMeleeCombat.ANIM_SWORD_CLEAVE_3,
                CompanionMeleeCombat.selectComboAnimation(MeleeWeaponClass.SWORD, -1));
        assertEquals(CompanionMeleeCombat.ANIM_AXE_SLAM,
                CompanionMeleeCombat.selectComboAnimation(MeleeWeaponClass.AXE, 2));
        assertEquals(CompanionMeleeCombat.ANIM_AXE_SLAM,
                CompanionMeleeCombat.selectComboAnimation(MeleeWeaponClass.HAMMER, 0));

        assertFalse(CompanionMeleeCombat.shouldRaiseShield(false, true, true, true, 10, 2.0));
        assertTrue(CompanionMeleeCombat.shouldRaiseShield(true, true, false, false, 0, 5.0));
        assertTrue(CompanionMeleeCombat.shouldRaiseShield(true, false, true, false, 0, 12.0));
        assertTrue(CompanionMeleeCombat.shouldRaiseShield(true, false, false, true, 8, 3.0));

        assertTrue(CompanionMeleeCombat.shouldAttemptCritJump(true, false, false, false, 0, 2, 2.5, 0.2, 0.8));
        assertFalse(CompanionMeleeCombat.shouldAttemptCritJump(false, false, false, false, 0, 2, 2.5, 0.2, 0.8));
        assertFalse(CompanionMeleeCombat.shouldAttemptCritJump(true, true, false, false, 0, 2, 2.5, 0.2, 0.8));
        assertFalse(CompanionMeleeCombat.shouldAttemptCritJump(true, false, true, false, 0, 2, 2.5, 0.2, 0.8));
        assertFalse(CompanionMeleeCombat.shouldAttemptCritJump(true, false, false, true, 0, 2, 2.5, 0.2, 0.8));
        assertFalse(CompanionMeleeCombat.shouldAttemptCritJump(true, false, false, false, 0, 2, 2.5, 0.2, 0.2));

        assertTrue(CompanionMeleeCombat.shouldWaitForCritApex(true, false, 0.25, 0));
        assertFalse(CompanionMeleeCombat.shouldWaitForCritApex(true, false, 0.25,
                CompanionMeleeCombat.MAX_PENDING_CRIT_WAIT_TICKS),
                "Crit apex wait must cap at MAX_PENDING_CRIT_WAIT_TICKS to prevent Levitation stall");
        assertFalse(CompanionMeleeCombat.shouldWaitForCritApex(true, false, -0.15, 1),
                "Falling downward should strike immediately, not wait");
        assertFalse(CompanionMeleeCombat.shouldWaitForCritApex(true, true, 0.0, 0));

        assertTrue(CompanionMeleeCombat.isClearableCombatAnimation(CompanionMeleeCombat.ANIM_SHIELD_BLOCK));
        assertTrue(CompanionMeleeCombat.isClearableCombatAnimation(CompanionMeleeCombat.ANIM_SWORD_SLASH_1));
        assertFalse(CompanionMeleeCombat.isClearableCombatAnimation(CompanionMeleeCombat.ANIM_VICTORY_SALUTE));
        assertFalse(CompanionMeleeCombat.isClearableCombatAnimation("hug_warm"));

        // Strafe geometry: opposite signs move opposite laterally; too-close backs off, too-far closes in.
        double[] strafeRight = CompanionMeleeCombat.computeTacticalStrafePoint(0, 64, 0, 0, 64, 3.0, 3.0, 1, 1.6);
        double[] strafeLeft = CompanionMeleeCombat.computeTacticalStrafePoint(0, 64, 0, 0, 64, 3.0, 3.0, -1, 1.6);
        assertEquals(64.0, strafeRight[1], 1e-6);
        assertEquals(1.6, Math.hypot(strafeRight[0], strafeRight[2]), 1e-3);
        assertEquals(-strafeRight[0], strafeLeft[0], 1e-3, "Opposite strafeDir must mirror lateral X");
        double[] tooClose = CompanionMeleeCombat.computeTacticalStrafePoint(0, 64, 0, 0, 64, 1.0, 3.5, 1, 1.6);
        assertTrue(tooClose[2] < 0.0, "Too close to +Z target must back off toward -Z");
        double[] tooFar = CompanionMeleeCombat.computeTacticalStrafePoint(0, 64, 0, 0, 64, 8.0, 2.5, 1, 1.6);
        assertTrue(tooFar[2] > 0.0, "Too far from +Z target must close in toward +Z");

        BenchStats meleeBench = benchmark("CompanionMeleeCombat.threat_and_predicates_10k", 5, 15, () -> {
            long acc = 0L;
            for (int i = 0; i < 10_000; i++) {
                double sc = CompanionMeleeCombat.scoreThreat(swellingCreeperNearOwner);
                if (CompanionMeleeCombat.shouldRaiseShield(true, (i & 1) == 0, false, true, i & 15, 4.0)) acc++;
                if (CompanionMeleeCombat.shouldAttemptCritJump(true, false, false, false, 0, 2, 2.4, 0.1, 0.9)) acc++;
                acc += (long) sc;
            }
            return acc;
        });
        assertTrue(meleeBench.p95Ms < ONE_TICK_MS,
                "10k melee threat + predicate checks exceeded 1 tick (50 ms): " + meleeBench);
    }

    // =========================================================================
    // 9. SafeMinerTask: Hazard Gate, Geometry, Tool Guards & Throughput
    // =========================================================================

    @Test
    void safeMinerHazardGateGeometryToolGuardsAndThroughputInvariants() {
        BlockClassifier allStone = (x, y, z) -> "minecraft:stone";

        // 9a. Safe solid stone & ore pass cleanly.
        HazardReport safe = SafeMinerTask.evaluateSafetyAt(10, 30, -5, allStone);
        assertTrue(safe.safe() && SafeMinerTask.isSafeToBreak(safe) && safe.reasons().isEmpty());
        assertTrue(safe.toJson().get("safe").getAsBoolean());

        // 9b. Null classifier, out-of-world Y, and unbreakable blocks refused.
        assertTrue(SafeMinerTask.evaluateSafetyAt(0, 10, 0, null).hasReason(HazardReason.OUT_OF_WORLD));
        assertTrue(SafeMinerTask.evaluateSafetyAt(0, -65, 0, allStone, -64, 320, false)
                .hasReason(HazardReason.OUT_OF_WORLD));
        for (String unbreakable : List.of("minecraft:bedrock", "minecraft:barrier", "minecraft:reinforced_deepslate")) {
            BlockClassifier w = (x, y, z) -> (x == 0 && y == 10 && z == 0) ? unbreakable : "minecraft:stone";
            HazardReport r = SafeMinerTask.evaluateSafetyAt(0, 10, 0, w);
            assertFalse(r.safe());
            assertTrue(r.hasReason(HazardReason.UNBREAKABLE), "Expected UNBREAKABLE for " + unbreakable);
        }

        // 9c. All 6 adjacent faces detect lava, fire, and water.
        int[][] sixDirs = {{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}};
        for (int[] d : sixDirs) {
            BlockClassifier lavaFace = (x, y, z) ->
                    (x == d[0] && y == 10 + d[1] && z == d[2]) ? "minecraft:lava" : "minecraft:stone";
            HazardReport lr = SafeMinerTask.evaluateSafetyAt(0, 10, 0, lavaFace, -64, 320, true);
            assertFalse(lr.safe(), "Adjacent lava must be refused even with allowWater=true");
            assertTrue(lr.hasReason(HazardReason.LAVA_ADJACENT));
            if (d[1] == 1) assertTrue(lr.hasReason(HazardReason.LAVA_ABOVE));
            if (d[1] == -1) assertTrue(lr.hasReason(HazardReason.LAVA_BELOW));

            BlockClassifier fireFace = (x, y, z) ->
                    (x == d[0] && y == 10 + d[1] && z == d[2]) ? "minecraft:soul_fire" : "minecraft:stone";
            HazardReport fr = SafeMinerTask.evaluateSafetyAt(0, 10, 0, fireFace);
            assertFalse(fr.safe());
            assertTrue(fr.hasReason(HazardReason.FIRE_ADJACENT));

            BlockClassifier waterFace = (x, y, z) ->
                    (x == d[0] && y == 10 + d[1] && z == d[2]) ? "minecraft:water" : "minecraft:stone";
            HazardReport wrStrict = SafeMinerTask.evaluateSafetyAt(0, 10, 0, waterFace, -64, 320, false);
            assertFalse(wrStrict.safe());
            assertTrue(wrStrict.hasReason(HazardReason.WATER_BREACH));
            HazardReport wrAllow = SafeMinerTask.evaluateSafetyAt(0, 10, 0, waterFace, -64, 320, true);
            assertTrue(wrAllow.safe() && SafeMinerTask.isSafeToBreak(wrAllow),
                    "Pure water breach must be allowed when allowWater=true");
        }

        // 9d. Overhead 3-block lookahead (y+1..y+3) catches gravel/sand/anvil/concrete_powder/lava; y+4 does not.
        for (int dy = 1; dy <= SafeMinerTask.DEFAULT_OVERHEAD_CHECK; dy++) {
            final int oy = 10 + dy;
            BlockClassifier overheadGravel = (x, y, z) ->
                    (x == 0 && y == oy && z == 0) ? "minecraft:blue_concrete_powder" : "minecraft:stone";
            HazardReport gr = SafeMinerTask.evaluateSafetyAt(0, 10, 0, overheadGravel);
            assertFalse(gr.safe());
            assertTrue(gr.hasReason(HazardReason.OVERHEAD_GRAVEL));
        }
        BlockClassifier highGravel = (x, y, z) -> (x == 0 && y == 14 && z == 0) ? "minecraft:gravel" : "minecraft:stone";
        assertTrue(SafeMinerTask.evaluateSafetyAt(0, 10, 0, highGravel).safe(),
                "Gravel 4 blocks above is outside 3-block overhead check");

        // 9e. Underfoot 4-block drop & lava lookahead vs solid floor shielding.
        BlockClassifier drop3Safe = (x, y, z) -> (x == 0 && z == 0 && y >= 7 && y <= 9) ? "minecraft:air" : "minecraft:stone";
        HazardReport d3 = SafeMinerTask.evaluateSafetyAt(0, 10, 0, drop3Safe);
        assertTrue(d3.safe() && d3.dropDepth() == 3, "3-block open drop onto solid floor is safe");

        BlockClassifier drop4Void = (x, y, z) -> (x == 0 && z == 0 && y >= 6 && y <= 9) ? "minecraft:air" : "minecraft:stone";
        HazardReport d4 = SafeMinerTask.evaluateSafetyAt(0, 10, 0, drop4Void);
        assertFalse(d4.safe());
        assertTrue(d4.hasReason(HazardReason.VOID_BELOW) && d4.dropDepth() >= 4);

        BlockClassifier shieldedLava = (x, y, z) -> (x == 0 && y == 7 && z == 0) ? "minecraft:lava" : "minecraft:stone";
        assertTrue(SafeMinerTask.evaluateSafetyAt(0, 10, 0, shieldedLava).safe(),
                "Solid stone at y-1..y-2 shields lava at y-3");

        // 9f. Tool categories, swap guard, and tunnel/quarry geometry invariants.
        assertEquals(ToolCategory.PICKAXE, SafeMinerTask.selectBestToolCategory("minecraft:deepslate_diamond_ore"));
        assertEquals(ToolCategory.SHOVEL, SafeMinerTask.selectBestToolCategory("minecraft:gravel"));
        assertEquals(ToolCategory.AXE, SafeMinerTask.selectBestToolCategory("minecraft:oak_log"));
        assertEquals(ToolCategory.HOE, SafeMinerTask.selectBestToolCategory("minecraft:sculk"));
        assertEquals(ToolCategory.SHEARS, SafeMinerTask.selectBestToolCategory("minecraft:oak_leaves"));
        assertEquals(ToolCategory.ANY, SafeMinerTask.selectBestToolCategory("minecraft:glass"));

        assertFalse(SafeMinerTask.shouldSwapToolFromMain(false, true, false, true, 50.0, 0.0));
        assertFalse(SafeMinerTask.shouldSwapToolFromMain(true, true, false, false, 50.0, 0.0));
        assertTrue(SafeMinerTask.shouldSwapToolFromMain(true, true, false, true, 5.0, 10.0));
        assertTrue(SafeMinerTask.describeMissingTool("minecraft:diamond_ore", true, false, 10).contains("low-durability"));

        List<BlockPos> tunnel1x2 = SafeMinerTask.computeTunnelPositions(new BlockPos(0, 64, 0), Direction.NORTH, 5, false);
        assertEquals(10, tunnel1x2.size());
        assertEquals(new BlockPos(0, 65, -1), tunnel1x2.get(0), "1x2 tunnel mines head before feet");
        assertEquals(new BlockPos(0, 64, -1), tunnel1x2.get(1));

        List<BlockPos> tunnel3x3 = SafeMinerTask.computeTunnelPositions(new BlockPos(0, 64, 0), Direction.EAST, 4, true);
        assertEquals(36, tunnel3x3.size());
        assertEquals(0, SafeMinerTask.computeTunnelPositions(null, Direction.NORTH, 5, false).size());

        List<BlockPos> quarry = SafeMinerTask.computeQuarryPositions(new BlockPos(2, 62, 3), new BlockPos(0, 60, 1));
        assertEquals(27, quarry.size());
        assertEquals(62, quarry.get(0).getY(), "Quarry must start at maxY (top-down)");
        assertEquals(60, quarry.get(quarry.size() - 1).getY(), "Quarry must finish at minY");
        for (int i = 1; i < quarry.size(); i++) {
            assertTrue(quarry.get(i).getY() <= quarry.get(i - 1).getY(), "Quarry Y must be non-increasing");
        }
        List<BlockPos> cappedQuarry = SafeMinerTask.computeQuarryPositions(new BlockPos(0, 0, 0), new BlockPos(30, 30, 30));
        assertEquals(SafeMinerTask.MAX_QUARRY_BLOCKS, cappedQuarry.size());

        BenchStats minerBench = benchmark("SafeMinerTask.evaluateSafetyAt_10k", 5, 15, () -> {
            long acc = 0L;
            for (int i = 0; i < 10_000; i++) {
                HazardReport r = SafeMinerTask.evaluateSafetyAt(i & 63, 32, (i >> 6) & 63, allStone);
                if (r.safe()) acc++;
            }
            return acc;
        });
        assertTrue(minerBench.p95Ms < ONE_TICK_MS,
                "10k SafeMinerTask safety evaluations exceeded 1 tick (50 ms): " + minerBench);
    }

    // =========================================================================
    // 10. AimController & Motor Math Invariants + Throughput
    // =========================================================================

    @Test
    void aimControllerMathConvergenceBallisticsAndMotorInvariants() {
        // 10a. Angle wrapping & pitch clamping across wraparound seams and non-finite inputs.
        float[] testAngles = {-720f, -540f, -181f, -180f, -90f, 0f, 90f, 180f, 181f, 540f, 720f};
        for (float a : testAngles) {
            float wf = AimController.wrapDegrees(a);
            double wd = AimController.wrapDegrees((double) a);
            assertTrue(wf >= -180.0f && wf < 180.0f, "wrapDegrees(float) out of [-180,180): " + wf);
            assertTrue(wd >= -180.0 && wd < 180.0, "wrapDegrees(double) out of [-180,180): " + wd);
            assertEquals(wf, (float) wd, 1e-4f);
        }
        assertEquals(0.0f, AimController.wrapDegrees(Float.NaN));
        assertEquals(0.0f, AimController.wrapDegrees(Float.POSITIVE_INFINITY));
        assertEquals(0.0, AimController.wrapDegrees(Double.NaN));

        assertEquals(90.0f, AimController.clampPitch(120.0f));
        assertEquals(-90.0f, AimController.clampPitch(-120.0f));
        assertEquals(0.0f, AimController.clampPitch(Float.NaN));

        // Shortest-arc delta across ±180 seam.
        assertEquals(20.0f, AimController.shortestAngleDelta(170.0f, -170.0f), 1e-4f);
        assertEquals(-20.0f, AimController.shortestAngleDelta(-170.0f, 170.0f), 1e-4f);
        assertEquals(0.0f, AimController.shortestAngleDelta(-180.0f, 180.0f), 1e-4f);

        // 10b. stepAngle & stepPitch monotonic convergence across ±180 seam without overshoot.
        float curYaw = 165.0f;
        float targetYaw = -165.0f; // shortest arc is +30 deg across +180/-180
        float prevErr = Math.abs(AimController.shortestAngleDelta(curYaw, targetYaw));
        for (int step = 0; step < 5; step++) {
            curYaw = AimController.stepAngle(curYaw, targetYaw, 10.0f);
            float err = Math.abs(AimController.shortestAngleDelta(curYaw, targetYaw));
            assertTrue(err <= prevErr + 1e-4f, "stepAngle must converge monotonically");
            prevErr = err;
        }
        assertEquals(0.0f, Math.abs(AimController.shortestAngleDelta(curYaw, targetYaw)), 1e-3f);
        assertEquals(AimController.wrapDegrees(-135.0f), AimController.stepAngle(45.0f, -135.0f, 0.0f), 1e-4f,
                "maxStepDeg <= 0 must snap immediately");

        float curPitch = -60.0f;
        float targetPitch = 30.0f;
        for (int step = 0; step < 10; step++) {
            curPitch = AimController.stepPitch(curPitch, targetPitch, 10.0f);
            assertTrue(curPitch >= -90.0f && curPitch <= 90.0f);
        }
        assertEquals(targetPitch, curPitch, 1e-4f);

        // 10c. computeYawPitch cardinal & vertical geometry.
        float[] north = AimController.computeYawPitch(0, 65, 0, 0, 65, -10);
        float[] south = AimController.computeYawPitch(0, 65, 0, 0, 65, 10);
        float[] east = AimController.computeYawPitch(0, 65, 0, 10, 65, 0);
        float[] west = AimController.computeYawPitch(0, 65, 0, -10, 65, 0);
        float[] up = AimController.computeYawPitch(0, 65, 0, 0, 75, 0);
        float[] down = AimController.computeYawPitch(0, 65, 0, 0, 55, 0);
        assertTrue(Math.abs(AimController.shortestAngleDelta(north[0], 180.0f)) < 1e-3f);
        assertEquals(0.0f, south[0], 1e-3f);
        assertEquals(-90.0f, east[0], 1e-3f);
        assertEquals(90.0f, west[0], 1e-3f);
        assertEquals(-90.0f, up[1], 1e-3f);
        assertEquals(90.0f, down[1], 1e-3f);

        // 10d. Ballistic pitch & moving-target lead invariants.
        assertEquals(-45.0, AimController.computeBallisticPitch(10, 10, 0, 10.0, 0.0), 1e-3);
        double p20 = AimController.computeBallisticPitch(20, 0, 0, 3.0, 0.05);
        double p40 = AimController.computeBallisticPitch(40, 0, 0, 3.0, 0.05);
        assertTrue(Double.isFinite(p20) && p20 < 0.0 && p40 < p20);
        assertTrue(Double.isNaN(AimController.computeBallisticPitch(500, 0, 0, 3.0, 0.05)));
        assertTrue(Double.isNaN(AimController.computeBallisticPitch(10, 0, 0, 0.0, 0.05)));

        double[] lead = AimController.predictLeadPosition(0, 65, 0, 0, 65, 24, 0.25, 0, 0, 3.0, 0.05);
        assertTrue(lead[0] > 1.5 && lead[3] > 6.0 && lead[3] <= 100.0);
        double[] noLead = AimController.predictLeadPosition(0, 65, 0, 5, 65, 24, 0.25, 0, 0, 0.0, 0.05);
        assertEquals(5.0, noLead[0], 1e-6);
        assertEquals(0.0, noLead[3], 1e-6);

        // AimController idle lifecycle + VirtualInputController & BlockInteractionEngine motor math.
        AimController aimCtrl = new AimController();
        assertFalse(aimCtrl.isActive());
        assertTrue(aimCtrl.isAligned(1.0f));
        aimCtrl.stop();
        assertFalse(aimCtrl.isActive());

        assertEquals(1.0f, VirtualInputController.calculateImpulse(true, false));
        assertEquals(-1.0f, VirtualInputController.calculateImpulse(false, true));
        assertEquals(0.0f, VirtualInputController.calculateImpulse(true, true));
        Vec2 diag = VirtualInputController.computeMoveVector(true, false, true, false);
        assertEquals(1.0, Math.hypot(diag.x, diag.y), 1e-4);
        Vec2 clampedAnalog = VirtualInputController.computeMoveVector(false, false, false, false, 2.0f, 2.0f);
        assertTrue(clampedAnalog.length() <= 1.0001f);

        assertTrue(BlockInteractionEngine.isWithinReach(0, 65, 0, 3, 65, 0, 4.5));
        assertFalse(BlockInteractionEngine.isWithinReach(0, 65, 0, 6, 65, 0, 4.5));
        double[] cam = BlockInteractionEngine.computeFloorSafeCameraPos(10, 64, 20, 1, 0, 0, 1.5, 64.2);
        assertTrue(cam[1] >= 64.2);

        BenchStats aimBench = benchmark("AimController.math_100k", 5, 15, () -> {
            long acc = 0L;
            float yaw = 0.0f;
            float pitch = 0.0f;
            for (int i = 0; i < 100_000; i++) {
                float targetY = ((i * 37) % 360) - 180.0f;
                float targetP = ((i * 19) % 160) - 80.0f;
                yaw = AimController.stepAngle(yaw, targetY, 18.0f);
                pitch = AimController.stepPitch(pitch, targetP, 18.0f);
                acc += Float.floatToRawIntBits(yaw + pitch);
            }
            return acc;
        });
        assertTrue(aimBench.p95Ms < ONE_TICK_MS,
                "100k AimController math steps exceeded 1 tick (50 ms): " + aimBench);
    }

    // =========================================================================
    // 11. Dedicated-Server & Soft-Mod Bytecode Isolation Audit
    // =========================================================================

    @Test
    void autonomyClassesEnforceStrictBytecodeIsolation() throws Exception {
        // Server-side companion AI & shared node classes: ZERO client, fbxskins, or TaCZ compile-time refs.
        Class<?>[] serverSafeClasses = {
                PathNode.class,
                CompanionPathNavigator.class,
                CompanionMeleeCombat.class,
                CompanionRangedCombat.class,
                TaczCompanionBridge.class
        };
        for (Class<?> cls : serverSafeClasses) {
            String raw = readClassBytesLatin1(cls);
            assertFalse(raw.contains("net/minecraft/client/"),
                    cls.getName() + " leaked net/minecraft/client bytecode reference");
            assertFalse(raw.contains("dev/fbxskins/"),
                    cls.getName() + " leaked dev/fbxskins bytecode reference");
            assertFalse(raw.contains("com/tacz/"),
                    cls.getName() + " leaked com/tacz bytecode reference");
        }

        // Client-side autonomy & motor classes: ZERO fbxskins or TaCZ compile-time refs.
        Class<?>[] clientAutonomyClasses = {
                Pathfinder3D.class,
                NavigationTask.class,
                SurvivalReflexEngine.class,
                SafeMinerTask.class,
                CombatWeaponController.class,
                AimController.class,
                BlockInteractionEngine.class,
                VirtualInputController.class
        };
        for (Class<?> cls : clientAutonomyClasses) {
            String raw = readClassBytesLatin1(cls);
            assertFalse(raw.contains("dev/fbxskins/"),
                    cls.getName() + " leaked dev/fbxskins bytecode reference");
            assertFalse(raw.contains("com/tacz/"),
                    cls.getName() + " leaked com/tacz bytecode reference");
        }
    }

    // =========================================================================
    // Benchmark & Bytecode Utilities
    // =========================================================================

    private record BenchStats(String name, double meanMs, double p95Ms, double allocKbPerOp) {
        @Override
        public String toString() {
            return String.format(Locale.ROOT,
                    "%s: mean=%.3f ms, p95=%.3f ms, alloc=%.1f KB/op",
                    name, meanMs, p95Ms, allocKbPerOp);
        }
    }

    @FunctionalInterface
    private interface LongOp {
        long run();
    }

    private static BenchStats benchmark(String name, int warmup, int iters, LongOp op) {
        long sink = 0L;
        for (int i = 0; i < warmup; i++) {
            sink ^= op.run();
        }
        double[] samplesMs = new double[iters];
        long totalNs = 0L;
        long allocBefore = currentThreadAllocBytes();
        for (int i = 0; i < iters; i++) {
            long t0 = System.nanoTime();
            sink ^= op.run();
            long dt = System.nanoTime() - t0;
            totalNs += dt;
            samplesMs[i] = dt / 1_000_000.0;
        }
        long allocAfter = currentThreadAllocBytes();
        BENCH_SINK ^= sink;

        Arrays.sort(samplesMs);
        double meanMs = (totalNs / (double) iters) / 1_000_000.0;
        double p95Ms = samplesMs[Math.min(iters - 1, (int) Math.floor(0.95 * (iters - 1)))];
        double allocKb = (allocBefore >= 0L && allocAfter >= allocBefore)
                ? ((allocAfter - allocBefore) / (double) iters) / 1024.0
                : -1.0;
        BenchStats stats = new BenchStats(name, meanMs, p95Ms, allocKb);
        System.out.println("[BENCH] " + stats);
        return stats;
    }

    private static long currentThreadAllocBytes() {
        java.lang.management.ThreadMXBean raw = ManagementFactory.getThreadMXBean();
        if (!(raw instanceof ThreadMXBean sun) || !sun.isThreadAllocatedMemorySupported()) {
            return -1L;
        }
        if (!sun.isThreadAllocatedMemoryEnabled()) {
            try {
                sun.setThreadAllocatedMemoryEnabled(true);
            } catch (Throwable ignored) {
                return -1L;
            }
        }
        return sun.getCurrentThreadAllocatedBytes();
    }

    private static String readClassBytesLatin1(Class<?> cls) throws Exception {
        String resource = cls.getName().replace('.', '/') + ".class";
        try (InputStream in = cls.getClassLoader().getResourceAsStream(resource)) {
            assertNotNull(in, "Missing compiled class bytes for " + cls.getName());
            return new String(in.readAllBytes(), StandardCharsets.ISO_8859_1);
        }
    }
}
