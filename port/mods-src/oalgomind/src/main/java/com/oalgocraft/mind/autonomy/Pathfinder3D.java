package com.oalgocraft.mind.autonomy;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MovementGoal;
import com.oalgocraft.mind.autonomy.PathNode.Action;
import com.oalgocraft.mind.autonomy.PathNode.BlockPos3;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.CampfireBlock;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.Fallable;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.TrapDoorBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Half;
import net.minecraft.world.level.block.state.properties.SlabType;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Bounded 3D A* pathfinder with pure-Java {@link VoxelWorldView} abstraction for unit testing,
 * MC 26.4 {@link Level} adapter via {@link #fromLevel(Level)}, primitive SoA node pools,
 * indexed binary min-heap with in-place decrease-key, {@code long}-keyed open-addressing hash map
 * ({@link BlockPos#asLong(int, int, int)}), zero-collision local 3D voxel cache, and
 * {@code <= 1.5 ms/tick} time-sliced incremental search.
 */
public final class Pathfinder3D {
    public static final int DEFAULT_MAX_EXPANSIONS = 4000;
    public static final int MAX_ALLOWED_EXPANSIONS = 50_000;
    public static final int SAFE_DROP_MAX = 3;
    public static final int UNSAFE_DROP_MAX = 8;
    public static final int PARKOUR_MAX_GAP = 3;

    /** Default per-tick wall-clock budget for incremental time-sliced A* (1.5 ms). */
    public static final double DEFAULT_TIME_SLICE_MS = 1.5;
    public static final long DEFAULT_TIME_SLICE_NANOS = 1_500_000L;

    private static final double SQRT2 = Math.sqrt(2.0);
    private static final double COST_WALK = 1.0;
    private static final double COST_WALK_DIAG = SQRT2;
    private static final double COST_SPRINT = 0.85;
    private static final double COST_SLAB_STEP = 1.08;
    private static final double COST_JUMP_UP = 1.35;
    private static final double COST_DROP_BASE = 1.0;
    private static final double COST_DROP_PER_BLOCK = 0.35;
    private static final double COST_DROP_UNSAFE_PER_BLOCK = 3.0;
    private static final double COST_PARKOUR_BASE = 1.6;
    private static final double COST_PARKOUR_PER_GAP = 1.15;
    private static final double COST_CLIMB_UP = 1.5;
    private static final double COST_CLIMB_DOWN = 1.3;
    private static final double COST_LADDER_ENTER = 1.35;
    private static final double COST_TRAPDOOR_OPEN = 0.65;
    private static final double COST_SWIM_HORIZ = 1.8;
    private static final double COST_SWIM_UP = 1.9;
    private static final double COST_SWIM_DOWN = 2.0;
    private static final double COST_SWIM_EXIT = 2.1;
    private static final double COST_SWIM_SUBMERGED_PENALTY = 0.35;
    private static final double COST_DOOR = 1.8;
    private static final double COST_BRIDGE = 2.8;
    private static final double COST_PILLAR = 2.6;
    private static final double COST_HAZARD_ADJ = 1.5;
    private static final double COST_BELT_WITH = 0.90;
    private static final double COST_BELT_CROSS_EXTRA = 0.75;
    private static final double COST_BELT_UNKNOWN_EXTRA = 1.6;
    private static final double COST_BELT_AGAINST_EXTRA = 4.5;
    private static final double COST_FLY_HORIZ = 0.60;
    private static final double COST_FLY_DIAG = COST_FLY_HORIZ * SQRT2;
    private static final double COST_FLY_VERT = 0.65;
    private static final double TIE_BREAK_EPS = 1.001;
    private static final double MIN_FLAT_COST = COST_SPRINT;

    private static final Action[] ACTIONS = Action.values();

    private static final int[] CARDINAL_DX = {1, -1, 0, 0};
    private static final int[] CARDINAL_DZ = {0, 0, 1, -1};
    private static final int[] DIAGONAL_DX = {1, 1, -1, -1};
    private static final int[] DIAGONAL_DZ = {1, -1, 1, -1};
    private static final int[] FLY_DX = {1, -1, 0, 0, 0, 0, 1, 1, -1, -1};
    private static final int[] FLY_DY = {0, 0, 0, 0, 1, -1, 0, 0, 0, 0};
    private static final int[] FLY_DZ = {0, 0, 1, -1, 0, 0, 1, -1, 1, -1};

    // 8-bit voxel flag byte (bit 7 = VF_CACHED -> negative signed byte when cached, 0 when uncached!)
    private static final int VF_LOADED = 1 << 0;
    private static final int VF_SOLID = 1 << 1;
    private static final int VF_PASSABLE = 1 << 2;
    private static final int VF_HAZARD = 1 << 3;
    private static final int VF_WATER = 1 << 4;
    private static final int VF_CLIMBABLE = 1 << 5;
    private static final int VF_SPECIAL = 1 << 6;
    private static final int VF_CACHED = 1 << 7;
    private static final int VF_LOADED_PASSABLE = VF_LOADED | VF_PASSABLE;
    private static final int VF_LOADED_SOLID = VF_LOADED | VF_SOLID;
    private static final int VF_FREE_MASK = VF_LOADED | VF_PASSABLE | VF_HAZARD;
    private static final int VF_FLOOR_MASK = VF_LOADED | VF_SOLID | VF_HAZARD;
    private static final int VF_WATER_SAFE_MASK = VF_WATER | VF_HAZARD;

    // Local zero-collision 3D voxel window: 64 x 16 x 64 (64 KB byte[] with dirty-slice fast clear)
    private static final int GRID_XZ = 64;
    private static final int GRID_Y = 16;
    private static final int GRID_SLICE = GRID_XZ * GRID_XZ; // 4096
    private static final int GRID_SIZE = GRID_SLICE * GRID_Y; // 65536

    // Primitive block-operation kinds stored in SearchPool (zero List/BlockPos3 allocations during search)
    private static final byte OP_NONE = 0;
    private static final byte OP_BREAK = 1;
    private static final byte OP_PLACE = 2;
    private static final byte OP_INTERACT = 3;

    // Constant note lookup table (eliminates all per-edge String concatenations during search)
    private static final byte NOTE_EMPTY = 0;
    private static final byte NOTE_UP = 1;
    private static final byte NOTE_DOWN = 2;
    private static final byte NOTE_EXIT = 3;
    private static final byte NOTE_SLAB = 4;
    private static final byte NOTE_TRAPDOOR = 5;
    private static final byte NOTE_LADDER_ENTER = 6;
    private static final byte NOTE_BELT = 7;
    private static final byte NOTE_BELT_WITH = 8;
    private static final byte NOTE_BELT_AGAINST = 9;
    private static final byte NOTE_DIG_1 = 10;
    private static final byte NOTE_DIG_2 = 11;
    private static final byte NOTE_DIG_UP_1 = 12;
    private static final byte NOTE_DIG_UP_2 = 13;
    private static final byte NOTE_DIG_DOWN_1 = 14;
    private static final byte NOTE_DIG_DOWN_2 = 15;
    private static final byte NOTE_GAP_BASE = 16;
    private static final byte NOTE_DROP_BASE = 20;
    private static final byte NOTE_WATER_DROP_BASE = 29;
    private static final byte NOTE_DIG_DOWN_D_BASE = 38;
    private static final byte NOTE_DIG_DOWN_WATER_BASE = 47;

    private static final String[] NOTE_STRINGS = buildNoteStrings();

    private static String[] buildNoteStrings() {
        String[] s = new String[56];
        s[NOTE_EMPTY] = "";
        s[NOTE_UP] = "up";
        s[NOTE_DOWN] = "down";
        s[NOTE_EXIT] = "exit";
        s[NOTE_SLAB] = "slab";
        s[NOTE_TRAPDOOR] = "trapdoor";
        s[NOTE_LADDER_ENTER] = "ladder_enter";
        s[NOTE_BELT] = "belt";
        s[NOTE_BELT_WITH] = "belt_with";
        s[NOTE_BELT_AGAINST] = "belt_against";
        s[NOTE_DIG_1] = "dig=1";
        s[NOTE_DIG_2] = "dig=2";
        s[NOTE_DIG_UP_1] = "dig_up=1";
        s[NOTE_DIG_UP_2] = "dig_up=2";
        s[NOTE_DIG_DOWN_1] = "dig_down=1";
        s[NOTE_DIG_DOWN_2] = "dig_down=2";
        for (int g = 1; g <= PARKOUR_MAX_GAP; g++) {
            s[NOTE_GAP_BASE + g] = "gap=" + g;
        }
        for (int d = 1; d <= UNSAFE_DROP_MAX; d++) {
            s[NOTE_DROP_BASE + d] = "drop=" + d;
            s[NOTE_WATER_DROP_BASE + d] = "water_drop=" + d;
            s[NOTE_DIG_DOWN_D_BASE + d] = "dig_down=" + d;
            s[NOTE_DIG_DOWN_WATER_BASE + d] = "dig_down_water=" + d;
        }
        return s;
    }

    // Reusable per-thread SoA pool for synchronous findPath() calls (re-entrancy safe + bounded RAM)
    private static final int INITIAL_NODE_CAP = 512;
    private static final int INITIAL_HEAP_CAP = 512;
    private static final int INITIAL_MAP_CAP = 1024;
    private static final int MAX_RETAINED_NODE_CAP = 8192;
    private static final int MAX_RETAINED_MAP_CAP = 16384;
    private static final ThreadLocal<SearchPool> THREAD_POOL = ThreadLocal.withInitial(SearchPool::new);

    private Pathfinder3D() {
    }

    /**
     * Minimal world query interface so unit tests run on synthetic 3D worlds with zero Minecraft runtime.
     */
    public interface VoxelWorldView {
        boolean isLoaded(int x, int y, int z);

        boolean isSolid(int x, int y, int z);

        boolean isPassable(int x, int y, int z);

        default boolean isHazard(int x, int y, int z) {
            return isLava(x, y, z)
                    || isFire(x, y, z)
                    || isMagma(x, y, z)
                    || isCactus(x, y, z)
                    || isPowderSnow(x, y, z);
        }

        default boolean isWater(int x, int y, int z) {
            return false;
        }

        default boolean isLava(int x, int y, int z) {
            return false;
        }

        default boolean isFire(int x, int y, int z) {
            return false;
        }

        default boolean isMagma(int x, int y, int z) {
            return false;
        }

        default boolean isCactus(int x, int y, int z) {
            return false;
        }

        default boolean isPowderSnow(int x, int y, int z) {
            return false;
        }

        default boolean isClimbable(int x, int y, int z) {
            return false;
        }

        /** True only for player-openable doors / fence gates (NOT iron doors). */
        default boolean isDoor(int x, int y, int z) {
            return false;
        }

        default boolean isDoorOpen(int x, int y, int z) {
            return false;
        }

        /** True for hand-openable trapdoors (wooden/copper, NOT iron trapdoors). */
        default boolean isTrapdoor(int x, int y, int z) {
            return false;
        }

        /** True when a trapdoor is flipped open (vertical, allowing vertical shaft traversal). */
        default boolean isTrapdoorOpen(int x, int y, int z) {
            return false;
        }

        /**
         * True for half-height walkable surfaces (bottom slabs, bottom stairs, closed bottom trapdoors)
         * that can be stepped onto smoothly without a full-block jump.
         */
        default boolean isBottomSlabOrLowStep(int x, int y, int z) {
            return false;
        }

        /** True for moving mechanical conveyors / Create belts. */
        default boolean isConveyorBelt(int x, int y, int z) {
            return false;
        }

        /** Horizontal X push direction (-1, 0, +1) of a conveyor/belt, or 0 if unknown/stationary. */
        default int beltPushX(int x, int y, int z) {
            return 0;
        }

        /** Horizontal Z push direction (-1, 0, +1) of a conveyor/belt, or 0 if unknown/stationary. */
        default int beltPushZ(int x, int y, int z) {
            return 0;
        }

        default boolean isFallingBlock(int x, int y, int z) {
            return false;
        }

        default boolean isUnbreakable(int x, int y, int z) {
            return false;
        }

        default boolean isBreakable(int x, int y, int z) {
            return isSolid(x, y, z) && !isUnbreakable(x, y, z) && !isDoor(x, y, z);
        }

        default double breakCost(int x, int y, int z) {
            return 2.5;
        }

        default int getMinY() {
            return -64;
        }

        default int getMaxY() {
            return 320;
        }
    }

    /**
     * Tunable planner limits beyond {@link MovementGoal}.
     */
    public record PlanOptions(int maxExpansions, boolean allowSprint) {
        public static final PlanOptions DEFAULT = new PlanOptions(DEFAULT_MAX_EXPANSIONS, true);

        public PlanOptions {
            maxExpansions = Math.max(1, Math.min(MAX_ALLOWED_EXPANSIONS, maxExpansions));
        }
    }

    /**
     * Pathfinding result containing waypoints, partial status, cost, and JSON export.
     */
    public record PlanResult(
            boolean reached,
            boolean partial,
            double totalCost,
            int nodesExpanded,
            double elapsedMs,
            BlockPos3 start,
            BlockPos3 goal,
            BlockPos3 bestEnd,
            List<PathNode> waypoints
    ) {
        public PlanResult {
            waypoints = waypoints != null ? List.copyOf(waypoints) : List.of();
        }

        public JsonObject toJson() {
            JsonObject o = JsonUtil.ok();
            o.addProperty("reached", reached);
            o.addProperty("partial", partial);
            o.addProperty("totalCost", PathNode.round3(totalCost));
            o.addProperty("nodesExpanded", nodesExpanded);
            o.addProperty("elapsedMs", PathNode.round3(elapsedMs));
            if (start != null) {
                o.add("start", start.toJson());
            }
            if (goal != null) {
                o.add("goal", goal.toJson());
            }
            if (bestEnd != null) {
                o.add("bestEnd", bestEnd.toJson());
            }
            o.addProperty("waypointCount", waypoints.size());
            JsonArray wpArr = new JsonArray();
            Map<Action, Integer> counts = new EnumMap<>(Action.class);
            for (PathNode wp : waypoints) {
                wpArr.add(wp.toJson());
                counts.merge(wp.action(), 1, Integer::sum);
            }
            o.add("waypoints", wpArr);
            JsonObject countObj = new JsonObject();
            for (Map.Entry<Action, Integer> entry : counts.entrySet()) {
                countObj.addProperty(entry.getKey().name(), entry.getValue());
            }
            o.add("actionCounts", countObj);
            return o;
        }
    }

    // -------------------------------------------------------------------------
    // Primitive Structure-of-Arrays (SoA) node pool + indexed binary min-heap
    // + long->int open-addressing hash map + zero-collision 64x16x64 voxel grid
    // -------------------------------------------------------------------------

    private static final class SearchPool {
        private static final int META_VIRTUAL_FLOOR = 1 << 4;
        private static final int META_CLOSED = 1 << 5;
        static final long EMPTY_KEY = Long.MIN_VALUE;
        static final int FAR_VOX_CAP = 1024;
        static final int FAR_VOX_MASK = FAR_VOX_CAP - 1;

        boolean inUse;

        // SoA node pool
        int nodeCount;
        int[] nodeX = new int[INITIAL_NODE_CAP];
        int[] nodeY = new int[INITIAL_NODE_CAP];
        int[] nodeZ = new int[INITIAL_NODE_CAP];
        int[] parentIdx = new int[INITIAL_NODE_CAP];
        double[] gCost = new double[INITIAL_NODE_CAP];
        double[] hCost = new double[INITIAL_NODE_CAP];
        double[] stepCost = new double[INITIAL_NODE_CAP];
        byte[] actionOrd = new byte[INITIAL_NODE_CAP];
        byte[] packedMeta = new byte[INITIAL_NODE_CAP];
        byte[] noteCode = new byte[INITIAL_NODE_CAP];
        byte[] blockOpKind = new byte[INITIAL_NODE_CAP];
        byte[] blockOpCount = new byte[INITIAL_NODE_CAP];
        long[] blockOpPos1 = new long[INITIAL_NODE_CAP];
        long[] blockOpPos2 = new long[INITIAL_NODE_CAP];
        int[] heapPos = new int[INITIAL_NODE_CAP];

        // Primitive indexed binary min-heap
        int heapSize;
        int[] heapNodes = new int[INITIAL_HEAP_CAP];
        double[] heapF = new double[INITIAL_HEAP_CAP];
        double[] heapH = new double[INITIAL_HEAP_CAP];

        // Compact long -> int open-addressing hash map
        long[] mapKeys = new long[INITIAL_MAP_CAP];
        int[] mapVals = new int[INITIAL_MAP_CAP];
        int mapMask = INITIAL_MAP_CAP - 1;
        int mapSize;
        int mapThreshold = (INITIAL_MAP_CAP * 5) >>> 3;
        boolean hasMinKey;
        int minKeyVal = -1;

        // Zero-collision 64x16x64 local 3D voxel flag grid (no key array, 1 byte load per hit!)
        final byte[] voxGrid = new byte[GRID_SIZE];
        int gridOx, gridOy, gridOz;
        int dirtyMinSlice = GRID_Y;
        int dirtyMaxSlice = -1;

        // Fallback 1024-entry hash cache for coordinates outside the 64x16x64 local window (80+ block paths)
        final long[] farKeys = new long[FAR_VOX_CAP];
        final byte[] farFlags = new byte[FAR_VOX_CAP];
        boolean farDirty;

        SearchPool() {
            Arrays.fill(mapKeys, EMPTY_KEY);
            Arrays.fill(farKeys, EMPTY_KEY);
        }

        void reset(int startX, int startY, int startZ, int gx, int gy, int gz) {
            nodeCount = 0;
            heapSize = 0;
            if (mapSize > 0) {
                Arrays.fill(mapKeys, EMPTY_KEY);
                mapSize = 0;
            }
            hasMinKey = false;
            minKeyVal = -1;
            resetVoxelCache();
            gridOx = ((startX + gx) >> 1) - (GRID_XZ >> 1);
            gridOy = Math.min(startY, gy) - 4;
            gridOz = ((startZ + gz) >> 1) - (GRID_XZ >> 1);
        }

        void resetVoxelCache() {
            if (dirtyMaxSlice >= dirtyMinSlice) {
                Arrays.fill(voxGrid, dirtyMinSlice << 12, (dirtyMaxSlice + 1) << 12, (byte) 0);
                dirtyMinSlice = GRID_Y;
                dirtyMaxSlice = -1;
            }
            if (farDirty) {
                Arrays.fill(farKeys, EMPTY_KEY);
                farDirty = false;
            }
        }

        void markSliceDirty(int ry) {
            if (ry < dirtyMinSlice) {
                dirtyMinSlice = ry;
            }
            if (ry > dirtyMaxSlice) {
                dirtyMaxSlice = ry;
            }
        }

        boolean isOversized() {
            return nodeX.length > MAX_RETAINED_NODE_CAP || mapKeys.length > MAX_RETAINED_MAP_CAP;
        }

        static byte packMeta(int moveDx, int moveDz, boolean virtualFloor) {
            int dxBits = (moveDx + 1) & 3;
            int dzBits = (moveDz + 1) & 3;
            return (byte) (dxBits | (dzBits << 2) | (virtualFloor ? META_VIRTUAL_FLOOR : 0));
        }

        static int unpackMoveDx(byte meta) {
            return (meta & 3) - 1;
        }

        static int unpackMoveDz(byte meta) {
            return ((meta >>> 2) & 3) - 1;
        }

        static boolean isVirtualFloor(byte meta) {
            return (meta & META_VIRTUAL_FLOOR) != 0;
        }

        static boolean isClosed(byte meta) {
            return (meta & META_CLOSED) != 0;
        }

        void markClosed(int idx) {
            packedMeta[idx] = (byte) (packedMeta[idx] | META_CLOSED);
        }

        int allocNode(
                int x, int y, int z, int parent,
                Action action, double g, double h, double step,
                int moveDx, int moveDz, boolean virtualFloor,
                byte note, byte opKind, byte opCount, long opPos1, long opPos2
        ) {
            int idx = nodeCount++;
            if (idx >= nodeX.length) {
                growNodes();
            }
            nodeX[idx] = x;
            nodeY[idx] = y;
            nodeZ[idx] = z;
            parentIdx[idx] = parent;
            gCost[idx] = g;
            hCost[idx] = h;
            stepCost[idx] = step;
            actionOrd[idx] = (byte) action.ordinal();
            packedMeta[idx] = packMeta(moveDx, moveDz, virtualFloor);
            noteCode[idx] = note;
            blockOpKind[idx] = opKind;
            blockOpCount[idx] = opCount;
            blockOpPos1[idx] = opPos1;
            blockOpPos2[idx] = opPos2;
            heapPos[idx] = -1;
            return idx;
        }

        void updateNode(
                int idx, int parent,
                Action action, double g, double step,
                int moveDx, int moveDz, boolean virtualFloor,
                byte note, byte opKind, byte opCount, long opPos1, long opPos2
        ) {
            parentIdx[idx] = parent;
            actionOrd[idx] = (byte) action.ordinal();
            gCost[idx] = g;
            stepCost[idx] = step;
            packedMeta[idx] = packMeta(moveDx, moveDz, virtualFloor);
            noteCode[idx] = note;
            blockOpKind[idx] = opKind;
            blockOpCount[idx] = opCount;
            blockOpPos1[idx] = opPos1;
            blockOpPos2[idx] = opPos2;
        }

        private void growNodes() {
            int newCap = nodeX.length << 1;
            nodeX = Arrays.copyOf(nodeX, newCap);
            nodeY = Arrays.copyOf(nodeY, newCap);
            nodeZ = Arrays.copyOf(nodeZ, newCap);
            parentIdx = Arrays.copyOf(parentIdx, newCap);
            gCost = Arrays.copyOf(gCost, newCap);
            hCost = Arrays.copyOf(hCost, newCap);
            stepCost = Arrays.copyOf(stepCost, newCap);
            actionOrd = Arrays.copyOf(actionOrd, newCap);
            packedMeta = Arrays.copyOf(packedMeta, newCap);
            noteCode = Arrays.copyOf(noteCode, newCap);
            blockOpKind = Arrays.copyOf(blockOpKind, newCap);
            blockOpCount = Arrays.copyOf(blockOpCount, newCap);
            blockOpPos1 = Arrays.copyOf(blockOpPos1, newCap);
            blockOpPos2 = Arrays.copyOf(blockOpPos2, newCap);
            heapPos = Arrays.copyOf(heapPos, newCap);
        }

        // ---- Indexed binary min-heap ----

        void heapPush(int nodeIdx, double f, double h) {
            int i = heapSize++;
            if (i >= heapNodes.length) {
                int newCap = heapNodes.length << 1;
                heapNodes = Arrays.copyOf(heapNodes, newCap);
                heapF = Arrays.copyOf(heapF, newCap);
                heapH = Arrays.copyOf(heapH, newCap);
            }
            siftUp(i, nodeIdx, f, h);
        }

        void heapDecreaseKey(int nodeIdx, double newF, double h) {
            int pos = heapPos[nodeIdx];
            if (pos < 0) {
                heapPush(nodeIdx, newF, h);
                return;
            }
            siftUp(pos, nodeIdx, newF, h);
        }

        private void siftUp(int i, int nodeIdx, double f, double h) {
            int[] nodes = this.heapNodes;
            double[] fs = this.heapF;
            double[] hs = this.heapH;
            int[] positions = this.heapPos;
            while (i > 0) {
                int p = (i - 1) >>> 1;
                double pf = fs[p];
                if (f > pf || (f == pf && h >= hs[p])) {
                    break;
                }
                int pNode = nodes[p];
                nodes[i] = pNode;
                fs[i] = pf;
                hs[i] = hs[p];
                positions[pNode] = i;
                i = p;
            }
            nodes[i] = nodeIdx;
            fs[i] = f;
            hs[i] = h;
            positions[nodeIdx] = i;
        }

        int heapPoll() {
            int[] nodes = this.heapNodes;
            double[] fs = this.heapF;
            double[] hs = this.heapH;
            int[] positions = this.heapPos;

            int result = nodes[0];
            positions[result] = -1;
            int last = --heapSize;
            if (last > 0) {
                int moveNode = nodes[last];
                double mf = fs[last];
                double mh = hs[last];
                int half = last >>> 1;
                int i = 0;
                while (i < half) {
                    int c = (i << 1) + 1;
                    int r = c + 1;
                    double cf = fs[c];
                    double ch = hs[c];
                    if (r < last) {
                        double rf = fs[r];
                        double rh = hs[r];
                        if (rf < cf || (rf == cf && rh < ch)) {
                            c = r;
                            cf = rf;
                            ch = rh;
                        }
                    }
                    if (mf < cf || (mf == cf && mh <= ch)) {
                        break;
                    }
                    int cNode = nodes[c];
                    nodes[i] = cNode;
                    fs[i] = cf;
                    hs[i] = ch;
                    positions[cNode] = i;
                    i = c;
                }
                nodes[i] = moveNode;
                fs[i] = mf;
                hs[i] = mh;
                positions[moveNode] = i;
            }
            return result;
        }

        // ---- Compact long->int open-addressing hash map ----

        static int mix64(long x) {
            long h = x * 0x9E3779B97F4A7C15L;
            h ^= h >>> 32;
            return (int) (h ^ (h >>> 16));
        }

        static int mixVoxel(int x, int y, int z) {
            return (x * 0x9E3779B1) ^ (z * 0x85EBCA77) ^ (y * 0xC2B2AE3D);
        }

        int mapGet(long key) {
            if (key == EMPTY_KEY) {
                return hasMinKey ? minKeyVal : -1;
            }
            int mask = mapMask;
            long[] keys = mapKeys;
            int slot = mix64(key) & mask;
            while (true) {
                long k = keys[slot];
                if (k == key) {
                    return mapVals[slot];
                }
                if (k == EMPTY_KEY) {
                    return -1;
                }
                slot = (slot + 1) & mask;
            }
        }

        void mapPutNew(long key, int val) {
            if (key == EMPTY_KEY) {
                hasMinKey = true;
                minKeyVal = val;
                return;
            }
            if (mapSize >= mapThreshold) {
                rehashMap();
            }
            int mask = mapMask;
            long[] keys = mapKeys;
            int slot = mix64(key) & mask;
            while (true) {
                long k = keys[slot];
                if (k == EMPTY_KEY) {
                    keys[slot] = key;
                    mapVals[slot] = val;
                    mapSize++;
                    return;
                }
                if (k == key) {
                    mapVals[slot] = val;
                    return;
                }
                slot = (slot + 1) & mask;
            }
        }

        private void rehashMap() {
            int oldCap = mapKeys.length;
            int newCap = oldCap << 1;
            int newMask = newCap - 1;
            long[] oldKeys = mapKeys;
            int[] oldVals = mapVals;

            long[] newKeys = new long[newCap];
            Arrays.fill(newKeys, EMPTY_KEY);
            int[] newVals = new int[newCap];

            for (int i = 0; i < oldCap; i++) {
                long k = oldKeys[i];
                if (k != EMPTY_KEY) {
                    int slot = mix64(k) & newMask;
                    while (newKeys[slot] != EMPTY_KEY) {
                        slot = (slot + 1) & newMask;
                    }
                    newKeys[slot] = k;
                    newVals[slot] = oldVals[i];
                }
            }
            mapKeys = newKeys;
            mapVals = newVals;
            mapMask = newMask;
            mapThreshold = (newCap * 5) >>> 3;
        }
    }

    private static SearchPool acquirePool(int startX, int startY, int startZ, int gx, int gy, int gz) {
        SearchPool p = THREAD_POOL.get();
        if (p.inUse) {
            SearchPool fresh = new SearchPool();
            fresh.inUse = true;
            fresh.reset(startX, startY, startZ, gx, gy, gz);
            return fresh;
        }
        p.inUse = true;
        p.reset(startX, startY, startZ, gx, gy, gz);
        return p;
    }

    private static void releasePool(SearchPool p) {
        if (p == null) {
            return;
        }
        p.inUse = false;
        if (p == THREAD_POOL.get() && p.isOversized()) {
            THREAD_POOL.set(new SearchPool());
        }
    }

    // -------------------------------------------------------------------------
    // Zero-collision 64x16x64 voxel grid + far fallback cache
    // -------------------------------------------------------------------------

    private static int voxel(VoxelWorldView world, SearchPool pool, int x, int y, int z, int minY, int maxY) {
        int rx = x - pool.gridOx;
        int ry = y - pool.gridOy;
        int rz = z - pool.gridOz;
        if (((rx | rz) & ~63) == 0 && (ry & ~15) == 0) {
            int idx = (ry << 12) | (rz << 6) | rx;
            byte b = pool.voxGrid[idx];
            if (b < 0) {
                return b & 0x7F;
            }
            int f = sampleVoxelFlags(world, x, y, z, minY, maxY);
            pool.voxGrid[idx] = (byte) (f | VF_CACHED);
            pool.markSliceDirty(ry);
            return f;
        }
        return voxelFar(world, pool, x, y, z, minY, maxY);
    }

    private static int voxelFar(VoxelWorldView world, SearchPool pool, int x, int y, int z, int minY, int maxY) {
        if (y < minY || y >= maxY) {
            return 0;
        }
        long key = packPos(x, y, z);
        if (key == SearchPool.EMPTY_KEY) {
            return sampleVoxelFlags(world, x, y, z, minY, maxY);
        }
        int slot = SearchPool.mixVoxel(x, y, z) & SearchPool.FAR_VOX_MASK;
        if (pool.farKeys[slot] == key) {
            return pool.farFlags[slot] & 0x7F;
        }
        int f = sampleVoxelFlags(world, x, y, z, minY, maxY);
        pool.farKeys[slot] = key;
        pool.farFlags[slot] = (byte) (f | VF_CACHED);
        pool.farDirty = true;
        return f;
    }

    private static int sampleVoxelFlags(VoxelWorldView world, int x, int y, int z, int minY, int maxY) {
        if (y < minY || y >= maxY || !world.isLoaded(x, y, z)) {
            return 0;
        }
        int f = VF_LOADED;
        boolean solid = world.isSolid(x, y, z);
        boolean passable = world.isPassable(x, y, z);
        if (solid) {
            f |= VF_SOLID;
        }
        if (passable) {
            f |= VF_PASSABLE;
            if (world.isWater(x, y, z)) {
                f |= VF_WATER;
            }
            if (world.isClimbable(x, y, z)) {
                f |= VF_CLIMBABLE;
            }
        }
        if (world.isHazard(x, y, z)) {
            f |= VF_HAZARD;
        }
        if (solid || !passable) {
            if (world.isDoor(x, y, z)
                    || world.isTrapdoor(x, y, z)
                    || world.isBottomSlabOrLowStep(x, y, z)
                    || world.isConveyorBelt(x, y, z)) {
                f |= VF_SPECIAL;
            }
        }
        return f;
    }

    private static boolean isFreeFlags(int f, boolean avoidHazards) {
        return avoidHazards
                ? (f & VF_FREE_MASK) == VF_LOADED_PASSABLE
                : (f & VF_LOADED_PASSABLE) == VF_LOADED_PASSABLE;
    }

    private static boolean isSafeFloorFlags(int f, boolean avoidHazards) {
        return avoidHazards
                ? (f & VF_FLOOR_MASK) == VF_LOADED_SOLID
                : (f & VF_LOADED_SOLID) == VF_LOADED_SOLID;
    }

    private static boolean isWaterSafeFlags(int f, boolean avoidHazards) {
        return avoidHazards
                ? (f & VF_WATER_SAFE_MASK) == VF_WATER
                : (f & VF_WATER) != 0;
    }

    private static boolean isLoadedHazardFlags(int f) {
        return (f & (VF_LOADED | VF_HAZARD)) == (VF_LOADED | VF_HAZARD);
    }

    private static boolean hasStandingRoomCached(
            VoxelWorldView world, SearchPool pool, int x, int y, int z, boolean avoidHazards, int minY, int maxY) {
        return isFreeFlags(voxel(world, pool, x, y, z, minY, maxY), avoidHazards)
                && isFreeFlags(voxel(world, pool, x, y + 1, z, minY, maxY), avoidHazards);
    }

    // -------------------------------------------------------------------------
    // Time-sliced incremental 3D A* session (<= 1.5 ms/tick budget)
    // -------------------------------------------------------------------------

    /**
     * Stateful incremental A* search session that advances node expansions in bounded
     * wall-clock slices (default {@link #DEFAULT_TIME_SLICE_NANOS} = 1.5 ms/tick) so long
     * 80+ block paths never spike server or client TPS.
     */
    public static final class IncrementalSearch {
        private final VoxelWorldView world;
        private final int startX, startY, startZ;
        private final int gx, gy, gz;
        private final int minY, maxY;
        private final BlockPos3 startPos;
        private final BlockPos3 goalPos;
        private final boolean avoidHazards;
        private final boolean allowDig;
        private final boolean allowPlace;
        private final boolean allowFly;
        private final boolean allowParkour;
        private final boolean allowSprint;
        private final double tolerance;
        private final boolean goalIsHazard;
        private final boolean goalIsExactTarget;
        private final int maxExpansions;

        private SearchPool pool;
        private int bestPartialIdx;
        private double bestPartialDistSq;
        private int expanded;
        private int slicesExecuted;
        private long totalNanos;
        private long lastSliceNanos;
        private boolean done;
        private boolean reached;
        private PlanResult finalResult;

        IncrementalSearch(
                VoxelWorldView world,
                int startX, int startY, int startZ,
                MovementGoal goal,
                PlanOptions options
        ) {
            if (world == null) {
                throw new IllegalArgumentException("world must not be null");
            }
            if (goal == null) {
                throw new IllegalArgumentException("goal must not be null");
            }
            PlanOptions opts = options != null ? options : PlanOptions.DEFAULT;
            this.world = world;
            this.startX = startX;
            this.startY = startY;
            this.startZ = startZ;
            this.gx = (int) Math.floor(goal.x());
            this.gy = (int) Math.floor(goal.y());
            this.gz = (int) Math.floor(goal.z());
            this.minY = world.getMinY();
            this.maxY = world.getMaxY();
            this.startPos = new BlockPos3(startX, startY, startZ);
            this.goalPos = new BlockPos3(gx, gy, gz);
            this.avoidHazards = goal.avoidHazards();
            this.allowDig = goal.allowDig();
            this.allowPlace = goal.allowPlace();
            this.allowFly = goal.allowFly();
            this.allowParkour = goal.allowParkour();
            this.allowSprint = opts.allowSprint();
            this.tolerance = Math.max(0.0, goal.tolerance());
            this.maxExpansions = opts.maxExpansions();

            this.goalIsHazard = avoidHazards
                    && ((inBoundsDirect(world, gx, gy, gz, minY, maxY)
                            && (world.isHazard(gx, gy, gz) || world.isHazard(gx, gy + 1, gz)))
                            || (gy - 1 >= minY && world.isLoaded(gx, gy - 1, gz)
                                    && world.isHazard(gx, gy - 1, gz)));
            this.goalIsExactTarget = goalIsHazard
                    || tolerance < 1.0
                    || isGoalSpaceOpen(world, gx, gy, gz, avoidHazards, minY, maxY);

            double startDistSq = distSq(startX, startY, startZ, gx, gy, gz);
            this.bestPartialDistSq = startDistSq;
            if (isGoalReached(startX, startY, startZ, gx, gy, gz, startDistSq,
                    tolerance, goalIsHazard, goalIsExactTarget)) {
                PathNode single = new PathNode(startX, startY, startZ, Action.START, 0.0, 0.0, 0.0,
                        List.of(), List.of(), List.of(), "");
                this.done = true;
                this.reached = true;
                this.expanded = 1;
                this.finalResult = new PlanResult(true, false, 0.0, 1, 0.0,
                        startPos, goalPos, startPos, List.of(single));
                return;
            }

            this.pool = new SearchPool();
            this.pool.reset(startX, startY, startZ, gx, gy, gz);
            long startKey = packPos(startX, startY, startZ);
            double startH = heuristic(startX, startY, startZ, gx, gy, gz, allowFly, allowSprint);
            int rootIdx = pool.allocNode(
                    startX, startY, startZ, -1, Action.START,
                    0.0, startH, 0.0, 0, 0, false,
                    NOTE_EMPTY, OP_NONE, (byte) 0, 0L, 0L
            );
            pool.mapPutNew(startKey, rootIdx);
            pool.heapPush(rootIdx, startH * TIE_BREAK_EPS, startH);
            this.bestPartialIdx = rootIdx;
        }

        /** Advances search by up to {@link #DEFAULT_TIME_SLICE_NANOS} (1.5 ms). Returns {@code true} when done. */
        public boolean step() {
            return step(DEFAULT_TIME_SLICE_NANOS);
        }

        /**
         * Advances search for at most {@code budgetNanos} nanoseconds (defaulting to 1.5 ms if {@code <= 0}).
         * Always expands at least 1 node per call when unfinished to guarantee forward progress.
         */
        public boolean step(long budgetNanos) {
            if (done) {
                return true;
            }
            if (pool == null) {
                done = true;
                return true;
            }
            pool.resetVoxelCache();
            if (world instanceof LevelWorldView lwv) {
                lwv.clearCache();
            }

            long budget = budgetNanos > 0L ? budgetNanos : DEFAULT_TIME_SLICE_NANOS;
            long softBudget = budget >= 400_000L ? (budget - 25_000L) : budget;
            long sliceStart = System.nanoTime();
            long deadline = sliceStart + softBudget;
            boolean fineCheck = budget < 150_000L;
            int sliceExpanded = 0;

            while (pool.heapSize > 0 && expanded < maxExpansions) {
                if (sliceExpanded > 0 && (fineCheck || (sliceExpanded & 7) == 0)) {
                    if (System.nanoTime() >= deadline) {
                        break;
                    }
                }
                int curIdx = pool.heapPoll();
                if (SearchPool.isClosed(pool.packedMeta[curIdx])) {
                    continue;
                }
                pool.markClosed(curIdx);
                expanded++;
                sliceExpanded++;

                int cx = pool.nodeX[curIdx];
                int cy = pool.nodeY[curIdx];
                int cz = pool.nodeZ[curIdx];
                double curDistSq = distSq(cx, cy, cz, gx, gy, gz);
                if (curDistSq < bestPartialDistSq - 1e-9
                        || (Math.abs(curDistSq - bestPartialDistSq) <= 1e-9
                                && pool.gCost[curIdx] < pool.gCost[bestPartialIdx])) {
                    bestPartialDistSq = curDistSq;
                    bestPartialIdx = curIdx;
                }

                if (isGoalReached(cx, cy, cz, gx, gy, gz, curDistSq,
                        tolerance, goalIsHazard, goalIsExactTarget)) {
                    long sliceElapsed = System.nanoTime() - sliceStart;
                    lastSliceNanos = sliceElapsed;
                    totalNanos += sliceElapsed;
                    slicesExecuted++;
                    List<PathNode> path = reconstructPath(pool, curIdx);
                    double totalG = pool.gCost[curIdx];
                    this.done = true;
                    this.reached = true;
                    this.finalResult = new PlanResult(
                            true, false, totalG, expanded, totalNanos / 1e6,
                            startPos, goalPos, new BlockPos3(cx, cy, cz), path
                    );
                    this.pool = null;
                    return true;
                }

                expandNeighbors(world, pool, curIdx, gx, gy, gz, minY, maxY,
                        avoidHazards, allowDig, allowPlace, allowFly, allowParkour, allowSprint);
            }

            long sliceElapsed = System.nanoTime() - sliceStart;
            lastSliceNanos = sliceElapsed;
            totalNanos += sliceElapsed;
            slicesExecuted++;

            if (pool.heapSize == 0 || expanded >= maxExpansions) {
                List<PathNode> partialPath = reconstructPath(pool, bestPartialIdx);
                double bestG = pool.gCost[bestPartialIdx];
                BlockPos3 bestEnd = new BlockPos3(
                        pool.nodeX[bestPartialIdx], pool.nodeY[bestPartialIdx], pool.nodeZ[bestPartialIdx]);
                this.done = true;
                this.reached = false;
                this.finalResult = new PlanResult(
                        false, true, bestG, expanded, totalNanos / 1e6,
                        startPos, goalPos, bestEnd, partialPath
                );
                this.pool = null;
                return true;
            }
            return false;
        }

        public boolean isDone() {
            return done;
        }

        public boolean isReached() {
            return reached;
        }

        public int nodesExpanded() {
            return expanded;
        }

        public int slicesExecuted() {
            return slicesExecuted;
        }

        public double totalElapsedMs() {
            return totalNanos / 1e6;
        }

        public double lastSliceMs() {
            return lastSliceNanos / 1e6;
        }

        public PlanResult result() {
            if (finalResult != null) {
                return finalResult;
            }
            return peekBestPartial();
        }

        public PlanResult peekBestPartial() {
            if (finalResult != null) {
                return finalResult;
            }
            if (pool == null || pool.nodeCount == 0) {
                PathNode single = new PathNode(startX, startY, startZ, Action.START, 0.0, 0.0, 0.0,
                        List.of(), List.of(), List.of(), "");
                return new PlanResult(false, true, 0.0, expanded, totalNanos / 1e6,
                        startPos, goalPos, startPos, List.of(single));
            }
            List<PathNode> partialPath = reconstructPath(pool, bestPartialIdx);
            BlockPos3 bestEnd = new BlockPos3(
                    pool.nodeX[bestPartialIdx], pool.nodeY[bestPartialIdx], pool.nodeZ[bestPartialIdx]);
            return new PlanResult(
                    false, true, pool.gCost[bestPartialIdx], expanded, totalNanos / 1e6,
                    startPos, goalPos, bestEnd, partialPath
            );
        }

        public void release() {
            this.pool = null;
            this.done = true;
        }
    }

    public static IncrementalSearch beginIncremental(
            Level level, int startX, int startY, int startZ, MovementGoal goal, PlanOptions options) {
        return new IncrementalSearch(fromLevel(level), startX, startY, startZ, goal, options);
    }

    public static IncrementalSearch beginIncremental(
            VoxelWorldView world, int startX, int startY, int startZ, MovementGoal goal) {
        return new IncrementalSearch(world, startX, startY, startZ, goal, PlanOptions.DEFAULT);
    }

    public static IncrementalSearch beginIncremental(
            VoxelWorldView world, int startX, int startY, int startZ, MovementGoal goal, PlanOptions options) {
        return new IncrementalSearch(world, startX, startY, startZ, goal, options);
    }

    // -------------------------------------------------------------------------
    // RPC registration & handlers
    // -------------------------------------------------------------------------

    public static void registerRpcs() {
        registerRpcs(MindContext.get());
    }

    public static void registerRpcs(MindContext ctx) {
        if (ctx == null) {
            return;
        }
        ctx.registerRpc("nav.plan", ClientRpcBridge::handlePlanRpc);
    }

    /**
     * Client-only RPC bridge isolated in its own nested class so {@link Pathfinder3D} itself has
     * zero {@code net.minecraft.client.*} bytecode references and can be loaded safely on a
     * dedicated server by {@link com.oalgocraft.mind.companion.ai.CompanionPathNavigator}.
     */
    private static final class ClientRpcBridge {
        private ClientRpcBridge() {
        }

        static JsonObject handlePlanRpc(JsonObject params) {
            net.minecraft.client.Minecraft mc = net.minecraft.client.Minecraft.getInstance();
            if (mc == null || mc.level == null || mc.player == null) {
                return JsonUtil.err("NOT_IN_WORLD", "No active player or client level");
            }
            JsonObject p = params != null ? params : new JsonObject();
            MovementGoal goal;
            try {
                if (p.has("goal") && p.get("goal").isJsonObject()) {
                    JsonObject gObj = p.getAsJsonObject("goal").deepCopy();
                    copyGoalPolicyDefaults(p, gObj);
                    goal = MovementGoal.fromJson(gObj);
                } else if (p.has("target") && p.get("target").isJsonObject()) {
                    JsonObject t = p.getAsJsonObject("target").deepCopy();
                    copyGoalPolicyDefaults(p, t);
                    goal = MovementGoal.fromJson(t);
                } else if (p.has("x") && p.has("y") && p.has("z")) {
                    goal = MovementGoal.fromJson(p);
                } else {
                    return JsonUtil.err("INVALID_PARAMS", "Expected goal {x,y,z} or top-level x, y, z");
                }
            } catch (Exception e) {
                return JsonUtil.err("INVALID_PARAMS", "Invalid goal parameters: " + e.getMessage());
            }

            int sx;
            int sy;
            int sz;
            if (p.has("start") && p.get("start").isJsonObject()) {
                JsonObject s = p.getAsJsonObject("start");
                BlockPos bp = mc.player.blockPosition();
                sx = JsonUtil.getInt(s, "x", bp.getX());
                sy = JsonUtil.getInt(s, "y", bp.getY());
                sz = JsonUtil.getInt(s, "z", bp.getZ());
            } else {
                BlockPos bp = mc.player.blockPosition();
                sx = JsonUtil.getInt(p, "startX", bp.getX());
                sy = JsonUtil.getInt(p, "startY", bp.getY());
                sz = JsonUtil.getInt(p, "startZ", bp.getZ());
            }

            int maxExp = JsonUtil.getInt(p, "maxExpansions", DEFAULT_MAX_EXPANSIONS);
            boolean allowSprint = JsonUtil.getBool(p, "allowSprint", true);
            PlanResult result = findPath(fromLevel(mc.level), sx, sy, sz, goal, new PlanOptions(maxExp, allowSprint));
            return result.toJson();
        }
    }

    private static void copyGoalPolicyDefaults(JsonObject from, JsonObject to) {
        String[] keys = {"tolerance", "allowDig", "allowPlace", "allowFly", "allowParkour", "avoidHazards", "maxTicks"};
        for (String key : keys) {
            if (!to.has(key) && from.has(key)) {
                to.add(key, from.get(key));
            }
        }
    }

    // -------------------------------------------------------------------------
    // Synchronous & time-budgeted findPath entry points
    // -------------------------------------------------------------------------

    public static PlanResult findPath(Level level, int startX, int startY, int startZ, MovementGoal goal) {
        return findPath(fromLevel(level), startX, startY, startZ, goal, PlanOptions.DEFAULT);
    }

    public static PlanResult findPath(VoxelWorldView world, int startX, int startY, int startZ, MovementGoal goal) {
        return findPath(world, startX, startY, startZ, goal, PlanOptions.DEFAULT);
    }

    public static PlanResult findPath(
            VoxelWorldView world,
            int startX,
            int startY,
            int startZ,
            MovementGoal goal,
            int maxExpansions
    ) {
        return findPath(world, startX, startY, startZ, goal, new PlanOptions(maxExpansions, true));
    }

    public static PlanResult findPath(
            VoxelWorldView world,
            int startX,
            int startY,
            int startZ,
            MovementGoal goal,
            PlanOptions options
    ) {
        return findPathInternal(world, startX, startY, startZ, goal, options, 0L);
    }

    /**
     * Runs bounded 3D A* with a hard wall-clock budget (default {@link #DEFAULT_TIME_SLICE_NANOS} = 1.5 ms
     * if {@code timeBudgetNanos <= 0}). Returns immediately with the best partial path when the budget elapses.
     */
    public static PlanResult findPathWithBudget(
            VoxelWorldView world,
            int startX,
            int startY,
            int startZ,
            MovementGoal goal,
            PlanOptions options,
            long timeBudgetNanos
    ) {
        long budget = timeBudgetNanos > 0L ? timeBudgetNanos : DEFAULT_TIME_SLICE_NANOS;
        return findPathInternal(world, startX, startY, startZ, goal, options, budget);
    }

    private static PlanResult findPathInternal(
            VoxelWorldView world,
            int startX,
            int startY,
            int startZ,
            MovementGoal goal,
            PlanOptions options,
            long timeBudgetNanos
    ) {
        long t0 = System.nanoTime();
        if (world == null) {
            throw new IllegalArgumentException("world must not be null");
        }
        if (goal == null) {
            throw new IllegalArgumentException("goal must not be null");
        }
        PlanOptions opts = options != null ? options : PlanOptions.DEFAULT;

        int gx = (int) Math.floor(goal.x());
        int gy = (int) Math.floor(goal.y());
        int gz = (int) Math.floor(goal.z());
        int minY = world.getMinY();
        int maxY = world.getMaxY();
        BlockPos3 startPos = new BlockPos3(startX, startY, startZ);
        BlockPos3 goalPos = new BlockPos3(gx, gy, gz);

        boolean avoidHazards = goal.avoidHazards();
        boolean allowDig = goal.allowDig();
        boolean allowPlace = goal.allowPlace();
        boolean allowFly = goal.allowFly();
        boolean allowParkour = goal.allowParkour();
        boolean allowSprint = opts.allowSprint();
        double tolerance = Math.max(0.0, goal.tolerance());
        boolean goalIsHazard = avoidHazards
                && ((inBoundsDirect(world, gx, gy, gz, minY, maxY)
                        && (world.isHazard(gx, gy, gz) || world.isHazard(gx, gy + 1, gz)))
                        || (gy - 1 >= minY && world.isLoaded(gx, gy - 1, gz)
                                && world.isHazard(gx, gy - 1, gz)));
        boolean goalIsExactTarget = goalIsHazard
                || tolerance < 1.0
                || isGoalSpaceOpen(world, gx, gy, gz, avoidHazards, minY, maxY);

        double startDistSq = distSq(startX, startY, startZ, gx, gy, gz);
        if (isGoalReached(startX, startY, startZ, gx, gy, gz, startDistSq, tolerance, goalIsHazard, goalIsExactTarget)) {
            PathNode single = new PathNode(startX, startY, startZ, Action.START, 0.0, 0.0, 0.0,
                    List.of(), List.of(), List.of(), "");
            double elapsedMs = (System.nanoTime() - t0) / 1e6;
            return new PlanResult(true, false, 0.0, 1, elapsedMs, startPos, goalPos, startPos, List.of(single));
        }

        boolean hasBudget = timeBudgetNanos > 0L;
        long softBudget = hasBudget
                ? (timeBudgetNanos >= 400_000L ? timeBudgetNanos - 25_000L : timeBudgetNanos)
                : 0L;
        long deadline = hasBudget ? t0 + softBudget : 0L;
        boolean fineCheck = hasBudget && timeBudgetNanos < 150_000L;

        SearchPool pool = acquirePool(startX, startY, startZ, gx, gy, gz);
        try {
            long startKey = packPos(startX, startY, startZ);
            double startH = heuristic(startX, startY, startZ, gx, gy, gz, allowFly, allowSprint);
            int rootIdx = pool.allocNode(
                    startX, startY, startZ, -1, Action.START,
                    0.0, startH, 0.0, 0, 0, false,
                    NOTE_EMPTY, OP_NONE, (byte) 0, 0L, 0L
            );
            pool.mapPutNew(startKey, rootIdx);
            pool.heapPush(rootIdx, startH * TIE_BREAK_EPS, startH);

            int bestPartialIdx = rootIdx;
            double bestPartialDistSq = startDistSq;
            int expanded = 0;
            int maxExp = opts.maxExpansions();

            while (pool.heapSize > 0 && expanded < maxExp) {
                if (hasBudget && expanded > 0 && (fineCheck || (expanded & 7) == 0)) {
                    if (System.nanoTime() >= deadline) {
                        break;
                    }
                }
                int curIdx = pool.heapPoll();
                if (SearchPool.isClosed(pool.packedMeta[curIdx])) {
                    continue;
                }
                pool.markClosed(curIdx);
                expanded++;

                int cx = pool.nodeX[curIdx];
                int cy = pool.nodeY[curIdx];
                int cz = pool.nodeZ[curIdx];
                double curDistSq = distSq(cx, cy, cz, gx, gy, gz);
                if (curDistSq < bestPartialDistSq - 1e-9
                        || (Math.abs(curDistSq - bestPartialDistSq) <= 1e-9
                                && pool.gCost[curIdx] < pool.gCost[bestPartialIdx])) {
                    bestPartialDistSq = curDistSq;
                    bestPartialIdx = curIdx;
                }

                if (isGoalReached(cx, cy, cz, gx, gy, gz, curDistSq, tolerance,
                        goalIsHazard, goalIsExactTarget)) {
                    List<PathNode> path = reconstructPath(pool, curIdx);
                    double elapsedMs = (System.nanoTime() - t0) / 1e6;
                    return new PlanResult(
                            true, false, pool.gCost[curIdx], expanded, elapsedMs,
                            startPos, goalPos, new BlockPos3(cx, cy, cz), path
                    );
                }

                expandNeighbors(world, pool, curIdx, gx, gy, gz, minY, maxY,
                        avoidHazards, allowDig, allowPlace, allowFly, allowParkour, allowSprint);
            }

            List<PathNode> partialPath = reconstructPath(pool, bestPartialIdx);
            double elapsedMs = (System.nanoTime() - t0) / 1e6;
            return new PlanResult(
                    false, true, pool.gCost[bestPartialIdx], expanded, elapsedMs,
                    startPos, goalPos,
                    new BlockPos3(pool.nodeX[bestPartialIdx], pool.nodeY[bestPartialIdx], pool.nodeZ[bestPartialIdx]),
                    partialPath
            );
        } finally {
            releasePool(pool);
        }
    }

    private static boolean isGoalSpaceOpen(
            VoxelWorldView world, int gx, int gy, int gz, boolean avoidHazards, int minY, int maxY) {
        if (!inBoundsDirect(world, gx, gy, gz, minY, maxY)) {
            return false;
        }
        boolean floorSafe = !avoidHazards
                || gy - 1 < minY
                || !world.isLoaded(gx, gy - 1, gz)
                || !world.isHazard(gx, gy - 1, gz);
        return world.isPassable(gx, gy, gz)
                && world.isPassable(gx, gy + 1, gz)
                && (!avoidHazards || (!world.isHazard(gx, gy, gz) && !world.isHazard(gx, gy + 1, gz)))
                && floorSafe;
    }

    private static boolean isGoalReached(
            int x, int y, int z,
            int gx, int gy, int gz,
            double dSq,
            double tolerance,
            boolean goalIsHazard,
            boolean goalIsExactTarget
    ) {
        if (x == gx && y == gy && z == gz) {
            return !goalIsHazard;
        }
        if (goalIsHazard) {
            return false;
        }
        if (goalIsExactTarget) {
            return tolerance > 1.0 && dSq <= tolerance * tolerance;
        }
        return dSq <= tolerance * tolerance;
    }

    // -------------------------------------------------------------------------
    // Neighbor expansion (policy-separated compact kernels, zero alloc)
    // -------------------------------------------------------------------------

    private static void expandNeighbors(
            VoxelWorldView world,
            SearchPool pool,
            int curIdx,
            int gx, int gy, int gz,
            int minY, int maxY,
            boolean avoidHazards,
            boolean allowDig,
            boolean allowPlace,
            boolean allowFly,
            boolean allowParkour,
            boolean allowSprint
    ) {
        final int x = pool.nodeX[curIdx];
        final int y = pool.nodeY[curIdx];
        final int z = pool.nodeZ[curIdx];
        final double curG = pool.gCost[curIdx];
        final byte curMeta = pool.packedMeta[curIdx];

        final int fCur = voxel(world, pool, x, y, z, minY, maxY);
        final int fBelow = voxel(world, pool, x, y - 1, z, minY, maxY);
        final int fAbove = voxel(world, pool, x, y + 1, z, minY, maxY);
        final int fHead2 = voxel(world, pool, x, y + 2, z, minY, maxY);

        final boolean curInWater = isWaterSafeFlags(fCur, avoidHazards);
        final boolean curClimbable = (fCur & VF_CLIMBABLE) != 0
                || ((fBelow & VF_CLIMBABLE) != 0 && world.isTrapdoor(x, y, z));
        final boolean curSupported = SearchPool.isVirtualFloor(curMeta)
                || isSafeFloorFlags(fBelow, avoidHazards);
        final boolean curHeadAboveFree = isFreeFlags(fHead2, avoidHazards);

        if (allowFly) {
            expandFly(world, pool, curIdx, x, y, z, curG, gx, gy, gz, minY, maxY, avoidHazards, allowSprint);
        }

        if (curClimbable || (fAbove & VF_CLIMBABLE) != 0 || (fBelow & (VF_CLIMBABLE | VF_SPECIAL)) != 0) {
            expandClimb(world, pool, curIdx, x, y, z, curG, fCur, fBelow, curClimbable,
                    gx, gy, gz, minY, maxY, avoidHazards, allowFly, allowSprint);
        }

        if (curInWater) {
            expandSwimVertical(world, pool, curIdx, x, y, z, curG, fCur,
                    gx, gy, gz, minY, maxY, avoidHazards, allowFly, allowSprint);
        }

        int cardMask = expandCardinalsCore(world, pool, curIdx, x, y, z, curG,
                curInWater, curClimbable, curSupported, curHeadAboveFree,
                gx, gy, gz, minY, maxY, avoidHazards, allowFly, allowSprint);

        if ((cardMask & 0xF) != 0) {
            expandDiagonals(world, pool, curIdx, x, y, z, curG, cardMask,
                    gx, gy, gz, minY, maxY, avoidHazards, allowFly, allowSprint);
        }

        if (allowParkour && (cardMask & 0xF000) != 0 && curSupported && !curInWater && !curClimbable && curHeadAboveFree) {
            expandParkourGapDirs(world, pool, curIdx, x, y, z, curG, cardMask >>> 12, avoidHazards, minY, maxY,
                    gx, gy, gz, allowFly, allowSprint);
        }

        if (allowPlace && curSupported && !curInWater) {
            expandPlaceMoves(world, pool, curIdx, x, y, z, curG, fCur, fAbove, curHeadAboveFree, cardMask >>> 12,
                    gx, gy, gz, minY, maxY, avoidHazards, allowFly, allowSprint);
        }

        if (allowDig) {
            expandDigMoves(world, pool, curIdx, x, y, z, curG, fBelow,
                    gx, gy, gz, minY, maxY, avoidHazards, allowFly, allowSprint);
        }
    }

    private static void expandFly(
            VoxelWorldView world, SearchPool pool, int curIdx,
            int x, int y, int z, double curG,
            int gx, int gy, int gz, int minY, int maxY,
            boolean avoidHazards, boolean allowSprint
    ) {
        for (int i = 0; i < 10; i++) {
            int dx = FLY_DX[i];
            int dy = FLY_DY[i];
            int dz = FLY_DZ[i];
            int nx = x + dx;
            int ny = y + dy;
            int nz = z + dz;
            double cost = dy != 0 ? COST_FLY_VERT : (dx != 0 && dz != 0 ? COST_FLY_DIAG : COST_FLY_HORIZ);
            long key = packPos(nx, ny, nz);
            int ex = pool.mapGet(key);
            if (!canImproveIdx(pool, ex, curG + cost)) {
                continue;
            }
            if (!hasStandingRoomCached(world, pool, nx, ny, nz, avoidHazards, minY, maxY)) {
                continue;
            }
            if (avoidHazards && (dx != 0 || dz != 0 || dy <= 0)
                    && isLoadedHazardFlags(voxel(world, pool, nx, ny - 1, nz, minY, maxY))) {
                continue;
            }
            if (dx != 0 && dz != 0) {
                if (!hasStandingRoomCached(world, pool, x + dx, ny, z, avoidHazards, minY, maxY)
                        || !hasStandingRoomCached(world, pool, x, ny, z + dz, avoidHazards, minY, maxY)) {
                    continue;
                }
                if (avoidHazards
                        && (isLoadedHazardFlags(voxel(world, pool, x + dx, ny - 1, z, minY, maxY))
                                || isLoadedHazardFlags(voxel(world, pool, x, ny - 1, z + dz, minY, maxY)))) {
                    continue;
                }
            }
            offerKnown(pool, curIdx, ex, nx, ny, nz, key, Action.FLY, cost, dx, dz, false,
                    NOTE_EMPTY, OP_NONE, (byte) 0, 0L, 0L, gx, gy, gz, true, allowSprint);
        }
    }

    private static void expandClimb(
            VoxelWorldView world, SearchPool pool, int curIdx,
            int x, int y, int z, double curG, int fCur, int fBelow, boolean curClimbable,
            int gx, int gy, int gz, int minY, int maxY,
            boolean avoidHazards, boolean allowFly, boolean allowSprint
    ) {
        if (curClimbable || (voxel(world, pool, x, y + 1, z, minY, maxY) & VF_CLIMBABLE) != 0) {
            long upKey = packPos(x, y + 1, z);
            int upEx = pool.mapGet(upKey);
            if (canImproveIdx(pool, upEx, curG + COST_CLIMB_UP)) {
                int f1 = voxel(world, pool, x, y + 1, z, minY, maxY);
                int f2 = voxel(world, pool, x, y + 2, z, minY, maxY);
                if (isFreeFlags(f1, avoidHazards) && isFreeFlags(f2, avoidHazards)) {
                    offerKnown(pool, curIdx, upEx, x, y + 1, z, upKey, Action.CLIMB, COST_CLIMB_UP, 0, 0, false,
                            NOTE_UP, OP_NONE, (byte) 0, 0L, 0L, gx, gy, gz, allowFly, allowSprint);
                } else if (((f1 | f2) & VF_SPECIAL) != 0 && (f1 & VF_LOADED) != 0 && (f2 & VF_LOADED) != 0) {
                    boolean td1 = (f1 & VF_SPECIAL) != 0 && world.isTrapdoor(x, y + 1, z) && !world.isTrapdoorOpen(x, y + 1, z);
                    boolean td2 = (f2 & VF_SPECIAL) != 0 && world.isTrapdoor(x, y + 2, z) && !world.isTrapdoorOpen(x, y + 2, z);
                    if ((td1 || td2)
                            && (td1 || isFreeFlags(f1, avoidHazards))
                            && (td2 || isFreeFlags(f2, avoidHazards))
                            && (!avoidHazards || ((f1 | f2) & VF_HAZARD) == 0)) {
                        byte cnt = (byte) ((td1 ? 1 : 0) + (td2 ? 1 : 0));
                        long p1 = td1 ? packPos(x, y + 1, z) : packPos(x, y + 2, z);
                        long p2 = (td1 && td2) ? packPos(x, y + 2, z) : 0L;
                        offerKnown(pool, curIdx, upEx, x, y + 1, z, upKey, Action.CLIMB, COST_CLIMB_UP + COST_TRAPDOOR_OPEN,
                                0, 0, false, NOTE_TRAPDOOR, OP_INTERACT, cnt, p1, p2,
                                gx, gy, gz, allowFly, allowSprint);
                    }
                }
            }
        }
        if ((fBelow & (VF_CLIMBABLE | VF_SPECIAL)) != 0 && (fBelow & VF_LOADED) != 0 && (fCur & VF_LOADED) != 0) {
            long dnKey = packPos(x, y - 1, z);
            int dnEx = pool.mapGet(dnKey);
            if (canImproveIdx(pool, dnEx, curG + COST_CLIMB_DOWN)) {
                int fBelow2 = voxel(world, pool, x, y - 2, z, minY, maxY);
                if ((fBelow & VF_CLIMBABLE) != 0) {
                    boolean headClear = isFreeFlags(fCur, avoidHazards)
                            || (((fCur & VF_SPECIAL) != 0 || world.isTrapdoor(x, y, z))
                                    && world.isTrapdoor(x, y, z)
                                    && (!avoidHazards || (fCur & VF_HAZARD) == 0));
                    if (isFreeFlags(fBelow, avoidHazards) && headClear
                            && (!avoidHazards || !isLoadedHazardFlags(fBelow2))) {
                        offerKnown(pool, curIdx, dnEx, x, y - 1, z, dnKey, Action.CLIMB, COST_CLIMB_DOWN, 0, 0, false,
                                NOTE_DOWN, OP_NONE, (byte) 0, 0L, 0L, gx, gy, gz, allowFly, allowSprint);
                    }
                } else if ((fBelow & VF_SPECIAL) != 0 && (fBelow2 & (VF_LOADED | VF_CLIMBABLE)) == (VF_LOADED | VF_CLIMBABLE)
                        && world.isTrapdoor(x, y - 1, z) && !world.isTrapdoorOpen(x, y - 1, z)
                        && isFreeFlags(fCur, avoidHazards)
                        && (!avoidHazards || ((fBelow & VF_HAZARD) == 0 && !isLoadedHazardFlags(fBelow2)))) {
                    offerKnown(pool, curIdx, dnEx, x, y - 1, z, dnKey, Action.CLIMB, COST_CLIMB_DOWN + COST_TRAPDOOR_OPEN,
                            0, 0, false, NOTE_TRAPDOOR, OP_INTERACT, (byte) 1, dnKey, 0L,
                            gx, gy, gz, allowFly, allowSprint);
                }
            }
        }
    }

    private static void expandSwimVertical(
            VoxelWorldView world, SearchPool pool, int curIdx,
            int x, int y, int z, double curG, int fCur,
            int gx, int gy, int gz, int minY, int maxY,
            boolean avoidHazards, boolean allowFly, boolean allowSprint
    ) {
        long upKey = packPos(x, y + 1, z);
        int upEx = pool.mapGet(upKey);
        if (canImproveIdx(pool, upEx, curG + COST_SWIM_UP)) {
            int f1 = voxel(world, pool, x, y + 1, z, minY, maxY);
            if (isWaterSafeFlags(f1, avoidHazards) && isFreeFlags(f1, avoidHazards)
                    && isFreeFlags(voxel(world, pool, x, y + 2, z, minY, maxY), avoidHazards)) {
                offerKnown(pool, curIdx, upEx, x, y + 1, z, upKey, Action.SWIM, COST_SWIM_UP, 0, 0, false,
                        NOTE_UP, OP_NONE, (byte) 0, 0L, 0L, gx, gy, gz, allowFly, allowSprint);
            }
        }
        long dnKey = packPos(x, y - 1, z);
        int dnEx = pool.mapGet(dnKey);
        if (canImproveIdx(pool, dnEx, curG + COST_SWIM_DOWN)) {
            int fDown = voxel(world, pool, x, y - 1, z, minY, maxY);
            if (isWaterSafeFlags(fDown, avoidHazards) && isFreeFlags(fDown, avoidHazards)
                    && isFreeFlags(fCur, avoidHazards)
                    && (!avoidHazards || !isLoadedHazardFlags(voxel(world, pool, x, y - 2, z, minY, maxY)))) {
                double subPen = (fCur & VF_WATER) != 0 ? COST_SWIM_SUBMERGED_PENALTY : 0.0;
                offerKnown(pool, curIdx, dnEx, x, y - 1, z, dnKey, Action.SWIM, COST_SWIM_DOWN + subPen, 0, 0, false,
                        NOTE_DOWN, OP_NONE, (byte) 0, 0L, 0L, gx, gy, gz, allowFly, allowSprint);
            }
        }
    }

    private static int expandCardinalsCore(
            VoxelWorldView world, SearchPool pool, int curIdx,
            int x, int y, int z, double curG,
            boolean curInWater, boolean curClimbable, boolean curSupported, boolean curHeadAboveFree,
            int gx, int gy, int gz, int minY, int maxY,
            boolean avoidHazards, boolean allowFly, boolean allowSprint
    ) {
        // Cardinal summary bitmask returned to prune diagonals, parkour, and bridges in O(1):
        // bits 0..3: destRoom, bits 4..7: destSafeFloor, bits 8..11: destWater, bits 12..15: open gap edge
        int mask = 0;
        for (int dIdx = 0; dIdx < 4; dIdx++) {
            int dx = CARDINAL_DX[dIdx];
            int dz = CARDINAL_DZ[dIdx];
            int nx = x + dx;
            int nz = z + dz;

            int fFeet = voxel(world, pool, nx, y, nz, minY, maxY);
            if ((fFeet & VF_LOADED) == 0) {
                continue;
            }
            int fHead = voxel(world, pool, nx, y + 1, nz, minY, maxY);
            if ((fHead & VF_LOADED) == 0) {
                continue;
            }
            int fFloor = voxel(world, pool, nx, y - 1, nz, minY, maxY);

            boolean destRoom = isFreeFlags(fFeet, avoidHazards) && isFreeFlags(fHead, avoidHazards);
            boolean destWater = destRoom && isWaterSafeFlags(fFeet, avoidHazards);
            boolean destSafeFloor = isSafeFloorFlags(fFloor, avoidHazards);

            if (destRoom) {
                int bit = 1 << dIdx;
                mask |= bit;
                if (destSafeFloor) {
                    mask |= (bit << 4);
                }
                if (destWater) {
                    mask |= (bit << 8);
                }
                if (destSafeFloor || destWater) {
                    long flatKey = packPos(nx, y, nz);
                    int flatEx = pool.mapGet(flatKey);
                    if (canImproveIdx(pool, flatEx, curG + MIN_FLAT_COST)) {
                        expandCardinalFlat(world, pool, curIdx, flatEx, nx, y, nz, flatKey, curG,
                                dx, dz, fHead, fFloor, destWater,
                                curInWater, curClimbable, avoidHazards, minY, maxY, gx, gy, gz, allowFly, allowSprint);
                    }
                } else {
                    mask |= (bit << 12);
                    expandCardinalDrop(world, pool, curIdx, nx, y, nz, curG,
                            dx, dz, fFeet, fFloor, avoidHazards, minY, maxY, gx, gy, gz, allowFly, allowSprint);
                }
            } else {
                if (((fFeet | fHead) & VF_SPECIAL) != 0) {
                    expandCardinalDoorOrHatch(world, pool, curIdx, nx, y, nz, curG,
                            dx, dz, fFeet, fHead, fFloor, destSafeFloor, avoidHazards, minY, maxY,
                            gx, gy, gz, allowFly, allowSprint);
                }
                if ((curSupported || curClimbable || curInWater) && isSafeFloorFlags(fFeet, avoidHazards)) {
                    expandCardinalStepUp(world, pool, curIdx, nx, y, nz, curG, dx, dz, fFeet, fHead,
                            curInWater, curHeadAboveFree, avoidHazards, minY, maxY, gx, gy, gz, allowFly, allowSprint);
                }
            }
        }
        return mask;
    }

    private static void expandCardinalFlat(
            VoxelWorldView world, SearchPool pool, int curIdx, int flatEx,
            int nx, int y, int nz, long flatKey, double curG,
            int dx, int dz, int fHead, int fFloor, boolean destWater,
            boolean curInWater, boolean curClimbable,
            boolean avoidHazards, int minY, int maxY,
            int gx, int gy, int gz, boolean allowFly, boolean allowSprint
    ) {
        if (destWater) {
            if (avoidHazards && isLoadedHazardFlags(fFloor)) {
                return;
            }
            double swimCost = COST_SWIM_HORIZ + ((fHead & VF_WATER) != 0 ? COST_SWIM_SUBMERGED_PENALTY : 0.0);
            if (canImproveIdx(pool, flatEx, curG + swimCost)) {
                offerKnown(pool, curIdx, flatEx, nx, y, nz, flatKey, Action.SWIM, swimCost, dx, dz, false,
                        NOTE_EMPTY, OP_NONE, (byte) 0, 0L, 0L, gx, gy, gz, allowFly, allowSprint);
            }
            return;
        }
        if ((fFloor & VF_SPECIAL) != 0 && world.isConveyorBelt(nx, y - 1, nz)) {
            double beltCost = computeBeltStepCost(world, nx, y - 1, nz, dx, dz);
            if (canImproveIdx(pool, flatEx, curG + beltCost)) {
                byte beltNote = computeBeltNote(world, nx, y - 1, nz, dx, dz);
                double hazardAdj = hazardProximityCost(world, pool, nx, y, nz, avoidHazards, minY, maxY);
                offerKnown(pool, curIdx, flatEx, nx, y, nz, flatKey, Action.WALK, beltCost + hazardAdj, dx, dz, false,
                        beltNote, OP_NONE, (byte) 0, 0L, 0L, gx, gy, gz, allowFly, allowSprint);
            }
            return;
        }
        double hazardAdj = hazardProximityCost(world, pool, nx, y, nz, avoidHazards, minY, maxY);
        if (hazardAdj > 0.0) {
            double cost = COST_WALK + hazardAdj;
            if (canImproveIdx(pool, flatEx, curG + cost)) {
                offerKnown(pool, curIdx, flatEx, nx, y, nz, flatKey, Action.WALK, cost, dx, dz, false,
                        NOTE_EMPTY, OP_NONE, (byte) 0, 0L, 0L, gx, gy, gz, allowFly, allowSprint);
            }
            return;
        }
        boolean sprint = allowSprint
                && !curInWater
                && !curClimbable
                && isGoodSprintMove(world, pool, curIdx, nx, y, nz, dx, dz, avoidHazards, minY, maxY);
        Action act = sprint ? Action.SPRINT : Action.WALK;
        double cost = sprint ? COST_SPRINT : COST_WALK;
        if (canImproveIdx(pool, flatEx, curG + cost)) {
            offerKnown(pool, curIdx, flatEx, nx, y, nz, flatKey, act, cost, dx, dz, false,
                    NOTE_EMPTY, OP_NONE, (byte) 0, 0L, 0L, gx, gy, gz, allowFly, allowSprint);
        }
    }

    private static void expandCardinalDoorOrHatch(
            VoxelWorldView world, SearchPool pool, int curIdx,
            int nx, int y, int nz, double curG,
            int dx, int dz, int fFeet, int fHead, int fFloor, boolean destSafeFloor,
            boolean avoidHazards, int minY, int maxY,
            int gx, int gy, int gz, boolean allowFly, boolean allowSprint
    ) {
        long flatKey = packPos(nx, y, nz);
        if (destSafeFloor) {
            int flatEx = pool.mapGet(flatKey);
            if (canImproveIdx(pool, flatEx, curG + COST_DOOR)) {
                tryOfferClosedDoorOrTrapdoor(world, pool, curIdx, flatEx, nx, y, nz, flatKey, dx, dz, fFeet, fHead,
                        avoidHazards, gx, gy, gz, allowFly, allowSprint);
            }
        } else if ((fFeet & VF_SPECIAL) != 0 && (fFloor & VF_CLIMBABLE) != 0
                && world.isTrapdoor(nx, y, nz) && !world.isTrapdoorOpen(nx, y, nz)
                && isFreeFlags(fHead, avoidHazards)
                && isFreeFlags(fFloor, avoidHazards)
                && (!avoidHazards || ((fFeet & VF_HAZARD) == 0
                        && !isLoadedHazardFlags(voxel(world, pool, nx, y - 2, nz, minY, maxY))))) {
            long ladKey = packPos(nx, y - 1, nz);
            int ladEx = pool.mapGet(ladKey);
            if (canImproveIdx(pool, ladEx, curG + COST_CLIMB_DOWN + COST_TRAPDOOR_OPEN)) {
                offerKnown(pool, curIdx, ladEx, nx, y - 1, nz, ladKey, Action.CLIMB,
                        COST_CLIMB_DOWN + COST_TRAPDOOR_OPEN, dx, dz, false,
                        NOTE_TRAPDOOR, OP_INTERACT, (byte) 1, flatKey, 0L,
                        gx, gy, gz, allowFly, allowSprint);
            }
        }
    }

    private static void expandCardinalStepUp(
            VoxelWorldView world, SearchPool pool, int curIdx,
            int nx, int y, int nz, double curG, int dx, int dz, int fFeet, int fHead,
            boolean curInWater, boolean curHeadAboveFree,
            boolean avoidHazards, int minY, int maxY,
            int gx, int gy, int gz, boolean allowFly, boolean allowSprint
    ) {
        if (!isFreeFlags(fHead, avoidHazards)) {
            return;
        }
        int fTop = voxel(world, pool, nx, y + 2, nz, minY, maxY);
        if (!isFreeFlags(fTop, avoidHazards)) {
            return;
        }
        long upKey = packPos(nx, y + 1, nz);
        int upEx = pool.mapGet(upKey);
        if (!canImproveIdx(pool, upEx, curG + COST_SLAB_STEP)) {
            return;
        }
        boolean lowStep = !curInWater && (fFeet & VF_SPECIAL) != 0 && world.isBottomSlabOrLowStep(nx, y, nz);
        if (lowStep) {
            double cost = COST_SLAB_STEP + hazardProximityCost(world, pool, nx, y + 1, nz, avoidHazards, minY, maxY);
            offerKnown(pool, curIdx, upEx, nx, y + 1, nz, upKey, Action.WALK, cost, dx, dz, false,
                    NOTE_SLAB, OP_NONE, (byte) 0, 0L, 0L, gx, gy, gz, allowFly, allowSprint);
        } else if (curHeadAboveFree) {
            Action act = curInWater ? Action.SWIM : Action.JUMP_UP;
            double base = curInWater ? COST_SWIM_EXIT : COST_JUMP_UP;
            if (canImproveIdx(pool, upEx, curG + base)) {
                double cost = base + (curInWater ? 0.0 : hazardProximityCost(world, pool, nx, y + 1, nz, avoidHazards, minY, maxY));
                byte note = curInWater ? NOTE_EXIT : NOTE_EMPTY;
                offerKnown(pool, curIdx, upEx, nx, y + 1, nz, upKey, act, cost, dx, dz, false,
                        note, OP_NONE, (byte) 0, 0L, 0L, gx, gy, gz, allowFly, allowSprint);
            }
        }
    }

    private static void expandCardinalDrop(
            VoxelWorldView world, SearchPool pool, int curIdx,
            int nx, int y, int nz, double curG,
            int dx, int dz, int fFeet, int fFloor,
            boolean avoidHazards, int minY, int maxY,
            int gx, int gy, int gz, boolean allowFly, boolean allowSprint
    ) {
        if ((fFeet & VF_CLIMBABLE) != 0) {
            long flatKey = packPos(nx, y, nz);
            int flatEx = pool.mapGet(flatKey);
            if (canImproveIdx(pool, flatEx, curG + COST_LADDER_ENTER)) {
                offerKnown(pool, curIdx, flatEx, nx, y, nz, flatKey, Action.CLIMB, COST_LADDER_ENTER, dx, dz, false,
                        NOTE_LADDER_ENTER, OP_NONE, (byte) 0, 0L, 0L, gx, gy, gz, allowFly, allowSprint);
            }
        } else if ((fFloor & VF_SPECIAL) != 0 && world.isTrapdoor(nx, y - 1, nz) && !world.isTrapdoorOpen(nx, y - 1, nz)) {
            int fBelow2 = voxel(world, pool, nx, y - 2, nz, minY, maxY);
            if ((fBelow2 & (VF_LOADED | VF_CLIMBABLE)) == (VF_LOADED | VF_CLIMBABLE)
                    && (!avoidHazards || ((fFloor & VF_HAZARD) == 0 && !isLoadedHazardFlags(fBelow2)))) {
                long ladKey = packPos(nx, y - 1, nz);
                int ladEx = pool.mapGet(ladKey);
                if (canImproveIdx(pool, ladEx, curG + COST_CLIMB_DOWN + COST_TRAPDOOR_OPEN)) {
                    offerKnown(pool, curIdx, ladEx, nx, y - 1, nz, ladKey, Action.CLIMB,
                            COST_CLIMB_DOWN + COST_TRAPDOOR_OPEN, dx, dz, false,
                            NOTE_TRAPDOOR, OP_INTERACT, (byte) 1, ladKey, 0L,
                            gx, gy, gz, allowFly, allowSprint);
                }
            }
        }

        int maxDrop = avoidHazards ? SAFE_DROP_MAX : UNSAFE_DROP_MAX;
        for (int d = 1; d <= maxDrop; d++) {
            int dy = y - d;
            int fCurD = (d == 1) ? fFloor : voxel(world, pool, nx, dy, nz, minY, maxY);
            if (!isFreeFlags(fCurD, avoidHazards)) {
                break;
            }
            int fUnder = voxel(world, pool, nx, dy - 1, nz, minY, maxY);
            if ((fCurD & VF_CLIMBABLE) != 0) {
                if (avoidHazards && isLoadedHazardFlags(fUnder)) {
                    break;
                }
                long ladKey = packPos(nx, dy, nz);
                int ladEx = pool.mapGet(ladKey);
                double cost = COST_CLIMB_DOWN + d * COST_DROP_PER_BLOCK;
                if (canImproveIdx(pool, ladEx, curG + cost)) {
                    Action dropAct = (d == 1) ? Action.CLIMB : Action.DROP;
                    offerKnown(pool, curIdx, ladEx, nx, dy, nz, ladKey, dropAct, cost, dx, dz, false,
                            NOTE_DOWN, OP_NONE, (byte) 0, 0L, 0L, gx, gy, gz, allowFly, allowSprint);
                }
                break;
            }
            if (isWaterSafeFlags(fCurD, avoidHazards)) {
                if (avoidHazards && isLoadedHazardFlags(fUnder)) {
                    break;
                }
                long dropKey = packPos(nx, dy, nz);
                int dropEx = pool.mapGet(dropKey);
                double cost = COST_DROP_BASE + d * COST_DROP_PER_BLOCK;
                if (canImproveIdx(pool, dropEx, curG + cost)) {
                    offerKnown(pool, curIdx, dropEx, nx, dy, nz, dropKey, Action.DROP, cost, dx, dz, false,
                            (byte) (NOTE_WATER_DROP_BASE + d), OP_NONE, (byte) 0, 0L, 0L,
                            gx, gy, gz, allowFly, allowSprint);
                }
                break;
            }
            if (isSafeFloorFlags(fUnder, avoidHazards)) {
                long dropKey = packPos(nx, dy, nz);
                int dropEx = pool.mapGet(dropKey);
                double perBlock = d <= SAFE_DROP_MAX ? COST_DROP_PER_BLOCK : COST_DROP_UNSAFE_PER_BLOCK;
                double baseCost = COST_DROP_BASE + d * perBlock;
                if (canImproveIdx(pool, dropEx, curG + baseCost)) {
                    double cost = baseCost + hazardProximityCost(world, pool, nx, dy, nz, avoidHazards, minY, maxY);
                    offerKnown(pool, curIdx, dropEx, nx, dy, nz, dropKey, Action.DROP, cost, dx, dz, false,
                            (byte) (NOTE_DROP_BASE + d), OP_NONE, (byte) 0, 0L, 0L,
                            gx, gy, gz, allowFly, allowSprint);
                }
                break;
            }
            if ((avoidHazards && (fUnder & VF_HAZARD) != 0) || (fUnder & VF_SOLID) != 0) {
                break;
            }
        }
    }

    private static void expandDiagonals(
            VoxelWorldView world, SearchPool pool, int curIdx,
            int x, int y, int z, double curG, int cardMask,
            int gx, int gy, int gz, int minY, int maxY,
            boolean avoidHazards, boolean allowFly, boolean allowSprint
    ) {
        // DIAGONAL i -> (dx, dz):
        // i=0 (+1,+1) uses cardinal 0 (+X) and 2 (+Z) -> pairMask = (1<<0)|(1<<2) = 0b0101
        // i=1 (+1,-1) uses cardinal 0 (+X) and 3 (-Z) -> pairMask = (1<<0)|(1<<3) = 0b1001
        // i=2 (-1,+1) uses cardinal 1 (-X) and 2 (+Z) -> pairMask = (1<<1)|(1<<2) = 0b0110
        // i=3 (-1,-1) uses cardinal 1 (-X) and 3 (-Z) -> pairMask = (1<<1)|(1<<3) = 0b1010
        for (int i = 0; i < 4; i++) {
            int dx = DIAGONAL_DX[i];
            int dz = DIAGONAL_DZ[i];
            int pair = (dx > 0 ? 1 : 2) | (dz > 0 ? 4 : 8);
            if ((cardMask & pair) != pair) {
                continue; // One or both cardinal corner sides lack standing room!
            }
            int nx = x + dx;
            int nz = z + dz;
            long diagKey = packPos(nx, y, nz);
            int diagEx = pool.mapGet(diagKey);
            if (!canImproveIdx(pool, diagEx, curG + COST_WALK_DIAG)) {
                continue;
            }
            int fDest = voxel(world, pool, nx, y, nz, minY, maxY);
            if (!isFreeFlags(fDest, avoidHazards)) {
                continue;
            }
            int fDestHead = voxel(world, pool, nx, y + 1, nz, minY, maxY);
            if (!isFreeFlags(fDestHead, avoidHazards)) {
                continue;
            }
            int fFloorD = voxel(world, pool, nx, y - 1, nz, minY, maxY);
            if (avoidHazards && isLoadedHazardFlags(fFloorD)) {
                continue;
            }
            if (isWaterSafeFlags(fDest, avoidHazards)) {
                if (avoidHazards) {
                    if (((cardMask >>> 8) & pair) != pair) {
                        continue;
                    }
                    if (isLoadedHazardFlags(voxel(world, pool, x + dx, y - 1, z, minY, maxY))
                            || isLoadedHazardFlags(voxel(world, pool, x, y - 1, z + dz, minY, maxY))) {
                        continue;
                    }
                }
                double subPen = (fDestHead & VF_WATER) != 0 ? COST_SWIM_SUBMERGED_PENALTY : 0.0;
                offerKnown(pool, curIdx, diagEx, nx, y, nz, diagKey, Action.SWIM, COST_SWIM_HORIZ * SQRT2 + subPen,
                        dx, dz, false, NOTE_EMPTY, OP_NONE, (byte) 0, 0L, 0L, gx, gy, gz, allowFly, allowSprint);
            } else if (isSafeFloorFlags(fFloorD, avoidHazards)
                    && (!avoidHazards || ((cardMask >>> 4) & pair) == pair)) {
                double extraBelt = 0.0;
                byte note = NOTE_EMPTY;
                if ((fFloorD & VF_SPECIAL) != 0 && world.isConveyorBelt(nx, y - 1, nz)) {
                    extraBelt = computeBeltStepCost(world, nx, y - 1, nz, dx, dz) - COST_WALK;
                    note = computeBeltNote(world, nx, y - 1, nz, dx, dz);
                }
                double cost = COST_WALK_DIAG + Math.max(0.0, extraBelt)
                        + hazardProximityCost(world, pool, nx, y, nz, avoidHazards, minY, maxY);
                offerKnown(pool, curIdx, diagEx, nx, y, nz, diagKey, Action.WALK, cost, dx, dz, false,
                        note, OP_NONE, (byte) 0, 0L, 0L, gx, gy, gz, allowFly, allowSprint);
            }
        }
    }

    private static void expandParkourGapDirs(
            VoxelWorldView world, SearchPool pool, int curIdx,
            int x, int y, int z, double curG, int gapMask, boolean avoidHazards, int minY, int maxY,
            int gx, int gy, int gz, boolean allowFly, boolean allowSprint
    ) {
        for (int dIdx = 0; dIdx < 4; dIdx++) {
            if ((gapMask & (1 << dIdx)) != 0) {
                tryParkour(world, pool, curIdx, x, y, z, curG, CARDINAL_DX[dIdx], CARDINAL_DZ[dIdx],
                        avoidHazards, minY, maxY, gx, gy, gz, allowFly, allowSprint);
            }
        }
    }

    private static void expandPlaceMoves(
            VoxelWorldView world, SearchPool pool, int curIdx,
            int x, int y, int z, double curG, int fCur, int fAbove, boolean curHeadAboveFree, int gapMask,
            int gx, int gy, int gz, int minY, int maxY,
            boolean avoidHazards, boolean allowFly, boolean allowSprint
    ) {
        if (gapMask != 0) {
            for (int dIdx = 0; dIdx < 4; dIdx++) {
                if ((gapMask & (1 << dIdx)) == 0) {
                    continue;
                }
                int dx = CARDINAL_DX[dIdx];
                int dz = CARDINAL_DZ[dIdx];
                int nx = x + dx;
                int nz = z + dz;
                long flatKey = packPos(nx, y, nz);
                int flatEx = pool.mapGet(flatKey);
                if (!canImproveIdx(pool, flatEx, curG + COST_BRIDGE)) {
                    continue;
                }
                int fFloor = voxel(world, pool, nx, y - 1, nz, minY, maxY);
                if (isFreeFlags(fFloor, avoidHazards)) {
                    offerKnown(pool, curIdx, flatEx, nx, y, nz, flatKey, Action.BRIDGE, COST_BRIDGE, dx, dz, true,
                            NOTE_EMPTY, OP_PLACE, (byte) 1, packPos(nx, y - 1, nz), 0L,
                            gx, gy, gz, allowFly, allowSprint);
                }
            }
        }
        if (curHeadAboveFree && isFreeFlags(fCur, avoidHazards) && isFreeFlags(fAbove, avoidHazards)) {
            long pillarKey = packPos(x, y + 1, z);
            int pillarEx = pool.mapGet(pillarKey);
            if (canImproveIdx(pool, pillarEx, curG + COST_PILLAR)) {
                offerKnown(pool, curIdx, pillarEx, x, y + 1, z, pillarKey, Action.PILLAR, COST_PILLAR, 0, 0, true,
                        NOTE_EMPTY, OP_PLACE, (byte) 1, packPos(x, y, z), 0L,
                        gx, gy, gz, allowFly, allowSprint);
            }
        }
    }

    private static void expandDigMoves(
            VoxelWorldView world, SearchPool pool, int curIdx,
            int x, int y, int z, double curG, int fBelow,
            int gx, int gy, int gz, int minY, int maxY,
            boolean avoidHazards, boolean allowFly, boolean allowSprint
    ) {
        for (int dIdx = 0; dIdx < 4; dIdx++) {
            int dx = CARDINAL_DX[dIdx];
            int dz = CARDINAL_DZ[dIdx];
            int nx = x + dx;
            int nz = z + dz;
            int fFeet = voxel(world, pool, nx, y, nz, minY, maxY);
            if ((fFeet & VF_LOADED) == 0) {
                continue;
            }
            int fHead = voxel(world, pool, nx, y + 1, nz, minY, maxY);
            if ((fHead & VF_LOADED) == 0) {
                continue;
            }
            int fFloor = voxel(world, pool, nx, y - 1, nz, minY, maxY);
            tryDigCardinal(world, pool, curIdx, x, y, z, curG, dx, dz,
                    fFeet, fHead, fFloor, avoidHazards, minY, maxY, gx, gy, gz, allowFly, allowSprint);
        }
        if ((fBelow & VF_LOADED_SOLID) == VF_LOADED_SOLID) {
            expandDigDown(world, pool, curIdx, x, y, z, curG,
                    gx, gy, gz, minY, maxY, avoidHazards, allowFly, allowSprint);
        }
    }

    private static void expandDigDown(
            VoxelWorldView world, SearchPool pool, int curIdx,
            int x, int y, int z, double curG,
            int gx, int gy, int gz, int minY, int maxY,
            boolean avoidHazards, boolean allowFly, boolean allowSprint
    ) {
        if (!areBreaksSafe1(world, pool, x, y - 1, z, avoidHazards, minY, maxY)) {
            return;
        }
        double bCost = world.breakCost(x, y - 1, z);
        long breakKey = packPos(x, y - 1, z);
        int maxDown = avoidHazards ? SAFE_DROP_MAX : UNSAFE_DROP_MAX;
        for (int d = 1; d <= maxDown; d++) {
            int ny = y - d;
            int fNy = voxel(world, pool, x, ny, z, minY, maxY);
            if (d >= 2 && !isFreeFlags(fNy, avoidHazards)) {
                break;
            }
            int fUnder = voxel(world, pool, x, ny - 1, z, minY, maxY);
            if (isWaterSafeFlags(fNy, avoidHazards)) {
                if (d == 1 || (avoidHazards && isLoadedHazardFlags(fUnder))) {
                    break;
                }
                long destKey = packPos(x, ny, z);
                int destEx = pool.mapGet(destKey);
                double cost = COST_DROP_BASE + d * COST_DROP_PER_BLOCK + bCost;
                if (canImproveIdx(pool, destEx, curG + cost)) {
                    offerKnown(pool, curIdx, destEx, x, ny, z, destKey, Action.DIG, cost, 0, 0, false,
                            (byte) (NOTE_DIG_DOWN_WATER_BASE + d), OP_BREAK, (byte) 1, breakKey, 0L,
                            gx, gy, gz, allowFly, allowSprint);
                }
                break;
            }
            if (isSafeFloorFlags(fUnder, avoidHazards)) {
                long destKey = packPos(x, ny, z);
                int destEx = pool.mapGet(destKey);
                double cost = COST_DROP_BASE + (d - 1) * COST_DROP_PER_BLOCK + bCost;
                if (canImproveIdx(pool, destEx, curG + cost)) {
                    offerKnown(pool, curIdx, destEx, x, ny, z, destKey, Action.DIG, cost, 0, 0, false,
                            (byte) (NOTE_DIG_DOWN_D_BASE + d), OP_BREAK, (byte) 1, breakKey, 0L,
                            gx, gy, gz, allowFly, allowSprint);
                }
                break;
            }
            if ((avoidHazards && (fUnder & VF_HAZARD) != 0) || (fUnder & VF_SOLID) != 0) {
                break;
            }
        }
    }

    private static double computeBeltStepCost(VoxelWorldView world, int fx, int fy, int fz, int dx, int dz) {
        int bx = world.beltPushX(fx, fy, fz);
        int bz = world.beltPushZ(fx, fy, fz);
        if (bx == 0 && bz == 0) {
            return COST_WALK + COST_BELT_UNKNOWN_EXTRA;
        }
        int dot = dx * bx + dz * bz;
        if (dot > 0) {
            return COST_BELT_WITH;
        }
        if (dot < 0) {
            return COST_WALK + COST_BELT_AGAINST_EXTRA;
        }
        return COST_WALK + COST_BELT_CROSS_EXTRA;
    }

    private static byte computeBeltNote(VoxelWorldView world, int fx, int fy, int fz, int dx, int dz) {
        int bx = world.beltPushX(fx, fy, fz);
        int bz = world.beltPushZ(fx, fy, fz);
        if (bx == 0 && bz == 0) {
            return NOTE_BELT;
        }
        int dot = dx * bx + dz * bz;
        if (dot > 0) {
            return NOTE_BELT_WITH;
        }
        if (dot < 0) {
            return NOTE_BELT_AGAINST;
        }
        return NOTE_BELT;
    }

    private static void tryParkour(
            VoxelWorldView world, SearchPool pool, int curIdx,
            int x, int y, int z, double curG, int dx, int dz,
            boolean avoidHazards, int minY, int maxY,
            int gx, int gy, int gz, boolean allowFly, boolean allowSprint
    ) {
        boolean sawGap = false;
        for (int step = 1; step <= PARKOUR_MAX_GAP + 1; step++) {
            int cx = x + dx * step;
            int cz = z + dz * step;
            int f0 = voxel(world, pool, cx, y, cz, minY, maxY);
            if (!isFreeFlags(f0, avoidHazards)) {
                return;
            }
            int f1 = voxel(world, pool, cx, y + 1, cz, minY, maxY);
            if (!isFreeFlags(f1, avoidHazards)) {
                return;
            }
            int fFloor = voxel(world, pool, cx, y - 1, cz, minY, maxY);
            int gap = step - 1;
            if (gap >= 1 && sawGap && isSafeFloorFlags(fFloor, avoidHazards) && !isWaterSafeFlags(f0, avoidHazards)) {
                double cost = COST_PARKOUR_BASE + gap * COST_PARKOUR_PER_GAP;
                long destKey = packPos(cx, y, cz);
                int destEx = pool.mapGet(destKey);
                if (canImproveIdx(pool, destEx, curG + cost)) {
                    offerKnown(pool, curIdx, destEx, cx, y, cz, destKey, Action.PARKOUR, cost, dx, dz, false,
                            (byte) (NOTE_GAP_BASE + gap), OP_NONE, (byte) 0, 0L, 0L,
                            gx, gy, gz, allowFly, allowSprint);
                }
            }
            if (step > PARKOUR_MAX_GAP) {
                return;
            }
            if (!isFreeFlags(voxel(world, pool, cx, y + 2, cz, minY, maxY), avoidHazards)) {
                return;
            }
            if (avoidHazards && hasHazardInGapColumn(world, pool, cx, y - 1, cz, minY, maxY)) {
                return;
            }
            if ((fFloor & VF_SOLID) == 0) {
                sawGap = true;
            }
        }
    }

    private static void tryDigCardinal(
            VoxelWorldView world, SearchPool pool, int curIdx,
            int x, int y, int z, double curG, int dx, int dz,
            int fFeet, int fHead, int fFloor,
            boolean avoidHazards, int minY, int maxY,
            int gx, int gy, int gz, boolean allowFly, boolean allowSprint
    ) {
        int nx = x + dx;
        int nz = z + dz;

        boolean s1 = (fFeet & VF_SOLID) != 0;
        boolean s2 = (fHead & VF_SOLID) != 0;
        if ((s1 || s2) && isSafeFloorFlags(fFloor, avoidHazards)
                && (!avoidHazards || ((fFeet | fHead) & VF_HAZARD) == 0)) {
            long flatKey = packPos(nx, y, nz);
            int flatEx = pool.mapGet(flatKey);
            if (canImproveIdx(pool, flatEx, curG + COST_WALK)) {
                if (s1 && s2) {
                    double cost = COST_WALK + world.breakCost(nx, y, nz) + world.breakCost(nx, y + 1, nz);
                    if (canImproveIdx(pool, flatEx, curG + cost)
                            && areBreaksSafe2(world, pool, nx, y, nz, nx, y + 1, nz, avoidHazards, minY, maxY)) {
                        offerKnown(pool, curIdx, flatEx, nx, y, nz, flatKey, Action.DIG, cost, dx, dz, false,
                                NOTE_DIG_2, OP_BREAK, (byte) 2, packPos(nx, y, nz), packPos(nx, y + 1, nz),
                                gx, gy, gz, allowFly, allowSprint);
                    }
                } else {
                    int by = s1 ? y : y + 1;
                    double cost = COST_WALK + world.breakCost(nx, by, nz);
                    if (canImproveIdx(pool, flatEx, curG + cost)
                            && areBreaksSafe1(world, pool, nx, by, nz, avoidHazards, minY, maxY)) {
                        offerKnown(pool, curIdx, flatEx, nx, y, nz, flatKey, Action.DIG, cost, dx, dz, false,
                                NOTE_DIG_1, OP_BREAK, (byte) 1, packPos(nx, by, nz), 0L,
                                gx, gy, gz, allowFly, allowSprint);
                    }
                }
            }
        }

        if (isSafeFloorFlags(fFeet, avoidHazards)) {
            int fTop = voxel(world, pool, nx, y + 2, nz, minY, maxY);
            if ((fTop & VF_LOADED) != 0) {
                long upKey = packPos(nx, y + 1, nz);
                int upEx = pool.mapGet(upKey);
                if (canImproveIdx(pool, upEx, curG + COST_JUMP_UP)) {
                    int fCurHead2 = voxel(world, pool, x, y + 2, z, minY, maxY);
                    boolean b0 = (fCurHead2 & VF_SOLID) != 0;
                    boolean b1 = (fHead & VF_SOLID) != 0;
                    boolean b2 = (fTop & VF_SOLID) != 0;
                    int cnt = (b0 ? 1 : 0) + (b1 ? 1 : 0) + (b2 ? 1 : 0);
                    if ((cnt == 1 || cnt == 2)
                            && (!avoidHazards || ((fCurHead2 | fHead | fTop) & VF_HAZARD) == 0)) {
                        int bx1, by1, bz1;
                        int bx2 = 0, by2 = 0, bz2 = 0;
                        if (b0) {
                            bx1 = x; by1 = y + 2; bz1 = z;
                            if (b1) { bx2 = nx; by2 = y + 1; bz2 = nz; }
                            else if (b2) { bx2 = nx; by2 = y + 2; bz2 = nz; }
                        } else if (b1) {
                            bx1 = nx; by1 = y + 1; bz1 = nz;
                            if (b2) { bx2 = nx; by2 = y + 2; bz2 = nz; }
                        } else {
                            bx1 = nx; by1 = y + 2; bz1 = nz;
                        }
                        if (cnt == 1) {
                            double cost = COST_JUMP_UP + world.breakCost(bx1, by1, bz1);
                            if (canImproveIdx(pool, upEx, curG + cost)
                                    && areBreaksSafe1(world, pool, bx1, by1, bz1, avoidHazards, minY, maxY)) {
                                offerKnown(pool, curIdx, upEx, nx, y + 1, nz, upKey, Action.DIG, cost, dx, dz, false,
                                        NOTE_DIG_UP_1, OP_BREAK, (byte) 1, packPos(bx1, by1, bz1), 0L,
                                        gx, gy, gz, allowFly, allowSprint);
                            }
                        } else {
                            double cost = COST_JUMP_UP + world.breakCost(bx1, by1, bz1) + world.breakCost(bx2, by2, bz2);
                            if (canImproveIdx(pool, upEx, curG + cost)
                                    && areBreaksSafe2(world, pool, bx1, by1, bz1, bx2, by2, bz2, avoidHazards, minY, maxY)) {
                                offerKnown(pool, curIdx, upEx, nx, y + 1, nz, upKey, Action.DIG, cost, dx, dz, false,
                                        NOTE_DIG_UP_2, OP_BREAK, (byte) 2,
                                        packPos(bx1, by1, bz1), packPos(bx2, by2, bz2),
                                        gx, gy, gz, allowFly, allowSprint);
                            }
                        }
                    }
                }
            }
        }

        if ((s1 || s2) && isFreeFlags(fFloor, avoidHazards)
                && (!avoidHazards || ((fFeet | fHead) & VF_HAZARD) == 0)) {
            int fFloor2 = voxel(world, pool, nx, y - 2, nz, minY, maxY);
            if (isSafeFloorFlags(fFloor2, avoidHazards)) {
                long dnKey = packPos(nx, y - 1, nz);
                int dnEx = pool.mapGet(dnKey);
                double minCost = COST_DROP_BASE + COST_DROP_PER_BLOCK;
                if (canImproveIdx(pool, dnEx, curG + minCost)) {
                    if (s1 && s2) {
                        double cost = minCost + world.breakCost(nx, y, nz) + world.breakCost(nx, y + 1, nz);
                        if (canImproveIdx(pool, dnEx, curG + cost)
                                && areBreaksSafe2(world, pool, nx, y, nz, nx, y + 1, nz, avoidHazards, minY, maxY)) {
                            offerKnown(pool, curIdx, dnEx, nx, y - 1, nz, dnKey, Action.DIG, cost, dx, dz, false,
                                    NOTE_DIG_DOWN_2, OP_BREAK, (byte) 2, packPos(nx, y, nz), packPos(nx, y + 1, nz),
                                    gx, gy, gz, allowFly, allowSprint);
                        }
                    } else {
                        int by = s1 ? y : y + 1;
                        double cost = minCost + world.breakCost(nx, by, nz);
                        if (canImproveIdx(pool, dnEx, curG + cost)
                                && areBreaksSafe1(world, pool, nx, by, nz, avoidHazards, minY, maxY)) {
                            offerKnown(pool, curIdx, dnEx, nx, y - 1, nz, dnKey, Action.DIG, cost, dx, dz, false,
                                    NOTE_DIG_DOWN_1, OP_BREAK, (byte) 1, packPos(nx, by, nz), 0L,
                                    gx, gy, gz, allowFly, allowSprint);
                        }
                    }
                }
            }
        }
    }

    private static boolean areBreaksSafe1(
            VoxelWorldView world, SearchPool pool, int bx, int by, int bz, boolean avoidHazards, int minY, int maxY) {
        if ((voxel(world, pool, bx, by, bz, minY, maxY) & VF_LOADED) == 0
                || (voxel(world, pool, bx, by + 1, bz, minY, maxY) & VF_LOADED) == 0
                || world.isUnbreakable(bx, by, bz)
                || !world.isBreakable(bx, by, bz)) {
            return false;
        }
        if (!avoidHazards) {
            return true;
        }
        int fUp = voxel(world, pool, bx, by + 1, bz, minY, maxY);
        if (world.isFallingBlock(bx, by + 1, bz) || (fUp & (VF_HAZARD | VF_WATER)) != 0) {
            return false;
        }
        if ((voxel(world, pool, bx, by - 1, bz, minY, maxY) & VF_HAZARD) != 0) {
            return false;
        }
        if ((voxel(world, pool, bx + 1, by, bz, minY, maxY) & (VF_HAZARD | VF_WATER)) != 0) return false;
        if ((voxel(world, pool, bx - 1, by, bz, minY, maxY) & (VF_HAZARD | VF_WATER)) != 0) return false;
        if ((voxel(world, pool, bx, by, bz + 1, minY, maxY) & (VF_HAZARD | VF_WATER)) != 0) return false;
        if ((voxel(world, pool, bx, by, bz - 1, minY, maxY) & (VF_HAZARD | VF_WATER)) != 0) return false;
        return true;
    }

    private static boolean areBreaksSafe2(
            VoxelWorldView world, SearchPool pool,
            int bx1, int by1, int bz1,
            int bx2, int by2, int bz2,
            boolean avoidHazards, int minY, int maxY
    ) {
        if ((voxel(world, pool, bx1, by1, bz1, minY, maxY) & VF_LOADED) == 0
                || (voxel(world, pool, bx1, by1 + 1, bz1, minY, maxY) & VF_LOADED) == 0
                || world.isUnbreakable(bx1, by1, bz1)
                || !world.isBreakable(bx1, by1, bz1)) {
            return false;
        }
        if ((voxel(world, pool, bx2, by2, bz2, minY, maxY) & VF_LOADED) == 0
                || (voxel(world, pool, bx2, by2 + 1, bz2, minY, maxY) & VF_LOADED) == 0
                || world.isUnbreakable(bx2, by2, bz2)
                || !world.isBreakable(bx2, by2, bz2)) {
            return false;
        }
        if (!avoidHazards) {
            return true;
        }
        return checkBreakNeighbors(world, pool, bx1, by1, bz1, bx2, by2, bz2, minY, maxY)
                && checkBreakNeighbors(world, pool, bx2, by2, bz2, bx1, by1, bz1, minY, maxY);
    }

    private static boolean checkBreakNeighbors(
            VoxelWorldView world, SearchPool pool,
            int bx, int by, int bz, int ox, int oy, int oz, int minY, int maxY) {
        if (world.isFallingBlock(bx, by + 1, bz)) {
            return false;
        }
        if (!(bx == ox && by + 1 == oy && bz == oz)
                && (voxel(world, pool, bx, by + 1, bz, minY, maxY) & (VF_HAZARD | VF_WATER)) != 0) {
            return false;
        }
        if (!(bx == ox && by - 1 == oy && bz == oz)
                && (voxel(world, pool, bx, by - 1, bz, minY, maxY) & VF_HAZARD) != 0) {
            return false;
        }
        if (!(bx + 1 == ox && by == oy && bz == oz)
                && (voxel(world, pool, bx + 1, by, bz, minY, maxY) & (VF_HAZARD | VF_WATER)) != 0) {
            return false;
        }
        if (!(bx - 1 == ox && by == oy && bz == oz)
                && (voxel(world, pool, bx - 1, by, bz, minY, maxY) & (VF_HAZARD | VF_WATER)) != 0) {
            return false;
        }
        if (!(bx == ox && by == oy && bz + 1 == oz)
                && (voxel(world, pool, bx, by, bz + 1, minY, maxY) & (VF_HAZARD | VF_WATER)) != 0) {
            return false;
        }
        if (!(bx == ox && by == oy && bz - 1 == oz)
                && (voxel(world, pool, bx, by, bz - 1, minY, maxY) & (VF_HAZARD | VF_WATER)) != 0) {
            return false;
        }
        return true;
    }

    private static void tryOfferClosedDoorOrTrapdoor(
            VoxelWorldView world, SearchPool pool, int curIdx, int flatEx,
            int x, int y, int z, long destKey, int dx, int dz, int fFeet, int fHead,
            boolean avoidHazards,
            int gx, int gy, int gz, boolean allowFly, boolean allowSprint
    ) {
        boolean feetDoor = (fFeet & VF_SPECIAL) != 0 && world.isDoor(x, y, z) && !world.isDoorOpen(x, y, z);
        boolean headDoor = (fHead & VF_SPECIAL) != 0 && world.isDoor(x, y + 1, z) && !world.isDoorOpen(x, y + 1, z);
        boolean feetTd = !feetDoor && (fFeet & VF_SPECIAL) != 0 && world.isTrapdoor(x, y, z) && !world.isTrapdoorOpen(x, y, z);
        boolean headTd = !headDoor && (fHead & VF_SPECIAL) != 0 && world.isTrapdoor(x, y + 1, z) && !world.isTrapdoorOpen(x, y + 1, z);

        boolean feetOpenable = feetDoor || feetTd;
        boolean headOpenable = headDoor || headTd;
        if (!feetOpenable && !headOpenable) {
            return;
        }
        if (!feetOpenable && !isFreeFlags(fFeet, avoidHazards)) {
            return;
        }
        if (!headOpenable && !isFreeFlags(fHead, avoidHazards)) {
            return;
        }
        if (avoidHazards && ((fFeet | fHead) & VF_HAZARD) != 0) {
            return;
        }
        long p1;
        long p2 = 0L;
        byte count = 1;
        byte note = (feetTd || headTd) && !feetDoor && !headDoor ? NOTE_TRAPDOOR : NOTE_EMPTY;
        if (feetDoor || headDoor) {
            p1 = feetDoor ? packPos(x, y, z) : packPos(x, y + 1, z);
            if (feetDoor && headTd) {
                p2 = packPos(x, y + 1, z);
                count = 2;
            } else if (headDoor && feetTd) {
                p2 = packPos(x, y, z);
                count = 2;
            }
        } else if (feetTd && headTd) {
            p1 = packPos(x, y, z);
            p2 = packPos(x, y + 1, z);
            count = 2;
        } else {
            p1 = feetTd ? packPos(x, y, z) : packPos(x, y + 1, z);
        }
        offerKnown(pool, curIdx, flatEx, x, y, z, destKey, Action.DOOR, COST_DOOR, dx, dz, false,
                note, OP_INTERACT, count, p1, p2, gx, gy, gz, allowFly, allowSprint);
    }

    private static boolean isGoodSprintMove(
            VoxelWorldView world, SearchPool pool, int curIdx,
            int nx, int ny, int nz, int dx, int dz,
            boolean avoidHazards, int minY, int maxY
    ) {
        byte curMeta = pool.packedMeta[curIdx];
        int curActOrd = pool.actionOrd[curIdx];
        boolean continuingStraight = SearchPool.unpackMoveDx(curMeta) == dx
                && SearchPool.unpackMoveDz(curMeta) == dz
                && (curActOrd == Action.WALK.ordinal() || curActOrd == Action.SPRINT.ordinal());
        if (continuingStraight && !avoidHazards) {
            return true;
        }
        int ax = nx + dx;
        int az = nz + dz;
        int fAhead = voxel(world, pool, ax, ny, az, minY, maxY);
        if (!isFreeFlags(fAhead, avoidHazards) || isWaterSafeFlags(fAhead, avoidHazards)) {
            return false;
        }
        if (!isFreeFlags(voxel(world, pool, ax, ny + 1, az, minY, maxY), avoidHazards)) {
            return false;
        }
        int fAheadFloor = voxel(world, pool, ax, ny - 1, az, minY, maxY);
        if (!isSafeFloorFlags(fAheadFloor, avoidHazards)) {
            return false;
        }
        return (fAheadFloor & VF_SPECIAL) == 0 || !world.isConveyorBelt(ax, ny - 1, az);
    }

    private static boolean canImproveIdx(SearchPool pool, int existingIdx, double minNewG) {
        return existingIdx < 0
                || (!SearchPool.isClosed(pool.packedMeta[existingIdx])
                        && pool.gCost[existingIdx] > minNewG + 1e-9);
    }

    private static void offerKnown(
            SearchPool pool,
            int parentIdx,
            int existingIdx,
            int nx, int ny, int nz,
            long key,
            Action action,
            double stepCost,
            int moveDx, int moveDz,
            boolean virtualFloor,
            byte noteCode,
            byte opKind,
            byte opCount,
            long opPos1,
            long opPos2,
            int gx, int gy, int gz,
            boolean allowFly, boolean allowSprint
    ) {
        if (!Double.isFinite(stepCost) || stepCost < 0.0) {
            return;
        }
        double newG = pool.gCost[parentIdx] + stepCost;
        if (existingIdx >= 0) {
            if (SearchPool.isClosed(pool.packedMeta[existingIdx])
                    || pool.gCost[existingIdx] <= newG + 1e-9) {
                return;
            }
            pool.updateNode(existingIdx, parentIdx, action, newG, stepCost,
                    moveDx, moveDz, virtualFloor, noteCode, opKind, opCount, opPos1, opPos2);
            double h = pool.hCost[existingIdx];
            pool.heapDecreaseKey(existingIdx, newG + h * TIE_BREAK_EPS, h);
            return;
        }
        double h = heuristic(nx, ny, nz, gx, gy, gz, allowFly, allowSprint);
        int idx = pool.allocNode(
                nx, ny, nz, parentIdx, action,
                newG, h, stepCost, moveDx, moveDz, virtualFloor,
                noteCode, opKind, opCount, opPos1, opPos2
        );
        pool.mapPutNew(key, idx);
        pool.heapPush(idx, newG + h * TIE_BREAK_EPS, h);
    }

    private static List<PathNode> reconstructPath(SearchPool pool, int endIdx) {
        int len = 0;
        for (int c = endIdx; c >= 0; c = pool.parentIdx[c]) {
            len++;
        }
        List<PathNode> list = new ArrayList<>(len);
        for (int c = endIdx; c >= 0; c = pool.parentIdx[c]) {
            List<BlockPos3> breaks = List.of();
            List<BlockPos3> places = List.of();
            List<BlockPos3> interacts = List.of();
            byte opKind = pool.blockOpKind[c];
            byte opCnt = pool.blockOpCount[c];
            if (opKind != OP_NONE && opCnt > 0) {
                List<BlockPos3> blocks = opCnt == 1
                        ? List.of(BlockPos3.fromLong(pool.blockOpPos1[c]))
                        : List.of(BlockPos3.fromLong(pool.blockOpPos1[c]), BlockPos3.fromLong(pool.blockOpPos2[c]));
                if (opKind == OP_BREAK) {
                    breaks = blocks;
                } else if (opKind == OP_PLACE) {
                    places = blocks;
                } else if (opKind == OP_INTERACT) {
                    interacts = blocks;
                }
            }
            byte nc = pool.noteCode[c];
            String note = (nc >= 0 && nc < NOTE_STRINGS.length && NOTE_STRINGS[nc] != null) ? NOTE_STRINGS[nc] : "";
            list.add(new PathNode(
                    pool.nodeX[c], pool.nodeY[c], pool.nodeZ[c],
                    ACTIONS[pool.actionOrd[c]],
                    pool.gCost[c], pool.hCost[c], pool.stepCost[c],
                    breaks, places, interacts, note
            ));
        }
        Collections.reverse(list);
        return list;
    }

    /**
     * Admissible octile-3D heuristic matching minimum step costs for the active policy.
     */
    static double heuristic(
            int x, int y, int z,
            int gx, int gy, int gz,
            boolean allowFly,
            boolean allowSprint
    ) {
        double dx = Math.abs(gx - x);
        double dz = Math.abs(gz - z);
        double dy = Math.abs(gy - y);
        double dMin = Math.min(dx, dz);
        double dMax = Math.max(dx, dz);
        double octileXZ = dMax + (SQRT2 - 1.0) * dMin;
        if (allowFly) {
            return octileXZ * COST_FLY_HORIZ + dy * COST_FLY_VERT;
        }
        double hScale = allowSprint ? COST_SPRINT : COST_WALK;
        double vScale = gy >= y ? 0.50 : 0.35;
        return octileXZ * hScale + dy * vScale;
    }

    private static boolean inBoundsDirect(VoxelWorldView world, int x, int y, int z, int minY, int maxY) {
        return y >= minY
                && y + 1 < maxY
                && world.isLoaded(x, y, z)
                && world.isLoaded(x, y + 1, z);
    }

    private static boolean hasHazardInGapColumn(
            VoxelWorldView world, SearchPool pool, int x, int topY, int z, int minY, int maxY) {
        int minCheckY = Math.max(minY, topY - SAFE_DROP_MAX);
        for (int hy = topY; hy >= minCheckY; hy--) {
            int f = voxel(world, pool, x, hy, z, minY, maxY);
            if ((f & VF_LOADED) == 0) {
                break;
            }
            if ((f & VF_HAZARD) != 0) {
                return true;
            }
            if ((f & VF_SOLID) != 0) {
                break;
            }
        }
        return false;
    }

    private static double hazardProximityCost(
            VoxelWorldView world, SearchPool pool, int x, int y, int z, boolean avoidHazards, int minY, int maxY) {
        if (!avoidHazards) {
            return 0.0;
        }
        // Ultra-fast branchless 12-neighbor check inside the 64x16x64 local voxel grid!
        int rx = x - pool.gridOx;
        int ry = y - pool.gridOy;
        int rz = z - pool.gridOz;
        if (rx >= 1 && rx <= 62 && rz >= 1 && rz <= 62 && ry >= 1 && ry <= 14) {
            byte[] g = pool.voxGrid;
            int idx = (ry << 12) | (rz << 6) | rx;
            int dn = idx - GRID_SLICE;
            int up = idx + GRID_SLICE;
            byte b0 = g[dn + 1];
            byte b1 = g[dn - 1];
            byte b2 = g[dn + GRID_XZ];
            byte b3 = g[dn - GRID_XZ];
            byte b4 = g[idx + 1];
            byte b5 = g[idx - 1];
            byte b6 = g[idx + GRID_XZ];
            byte b7 = g[idx - GRID_XZ];
            byte b8 = g[up + 1];
            byte b9 = g[up - 1];
            byte b10 = g[up + GRID_XZ];
            byte b11 = g[up - GRID_XZ];
            if ((b0 & b1 & b2 & b3 & b4 & b5 & b6 & b7 & b8 & b9 & b10 & b11) < 0) {
                return ((b0 | b1 | b2 | b3 | b4 | b5 | b6 | b7 | b8 | b9 | b10 | b11) & VF_HAZARD) != 0
                        ? COST_HAZARD_ADJ : 0.0;
            }
        }
        return hazardProximitySlow(world, pool, x, y, z, minY, maxY);
    }

    private static double hazardProximitySlow(
            VoxelWorldView world, SearchPool pool, int x, int y, int z, int minY, int maxY) {
        for (int i = 0; i < 4; i++) {
            int nx = x + CARDINAL_DX[i];
            int nz = z + CARDINAL_DZ[i];
            if (isLoadedHazardFlags(voxel(world, pool, nx, y - 1, nz, minY, maxY))) {
                return COST_HAZARD_ADJ;
            }
            int f0 = voxel(world, pool, nx, y, nz, minY, maxY);
            if ((f0 & VF_LOADED) != 0) {
                int f1 = voxel(world, pool, nx, y + 1, nz, minY, maxY);
                if ((f1 & VF_LOADED) != 0 && ((f0 | f1) & VF_HAZARD) != 0) {
                    return COST_HAZARD_ADJ;
                }
            }
        }
        return 0.0;
    }

    private static double distSq(int x1, int y1, int z1, int x2, int y2, int z2) {
        double dx = x1 - x2;
        double dy = y1 - y2;
        double dz = z1 - z2;
        return dx * dx + dy * dy + dz * dz;
    }

    static long packPos(int x, int y, int z) {
        return BlockPos.asLong(x, y, z);
    }

    /**
     * Pure-Java conveyor / Create belt block-ID classifier (zero compile-time Create imports).
     */
    public static boolean isConveyorBeltBlockId(String namespace, String path) {
        if (path == null || path.isEmpty()) {
            return false;
        }
        if ("create".equals(namespace) && "belt".equals(path)) {
            return true;
        }
        return "conveyor_belt".equals(path)
                || "conveyor".equals(path)
                || path.endsWith("_conveyor_belt")
                || path.endsWith("_conveyor");
    }

    /**
     * Wraps a live Minecraft 26.4 {@link Level} / {@code ClientLevel} as a {@link VoxelWorldView}.
     */
    public static VoxelWorldView fromLevel(Level level) {
        if (level == null) {
            throw new IllegalArgumentException("level must not be null");
        }
        return new LevelWorldView(level);
    }

    private static final class LevelWorldView implements VoxelWorldView {
        // Must remain static ThreadLocal (verified by BugHuntRegressionTest).
        private static final ThreadLocal<BlockPos.MutableBlockPos> CURSOR =
                ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

        private static final ConcurrentHashMap<Block, Boolean> BELT_BLOCK_CACHE = new ConcurrentHashMap<>(64);
        private static final int MAX_BELT_CACHE_SIZE = 16_384;

        private static final int CACHE_SIZE = 2048;
        private static final int CACHE_MASK = CACHE_SIZE - 1;

        private static final int F_LOADED = 1 << 0;
        private static final int F_SOLID = 1 << 1;
        private static final int F_PASSABLE = 1 << 2;
        private static final int F_WATER = 1 << 3;
        private static final int F_LAVA = 1 << 4;
        private static final int F_FIRE = 1 << 5;
        private static final int F_MAGMA = 1 << 6;
        private static final int F_CACTUS = 1 << 7;
        private static final int F_POWDER_SNOW = 1 << 8;
        private static final int F_CLIMBABLE = 1 << 9;
        private static final int F_DOOR = 1 << 10;
        private static final int F_DOOR_OPEN = 1 << 11;
        private static final int F_TRAPDOOR = 1 << 12;
        private static final int F_TRAPDOOR_OPEN = 1 << 13;
        private static final int F_LOW_STEP = 1 << 14;
        private static final int F_CONVEYOR_BELT = 1 << 15;
        private static final int F_FALLING = 1 << 16;
        private static final int F_UNBREAKABLE = 1 << 17;
        private static final int F_BREAKABLE = 1 << 18;
        private static final int F_HAZARD = F_LAVA | F_FIRE | F_MAGMA | F_CACTUS | F_POWDER_SNOW;

        private final Level level;
        private final Thread ownerThread;
        private final long[] cacheKeys = new long[CACHE_SIZE];
        private final int[] cacheFlags = new int[CACHE_SIZE];

        LevelWorldView(Level level) {
            this.level = level;
            this.ownerThread = Thread.currentThread();
            Arrays.fill(cacheKeys, SearchPool.EMPTY_KEY);
        }

        void clearCache() {
            if (Thread.currentThread() == ownerThread) {
                Arrays.fill(cacheKeys, SearchPool.EMPTY_KEY);
            }
        }

        private BlockPos.MutableBlockPos pos(int x, int y, int z) {
            return CURSOR.get().set(x, y, z);
        }

        private int flags(int x, int y, int z) {
            long key = BlockPos.asLong(x, y, z);
            if (Thread.currentThread() == ownerThread && key != SearchPool.EMPTY_KEY) {
                int slot = SearchPool.mixVoxel(x, y, z) & CACHE_MASK;
                if (cacheKeys[slot] == key) {
                    return cacheFlags[slot];
                }
                int computed = computeFlags(x, y, z);
                cacheKeys[slot] = key;
                cacheFlags[slot] = computed;
                return computed;
            }
            return computeFlags(x, y, z);
        }

        @SuppressWarnings("deprecation")
        private int computeFlags(int x, int y, int z) {
            BlockPos.MutableBlockPos p = pos(x, y, z);
            if (!level.isLoaded(p)) {
                return 0;
            }
            BlockState s = level.getBlockState(p);
            if (s.isAir()) {
                return F_LOADED | F_PASSABLE;
            }

            int f = F_LOADED;
            Block b = s.getBlock();

            FluidState fs = s.getFluidState();
            if (fs.isEmpty()) {
                fs = level.getFluidState(p);
            }
            if (!fs.isEmpty()) {
                if (fs.is(Fluids.WATER) || fs.is(FluidTags.WATER)) {
                    f |= F_WATER;
                }
                if (fs.is(Fluids.LAVA) || fs.is(FluidTags.LAVA)) {
                    f |= F_LAVA;
                }
            }
            if (s.is(Blocks.LAVA) || s.is(Blocks.LAVA_CAULDRON)) {
                f |= F_LAVA;
            }

            if (s.is(BlockTags.FIRE) || s.is(Blocks.FIRE) || s.is(Blocks.SOUL_FIRE)
                    || (s.is(BlockTags.CAMPFIRES) && s.hasProperty(CampfireBlock.LIT)
                            && Boolean.TRUE.equals(s.getValue(CampfireBlock.LIT)))) {
                f |= F_FIRE;
            }
            if (s.is(Blocks.MAGMA_BLOCK)) {
                f |= F_MAGMA;
            }
            boolean cactusLike = s.is(Blocks.CACTUS) || s.is(Blocks.SWEET_BERRY_BUSH) || s.is(Blocks.WITHER_ROSE);
            if (cactusLike) {
                f |= F_CACTUS;
            }
            boolean powderSnow = s.is(Blocks.POWDER_SNOW)
                    || s.is(Blocks.POWDER_SNOW_CAULDRON)
                    || s.is(BlockTags.PATHFINDING_POWDER_SNOW);
            if (powderSnow) {
                f |= F_POWDER_SNOW;
            }

            if (s.is(BlockTags.CLIMBABLE)
                    || s.is(Blocks.LADDER)
                    || s.is(Blocks.VINE)
                    || s.is(Blocks.SCAFFOLDING)
                    || s.is(Blocks.WEEPING_VINES)
                    || s.is(Blocks.WEEPING_VINES_PLANT)
                    || s.is(Blocks.TWISTING_VINES)
                    || s.is(Blocks.TWISTING_VINES_PLANT)
                    || s.is(Blocks.CAVE_VINES)
                    || s.is(Blocks.CAVE_VINES_PLANT)) {
                f |= F_CLIMBABLE;
            }

            boolean doorOpen = false;
            boolean trapdoorOpen = false;
            boolean openableDoor = false;
            if (b instanceof DoorBlock db) {
                openableDoor = db.type().canOpenByHand();
                if (openableDoor) {
                    f |= F_DOOR;
                }
                if (db.isOpen(s)) {
                    doorOpen = true;
                    f |= F_DOOR_OPEN;
                }
            } else if (b instanceof FenceGateBlock) {
                openableDoor = true;
                f |= F_DOOR;
                if (s.hasProperty(FenceGateBlock.OPEN) && Boolean.TRUE.equals(s.getValue(FenceGateBlock.OPEN))) {
                    doorOpen = true;
                    f |= F_DOOR_OPEN;
                }
            } else if (b instanceof TrapDoorBlock) {
                if (!s.is(Blocks.IRON_TRAPDOOR)) {
                    f |= F_TRAPDOOR;
                }
                if (s.hasProperty(TrapDoorBlock.OPEN) && Boolean.TRUE.equals(s.getValue(TrapDoorBlock.OPEN))) {
                    trapdoorOpen = true;
                    f |= F_TRAPDOOR_OPEN;
                } else if (s.hasProperty(TrapDoorBlock.HALF) && s.getValue(TrapDoorBlock.HALF) == Half.BOTTOM) {
                    f |= F_LOW_STEP;
                }
            }

            if (b instanceof SlabBlock && s.hasProperty(SlabBlock.TYPE)
                    && s.getValue(SlabBlock.TYPE) == SlabType.BOTTOM) {
                f |= F_LOW_STEP;
            } else if (b instanceof StairBlock && s.hasProperty(StairBlock.HALF)
                    && s.getValue(StairBlock.HALF) == Half.BOTTOM) {
                f |= F_LOW_STEP;
            }

            if (isBeltBlockCached(b)) {
                f |= F_CONVEYOR_BELT;
            }

            boolean scaffolding = s.is(Blocks.SCAFFOLDING);
            if (scaffolding) {
                f |= F_SOLID | F_PASSABLE;
            } else if (doorOpen || trapdoorOpen) {
                f |= F_PASSABLE;
            } else if (powderSnow) {
                f |= F_PASSABLE;
            } else {
                VoxelShape shape = s.getCollisionShape(level, p, CollisionContext.empty());
                if (shape.isEmpty()) {
                    if (!cactusLike) {
                        f |= F_PASSABLE;
                    }
                } else {
                    double maxY = shape.max(Direction.Axis.Y);
                    if (maxY > 0.125) {
                        f |= F_SOLID;
                        if (maxY <= 0.55) {
                            f |= F_LOW_STEP;
                        }
                    } else if (!cactusLike) {
                        f |= F_PASSABLE;
                    }
                }
            }

            if (b instanceof Fallable || s.is(BlockTags.SAND) || s.is(BlockTags.CONCRETE_POWDERS)) {
                f |= F_FALLING;
            }

            float destroySpeed = s.getDestroySpeed(level, p);
            boolean unbreakable = s.is(Blocks.BEDROCK) || destroySpeed < 0.0f;
            if (unbreakable) {
                f |= F_UNBREAKABLE;
            } else if (fs.isEmpty() && !openableDoor && (f & F_TRAPDOOR) == 0) {
                f |= F_BREAKABLE;
            }

            return f;
        }

        private static boolean isBeltBlockCached(Block block) {
            Boolean cached = BELT_BLOCK_CACHE.get(block);
            if (cached != null) {
                return cached;
            }
            Identifier key = BuiltInRegistries.BLOCK.getKey(block);
            boolean isBelt = key != null && isConveyorBeltBlockId(key.getNamespace(), key.getPath());
            if (BELT_BLOCK_CACHE.size() < MAX_BELT_CACHE_SIZE) {
                BELT_BLOCK_CACHE.putIfAbsent(block, isBelt);
            }
            return isBelt;
        }

        @Override
        public boolean isLoaded(int x, int y, int z) {
            return (flags(x, y, z) & F_LOADED) != 0;
        }

        @Override
        public boolean isSolid(int x, int y, int z) {
            return (flags(x, y, z) & F_SOLID) != 0;
        }

        @Override
        public boolean isPassable(int x, int y, int z) {
            return (flags(x, y, z) & F_PASSABLE) != 0;
        }

        @Override
        public boolean isHazard(int x, int y, int z) {
            return (flags(x, y, z) & F_HAZARD) != 0;
        }

        @Override
        public boolean isWater(int x, int y, int z) {
            return (flags(x, y, z) & F_WATER) != 0;
        }

        @Override
        public boolean isLava(int x, int y, int z) {
            return (flags(x, y, z) & F_LAVA) != 0;
        }

        @Override
        public boolean isFire(int x, int y, int z) {
            return (flags(x, y, z) & F_FIRE) != 0;
        }

        @Override
        public boolean isMagma(int x, int y, int z) {
            return (flags(x, y, z) & F_MAGMA) != 0;
        }

        @Override
        public boolean isCactus(int x, int y, int z) {
            return (flags(x, y, z) & F_CACTUS) != 0;
        }

        @Override
        public boolean isPowderSnow(int x, int y, int z) {
            return (flags(x, y, z) & F_POWDER_SNOW) != 0;
        }

        @Override
        public boolean isClimbable(int x, int y, int z) {
            return (flags(x, y, z) & F_CLIMBABLE) != 0;
        }

        @Override
        public boolean isDoor(int x, int y, int z) {
            return (flags(x, y, z) & F_DOOR) != 0;
        }

        @Override
        public boolean isDoorOpen(int x, int y, int z) {
            return (flags(x, y, z) & F_DOOR_OPEN) != 0;
        }

        @Override
        public boolean isTrapdoor(int x, int y, int z) {
            return (flags(x, y, z) & F_TRAPDOOR) != 0;
        }

        @Override
        public boolean isTrapdoorOpen(int x, int y, int z) {
            return (flags(x, y, z) & F_TRAPDOOR_OPEN) != 0;
        }

        @Override
        public boolean isBottomSlabOrLowStep(int x, int y, int z) {
            return (flags(x, y, z) & F_LOW_STEP) != 0;
        }

        @Override
        public boolean isConveyorBelt(int x, int y, int z) {
            return (flags(x, y, z) & F_CONVEYOR_BELT) != 0;
        }

        @Override
        public boolean isFallingBlock(int x, int y, int z) {
            return (flags(x, y, z) & F_FALLING) != 0;
        }

        @Override
        public boolean isUnbreakable(int x, int y, int z) {
            return (flags(x, y, z) & F_UNBREAKABLE) != 0;
        }

        @Override
        public boolean isBreakable(int x, int y, int z) {
            return (flags(x, y, z) & F_BREAKABLE) != 0;
        }

        @Override
        public double breakCost(int x, int y, int z) {
            BlockPos.MutableBlockPos p = pos(x, y, z);
            float speed = level.getBlockState(p).getDestroySpeed(level, p);
            if (speed < 0.0f) {
                return Double.POSITIVE_INFINITY;
            }
            return 1.5 + Math.min(20.0, speed * 0.8);
        }

        @Override
        public int getMinY() {
            return level.getMinY();
        }

        @Override
        public int getMaxY() {
            return level.getMaxY();
        }
    }
}
