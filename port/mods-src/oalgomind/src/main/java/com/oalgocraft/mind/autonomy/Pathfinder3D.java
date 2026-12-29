package com.oalgocraft.mind.autonomy;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MovementGoal;
import com.oalgocraft.mind.autonomy.PathNode.Action;
import com.oalgocraft.mind.autonomy.PathNode.BlockPos3;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.EnumMap;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.PriorityQueue;
import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.CampfireBlock;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.Fallable;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Bounded 3D A* pathfinder with pure-Java {@link VoxelWorldView} abstraction for unit testing
 * and MC 26.4 {@link Level} adapter via {@link #fromLevel(Level)}.
 */
public final class Pathfinder3D {
    public static final int DEFAULT_MAX_EXPANSIONS = 4000;
    public static final int MAX_ALLOWED_EXPANSIONS = 50_000;
    public static final int SAFE_DROP_MAX = 3;
    public static final int UNSAFE_DROP_MAX = 8;
    public static final int PARKOUR_MAX_GAP = 3;

    private static final double SQRT2 = Math.sqrt(2.0);
    private static final double COST_WALK = 1.0;
    private static final double COST_WALK_DIAG = SQRT2;
    private static final double COST_SPRINT = 0.85;
    private static final double COST_JUMP_UP = 1.35;
    private static final double COST_DROP_BASE = 1.0;
    private static final double COST_DROP_PER_BLOCK = 0.35;
    private static final double COST_DROP_UNSAFE_PER_BLOCK = 3.0;
    private static final double COST_PARKOUR_BASE = 1.6;
    private static final double COST_PARKOUR_PER_GAP = 1.15;
    private static final double COST_CLIMB_UP = 1.5;
    private static final double COST_CLIMB_DOWN = 1.3;
    private static final double COST_SWIM_HORIZ = 1.8;
    private static final double COST_SWIM_UP = 1.9;
    private static final double COST_SWIM_DOWN = 2.0;
    private static final double COST_SWIM_EXIT = 2.1;
    private static final double COST_DOOR = 1.8;
    private static final double COST_BRIDGE = 2.8;
    private static final double COST_PILLAR = 2.6;
    private static final double COST_HAZARD_ADJ = 1.5;
    private static final double COST_FLY_HORIZ = 0.60;
    private static final double COST_FLY_DIAG = COST_FLY_HORIZ * SQRT2;
    private static final double COST_FLY_VERT = 0.65;
    private static final double TIE_BREAK_EPS = 1.001;

    private static final int[][] CARDINAL_DIRS = {
            {1, 0}, {-1, 0}, {0, 1}, {0, -1}
    };
    private static final int[][] DIAGONAL_DIRS = {
            {1, 1}, {1, -1}, {-1, 1}, {-1, -1}
    };
    private static final int[][] ALL_DIRS_3D_FLY = {
            {1, 0, 0}, {-1, 0, 0}, {0, 0, 1}, {0, 0, -1},
            {0, 1, 0}, {0, -1, 0},
            {1, 0, 1}, {1, 0, -1}, {-1, 0, 1}, {-1, 0, -1}
    };
    private static final int[][] SIX_NEIGHBORS = {
            {1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}
    };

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

    private static final class SearchNode {
        final int index;
        final int x;
        final int y;
        final int z;
        final long key;
        final int parentIndex;
        final Action action;
        final double g;
        final double h;
        final double stepCost;
        final int moveDx;
        final int moveDz;
        final boolean virtualFloor;
        final List<BlockPos3> breakBlocks;
        final List<BlockPos3> placeBlocks;
        final List<BlockPos3> interactBlocks;
        final String note;
        boolean closed;

        SearchNode(
                int index,
                int x,
                int y,
                int z,
                long key,
                int parentIndex,
                Action action,
                double g,
                double h,
                double stepCost,
                int moveDx,
                int moveDz,
                boolean virtualFloor,
                List<BlockPos3> breakBlocks,
                List<BlockPos3> placeBlocks,
                List<BlockPos3> interactBlocks,
                String note
        ) {
            this.index = index;
            this.x = x;
            this.y = y;
            this.z = z;
            this.key = key;
            this.parentIndex = parentIndex;
            this.action = action;
            this.g = g;
            this.h = h;
            this.stepCost = stepCost;
            this.moveDx = moveDx;
            this.moveDz = moveDz;
            this.virtualFloor = virtualFloor;
            this.breakBlocks = breakBlocks;
            this.placeBlocks = placeBlocks;
            this.interactBlocks = interactBlocks;
            this.note = note;
        }
    }

    private record OpenEntry(int nodeIndex, double fCost, double hCost) {
    }

    public static void registerRpcs() {
        registerRpcs(MindContext.get());
    }

    public static void registerRpcs(MindContext ctx) {
        if (ctx == null) {
            return;
        }
        ctx.registerRpc("nav.plan", Pathfinder3D::handlePlanRpc);
    }

    private static JsonObject handlePlanRpc(JsonObject params) {
        Minecraft mc = Minecraft.getInstance();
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

    private static void copyGoalPolicyDefaults(JsonObject from, JsonObject to) {
        String[] keys = {"tolerance", "allowDig", "allowPlace", "allowFly", "allowParkour", "avoidHazards", "maxTicks"};
        for (String key : keys) {
            if (!to.has(key) && from.has(key)) {
                to.add(key, from.get(key));
            }
        }
    }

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
                && ((inBounds(world, gx, gy, gz)
                        && (isHazardousBody(world, gx, gy, gz) || isHazardousBody(world, gx, gy + 1, gz)))
                        || (gy - 1 >= world.getMinY() && world.isLoaded(gx, gy - 1, gz)
                                && isHazardousFloor(world, gx, gy - 1, gz)));
        boolean goalIsExactTarget = goalIsHazard
                || tolerance < 1.0
                || isGoalSpaceOpen(world, gx, gy, gz, avoidHazards);

        double startDistSq = distSq(startX, startY, startZ, gx, gy, gz);
        if (isGoalReached(startX, startY, startZ, gx, gy, gz, startDistSq, tolerance, goalIsHazard, goalIsExactTarget)) {
            PathNode single = new PathNode(startX, startY, startZ, Action.START, 0.0, 0.0, 0.0,
                    List.of(), List.of(), List.of(), "");
            double elapsedMs = (System.nanoTime() - t0) / 1e6;
            return new PlanResult(true, false, 0.0, 1, elapsedMs, startPos, goalPos, startPos, List.of(single));
        }

        List<SearchNode> arena = new ArrayList<>(256);
        Map<Long, SearchNode> bestByKey = new HashMap<>(256);
        PriorityQueue<OpenEntry> open = new PriorityQueue<>(
                Comparator.comparingDouble(OpenEntry::fCost).thenComparingDouble(OpenEntry::hCost)
        );

        long startKey = packPos(startX, startY, startZ);
        double startH = heuristic(startX, startY, startZ, gx, gy, gz, allowFly, allowSprint);
        SearchNode root = new SearchNode(
                0, startX, startY, startZ, startKey, -1, Action.START,
                0.0, startH, 0.0, 0, 0, false,
                List.of(), List.of(), List.of(), ""
        );
        arena.add(root);
        bestByKey.put(startKey, root);
        open.add(new OpenEntry(0, startH * TIE_BREAK_EPS, startH));

        SearchNode bestPartial = root;
        double bestPartialDistSq = startDistSq;
        int expanded = 0;

        while (!open.isEmpty() && expanded < opts.maxExpansions()) {
            OpenEntry entry = open.poll();
            SearchNode current = arena.get(entry.nodeIndex);
            SearchNode latest = bestByKey.get(current.key);
            if (latest != current || current.closed) {
                continue;
            }
            current.closed = true;
            expanded++;

            double curDistSq = distSq(current.x, current.y, current.z, gx, gy, gz);
            if (curDistSq < bestPartialDistSq - 1e-9
                    || (Math.abs(curDistSq - bestPartialDistSq) <= 1e-9 && current.g < bestPartial.g)) {
                bestPartialDistSq = curDistSq;
                bestPartial = current;
            }

            if (isGoalReached(current.x, current.y, current.z, gx, gy, gz, curDistSq, tolerance,
                    goalIsHazard, goalIsExactTarget)) {
                List<PathNode> path = reconstructPath(arena, current);
                double elapsedMs = (System.nanoTime() - t0) / 1e6;
                return new PlanResult(
                        true, false, current.g, expanded, elapsedMs,
                        startPos, goalPos, new BlockPos3(current.x, current.y, current.z), path
                );
            }

            expandNeighbors(world, current, gx, gy, gz,
                    avoidHazards, allowDig, allowPlace, allowFly, allowParkour, allowSprint,
                    arena, bestByKey, open);
        }

        List<PathNode> partialPath = reconstructPath(arena, bestPartial);
        double elapsedMs = (System.nanoTime() - t0) / 1e6;
        return new PlanResult(
                false, true, bestPartial.g, expanded, elapsedMs,
                startPos, goalPos, new BlockPos3(bestPartial.x, bestPartial.y, bestPartial.z), partialPath
        );
    }

    private static boolean isGoalSpaceOpen(VoxelWorldView world, int gx, int gy, int gz, boolean avoidHazards) {
        if (!inBounds(world, gx, gy, gz)) {
            return false;
        }
        boolean floorSafe = !avoidHazards
                || gy - 1 < world.getMinY()
                || !world.isLoaded(gx, gy - 1, gz)
                || !isHazardousFloor(world, gx, gy - 1, gz);
        return world.isPassable(gx, gy, gz)
                && world.isPassable(gx, gy + 1, gz)
                && (!avoidHazards || (!isHazardousBody(world, gx, gy, gz) && !isHazardousBody(world, gx, gy + 1, gz)))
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

    private static void expandNeighbors(
            VoxelWorldView world,
            SearchNode cur,
            int gx, int gy, int gz,
            boolean avoidHazards,
            boolean allowDig,
            boolean allowPlace,
            boolean allowFly,
            boolean allowParkour,
            boolean allowSprint,
            List<SearchNode> arena,
            Map<Long, SearchNode> bestByKey,
            PriorityQueue<OpenEntry> open
    ) {
        int x = cur.x;
        int y = cur.y;
        int z = cur.z;

        boolean curInWater = isWaterSafe(world, x, y, z, avoidHazards);
        boolean curClimbable = world.isClimbable(x, y, z);
        boolean curSupported = cur.virtualFloor || isSafeFloor(world, x, y - 1, z, avoidHazards);

        // 1. Flight (3D 10-way)
        if (allowFly) {
            for (int[] dir : ALL_DIRS_3D_FLY) {
                int dx = dir[0];
                int dy = dir[1];
                int dz = dir[2];
                int nx = x + dx;
                int ny = y + dy;
                int nz = z + dz;
                if (!hasStandingRoom(world, nx, ny, nz, avoidHazards)) {
                    continue;
                }
                if (avoidHazards && (dx != 0 || dz != 0 || dy <= 0)
                        && isLoadedHazardousFloor(world, nx, ny - 1, nz)) {
                    continue;
                }
                if (dx != 0 && dz != 0) {
                    if (!hasStandingRoom(world, x + dx, ny, z, avoidHazards)
                            || !hasStandingRoom(world, x, ny, z + dz, avoidHazards)) {
                        continue;
                    }
                    if (avoidHazards
                            && (isLoadedHazardousFloor(world, x + dx, ny - 1, z)
                                    || isLoadedHazardousFloor(world, x, ny - 1, z + dz))) {
                        continue;
                    }
                }
                double cost = dy != 0 ? COST_FLY_VERT : (dx != 0 && dz != 0 ? COST_FLY_DIAG : COST_FLY_HORIZ);
                offer(arena, bestByKey, open, cur, nx, ny, nz, Action.FLY, cost, dx, dz, false,
                        List.of(), List.of(), List.of(), "", gx, gy, gz, allowFly, allowSprint);
            }
        }

        // 2. Climb (ladders, vines, scaffolding)
        if (curClimbable || world.isClimbable(x, y + 1, z)) {
            if (hasStandingRoom(world, x, y + 1, z, avoidHazards)
                    && (curClimbable || world.isClimbable(x, y + 1, z))) {
                offer(arena, bestByKey, open, cur, x, y + 1, z, Action.CLIMB, COST_CLIMB_UP, 0, 0, false,
                        List.of(), List.of(), List.of(), "up", gx, gy, gz, allowFly, allowSprint);
            }
        }
        if (inBounds(world, x, y - 1, z) && world.isClimbable(x, y - 1, z)
                && hasStandingRoom(world, x, y - 1, z, avoidHazards)
                && (!avoidHazards || !isLoadedHazardousFloor(world, x, y - 2, z))) {
            offer(arena, bestByKey, open, cur, x, y - 1, z, Action.CLIMB, COST_CLIMB_DOWN, 0, 0, false,
                    List.of(), List.of(), List.of(), "down", gx, gy, gz, allowFly, allowSprint);
        }

        // 3. Swimming vertical moves
        if (curInWater) {
            if (isWaterSafe(world, x, y + 1, z, avoidHazards) && hasStandingRoom(world, x, y + 1, z, avoidHazards)) {
                offer(arena, bestByKey, open, cur, x, y + 1, z, Action.SWIM, COST_SWIM_UP, 0, 0, false,
                        List.of(), List.of(), List.of(), "up", gx, gy, gz, allowFly, allowSprint);
            }
            if (isWaterSafe(world, x, y - 1, z, avoidHazards) && hasStandingRoom(world, x, y - 1, z, avoidHazards)
                    && (!avoidHazards || !isLoadedHazardousFloor(world, x, y - 2, z))) {
                offer(arena, bestByKey, open, cur, x, y - 1, z, Action.SWIM, COST_SWIM_DOWN, 0, 0, false,
                        List.of(), List.of(), List.of(), "down", gx, gy, gz, allowFly, allowSprint);
            }
        }

        // 4. Cardinal moves (WALK / SPRINT / DOOR / SWIM / JUMP_UP / DROP / PARKOUR / BRIDGE / DIG)
        for (int[] dir : CARDINAL_DIRS) {
            int dx = dir[0];
            int dz = dir[1];
            int nx = x + dx;
            int ny = y;
            int nz = z + dz;

            if (!inBounds(world, nx, ny, nz)) {
                continue;
            }

            boolean destRoom = hasStandingRoom(world, nx, ny, nz, avoidHazards);
            boolean destWater = destRoom && isWaterSafe(world, nx, ny, nz, avoidHazards);
            boolean destSafeFloor = isSafeFloor(world, nx, ny - 1, nz, avoidHazards);

            // 4a. Flat WALK / SPRINT / SWIM
            if (destRoom && destWater && (!avoidHazards || !isLoadedHazardousFloor(world, nx, ny - 1, nz))) {
                offer(arena, bestByKey, open, cur, nx, ny, nz, Action.SWIM, COST_SWIM_HORIZ, dx, dz, false,
                        List.of(), List.of(), List.of(), "", gx, gy, gz, allowFly, allowSprint);
            } else if (destRoom && destSafeFloor) {
                double hazardAdj = hazardProximityCost(world, nx, ny, nz, avoidHazards);
                boolean sprint = allowSprint
                        && !curInWater
                        && !curClimbable
                        && hazardAdj == 0.0
                        && isGoodSprintMove(world, cur, nx, ny, nz, dx, dz, avoidHazards);
                Action act = sprint ? Action.SPRINT : Action.WALK;
                double cost = (sprint ? COST_SPRINT : COST_WALK) + hazardAdj;
                offer(arena, bestByKey, open, cur, nx, ny, nz, act, cost, dx, dz, false,
                        List.of(), List.of(), List.of(), "", gx, gy, gz, allowFly, allowSprint);
            }

            // 4b. Openable closed DOOR / fence gate
            if (!destRoom && destSafeFloor) {
                List<BlockPos3> closedDoors = findClosedOpenableDoors(world, nx, ny, nz, avoidHazards);
                if (!closedDoors.isEmpty()) {
                    offer(arena, bestByKey, open, cur, nx, ny, nz, Action.DOOR, COST_DOOR, dx, dz, false,
                            List.of(), List.of(), closedDoors, "", gx, gy, gz, allowFly, allowSprint);
                }
            }

            // 4c. JUMP_UP (+1) or SWIM exit onto bank
            if ((curSupported || curClimbable || curInWater)
                    && inBounds(world, nx, y + 1, nz)
                    && isFree(world, x, y + 2, z, avoidHazards)
                    && hasStandingRoom(world, nx, y + 1, nz, avoidHazards)
                    && isSafeFloor(world, nx, y, nz, avoidHazards)) {
                Action act = curInWater ? Action.SWIM : Action.JUMP_UP;
                double cost = (curInWater ? COST_SWIM_EXIT : COST_JUMP_UP)
                        + (curInWater ? 0.0 : hazardProximityCost(world, nx, y + 1, nz, avoidHazards));
                offer(arena, bestByKey, open, cur, nx, y + 1, nz, act, cost, dx, dz, false,
                        List.of(), List.of(), List.of(), curInWater ? "exit" : "", gx, gy, gz, allowFly, allowSprint);
            }

            // 4d. DROP (strictly <= 3 when avoidHazards=true)
            if (destRoom && !destSafeFloor && !destWater) {
                int maxDrop = avoidHazards ? SAFE_DROP_MAX : UNSAFE_DROP_MAX;
                boolean columnClear = true;
                for (int d = 1; d <= maxDrop; d++) {
                    int dy = y - d;
                    if (!inBounds(world, nx, dy, nz) || !isFree(world, nx, dy, nz, avoidHazards)) {
                        columnClear = false;
                        break;
                    }
                    if (isWaterSafe(world, nx, dy, nz, avoidHazards)) {
                        if (avoidHazards && isLoadedHazardousFloor(world, nx, dy - 1, nz)) {
                            columnClear = false;
                            break;
                        }
                        double cost = COST_DROP_BASE + d * COST_DROP_PER_BLOCK;
                        offer(arena, bestByKey, open, cur, nx, dy, nz, Action.DROP, cost, dx, dz, false,
                                List.of(), List.of(), List.of(), "water_drop=" + d, gx, gy, gz, allowFly, allowSprint);
                        break;
                    }
                    if (isSafeFloor(world, nx, dy - 1, nz, avoidHazards)) {
                        double perBlock = d <= SAFE_DROP_MAX ? COST_DROP_PER_BLOCK : COST_DROP_UNSAFE_PER_BLOCK;
                        double cost = COST_DROP_BASE + d * perBlock + hazardProximityCost(world, nx, dy, nz, avoidHazards);
                        offer(arena, bestByKey, open, cur, nx, dy, nz, Action.DROP, cost, dx, dz, false,
                                List.of(), List.of(), List.of(), "drop=" + d, gx, gy, gz, allowFly, allowSprint);
                        break;
                    }
                    // If floor directly at dy-1 is hazardous (e.g. lava/fire/cactus/magma/powder_snow) and avoidHazards, stop.
                    if (avoidHazards && isHazardousFloor(world, nx, dy - 1, nz)) {
                        columnClear = false;
                        break;
                    }
                    // If solid block was found that wasn't safe, stop searching deeper.
                    if (world.isSolid(nx, dy - 1, nz)) {
                        columnClear = false;
                        break;
                    }
                }
                if (!columnClear) {
                    // Explicit no-op: drop blocked by hazard or obstruction.
                }
            }

            // 4e. BRIDGE (place floor ahead when allowPlace)
            if (allowPlace && curSupported && !curInWater && destRoom && !destSafeFloor && !destWater
                    && canPlaceBlockAt(world, nx, ny - 1, nz, avoidHazards)) {
                List<BlockPos3> place = List.of(new BlockPos3(nx, ny - 1, nz));
                offer(arena, bestByKey, open, cur, nx, ny, nz, Action.BRIDGE, COST_BRIDGE, dx, dz, true,
                        List.of(), place, List.of(), "", gx, gy, gz, allowFly, allowSprint);
            }

            // 4f. PARKOUR (1-3 block horizontal gap)
            if (allowParkour && curSupported && !curInWater && !curClimbable
                    && isFree(world, x, y + 2, z, avoidHazards)) {
                tryParkour(world, cur, dx, dz, avoidHazards, gx, gy, gz, allowFly, allowSprint,
                        arena, bestByKey, open);
            }

            // 4g. DIG (horizontal, step-up, step-down; max 2 blocks broken per step)
            if (allowDig) {
                tryDigCardinal(world, cur, dx, dz, avoidHazards, gx, gy, gz, allowFly, allowSprint,
                        arena, bestByKey, open);
            }
        }

        // 5. Diagonal flat moves (no corner clipping over solids, missing floors, or hazards!)
        for (int[] dir : DIAGONAL_DIRS) {
            int dx = dir[0];
            int dz = dir[1];
            int nx = x + dx;
            int ny = y;
            int nz = z + dz;
            if (!hasStandingRoom(world, nx, ny, nz, avoidHazards)) {
                continue;
            }
            if (!hasStandingRoom(world, x + dx, ny, z, avoidHazards)
                    || !hasStandingRoom(world, x, ny, z + dz, avoidHazards)) {
                continue;
            }
            if (avoidHazards
                    && (isLoadedHazardousFloor(world, x + dx, ny - 1, z)
                            || isLoadedHazardousFloor(world, x, ny - 1, z + dz)
                            || isLoadedHazardousFloor(world, nx, ny - 1, nz))) {
                continue;
            }
            if (isWaterSafe(world, nx, ny, nz, avoidHazards)) {
                if (avoidHazards && (!isWaterSafe(world, x + dx, ny, z, true)
                        || !isWaterSafe(world, x, ny, z + dz, true))) {
                    continue;
                }
                offer(arena, bestByKey, open, cur, nx, ny, nz, Action.SWIM, COST_SWIM_HORIZ * SQRT2, dx, dz, false,
                        List.of(), List.of(), List.of(), "", gx, gy, gz, allowFly, allowSprint);
            } else if (isSafeFloor(world, nx, ny - 1, nz, avoidHazards)
                    && (!avoidHazards || (isSafeFloor(world, x + dx, ny - 1, z, true)
                            && isSafeFloor(world, x, ny - 1, z + dz, true)))) {
                double cost = COST_WALK_DIAG + hazardProximityCost(world, nx, ny, nz, avoidHazards);
                offer(arena, bestByKey, open, cur, nx, ny, nz, Action.WALK, cost, dx, dz, false,
                        List.of(), List.of(), List.of(), "", gx, gy, gz, allowFly, allowSprint);
            }
        }

        // 6. PILLAR (place block below + jump up when allowPlace)
        if (allowPlace && curSupported && !curInWater
                && inBounds(world, x, y + 1, z)
                && isFree(world, x, y, z, avoidHazards)
                && isFree(world, x, y + 1, z, avoidHazards)
                && isFree(world, x, y + 2, z, avoidHazards)
                && canPlaceBlockAt(world, x, y, z, avoidHazards)) {
            List<BlockPos3> place = List.of(new BlockPos3(x, y, z));
            offer(arena, bestByKey, open, cur, x, y + 1, z, Action.PILLAR, COST_PILLAR, 0, 0, true,
                    List.of(), place, List.of(), "", gx, gy, gz, allowFly, allowSprint);
        }

        // 7. DIG straight down (1 block broken, landing safely within 1..SAFE_DROP_MAX below)
        if (allowDig && inBounds(world, x, y - 1, z) && world.isSolid(x, y - 1, z)) {
            List<BlockPos3> breaks = List.of(new BlockPos3(x, y - 1, z));
            if (areBreaksSafe(world, breaks, avoidHazards)) {
                int maxDown = avoidHazards ? SAFE_DROP_MAX : UNSAFE_DROP_MAX;
                for (int d = 1; d <= maxDown; d++) {
                    int ny = y - d;
                    if (d >= 2 && (!inBounds(world, x, ny, z) || !isFree(world, x, ny, z, avoidHazards))) {
                        break;
                    }
                    if (isWaterSafe(world, x, ny, z, avoidHazards)) {
                        if (d == 1 || (avoidHazards && isLoadedHazardousFloor(world, x, ny - 1, z))) {
                            break;
                        }
                        double cost = COST_DROP_BASE + d * COST_DROP_PER_BLOCK + world.breakCost(x, y - 1, z);
                        offer(arena, bestByKey, open, cur, x, ny, z, Action.DIG, cost, 0, 0, false,
                                breaks, List.of(), List.of(), "dig_down_water=" + d, gx, gy, gz, allowFly, allowSprint);
                        break;
                    }
                    if (isSafeFloor(world, x, ny - 1, z, avoidHazards)) {
                        double cost = COST_DROP_BASE + (d - 1) * COST_DROP_PER_BLOCK + world.breakCost(x, y - 1, z);
                        offer(arena, bestByKey, open, cur, x, ny, z, Action.DIG, cost, 0, 0, false,
                                breaks, List.of(), List.of(), "dig_down=" + d, gx, gy, gz, allowFly, allowSprint);
                        break;
                    }
                    if (avoidHazards && isHazardousFloor(world, x, ny - 1, z)) {
                        break;
                    }
                    if (world.isSolid(x, ny - 1, z)) {
                        break;
                    }
                }
            }
        }
    }

    private static void tryParkour(
            VoxelWorldView world,
            SearchNode cur,
            int dx, int dz,
            boolean avoidHazards,
            int gx, int gy, int gz,
            boolean allowFly, boolean allowSprint,
            List<SearchNode> arena,
            Map<Long, SearchNode> bestByKey,
            PriorityQueue<OpenEntry> open
    ) {
        int x = cur.x;
        int y = cur.y;
        int z = cur.z;

        boolean sawGap = false;
        for (int step = 1; step <= PARKOUR_MAX_GAP + 1; step++) {
            int cx = x + dx * step;
            int cz = z + dz * step;
            if (!inBounds(world, cx, y, cz)) {
                return;
            }
            if (!isFree(world, cx, y, cz, avoidHazards) || !isFree(world, cx, y + 1, cz, avoidHazards)) {
                return;
            }
            int gap = step - 1;
            if (gap >= 1 && sawGap && isSafeFloor(world, cx, y - 1, cz, avoidHazards)
                    && !isWaterSafe(world, cx, y, cz, avoidHazards)) {
                double cost = COST_PARKOUR_BASE + gap * COST_PARKOUR_PER_GAP;
                offer(arena, bestByKey, open, cur, cx, y, cz, Action.PARKOUR, cost, dx, dz, false,
                        List.of(), List.of(), List.of(), "gap=" + gap, gx, gy, gz, allowFly, allowSprint);
            }
            if (step > PARKOUR_MAX_GAP) {
                return;
            }
            if (!isFree(world, cx, y + 2, cz, avoidHazards)) {
                return;
            }
            // Never parkour over surface or recessed lava, fire, magma, cactus, or powder snow when avoiding hazards.
            if (avoidHazards && hasHazardInGapColumn(world, cx, y - 1, cz)) {
                return;
            }
            if (!world.isSolid(cx, y - 1, cz)) {
                sawGap = true;
            }
        }
    }

    private static void tryDigCardinal(
            VoxelWorldView world,
            SearchNode cur,
            int dx, int dz,
            boolean avoidHazards,
            int gx, int gy, int gz,
            boolean allowFly, boolean allowSprint,
            List<SearchNode> arena,
            Map<Long, SearchNode> bestByKey,
            PriorityQueue<OpenEntry> open
    ) {
        int x = cur.x;
        int y = cur.y;
        int z = cur.z;
        int nx = x + dx;
        int nz = z + dz;

        // Flat horizontal dig (1 or 2 blocks: feet + head)
        if (inBounds(world, nx, y, nz) && isSafeFloor(world, nx, y - 1, nz, avoidHazards)) {
            List<BlockPos3> breaks = collectSolidBlocks(world, nx, y, nz, nx, y + 1, nz);
            if (!breaks.isEmpty() && breaks.size() <= 2 && areBreaksSafe(world, breaks, avoidHazards)) {
                double cost = COST_WALK + sumBreakCost(world, breaks);
                if (!avoidHazards || (!isHazardousBody(world, nx, y, nz) && !isHazardousBody(world, nx, y + 1, nz))) {
                    offer(arena, bestByKey, open, cur, nx, y, nz, Action.DIG, cost, dx, dz, false,
                            breaks, List.of(), List.of(), "dig=" + breaks.size(), gx, gy, gz, allowFly, allowSprint);
                }
            }
        }

        // Step-up dig (+1, max 2 blocks across (x,y+2,z), (nx,y+1,nz), (nx,y+2,nz))
        if (inBounds(world, nx, y + 1, nz) && isSafeFloor(world, nx, y, nz, avoidHazards)) {
            List<BlockPos3> breaks = new ArrayList<>(3);
            if (world.isSolid(x, y + 2, z)) {
                breaks.add(new BlockPos3(x, y + 2, z));
            }
            if (world.isSolid(nx, y + 1, nz)) {
                breaks.add(new BlockPos3(nx, y + 1, nz));
            }
            if (world.isSolid(nx, y + 2, nz)) {
                breaks.add(new BlockPos3(nx, y + 2, nz));
            }
            if (!breaks.isEmpty() && breaks.size() <= 2 && areBreaksSafe(world, breaks, avoidHazards)
                    && (!avoidHazards || (!isHazardousBody(world, x, y + 2, z)
                    && !isHazardousBody(world, nx, y + 1, nz)
                    && !isHazardousBody(world, nx, y + 2, nz)))) {
                double cost = COST_JUMP_UP + sumBreakCost(world, breaks);
                offer(arena, bestByKey, open, cur, nx, y + 1, nz, Action.DIG, cost, dx, dz, false,
                        breaks, List.of(), List.of(), "dig_up=" + breaks.size(), gx, gy, gz, allowFly, allowSprint);
            }
        }

        // Step-down dig (-1, max 2 blocks across (nx,y,nz), (nx,y+1,nz))
        if (inBounds(world, nx, y - 1, nz) && isSafeFloor(world, nx, y - 2, nz, avoidHazards)
                && isFree(world, nx, y - 1, nz, avoidHazards)) {
            List<BlockPos3> breaks = collectSolidBlocks(world, nx, y, nz, nx, y + 1, nz);
            if (!breaks.isEmpty() && breaks.size() <= 2 && areBreaksSafe(world, breaks, avoidHazards)
                    && (!avoidHazards || (!isHazardousBody(world, nx, y, nz)
                    && !isHazardousBody(world, nx, y + 1, nz)))) {
                double cost = COST_DROP_BASE + COST_DROP_PER_BLOCK + sumBreakCost(world, breaks);
                offer(arena, bestByKey, open, cur, nx, y - 1, nz, Action.DIG, cost, dx, dz, false,
                        breaks, List.of(), List.of(), "dig_down=" + breaks.size(), gx, gy, gz, allowFly, allowSprint);
            }
        }
    }

    private static List<BlockPos3> collectSolidBlocks(
            VoxelWorldView world,
            int x1, int y1, int z1,
            int x2, int y2, int z2
    ) {
        List<BlockPos3> list = new ArrayList<>(2);
        if (world.isSolid(x1, y1, z1)) {
            list.add(new BlockPos3(x1, y1, z1));
        }
        if (world.isSolid(x2, y2, z2)) {
            list.add(new BlockPos3(x2, y2, z2));
        }
        return list;
    }

    private static double sumBreakCost(VoxelWorldView world, List<BlockPos3> blocks) {
        double sum = 0.0;
        for (BlockPos3 p : blocks) {
            sum += world.breakCost(p.x(), p.y(), p.z());
        }
        return sum;
    }

    private static boolean areBreaksSafe(VoxelWorldView world, List<BlockPos3> breaks, boolean avoidHazards) {
        for (BlockPos3 p : breaks) {
            int bx = p.x();
            int by = p.y();
            int bz = p.z();
            if (!inBounds(world, bx, by, bz) || world.isUnbreakable(bx, by, bz) || !world.isBreakable(bx, by, bz)) {
                return false;
            }
            if (!avoidHazards) {
                continue;
            }
            for (int[] off : SIX_NEIGHBORS) {
                int nx = bx + off[0];
                int ny = by + off[1];
                int nz = bz + off[2];
                if (ny > by && world.isFallingBlock(nx, ny, nz)) {
                    return false;
                }
                if (containsCoord(breaks, nx, ny, nz)) {
                    continue;
                }
                if (ny > by) {
                    if (isHazardousBody(world, nx, ny, nz) || world.isWater(nx, ny, nz)) {
                        return false;
                    }
                } else if (ny < by) {
                    if (isHazardousFloor(world, nx, ny, nz)) {
                        return false;
                    }
                } else {
                    if (isHazardousBody(world, nx, ny, nz) || world.isWater(nx, ny, nz)) {
                        return false;
                    }
                }
            }
        }
        return true;
    }

    private static boolean containsCoord(List<BlockPos3> list, int x, int y, int z) {
        for (BlockPos3 p : list) {
            if (p.x() == x && p.y() == y && p.z() == z) {
                return true;
            }
        }
        return false;
    }

    private static List<BlockPos3> findClosedOpenableDoors(VoxelWorldView world, int x, int y, int z, boolean avoidHazards) {
        if (!inBounds(world, x, y, z)) {
            return List.of();
        }
        boolean feetDoor = world.isDoor(x, y, z) && !world.isDoorOpen(x, y, z);
        boolean headDoor = world.isDoor(x, y + 1, z) && !world.isDoorOpen(x, y + 1, z);
        if (!feetDoor && !headDoor) {
            return List.of();
        }
        if (!feetDoor && !isFree(world, x, y, z, avoidHazards)) {
            return List.of();
        }
        if (!headDoor && !isFree(world, x, y + 1, z, avoidHazards)) {
            return List.of();
        }
        if (avoidHazards && (isHazardousBody(world, x, y, z) || isHazardousBody(world, x, y + 1, z))) {
            return List.of();
        }
        // Interacting with one half of a 2-high DoorBlock opens both halves; record a single click point.
        return feetDoor ? List.of(new BlockPos3(x, y, z)) : List.of(new BlockPos3(x, y + 1, z));
    }

    private static boolean isGoodSprintMove(
            VoxelWorldView world,
            SearchNode cur,
            int nx, int ny, int nz,
            int dx, int dz,
            boolean avoidHazards
    ) {
        boolean continuingStraight = cur.moveDx == dx && cur.moveDz == dz
                && (cur.action == Action.WALK || cur.action == Action.SPRINT);
        int ax = nx + dx;
        int az = nz + dz;
        boolean aheadSafe = hasStandingRoom(world, ax, ny, az, avoidHazards)
                && isSafeFloor(world, ax, ny - 1, az, avoidHazards)
                && !isWaterSafe(world, ax, ny, az, avoidHazards);
        if (continuingStraight) {
            return !avoidHazards || aheadSafe;
        }
        return aheadSafe;
    }

    private static boolean canPlaceBlockAt(VoxelWorldView world, int x, int y, int z, boolean avoidHazards) {
        if (!world.isLoaded(x, y, z) || y < world.getMinY() || y >= world.getMaxY()) {
            return false;
        }
        if (!world.isPassable(x, y, z)) {
            return false;
        }
        return !avoidHazards || (!isHazardousBody(world, x, y, z) && !isHazardousFloor(world, x, y, z));
    }

    private static void offer(
            List<SearchNode> arena,
            Map<Long, SearchNode> bestByKey,
            PriorityQueue<OpenEntry> open,
            SearchNode parent,
            int nx, int ny, int nz,
            Action action,
            double stepCost,
            int moveDx, int moveDz,
            boolean virtualFloor,
            List<BlockPos3> breakBlocks,
            List<BlockPos3> placeBlocks,
            List<BlockPos3> interactBlocks,
            String note,
            int gx, int gy, int gz,
            boolean allowFly, boolean allowSprint
    ) {
        if (!Double.isFinite(stepCost) || stepCost < 0.0) {
            return;
        }
        long key = packPos(nx, ny, nz);
        double newG = parent.g + stepCost;
        SearchNode existing = bestByKey.get(key);
        if (existing != null && (existing.closed || existing.g <= newG + 1e-9)) {
            return;
        }
        double h = heuristic(nx, ny, nz, gx, gy, gz, allowFly, allowSprint);
        int idx = arena.size();
        SearchNode next = new SearchNode(
                idx, nx, ny, nz, key, parent.index, action,
                newG, h, stepCost, moveDx, moveDz, virtualFloor,
                breakBlocks, placeBlocks, interactBlocks, note
        );
        arena.add(next);
        bestByKey.put(key, next);
        open.add(new OpenEntry(idx, newG + h * TIE_BREAK_EPS, h));
    }

    private static List<PathNode> reconstructPath(List<SearchNode> arena, SearchNode end) {
        List<PathNode> list = new ArrayList<>();
        SearchNode cursor = end;
        while (cursor != null) {
            list.add(new PathNode(
                    cursor.x, cursor.y, cursor.z,
                    cursor.action,
                    cursor.g, cursor.h, cursor.stepCost,
                    cursor.breakBlocks, cursor.placeBlocks, cursor.interactBlocks,
                    cursor.note
            ));
            cursor = cursor.parentIndex >= 0 ? arena.get(cursor.parentIndex) : null;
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

    private static boolean inBounds(VoxelWorldView world, int x, int y, int z) {
        return y >= world.getMinY()
                && y + 1 < world.getMaxY()
                && world.isLoaded(x, y, z)
                && world.isLoaded(x, y + 1, z);
    }

    private static boolean isFree(VoxelWorldView world, int x, int y, int z, boolean avoidHazards) {
        if (!world.isLoaded(x, y, z) || y < world.getMinY() || y >= world.getMaxY()) {
            return false;
        }
        if (!world.isPassable(x, y, z)) {
            return false;
        }
        return !avoidHazards || !isHazardousBody(world, x, y, z);
    }

    private static boolean hasStandingRoom(VoxelWorldView world, int x, int y, int z, boolean avoidHazards) {
        return inBounds(world, x, y, z)
                && isFree(world, x, y, z, avoidHazards)
                && isFree(world, x, y + 1, z, avoidHazards);
    }

    private static boolean isSafeFloor(VoxelWorldView world, int x, int y, int z, boolean avoidHazards) {
        if (!world.isLoaded(x, y, z) || y < world.getMinY() || y >= world.getMaxY()) {
            return false;
        }
        if (!world.isSolid(x, y, z)) {
            return false;
        }
        return !avoidHazards || !isHazardousFloor(world, x, y, z);
    }

    private static boolean isWaterSafe(VoxelWorldView world, int x, int y, int z, boolean avoidHazards) {
        if (!world.isWater(x, y, z)) {
            return false;
        }
        return !avoidHazards || !isHazardousBody(world, x, y, z);
    }

    private static boolean isLoadedHazardousFloor(VoxelWorldView world, int x, int y, int z) {
        return y >= world.getMinY()
                && y < world.getMaxY()
                && world.isLoaded(x, y, z)
                && isHazardousFloor(world, x, y, z);
    }

    private static boolean hasHazardInGapColumn(VoxelWorldView world, int x, int topY, int z) {
        int minCheckY = Math.max(world.getMinY(), topY - SAFE_DROP_MAX);
        for (int hy = topY; hy >= minCheckY; hy--) {
            if (!world.isLoaded(x, hy, z)) {
                break;
            }
            if (isHazardousFloor(world, x, hy, z) || isHazardousBody(world, x, hy, z)) {
                return true;
            }
            if (world.isSolid(x, hy, z)) {
                break;
            }
        }
        return false;
    }

    private static double hazardProximityCost(VoxelWorldView world, int x, int y, int z, boolean avoidHazards) {
        if (!avoidHazards) {
            return 0.0;
        }
        for (int[] dir : CARDINAL_DIRS) {
            int nx = x + dir[0];
            int nz = z + dir[1];
            if (isLoadedHazardousFloor(world, nx, y - 1, nz)) {
                return COST_HAZARD_ADJ;
            }
            if (inBounds(world, nx, y, nz)
                    && (isHazardousBody(world, nx, y, nz) || isHazardousBody(world, nx, y + 1, nz))) {
                return COST_HAZARD_ADJ;
            }
        }
        return 0.0;
    }

    private static boolean isHazardousBody(VoxelWorldView world, int x, int y, int z) {
        return world.isLava(x, y, z)
                || world.isFire(x, y, z)
                || world.isMagma(x, y, z)
                || world.isCactus(x, y, z)
                || world.isPowderSnow(x, y, z)
                || world.isHazard(x, y, z);
    }

    private static boolean isHazardousFloor(VoxelWorldView world, int x, int y, int z) {
        return world.isLava(x, y, z)
                || world.isFire(x, y, z)
                || world.isMagma(x, y, z)
                || world.isCactus(x, y, z)
                || world.isPowderSnow(x, y, z)
                || world.isHazard(x, y, z);
    }

    private static double distSq(int x1, int y1, int z1, int x2, int y2, int z2) {
        double dx = x1 - x2;
        double dy = y1 - y2;
        double dz = z1 - z2;
        return dx * dx + dy * dy + dz * dz;
    }

    static long packPos(int x, int y, int z) {
        return (((long) x & 0x3FFFFFFL) << 38)
                | (((long) z & 0x3FFFFFFL) << 12)
                | ((long) y & 0xFFFL);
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
        private static final ThreadLocal<BlockPos.MutableBlockPos> CURSOR =
                ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);
        private final Level level;

        LevelWorldView(Level level) {
            this.level = level;
        }

        private BlockPos.MutableBlockPos pos(int x, int y, int z) {
            return CURSOR.get().set(x, y, z);
        }

        private BlockState state(int x, int y, int z) {
            return level.getBlockState(pos(x, y, z));
        }

        @Override
        public boolean isLoaded(int x, int y, int z) {
            return level.isLoaded(pos(x, y, z));
        }

        @Override
        public boolean isSolid(int x, int y, int z) {
            BlockPos.MutableBlockPos p = pos(x, y, z);
            BlockState s = level.getBlockState(p);
            if (s.isAir()) {
                return false;
            }
            if (s.is(Blocks.SCAFFOLDING)) {
                return true;
            }
            if (isDoorStateOpen(s)) {
                return false;
            }
            if (s.is(Blocks.POWDER_SNOW) || s.is(BlockTags.PATHFINDING_POWDER_SNOW)) {
                return false;
            }
            VoxelShape shape = s.getCollisionShape(level, p, CollisionContext.empty());
            if (shape.isEmpty()) {
                return false;
            }
            return shape.max(Direction.Axis.Y) > 0.125;
        }

        @Override
        public boolean isPassable(int x, int y, int z) {
            BlockPos.MutableBlockPos p = pos(x, y, z);
            BlockState s = level.getBlockState(p);
            if (s.isAir() || isDoorStateOpen(s) || s.is(Blocks.SCAFFOLDING)) {
                return true;
            }
            if (s.is(Blocks.CACTUS) || s.is(Blocks.SWEET_BERRY_BUSH) || s.is(Blocks.WITHER_ROSE)) {
                return false;
            }
            if (s.is(Blocks.POWDER_SNOW) || s.is(BlockTags.PATHFINDING_POWDER_SNOW)) {
                return true;
            }
            VoxelShape shape = s.getCollisionShape(level, p, CollisionContext.empty());
            return shape.isEmpty() || shape.max(Direction.Axis.Y) <= 0.125;
        }

        @Override
        @SuppressWarnings("deprecation")
        public boolean isWater(int x, int y, int z) {
            BlockPos.MutableBlockPos p = pos(x, y, z);
            FluidState fs = level.getBlockState(p).getFluidState();
            if (fs.isEmpty()) {
                fs = level.getFluidState(p);
            }
            return !fs.isEmpty() && (fs.is(Fluids.WATER) || fs.is(FluidTags.WATER));
        }

        @Override
        @SuppressWarnings("deprecation")
        public boolean isLava(int x, int y, int z) {
            BlockPos.MutableBlockPos p = pos(x, y, z);
            BlockState s = level.getBlockState(p);
            if (s.is(Blocks.LAVA) || s.is(Blocks.LAVA_CAULDRON)) {
                return true;
            }
            FluidState fs = s.getFluidState();
            if (fs.isEmpty()) {
                fs = level.getFluidState(p);
            }
            return !fs.isEmpty() && (fs.is(Fluids.LAVA) || fs.is(FluidTags.LAVA));
        }

        @Override
        public boolean isFire(int x, int y, int z) {
            BlockState s = state(x, y, z);
            if (s.is(BlockTags.FIRE) || s.is(Blocks.FIRE) || s.is(Blocks.SOUL_FIRE)) {
                return true;
            }
            return s.is(BlockTags.CAMPFIRES)
                    && s.hasProperty(CampfireBlock.LIT)
                    && Boolean.TRUE.equals(s.getValue(CampfireBlock.LIT));
        }

        @Override
        public boolean isMagma(int x, int y, int z) {
            return state(x, y, z).is(Blocks.MAGMA_BLOCK);
        }

        @Override
        public boolean isCactus(int x, int y, int z) {
            BlockState s = state(x, y, z);
            return s.is(Blocks.CACTUS) || s.is(Blocks.SWEET_BERRY_BUSH) || s.is(Blocks.WITHER_ROSE);
        }

        @Override
        public boolean isPowderSnow(int x, int y, int z) {
            BlockState s = state(x, y, z);
            return s.is(Blocks.POWDER_SNOW)
                    || s.is(Blocks.POWDER_SNOW_CAULDRON)
                    || s.is(BlockTags.PATHFINDING_POWDER_SNOW);
        }

        @Override
        public boolean isClimbable(int x, int y, int z) {
            BlockState s = state(x, y, z);
            return s.is(BlockTags.CLIMBABLE)
                    || s.is(Blocks.LADDER)
                    || s.is(Blocks.VINE)
                    || s.is(Blocks.SCAFFOLDING)
                    || s.is(Blocks.WEEPING_VINES)
                    || s.is(Blocks.WEEPING_VINES_PLANT)
                    || s.is(Blocks.TWISTING_VINES)
                    || s.is(Blocks.TWISTING_VINES_PLANT)
                    || s.is(Blocks.CAVE_VINES)
                    || s.is(Blocks.CAVE_VINES_PLANT);
        }

        @Override
        public boolean isDoor(int x, int y, int z) {
            Block b = state(x, y, z).getBlock();
            if (b instanceof DoorBlock db) {
                return db.type().canOpenByHand();
            }
            return b instanceof FenceGateBlock;
        }

        @Override
        public boolean isDoorOpen(int x, int y, int z) {
            return isDoorStateOpen(state(x, y, z));
        }

        private static boolean isDoorStateOpen(BlockState s) {
            Block b = s.getBlock();
            if (b instanceof DoorBlock db) {
                return db.isOpen(s);
            }
            if (b instanceof FenceGateBlock) {
                return s.hasProperty(FenceGateBlock.OPEN)
                        && Boolean.TRUE.equals(s.getValue(FenceGateBlock.OPEN));
            }
            return false;
        }

        @Override
        public boolean isFallingBlock(int x, int y, int z) {
            BlockState s = state(x, y, z);
            return s.getBlock() instanceof Fallable
                    || s.is(BlockTags.SAND)
                    || s.is(BlockTags.CONCRETE_POWDERS);
        }

        @Override
        public boolean isUnbreakable(int x, int y, int z) {
            BlockPos.MutableBlockPos p = pos(x, y, z);
            BlockState s = level.getBlockState(p);
            return s.is(Blocks.BEDROCK) || s.getDestroySpeed(level, p) < 0.0f;
        }

        @Override
        public boolean isBreakable(int x, int y, int z) {
            BlockPos.MutableBlockPos p = pos(x, y, z);
            BlockState s = level.getBlockState(p);
            if (s.isAir() || s.is(Blocks.BEDROCK) || !s.getFluidState().isEmpty()) {
                return false;
            }
            if (s.getDestroySpeed(level, p) < 0.0f) {
                return false;
            }
            Block b = s.getBlock();
            if (b instanceof DoorBlock db && db.type().canOpenByHand()) {
                return false;
            }
            return !(b instanceof FenceGateBlock);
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
