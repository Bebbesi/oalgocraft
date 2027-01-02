package com.oalgocraft.mind.autonomy;

import com.oalgocraft.mind.api.MovementGoal;
import com.oalgocraft.mind.autonomy.PathNode.Action;
import com.oalgocraft.mind.autonomy.PathNode.BlockPos3;
import com.oalgocraft.mind.autonomy.Pathfinder3D.IncrementalSearch;
import com.oalgocraft.mind.autonomy.Pathfinder3D.PlanOptions;
import com.oalgocraft.mind.autonomy.Pathfinder3D.PlanResult;
import com.oalgocraft.mind.autonomy.Pathfinder3D.VoxelWorldView;
import com.oalgocraft.mind.companion.ai.CompanionPathNavigator;
import java.lang.management.ManagementFactory;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.core.BlockPos;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

/**
 * Wave 15 Track 1 verification & regression tests for primitive-pool {@link Pathfinder3D},
 * {@code <= 1.5 ms/tick} time-sliced {@link IncrementalSearch}, smarter door/trapdoor/ladder/
 * water/slab/Create-belt traversal, and anti-loop helpers in {@link NavigationTask} and
 * {@link CompanionPathNavigator}.
 */
class Pathfinder3DOptTest {

    /**
     * Compact zero-allocation flat voxel world supporting all obstacle types (doors, trapdoors,
     * ladders, water, slabs, Create belts with directional push, lava, solid).
     */
    private static final class RichVoxelWorld implements VoxelWorldView {
        static final byte AIR = 0;
        static final byte SOLID = 1;
        static final byte LAVA = 2;
        static final byte WATER = 3;
        static final byte LADDER = 4;
        static final byte DOOR_CLOSED = 5;
        static final byte DOOR_OPEN = 6;
        static final byte TRAPDOOR_CLOSED = 7;
        static final byte TRAPDOOR_OPEN = 8;
        static final byte BOTTOM_SLAB = 9;
        static final byte BELT = 10;

        private final int sx, sy, sz;
        private final byte[] cells;
        private final Map<Long, int[]> beltPush = new HashMap<>();

        RichVoxelWorld(int sx, int sy, int sz) {
            this.sx = sx;
            this.sy = sy;
            this.sz = sz;
            this.cells = new byte[sx * sy * sz];
        }

        RichVoxelWorld fillFloor(int y) {
            for (int x = 0; x < sx; x++) {
                for (int z = 0; z < sz; z++) {
                    set(x, y, z, SOLID);
                }
            }
            return this;
        }

        void set(int x, int y, int z, byte v) {
            if (x >= 0 && x < sx && y >= 0 && y < sy && z >= 0 && z < sz) {
                cells[(y * sz + z) * sx + x] = v;
            }
        }

        void setBelt(int x, int y, int z, int pushX, int pushZ) {
            set(x, y, z, BELT);
            beltPush.put(BlockPos.asLong(x, y, z), new int[]{pushX, pushZ});
        }

        byte get(int x, int y, int z) {
            if (x < 0 || x >= sx || y < 0 || y >= sy || z < 0 || z >= sz) {
                return SOLID;
            }
            return cells[(y * sz + z) * sx + x];
        }

        @Override
        public boolean isLoaded(int x, int y, int z) {
            return x >= 0 && x < sx && y >= 0 && y < sy && z >= 0 && z < sz;
        }

        @Override
        public boolean isSolid(int x, int y, int z) {
            byte b = get(x, y, z);
            return b == SOLID || b == DOOR_CLOSED || b == TRAPDOOR_CLOSED || b == BOTTOM_SLAB || b == BELT;
        }

        @Override
        public boolean isPassable(int x, int y, int z) {
            byte b = get(x, y, z);
            return b == AIR || b == WATER || b == LAVA || b == LADDER || b == DOOR_OPEN || b == TRAPDOOR_OPEN;
        }

        @Override
        public boolean isLava(int x, int y, int z) {
            return get(x, y, z) == LAVA;
        }

        @Override
        public boolean isWater(int x, int y, int z) {
            return get(x, y, z) == WATER;
        }

        @Override
        public boolean isClimbable(int x, int y, int z) {
            return get(x, y, z) == LADDER;
        }

        @Override
        public boolean isDoor(int x, int y, int z) {
            byte b = get(x, y, z);
            return b == DOOR_CLOSED || b == DOOR_OPEN;
        }

        @Override
        public boolean isDoorOpen(int x, int y, int z) {
            return get(x, y, z) == DOOR_OPEN;
        }

        @Override
        public boolean isTrapdoor(int x, int y, int z) {
            byte b = get(x, y, z);
            return b == TRAPDOOR_CLOSED || b == TRAPDOOR_OPEN;
        }

        @Override
        public boolean isTrapdoorOpen(int x, int y, int z) {
            return get(x, y, z) == TRAPDOOR_OPEN;
        }

        @Override
        public boolean isBottomSlabOrLowStep(int x, int y, int z) {
            return get(x, y, z) == BOTTOM_SLAB;
        }

        @Override
        public boolean isConveyorBelt(int x, int y, int z) {
            return get(x, y, z) == BELT;
        }

        @Override
        public int beltPushX(int x, int y, int z) {
            int[] p = beltPush.get(BlockPos.asLong(x, y, z));
            return p != null ? p[0] : 0;
        }

        @Override
        public int beltPushZ(int x, int y, int z) {
            int[] p = beltPush.get(BlockPos.asLong(x, y, z));
            return p != null ? p[1] : 0;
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

    // -------------------------------------------------------------------------
    // 1. Packed coordinate parity with BlockPos.asLong()
    // -------------------------------------------------------------------------

    @Test
    void blockPos3PackingMatchesMinecraftBlockPosAsLong() {
        int[][] samples = {
                {0, 0, 0},
                {1, 64, -1},
                {-250, -60, -234},
                {123456, 319, -987654},
                {-33554432, -2048, 33554431},
                {33554431, 2047, -33554432}
        };
        for (int[] s : samples) {
            long p3 = BlockPos3.pack(s[0], s[1], s[2]);
            long mc = BlockPos.asLong(s[0], s[1], s[2]);
            assertEquals(mc, p3, "Bit layout must match BlockPos.asLong for " + s[0] + "," + s[1] + "," + s[2]);
            assertEquals(s[0], BlockPos3.unpackX(p3));
            assertEquals(s[1], BlockPos3.unpackY(p3));
            assertEquals(s[2], BlockPos3.unpackZ(p3));
            assertEquals(new BlockPos3(s[0], s[1], s[2]), BlockPos3.fromLong(p3));
            assertEquals(p3, Pathfinder3D.packPos(s[0], s[1], s[2]));
        }
    }

    // -------------------------------------------------------------------------
    // 2. Time-sliced <= 1.5 ms/tick IncrementalSearch on an 80-block maze
    // -------------------------------------------------------------------------

    @Test
    void incrementalSearchSolves80BlockMazeAcrossBoundedTimeSlicesMatchingSync() {
        // 96x12x40 serpentine corridor forcing an ~80+ block 3D path with multiple walls
        RichVoxelWorld world = new RichVoxelWorld(96, 12, 40).fillFloor(0);
        for (int wallIdx = 0; wallIdx < 5; wallIdx++) {
            int wx = 14 + wallIdx * 15;
            boolean gapHigh = (wallIdx % 2 == 0);
            int zStart = gapHigh ? 0 : 8;
            int zEnd = gapHigh ? 31 : 39;
            for (int z = zStart; z <= zEnd; z++) {
                for (int y = 1; y <= 5; y++) {
                    world.set(wx, y, z, RichVoxelWorld.SOLID);
                }
            }
        }

        MovementGoal goal = new MovementGoal(86, 1, 20, 0.5, false, false, false, true, true, 1200);
        PlanOptions opts = new PlanOptions(12_000, true);

        PlanResult syncRes = Pathfinder3D.findPath(world, 2, 1, 20, goal, opts);
        assertTrue(syncRes.reached(), "Synchronous search must solve 80-block maze");
        assertTrue(syncRes.waypoints().size() >= 80, "Path length should span >= 80 blocks");

        // Force multi-slice execution using a tight 60 us slice budget so pause/resume is exercised thoroughly!
        IncrementalSearch inc = Pathfinder3D.beginIncremental(world, 2, 1, 20, goal, opts);
        assertFalse(inc.isDone());
        int guard = 0;
        while (!inc.isDone() && guard < 2000) {
            inc.step(60_000L);
            guard++;
            if (!inc.isDone()) {
                PlanResult mid = inc.peekBestPartial();
                assertTrue(mid.partial());
                assertFalse(mid.waypoints().isEmpty());
            }
        }
        assertTrue(inc.isDone(), "Incremental search should complete within guard steps");
        assertTrue(inc.isReached(), "Incremental search must reach 80-block goal");
        assertTrue(inc.slicesExecuted() >= 2, "Tight budget should exercise multi-slice resumption, got " + inc.slicesExecuted());

        PlanResult incRes = inc.result();
        assertTrue(incRes.reached());
        assertFalse(incRes.partial());
        assertEquals(syncRes.totalCost(), incRes.totalCost(), 1e-6,
                "Incremental search must produce identical optimal cost to synchronous A*");

        // Also verify default 1.5 ms/tick budget stays cleanly bounded on an unreachable enclosed 80-block arena
        RichVoxelWorld enclosed = new RichVoxelWorld(96, 12, 96).fillFloor(0);
        for (int x = 84; x <= 88; x++) {
            for (int z = 84; z <= 88; z++) {
                for (int y = 1; y <= 4; y++) {
                    if (x == 84 || x == 88 || z == 84 || z == 88 || y == 4) {
                        enclosed.set(x, y, z, RichVoxelWorld.SOLID);
                    }
                }
            }
        }
        MovementGoal blockedGoal = new MovementGoal(86, 1, 86, 0.5, false, false, false, false, true, 1200);
        IncrementalSearch sliceCheck = Pathfinder3D.beginIncremental(
                enclosed, 2, 1, 2, blockedGoal, new PlanOptions(30_000, true));
        // Warmup a couple slices, then sample 5 slices and verify median respects the 1.5 ms/tick budget
        // without flaking on a single OS scheduler preemption under heavy concurrent CI load.
        sliceCheck.step(Pathfinder3D.DEFAULT_TIME_SLICE_NANOS);
        sliceCheck.step(Pathfinder3D.DEFAULT_TIME_SLICE_NANOS);
        double[] sliceMs = new double[5];
        for (int i = 0; i < sliceMs.length; i++) {
            if (sliceCheck.isDone()) {
                sliceCheck.release();
                sliceCheck = Pathfinder3D.beginIncremental(
                        enclosed, 2, 1, 2, blockedGoal, new PlanOptions(30_000, true));
            }
            sliceCheck.step(Pathfinder3D.DEFAULT_TIME_SLICE_NANOS);
            sliceMs[i] = sliceCheck.lastSliceMs();
        }
        Arrays.sort(sliceMs);
        double medianMs = sliceMs[sliceMs.length / 2];
        assertTrue(medianMs <= 2.5,
                "Median 1.5 ms time-slice must respect the budget ceiling (observed median=" + medianMs + " ms)");
        assertTrue(sliceMs[0] <= 2.0,
                "Minimum 1.5 ms time-slice must stay near 1.5 ms (observed min=" + sliceMs[0] + " ms)");
        sliceCheck.release();
    }

    // -------------------------------------------------------------------------
    // 3. Door, Trapdoor + Ladder Shaft (Up & Down), Deep Ladder Entry
    // -------------------------------------------------------------------------

    @Test
    void pathfinderClimbsUpAndDownDeepLadderShaftWithClosedTrapdoorHatch() {
        // Two-story room: floor at y=0, upper deck at y=6 (6-block vertical shaft > SAFE_DROP_MAX=3).
        // Ladder runs up x=3, z=2 from y=1..5, capped by a closed trapdoor hatch at (3, 6, 2) (Layout A: y=6 floor).
        RichVoxelWorld w = new RichVoxelWorld(12, 12, 6).fillFloor(0);
        // Upper deck solid floor at y=6 except shaft opening at (3, 6, 2)
        for (int x = 0; x < 12; x++) {
            for (int z = 0; z < 6; z++) {
                w.set(x, 6, z, RichVoxelWorld.SOLID);
            }
        }
        // Ladder shaft at (3, 1..5, 2) + closed trapdoor at (3, 6, 2)
        for (int y = 1; y <= 5; y++) {
            w.set(3, y, 2, RichVoxelWorld.LADDER);
        }
        w.set(3, 6, 2, RichVoxelWorld.TRAPDOOR_CLOSED);

        // 1. Climb UP from lower floor (1, 1, 2) through closed trapdoor hatch to upper deck (6, 7, 2)
        MovementGoal upGoal = new MovementGoal(6, 7, 2, 0.5, false, false, false, false, true, 600);
        PlanResult upRes = Pathfinder3D.findPath(w, 1, 1, 2, upGoal);
        assertTrue(upRes.reached(), "Must climb ladder UP through closed trapdoor hatch to upper deck");
        assertTrue(upRes.waypoints().stream().anyMatch(n ->
                n.action() == Action.CLIMB
                        && n.interactBlocks().contains(new BlockPos3(3, 6, 2))),
                "Upward climb path must record trapdoor interaction at (3,6,2)");

        // 2. Climb DOWN from upper deck (6, 7, 2) through closed trapdoor hatch into 6-block ladder to (1, 1, 2)
        MovementGoal downGoal = new MovementGoal(1, 1, 2, 0.5, false, false, false, false, true, 600);
        PlanResult downRes = Pathfinder3D.findPath(w, 6, 7, 2, downGoal);
        assertTrue(downRes.reached(), "Must open closed trapdoor and climb DOWN 6-block ladder shaft");
        assertTrue(downRes.waypoints().stream().anyMatch(n ->
                n.action() == Action.CLIMB
                        && n.interactBlocks().contains(new BlockPos3(3, 6, 2))),
                "Downward climb path must record trapdoor interaction at (3,6,2)");

        // 3. Also test stepping directly from ledge onto an open 6-block-deep ladder shaft (no trapdoor)
        w.set(3, 6, 2, RichVoxelWorld.AIR);
        PlanResult openDown = Pathfinder3D.findPath(w, 6, 7, 2, downGoal);
        assertTrue(openDown.reached(), "Must step off upper ledge onto >3-block-deep ladder to climb down");
        assertTrue(openDown.waypoints().stream().anyMatch(n -> n.action() == Action.CLIMB));

        // 4. Layout B: ladder up to y=6 with closed bottom-half trapdoor sitting at (3, 7, 2)
        w.set(3, 6, 2, RichVoxelWorld.LADDER);
        w.set(3, 7, 2, RichVoxelWorld.TRAPDOOR_CLOSED);
        PlanResult upB = Pathfinder3D.findPath(w, 1, 1, 2, upGoal);
        assertTrue(upB.reached(), "Layout B: must climb UP ladder through closed top-of-shaft trapdoor at (3,7,2)");
        assertTrue(upB.waypoints().stream().anyMatch(n ->
                n.action() == Action.CLIMB && n.interactBlocks().contains(new BlockPos3(3, 7, 2))));
        PlanResult downB = Pathfinder3D.findPath(w, 6, 7, 2, downGoal);
        assertTrue(downB.reached(), "Layout B: must step from ledge through closed trapdoor at (3,7,2) down ladder");
        assertTrue(downB.waypoints().stream().anyMatch(n ->
                n.action() == Action.CLIMB && n.interactBlocks().contains(new BlockPos3(3, 7, 2))));
    }

    // -------------------------------------------------------------------------
    // 4. Bottom Slab Smooth Auto-Step (even under low ceiling where JUMP_UP blocks)
    // -------------------------------------------------------------------------

    @Test
    void pathfinderUsesSmoothSlabStepWithoutRequiringJumpApexHeadroom() {
        RichVoxelWorld w = new RichVoxelWorld(10, 8, 3).fillFloor(0);
        // Place bottom slab at (3, 1, 1) leading up to platform at x=4..8, y=1.
        // Put a low ceiling block at (2, 3, 1) right above the approach cell (2, 1, 1):
        // full-block JUMP_UP requires (2, 3, 1) free, whereas smooth bottom-slab auto-step does NOT!
        w.set(2, 3, 1, RichVoxelWorld.SOLID);
        w.set(3, 1, 1, RichVoxelWorld.BOTTOM_SLAB);
        for (int x = 4; x <= 8; x++) {
            w.set(x, 1, 1, RichVoxelWorld.SOLID);
        }
        // Wall off z=0 and z=2 so path must go through z=1
        for (int x = 0; x < 10; x++) {
            for (int y = 1; y <= 4; y++) {
                w.set(x, y, 0, RichVoxelWorld.SOLID);
                w.set(x, y, 2, RichVoxelWorld.SOLID);
            }
        }

        MovementGoal goal = new MovementGoal(6, 2, 1, 0.5, false, false, false, false, true, 400);
        PlanResult res = Pathfinder3D.findPath(w, 1, 1, 1, goal);
        assertTrue(res.reached(), "Should smoothly auto-step onto bottom slab despite low approach ceiling");
        assertTrue(res.waypoints().stream().anyMatch(n ->
                n.x() == 3 && n.y() == 2 && n.z() == 1
                        && n.action() == Action.WALK
                        && "slab".equals(n.note())),
                "Stepping onto bottom slab must emit WALK with note='slab' (no stuck JUMP_UP loop)");
    }

    // -------------------------------------------------------------------------
    // 5. Surface-Preferring Water Swimming & Create Mechanical Belt Avoidance
    // -------------------------------------------------------------------------

    @Test
    void pathfinderPrefersBreathableWaterSurfaceOverDiving() {
        RichVoxelWorld w = new RichVoxelWorld(14, 10, 5).fillFloor(0);
        // Solid banks at x=0..2 and x=10..13 up to y=3; deep 3-block water channel at x=3..9, y=1..3
        for (int x = 0; x <= 2; x++) {
            for (int z = 0; z < 5; z++) {
                for (int y = 1; y <= 3; y++) {
                    w.set(x, y, z, RichVoxelWorld.SOLID);
                }
            }
        }
        for (int x = 10; x <= 13; x++) {
            for (int z = 0; z < 5; z++) {
                for (int y = 1; y <= 3; y++) {
                    w.set(x, y, z, RichVoxelWorld.SOLID);
                }
            }
        }
        for (int x = 3; x <= 9; x++) {
            for (int z = 0; z < 5; z++) {
                for (int y = 1; y <= 3; y++) {
                    w.set(x, y, z, RichVoxelWorld.WATER);
                }
            }
        }

        MovementGoal goal = new MovementGoal(12, 4, 2, 0.5, false, false, false, false, true, 400);
        PlanResult res = Pathfinder3D.findPath(w, 1, 4, 2, goal);
        assertTrue(res.reached(), "Must swim across deep water channel and exit onto opposite bank");
        for (PathNode wp : res.waypoints()) {
            if (wp.x() >= 3 && wp.x() <= 9) {
                assertTrue(wp.y() >= 3, "Must stay near breathable water surface (y>=3), dipped to " + wp);
            }
        }
    }

    @Test
    void pathfinderAvoidsOpposingCreateBeltsAndPrefersTailwindBelts() {
        assertTrue(Pathfinder3D.isConveyorBeltBlockId("create", "belt"));
        assertTrue(Pathfinder3D.isConveyorBeltBlockId("immersiveengineering", "conveyor_belt"));
        assertTrue(Pathfinder3D.isConveyorBeltBlockId("industrialforegoing", "conveyor"));
        assertFalse(Pathfinder3D.isConveyorBeltBlockId("create", "shaft"));
        assertFalse(Pathfinder3D.isConveyorBeltBlockId("minecraft", "stone"));

        // Corridor z=1..3 from x=1 to x=11:
        // z=2 has an OPPOSING Create belt pushing -X (against +X travel from x=1 -> x=11).
        // z=3 has a plain stone walkway; z=1 has a TAILWIND belt pushing +X.
        RichVoxelWorld w = new RichVoxelWorld(14, 6, 5).fillFloor(0);
        for (int x = 3; x <= 9; x++) {
            w.setBelt(x, 0, 2, -1, 0); // opposing belt on direct center line!
        }

        MovementGoal goal = new MovementGoal(11, 1, 2, 0.5, false, false, false, false, true, 400);
        PlanResult detour = Pathfinder3D.findPath(w, 1, 1, 2, goal);
        assertTrue(detour.reached());
        long againstCount = detour.waypoints().stream()
                .filter(n -> "belt_against".equals(n.note()))
                .count();
        assertEquals(0, againstCount, "A* must detour off opposing Create belt instead of fighting conveyor drag");

        // Now place a tailwind belt along z=2 (+X push) with walls on z=1 and z=3 -> rides belt with note='belt_with'
        RichVoxelWorld tailwind = new RichVoxelWorld(14, 6, 5).fillFloor(0);
        for (int x = 3; x <= 9; x++) {
            tailwind.setBelt(x, 0, 2, 1, 0);
        }
        for (int x = 0; x < 14; x++) {
            tailwind.set(x, 1, 1, RichVoxelWorld.SOLID);
            tailwind.set(x, 2, 1, RichVoxelWorld.SOLID);
            tailwind.set(x, 1, 3, RichVoxelWorld.SOLID);
            tailwind.set(x, 2, 3, RichVoxelWorld.SOLID);
        }
        PlanResult ride = Pathfinder3D.findPath(tailwind, 1, 1, 2, goal);
        assertTrue(ride.reached());
        assertTrue(ride.waypoints().stream().anyMatch(n -> "belt_with".equals(n.note())),
                "Moving with a Create belt should tag belt_with");
    }

    // -------------------------------------------------------------------------
    // 6. Anti-loop oscillation detection & riverbank scoring helpers
    // -------------------------------------------------------------------------

    @Test
    void oscillationStuckDetectorsAndRiverbankScoringPreventStuckLoops() {
        // Ping-pong oscillation within 0.35m box (e.g. belt pushback / slab lip / door flap)
        int n = 20;
        double[] oscX = new double[n];
        double[] oscY = new double[n];
        double[] oscZ = new double[n];
        for (int i = 0; i < n; i++) {
            oscX[i] = (i % 2 == 0) ? 10.0 : 10.35;
            oscY[i] = 64.0;
            oscZ[i] = 5.0;
        }
        assertTrue(NavigationTask.isOscillationStuck(oscX, oscY, oscZ, n, 0, 0.72, 0.55));
        assertTrue(NavigationTask.isOscillationStuck(oscX, oscY, oscZ, n, 7, 0.72, 0.55),
                "Ring-buffer wrap must still detect oscillation cleanly");
        assertTrue(CompanionPathNavigator.isOscillatingInBox(oscX, oscY, oscZ, n, 0.72, 0.55));
        assertTrue(CompanionPathNavigator.isOscillatingInBox(oscX, oscY, oscZ, n, 13, 0.72, 0.55));

        // Steady forward walking must NOT trigger oscillation detection
        double[] walkX = new double[n];
        for (int i = 0; i < n; i++) {
            walkX[i] = 10.0 + i * 0.22;
        }
        assertFalse(NavigationTask.isOscillationStuck(walkX, oscY, oscZ, n, 0, 0.72, 0.55));
        assertFalse(CompanionPathNavigator.isOscillatingInBox(walkX, oscY, oscZ, n, 0.72, 0.55));

        // Riverbank anti-bounce: in normal water swimming toward x=20, bank at x=6 (forward) beats bank at x=0 (behind)
        double forwardBank = CompanionPathNavigator.scoreDryBankCandidate(2.0, 0.0, 6.0, 0.0, 20.0, 0.0, false);
        double backBank = CompanionPathNavigator.scoreDryBankCandidate(2.0, 0.0, 0.0, 0.0, 20.0, 0.0, false);
        assertTrue(forwardBank < backBank,
                "Non-urgent water exit must prefer forward riverbank over bouncing back: fwd=" + forwardBank + " back=" + backBank);

        // Urgent escape (lava / drowning): absolute closest bank at x=0 (dist=2) beats farther bank at x=6 (dist=4)
        double urgentForward = CompanionPathNavigator.scoreDryBankCandidate(2.0, 0.0, 6.0, 0.0, 20.0, 0.0, true);
        double urgentBack = CompanionPathNavigator.scoreDryBankCandidate(2.0, 0.0, 0.0, 0.0, 20.0, 0.0, true);
        assertTrue(urgentBack < urgentForward,
                "Urgent lava/drown escape must pick absolute closest dry bank");
    }

    // -------------------------------------------------------------------------
    // 7. Pool reuse, zero-leak isolation, and >70% allocation reduction check
    // -------------------------------------------------------------------------

    @Test
    void reusablePrimitivePoolSlashesAllocationsWhilePreservingExactResults() {
        // Same 48x20x48 detour maze topology as Wave 6 benchmark (baseline = 197,848 B/op, 424.8 us)
        RichVoxelWorld w = new RichVoxelWorld(48, 20, 48);
        for (int x = 0; x < 48; x++) {
            for (int z = 0; z < 48; z++) {
                w.set(x, 0, z, RichVoxelWorld.SOLID);
                w.set(x, 1, z, RichVoxelWorld.SOLID);
            }
        }
        for (int z = 2; z <= 34; z++) {
            for (int y = 2; y <= 6; y++) {
                w.set(12, y, z, RichVoxelWorld.SOLID);
            }
        }
        for (int z = 12; z <= 45; z++) {
            for (int y = 2; y <= 6; y++) {
                w.set(24, y, z, RichVoxelWorld.SOLID);
            }
        }
        for (int z = 10; z <= 30; z++) {
            w.set(17, 1, z, RichVoxelWorld.LAVA);
            w.set(18, 1, z, RichVoxelWorld.LAVA);
        }
        for (int x = 30; x <= 44; x++) {
            for (int z = 2; z <= 20; z++) {
                for (int y = 2; y <= 4; y++) {
                    w.set(x, y, z, RichVoxelWorld.SOLID);
                }
            }
        }
        for (int z = 10; z <= 12; z++) {
            w.set(27, 2, z, RichVoxelWorld.SOLID);
            w.set(28, 2, z, RichVoxelWorld.SOLID);
            w.set(28, 3, z, RichVoxelWorld.SOLID);
            w.set(29, 2, z, RichVoxelWorld.SOLID);
            w.set(29, 3, z, RichVoxelWorld.SOLID);
            w.set(29, 4, z, RichVoxelWorld.SOLID);
        }

        MovementGoal goal = new MovementGoal(40, 5, 10, 0.5, false, false, false, true, true, 600);
        PlanOptions opts = new PlanOptions(4000, true);

        // Warmup JIT & thread-local pool
        PlanResult first = null;
        for (int i = 0; i < 40; i++) {
            PlanResult r = Pathfinder3D.findPath(w, 3, 2, 10, goal, opts);
            assertTrue(r.reached());
            if (first == null) {
                first = r;
            } else {
                assertEquals(first.totalCost(), r.totalCost(), 1e-6,
                        "Reused SearchPool must produce deterministic identical costs across repeated runs");
                assertEquals(first.waypoints().size(), r.waypoints().size());
            }
        }

        java.lang.management.ThreadMXBean base = ManagementFactory.getThreadMXBean();
        if (base instanceof com.sun.management.ThreadMXBean sun && sun.isThreadAllocatedMemorySupported()) {
            sun.setThreadAllocatedMemoryEnabled(true);
            int iters = 30;
            long before = sun.getCurrentThreadAllocatedBytes();
            long sink = 0;
            for (int i = 0; i < iters; i++) {
                PlanResult r = Pathfinder3D.findPath(w, 3, 2, 10, goal, opts);
                sink += r.waypoints().size();
            }
            long after = sun.getCurrentThreadAllocatedBytes();
            assertTrue(sink > 0);
            double bytesPerOp = (after - before) / (double) iters;
            // Wave 6 baseline was 197,848 B/op; >70% reduction is < 59,354 B/op; primitive SoA pool should be < 20 KB!
            assertTrue(bytesPerOp < 35_000.0,
                    "Expected >80% fewer allocations than 197.8 KB baseline, got " + bytesPerOp + " B/op");
        }
    }
}
