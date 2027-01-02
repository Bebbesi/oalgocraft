package com.oalgocraft.mind.companion.ai;

import com.oalgocraft.mind.api.MovementGoal;
import com.oalgocraft.mind.autonomy.PathNode;
import com.oalgocraft.mind.autonomy.PathNode.Action;
import com.oalgocraft.mind.autonomy.PathNode.BlockPos3;
import com.oalgocraft.mind.autonomy.Pathfinder3D;
import com.oalgocraft.mind.autonomy.Pathfinder3D.IncrementalSearch;
import com.oalgocraft.mind.autonomy.Pathfinder3D.PlanOptions;
import com.oalgocraft.mind.autonomy.Pathfinder3D.PlanResult;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.ai.navigation.GroundPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.TrapDoorBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Half;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.pathfinder.PathType;
import net.minecraft.world.phys.Vec3;

/**
 * Smart 3D navigation, fluid avoidance, foliage clearing, long-distance time-sliced 3D A*
 * ({@code <= 1.5 ms/tick}), door/trapdoor/ladder/water/slab/Create-belt traversal, and
 * multi-tier stuck/oscillation recovery controller for {@link OalgoCompanionEntity}.
 *
 * <p>Server-safe: zero client imports. Pure-Java decision helpers ({@link #distanceSq3D},
 * {@link #shouldTeleportFollow}, {@link #computeSteppedWaypoint}, {@link #evaluateStuckRecovery},
 * {@link #isTargetChanged}, {@link #isOscillatingInBox}, {@link #scoreDryBankCandidate}) are
 * directly unit-testable without booting Minecraft.
 */
public final class CompanionPathNavigator {
    public static final double DEFAULT_MOVE_SPEED = 1.15;
    public static final double DEFAULT_TELEPORT_DISTANCE = 48.0;
    public static final double LONG_DISTANCE_STEP_THRESHOLD = 14.0;
    public static final double INTERMEDIATE_STEP_DISTANCE = 11.0;

    public static final int STUCK_TIER1_TICKS = 15;
    public static final int STUCK_TIER2_TICKS = 32;
    public static final int STUCK_TIER3_TICKS = 55;
    public static final int STUCK_CYCLE_LIMIT_TICKS = 85;
    public static final int MAX_RECOVERY_CYCLES = 3;

    private static final int REPATH_NORMAL_TICKS = 40;
    private static final int REPATH_RETRY_TICKS = 14;
    private static final int DOOR_TOGGLE_COOLDOWN_TICKS = 12;
    private static final int PATH3D_MAX_EXPANSIONS = 6000;
    private static final int PATH3D_RETRY_COOLDOWN_TICKS = 40;
    private static final int OSC_WINDOW = 20;
    private static final double OSC_MAX_SPAN = 0.72;
    private static final double OSC_MIN_TRAVEL = 0.55;
    private static final double[] FLANK_ANGLES_DEG = {0.0, 35.0, -35.0, 70.0, -70.0, 110.0, -110.0};

    private static final int[][] LANDING_OFFSETS = {
            {2, 0}, {-2, 0}, {0, 2}, {0, -2},
            {2, 2}, {-2, 2}, {2, -2}, {-2, -2},
            {1, 0}, {-1, 0}, {0, 1}, {0, -1},
            {3, 0}, {-3, 0}, {0, 3}, {0, -3},
            {4, 0}, {-4, 0}, {0, 4}, {0, -4}
    };
    private static final int[][] SNAP_LATERAL = {
            {1, 0}, {-1, 0}, {0, 1}, {0, -1},
            {2, 0}, {-2, 0}, {0, 2}, {0, -2}
    };

    private static final ThreadLocal<BlockPos.MutableBlockPos> PROBE_CURSOR =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);
    private static final ThreadLocal<BlockPos.MutableBlockPos> AUX_CURSOR =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);
    private static final ConcurrentHashMap<Block, Boolean> BELT_CACHE = new ConcurrentHashMap<>(64);
    private static final int MAX_BELT_CACHE_SIZE = 16_384;

    private static final ConcurrentHashMap<UUID, NavState> STATES = new ConcurrentHashMap<>();

    public enum NavResult {
        ARRIVED,
        MOVING,
        TELEPORTED,
        STUCK_RECOVERED,
        FAILED
    }

    /**
     * Pure-Java recovery tier classification emitted by {@link #evaluateStuckRecovery}.
     */
    public enum RecoveryAction {
        NONE,
        JUMP_AND_CLEAR_FOLIAGE,
        STRAFE_AND_REPATH,
        FLANK_WAYPOINT,
        NEXT_CYCLE_FLANK,
        GIVE_UP
    }

    private static final class NavState {
        double lastX;
        double lastY;
        double lastZ;
        double targetX;
        double targetY;
        double targetZ;
        int stuckTicks;
        int recoveryCycles;
        int flankIndex;
        int repathCooldown;
        boolean initialized;
        boolean hasTarget;
        boolean configured;

        // Anti-flap door/trapdoor guard
        long lastDoorPosLong = Long.MIN_VALUE;
        int doorCooldownTicks;

        // Belt hop guard
        int beltHopCooldown;

        // Oscillation detection ring buffer (zero per-tick allocation)
        final double[] histX = new double[OSC_WINDOW];
        final double[] histY = new double[OSC_WINDOW];
        final double[] histZ = new double[OSC_WINDOW];
        int histCursor;
        int histCount;

        // Time-sliced <= 1.5 ms/tick Pathfinder3D incremental plan
        IncrementalSearch activeSearch;
        List<PathNode> plannedPath = List.of();
        int plannedIndex;
        int path3dCooldown;

        void resetForNewTarget(double tx, double ty, double tz) {
            this.targetX = tx;
            this.targetY = ty;
            this.targetZ = tz;
            this.hasTarget = true;
            this.stuckTicks = 0;
            this.recoveryCycles = 0;
            this.flankIndex = 0;
            this.repathCooldown = 0;
            this.histCursor = 0;
            this.histCount = 0;
            clearPlannedPath();
        }

        void clearPlannedPath() {
            if (activeSearch != null) {
                activeSearch.release();
                activeSearch = null;
            }
            plannedPath = List.of();
            plannedIndex = 0;
        }
    }

    private CompanionPathNavigator() {
    }

    /**
     * Configures vanilla {@link PathNavigation} and fluid/hazard {@link PathType} maluses so the
     * companion avoids walking straight into deep water, modded fluids, fire, lava, or cacti.
     */
    public static void configure(OalgoCompanionEntity companion) {
        if (companion == null) {
            return;
        }
        PathNavigation nav = companion.getNavigation();
        nav.setCanFloat(true);
        nav.setCanOpenDoors(true);
        if (nav instanceof GroundPathNavigation ground) {
            ground.setCanWalkOverFences(false);
        }
        companion.setPathfindingMalus(PathType.LAVA, -1.0F);
        companion.setPathfindingMalus(PathType.FIRE, -1.0F);
        companion.setPathfindingMalus(PathType.FIRE_IN_NEIGHBOR, 16.0F);
        companion.setPathfindingMalus(PathType.WATER, 12.0F);
        companion.setPathfindingMalus(PathType.WATER_BORDER, 4.0F);
        companion.setPathfindingMalus(PathType.DAMAGING, -1.0F);
        companion.setPathfindingMalus(PathType.DAMAGING_IN_NEIGHBOR, 8.0F);
        companion.setPathfindingMalus(PathType.POWDER_SNOW, 16.0F);
        companion.setPathfindingMalus(PathType.ON_TOP_OF_POWDER_SNOW, 16.0F);
    }

    public static void clearState(UUID companionId) {
        if (companionId != null) {
            NavState removed = STATES.remove(companionId);
            if (removed != null) {
                removed.clearPlannedPath();
            }
        }
    }

    public static void clearAllStates() {
        if (STATES.isEmpty()) {
            return;
        }
        for (NavState state : STATES.values()) {
            if (state != null) {
                state.clearPlannedPath();
            }
        }
        STATES.clear();
    }

    public static void stop(OalgoCompanionEntity companion) {
        if (companion == null) {
            return;
        }
        companion.getNavigation().stop();
        clearState(companion.getUUID());
    }

    public static NavResult moveTo(OalgoCompanionEntity companion, BlockPos target, double speed) {
        if (target == null) {
            return NavResult.FAILED;
        }
        return moveTo(companion, target.getX() + 0.5, target.getY(), target.getZ() + 0.5, speed, 1.8);
    }

    public static NavResult moveTo(OalgoCompanionEntity companion, double x, double y, double z, double speed) {
        return moveTo(companion, x, y, z, speed, 1.8);
    }

    public static NavResult moveTo(
            OalgoCompanionEntity companion,
            double x,
            double y,
            double z,
            double speed,
            double arrivalRadius
    ) {
        if (companion == null || companion.isRemoved() || !companion.isAlive()) {
            return NavResult.FAILED;
        }
        double cx = companion.getX();
        double cy = companion.getY();
        double cz = companion.getZ();
        double distSq = distanceSq3D(cx, cy, cz, x, y, z);
        if (distSq <= arrivalRadius * arrivalRadius) {
            stop(companion);
            return NavResult.ARRIVED;
        }

        NavState state = STATES.computeIfAbsent(companion.getUUID(), id -> new NavState());
        if (!state.configured) {
            configure(companion);
            state.configured = true;
        }
        if (state.doorCooldownTicks > 0) {
            state.doorCooldownTicks--;
        }
        if (state.beltHopCooldown > 0) {
            state.beltHopCooldown--;
        }
        if (state.path3dCooldown > 0) {
            state.path3dCooldown--;
        }

        boolean targetChanged = !state.hasTarget
                || isTargetChanged(state.targetX, state.targetY, state.targetZ, x, y, z, 1.5);
        if (targetChanged) {
            state.resetForNewTarget(x, y, z);
        }

        double moveSpeed = speed > 0.0 ? speed : DEFAULT_MOVE_SPEED;
        openAdjacentDoorsAndTrapdoors(companion, state, x, y, z);

        // Immediate fluid, ladder, and Create conveyor belt traversal assists!
        boolean inFluid = isInAnyFluid(companion);
        assistFluidLadderAndBelt(companion, state, x, y, z, moveSpeed, inFluid);

        RecoveryAction recovery = updateStuckState(companion, state);

        if (recovery == RecoveryAction.GIVE_UP) {
            state.stuckTicks = 0;
            state.recoveryCycles = 0;
            state.clearPlannedPath();
            companion.getNavigation().recomputePath();
            return NavResult.FAILED;
        }

        boolean recovered = false;
        if (recovery == RecoveryAction.JUMP_AND_CLEAR_FOLIAGE) {
            companion.getJumpControl().jump();
            clearObstructingFoliage(companion, x, z);
            recovered = true;
        } else if (recovery == RecoveryAction.STRAFE_AND_REPATH) {
            companion.getJumpControl().jump();
            clearObstructingFoliage(companion, x, z);
            state.flankIndex = (state.flankIndex + 1) % FLANK_ANGLES_DEG.length;
            applySideStrafeNudge(companion, x, y, z, moveSpeed, state.flankIndex);
            state.repathCooldown = 0;
            startOrKeepIncremental3DPlan(companion, state, x, y, z, arrivalRadius);
            recovered = true;
        } else if (recovery == RecoveryAction.FLANK_WAYPOINT || recovery == RecoveryAction.NEXT_CYCLE_FLANK) {
            companion.getJumpControl().jump();
            clearObstructingFoliage(companion, x, z);
            state.flankIndex = (state.flankIndex + 1) % FLANK_ANGLES_DEG.length;
            state.repathCooldown = 0;
            state.clearPlannedPath();
            startOrKeepIncremental3DPlan(companion, state, x, y, z, arrivalRadius);
            recovered = true;
        }

        // Advance active <= 1.5 ms/tick incremental 3D A* search when running
        tickIncremental3DPlan(companion, state);

        if (state.repathCooldown > 0) {
            state.repathCooldown--;
        }

        // Follow planned 3D A* waypoints if we have an active 3D path
        if (!state.plannedPath.isEmpty() && followPlanned3DPath(companion, state, moveSpeed)) {
            return recovered ? NavResult.STUCK_RECOVERED : NavResult.MOVING;
        }

        PathNavigation nav = companion.getNavigation();
        boolean needsPath = targetChanged || nav.isDone() || state.repathCooldown <= 0 || recovered;
        if (needsPath) {
            double horizDist = Math.hypot(x - cx, z - cz);
            boolean started = false;

            // If submerged in fluid, steer cleanly toward best dry bank (progress-weighted for normal water,
            // nearest-emergency for lava or low air so we never bounce back onto the starting riverbank!).
            if (inFluid && companion.level() instanceof ServerLevel sl) {
                boolean urgentEscape = companion.isInLava() || companion.getAirSupply() <= 100;
                BlockPos dryBank = findBestDryBankToward(sl, companion.blockPosition(), x, z, 10, urgentEscape);
                if (dryBank != null) {
                    started = nav.moveTo(dryBank.getX() + 0.5, dryBank.getY(), dryBank.getZ() + 0.5,
                            Math.max(moveSpeed, 1.25));
                    if (!started) {
                        companion.getMoveControl().setWantedPosition(
                                dryBank.getX() + 0.5, dryBank.getY() + 0.5, dryBank.getZ() + 0.5,
                                Math.max(moveSpeed, 1.2));
                    }
                    state.repathCooldown = REPATH_RETRY_TICKS;
                    return recovered ? NavResult.STUCK_RECOVERED : NavResult.MOVING;
                }
            }

            // Try direct vanilla navigation first if not actively flanking and within direct range.
            if (state.flankIndex == 0 && horizDist <= LONG_DISTANCE_STEP_THRESHOLD + 6.0) {
                started = nav.moveTo(x, y, z, moveSpeed);
            }

            // Long-distance (>14 blocks) or blocked direct path -> launch <= 1.5 ms/tick 3D A* + stepped waypoint!
            if (!started) {
                if (horizDist > LONG_DISTANCE_STEP_THRESHOLD || state.flankIndex > 0) {
                    startOrKeepIncremental3DPlan(companion, state, x, y, z, arrivalRadius);
                }
                double angle = FLANK_ANGLES_DEG[state.flankIndex % FLANK_ANGLES_DEG.length];
                double stepDist = Math.min(INTERMEDIATE_STEP_DISTANCE, Math.max(3.5, horizDist * 0.75));
                double[] wp = computeSteppedWaypoint(cx, cy, cz, x, y, z, stepDist, angle);
                Vec3 dryWp = snapWaypointToDryGround(companion, wp[0], wp[1], wp[2]);
                if (dryWp != null) {
                    started = nav.moveTo(dryWp.x, dryWp.y, dryWp.z, moveSpeed);
                    if (!started && !isHazardAhead(companion, dryWp.x, dryWp.z)) {
                        companion.getMoveControl().setWantedPosition(dryWp.x, dryWp.y, dryWp.z, moveSpeed * 0.95);
                    }
                } else if (state.flankIndex == 0) {
                    started = nav.moveTo(x, y, z, moveSpeed);
                    if (!started && !isHazardAhead(companion, x, z)) {
                        companion.getMoveControl().setWantedPosition(x, y, z, moveSpeed * 0.9);
                    }
                }
                if (!started) {
                    state.flankIndex = (state.flankIndex + 1) % FLANK_ANGLES_DEG.length;
                }
            }

            state.repathCooldown = started ? REPATH_NORMAL_TICKS : REPATH_RETRY_TICKS;
        }

        return recovered ? NavResult.STUCK_RECOVERED : NavResult.MOVING;
    }

    private static void startOrKeepIncremental3DPlan(
            OalgoCompanionEntity companion,
            NavState state,
            double tx, double ty, double tz,
            double arrivalRadius
    ) {
        if (state.activeSearch != null || state.path3dCooldown > 0) {
            return;
        }
        if (!(companion.level() instanceof ServerLevel sl)) {
            return;
        }
        BlockPos start = companion.blockPosition();
        MovementGoal goal = new MovementGoal(
                tx, ty, tz, Math.max(0.75, Math.min(2.0, arrivalRadius)),
                false, false, false, true, true, 600
        );
        state.activeSearch = Pathfinder3D.beginIncremental(
                Pathfinder3D.fromLevel(sl),
                start.getX(), start.getY(), start.getZ(),
                goal,
                new PlanOptions(PATH3D_MAX_EXPANSIONS, true)
        );
        state.path3dCooldown = PATH3D_RETRY_COOLDOWN_TICKS;
    }

    private static void tickIncremental3DPlan(OalgoCompanionEntity companion, NavState state) {
        IncrementalSearch search = state.activeSearch;
        if (search == null) {
            return;
        }
        // Strictly <= 1.5 ms/tick budget so 80+ block paths never spike server TPS!
        if (search.step(Pathfinder3D.DEFAULT_TIME_SLICE_NANOS)) {
            PlanResult res = search.result();
            state.activeSearch = null;
            if (res != null && res.waypoints().size() > 1) {
                state.plannedPath = res.waypoints();
                state.plannedIndex = 1;
            }
        }
    }

    private static boolean followPlanned3DPath(
            OalgoCompanionEntity companion, NavState state, double moveSpeed) {
        List<PathNode> path = state.plannedPath;
        int idx = state.plannedIndex;
        double cx = companion.getX();
        double cy = companion.getY();
        double cz = companion.getZ();

        while (idx < path.size()) {
            PathNode wp = path.get(idx);
            double wx = wp.x() + 0.5;
            double wy = wp.y();
            double wz = wp.z() + 0.5;
            double horizSq = (wx - cx) * (wx - cx) + (wz - cz) * (wz - cz);
            double dy = Math.abs(cy - wy);
            if (horizSq < 0.72 * 0.72 && dy <= 1.25) {
                idx++;
                continue;
            }
            break;
        }
        state.plannedIndex = idx;
        if (idx >= path.size()) {
            state.plannedPath = List.of();
            state.plannedIndex = 0;
            return false;
        }

        PathNode wp = path.get(idx);
        // Open any explicit door/trapdoor recorded by Pathfinder3D for this step
        if (!wp.interactBlocks().isEmpty() && companion.level() instanceof ServerLevel sl) {
            for (BlockPos3 ip : wp.interactBlocks()) {
                tryOpenDoorOrTrapdoorAt(companion, state, sl, ip.x(), ip.y(), ip.z(), true);
            }
        }

        // Look ahead 1-3 smooth walkable waypoints so vanilla PathNavigation moves fluidly without jitter
        int targetIdx = idx;
        while (targetIdx + 1 < path.size() && targetIdx - idx < 4) {
            PathNode cur = path.get(targetIdx);
            PathNode next = path.get(targetIdx + 1);
            if ((cur.action() == Action.WALK || cur.action() == Action.SPRINT)
                    && (next.action() == Action.WALK || next.action() == Action.SPRINT)
                    && next.interactBlocks().isEmpty()
                    && !next.note().startsWith("belt")) {
                targetIdx++;
            } else {
                break;
            }
        }
        PathNode aimNode = path.get(targetIdx);
        double wx = aimNode.x() + 0.5;
        double wy = aimNode.y();
        double wz = aimNode.z() + 0.5;

        // If drifting far from current 3D waypoint (> 5.5 blocks), discard stale plan and fall back cleanly
        if (distanceSq3D(cx, cy, cz, wp.x() + 0.5, wp.y(), wp.z() + 0.5) > 30.25) {
            state.plannedPath = List.of();
            state.plannedIndex = 0;
            return false;
        }

        // Hop cleanly for jump/parkour/belt steps
        if ((wp.action() == Action.JUMP_UP || wp.action() == Action.PARKOUR
                || "belt".equals(wp.note()) || "belt_against".equals(wp.note()))
                && companion.onGround()) {
            companion.getJumpControl().jump();
        }

        PathNavigation nav = companion.getNavigation();
        if (state.repathCooldown <= 0 || nav.isDone()) {
            boolean started = nav.moveTo(wx, wy, wz, moveSpeed);
            if (!started && !isHazardAhead(companion, wx, wz)) {
                companion.getMoveControl().setWantedPosition(wx, wy, wz, moveSpeed);
            }
            state.repathCooldown = started ? 10 : 5;
        }
        return true;
    }

    public static NavResult moveToEntity(OalgoCompanionEntity companion, Entity target, double speed) {
        if (companion == null || target == null || !target.isAlive()) {
            return NavResult.FAILED;
        }
        return moveTo(companion, target.getX(), target.getY(), target.getZ(), speed, 2.2);
    }

    /**
     * Follow behavior with cross-dimension and distance-based teleport fallback ({@code > teleportDist}).
     */
    public static NavResult followEntity(
            OalgoCompanionEntity companion,
            Entity owner,
            double minDist,
            double maxDist,
            double teleportDist
    ) {
        if (companion == null || owner == null || !owner.isAlive()) {
            return NavResult.FAILED;
        }
        if (!(companion.level() instanceof ServerLevel compLevel) || !(owner.level() instanceof ServerLevel ownerLevel)) {
            return NavResult.FAILED;
        }

        boolean sameDim = compLevel.dimension().equals(ownerLevel.dimension());
        double dist = sameDim
                ? Math.sqrt(distanceSq3D(companion.getX(), companion.getY(), companion.getZ(),
                        owner.getX(), owner.getY(), owner.getZ()))
                : Double.MAX_VALUE;
        double safeTeleportDist = teleportDist > 0.0 ? teleportDist : DEFAULT_TELEPORT_DISTANCE;

        if (shouldTeleportFollow(dist, safeTeleportDist, sameDim)) {
            if (teleportNear(companion, ownerLevel, owner.blockPosition())) {
                clearState(companion.getUUID());
                return NavResult.TELEPORTED;
            }
            return NavResult.FAILED;
        }

        if (dist <= Math.max(1.5, minDist)) {
            stop(companion);
            companion.getLookControl().setLookAt(owner, 25.0F, 25.0F);
            return NavResult.ARRIVED;
        }
        if (dist <= Math.max(minDist, maxDist) && companion.getNavigation().isDone()) {
            return NavResult.ARRIVED;
        }

        double speed = dist > 10.0 ? 1.35 : DEFAULT_MOVE_SPEED;
        return moveTo(companion, owner.getX(), owner.getY(), owner.getZ(), speed, Math.max(2.0, minDist));
    }

    /**
     * Teleports the companion to a safe standing spot near {@code anchor} in {@code targetLevel}.
     */
    public static boolean teleportNear(OalgoCompanionEntity companion, ServerLevel targetLevel, BlockPos anchor) {
        if (companion == null || targetLevel == null || anchor == null) {
            return false;
        }
        CompanionManager mgr = CompanionManager.get(targetLevel.getServer());
        if (mgr == null) {
            return false;
        }
        Vec3 dest = findSafeLandingPos(targetLevel, anchor);
        boolean ok = mgr.teleport(companion, targetLevel, dest);
        if (ok) {
            companion.getNavigation().stop();
            companion.resetFallDistance();
            clearState(companion.getUUID());
        }
        return ok;
    }

    /**
     * Finds the closest dry, solid, 2-block-tall stand position within {@code maxReach} of
     * {@code target} using zero-alloc mutable probes.
     */
    public static BlockPos findBestStandPosNear(
            ServerLevel level,
            BlockPos target,
            BlockPos fromPos,
            double maxReach
    ) {
        if (level == null || target == null) {
            return target;
        }
        int r = Math.max(1, Math.min(4, (int) Math.floor(maxReach)));
        double maxReachSq = maxReach * maxReach;
        int tx = target.getX();
        int ty = target.getY();
        int tz = target.getZ();
        BlockPos ref = fromPos != null ? fromPos : target;
        int rx = ref.getX();
        int ry = ref.getY();
        int rz = ref.getZ();

        int bestX = 0, bestY = 0, bestZ = 0;
        boolean found = false;
        double bestScore = Double.MAX_VALUE;
        BlockPos.MutableBlockPos cursor = PROBE_CURSOR.get();

        for (int dx = -r; dx <= r; dx++) {
            int cx = tx + dx;
            for (int dz = -r; dz <= r; dz++) {
                int cz = tz + dz;
                for (int dy = -4; dy <= 2; dy++) {
                    if (dx == 0 && dy == 0 && dz == 0) {
                        continue;
                    }
                    int cy = ty + dy;
                    double eyeDistSq = distanceSq3D(
                            cx + 0.5, cy + OalgoCompanionEntity.EYE_HEIGHT, cz + 0.5,
                            tx + 0.5, ty + 0.5, tz + 0.5);
                    if (eyeDistSq > maxReachSq) {
                        continue;
                    }
                    cursor.set(cx, cy, cz);
                    if (!isSafeStandPos(level, cursor)) {
                        continue;
                    }
                    double dRefSq = distanceSq3D(cx, cy, cz, rx, ry, rz);
                    double score = dRefSq + eyeDistSq * 0.15;
                    if (score < bestScore) {
                        bestScore = score;
                        bestX = cx;
                        bestY = cy;
                        bestZ = cz;
                        found = true;
                    }
                }
            }
        }
        return found ? new BlockPos(bestX, bestY, bestZ) : null;
    }

    /**
     * Finds the nearest dry solid standing block within {@code maxRadius} for emergency fluid/lava escape.
     */
    public static BlockPos findNearestDryBank(ServerLevel level, BlockPos origin, int maxRadius) {
        if (level == null || origin == null) {
            return null;
        }
        return findBestDryBankToward(level, origin, origin.getX() + 0.5, origin.getZ() + 0.5, maxRadius, true);
    }

    private static BlockPos findBestDryBankToward(
            ServerLevel level,
            BlockPos origin,
            double targetX,
            double targetZ,
            int maxRadius,
            boolean urgentEscape
    ) {
        if (level == null || origin == null) {
            return null;
        }
        int r = Math.max(2, Math.min(16, maxRadius));
        int ox = origin.getX();
        int oy = origin.getY();
        int oz = origin.getZ();
        int bestX = 0, bestY = 0, bestZ = 0;
        boolean found = false;
        double bestScore = Double.MAX_VALUE;
        BlockPos.MutableBlockPos cursor = PROBE_CURSOR.get();

        for (int radius = 1; radius <= r; radius++) {
            for (int dx = -radius; dx <= radius; dx++) {
                for (int dz = -radius; dz <= radius; dz++) {
                    if (Math.abs(dx) != radius && Math.abs(dz) != radius) {
                        continue;
                    }
                    int cx = ox + dx;
                    int cz = oz + dz;
                    for (int dy = 3; dy >= -2; dy--) {
                        int cy = oy + dy;
                        cursor.set(cx, cy, cz);
                        if (isSafeStandPos(level, cursor)) {
                            double score = scoreDryBankCandidate(
                                    ox + 0.5, oz + 0.5, cx + 0.5, cz + 0.5, targetX, targetZ, urgentEscape)
                                    + (dy * dy) * 0.25;
                            if (score < bestScore) {
                                bestScore = score;
                                bestX = cx;
                                bestY = cy;
                                bestZ = cz;
                                found = true;
                            }
                            break;
                        }
                    }
                }
            }
            if (found && (urgentEscape || radius >= 4)) {
                return new BlockPos(bestX, bestY, bestZ);
            }
        }
        return found ? new BlockPos(bestX, bestY, bestZ) : null;
    }

    /**
     * Finds a safe 2-block-tall dry open spot with solid ground underneath near {@code anchor}.
     */
    public static Vec3 findSafeLandingPos(ServerLevel level, BlockPos anchor) {
        int ax = anchor.getX();
        int ay = anchor.getY();
        int az = anchor.getZ();
        BlockPos.MutableBlockPos cursor = PROBE_CURSOR.get();
        for (int[] off : LANDING_OFFSETS) {
            for (int dy = 3; dy >= -3; dy--) {
                cursor.set(ax + off[0], ay + dy, az + off[1]);
                if (isSafeStandPos(level, cursor)) {
                    return new Vec3(cursor.getX() + 0.5, cursor.getY(), cursor.getZ() + 0.5);
                }
            }
        }
        BlockPos bank = findNearestDryBank(level, anchor, 8);
        if (bank != null) {
            return new Vec3(bank.getX() + 0.5, bank.getY(), bank.getZ() + 0.5);
        }
        return new Vec3(ax + 0.5, ay, az + 0.5);
    }

    /**
     * Returns {@code true} if {@code companion} is currently touching water, lava, or ANY modded fluid.
     */
    public static boolean isInAnyFluid(OalgoCompanionEntity companion) {
        if (companion == null) {
            return false;
        }
        if (companion.isInWater() || companion.isUnderWater() || companion.isInLava()) {
            return true;
        }
        if (companion.level() instanceof ServerLevel level) {
            BlockPos.MutableBlockPos p = AUX_CURSOR.get().set(
                    companion.getBlockX(), companion.getBlockY(), companion.getBlockZ());
            if (level.isLoaded(p)) {
                if (!level.getFluidState(p).isEmpty()) {
                    return true;
                }
                p.setY(p.getY() + 1);
                if (level.isLoaded(p) && !level.getFluidState(p).isEmpty()) {
                    return true;
                }
            }
        }
        return false;
    }

    public static boolean isSafeStandPos(ServerLevel level, BlockPos feet) {
        if (level == null || feet == null || !level.isLoaded(feet)) {
            return false;
        }
        int x = feet.getX();
        int y = feet.getY();
        int z = feet.getZ();
        BlockPos.MutableBlockPos aux = AUX_CURSOR.get();

        aux.set(x, y - 1, z);
        BlockState below = level.getBlockState(aux);
        if (below.getCollisionShape(level, aux).isEmpty() || !below.getFluidState().isEmpty()) {
            return false;
        }
        if (below.is(Blocks.MAGMA_BLOCK) || below.is(Blocks.CAMPFIRE) || below.is(Blocks.SOUL_CAMPFIRE)
                || below.is(Blocks.CACTUS)) {
            return false;
        }

        aux.set(x, y, z);
        BlockState body = level.getBlockState(aux);
        if (isHazardBlock(body) || !body.getFluidState().isEmpty()
                || !body.getCollisionShape(level, aux).isEmpty()) {
            return false;
        }

        aux.set(x, y + 1, z);
        BlockState head = level.getBlockState(aux);
        if (isHazardBlock(head) || !head.getFluidState().isEmpty()
                || !head.getCollisionShape(level, aux).isEmpty()) {
            return false;
        }
        return true;
    }

    private static boolean isHazardBlock(BlockState state) {
        if (state == null) {
            return false;
        }
        if (!state.getFluidState().isEmpty()) {
            return true;
        }
        return state.is(Blocks.FIRE) || state.is(Blocks.SOUL_FIRE) || state.is(Blocks.SWEET_BERRY_BUSH)
                || state.is(Blocks.WITHER_ROSE) || state.is(Blocks.CACTUS) || state.is(Blocks.POWDER_SNOW)
                || state.is(Blocks.MAGMA_BLOCK);
    }

    private static boolean isConveyorBeltState(BlockState state) {
        if (state == null || state.isAir()) {
            return false;
        }
        Block block = state.getBlock();
        Boolean cached = BELT_CACHE.get(block);
        if (cached != null) {
            return cached;
        }
        Identifier key = BuiltInRegistries.BLOCK.getKey(block);
        boolean isBelt = key != null && Pathfinder3D.isConveyorBeltBlockId(key.getNamespace(), key.getPath());
        if (BELT_CACHE.size() < MAX_BELT_CACHE_SIZE) {
            BELT_CACHE.putIfAbsent(block, isBelt);
        }
        return isBelt;
    }

    private static Vec3 snapWaypointToDryGround(OalgoCompanionEntity companion, double wx, double wy, double wz) {
        if (!(companion.level() instanceof ServerLevel level)) {
            return new Vec3(wx, wy, wz);
        }
        int px = (int) Math.floor(wx);
        int py = (int) Math.floor(wy);
        int pz = (int) Math.floor(wz);
        BlockPos.MutableBlockPos cursor = PROBE_CURSOR.get().set(px, py, pz);
        if (!level.isLoaded(cursor)) {
            return null;
        }
        for (int dy = 3; dy >= -4; dy--) {
            cursor.set(px, py + dy, pz);
            if (isSafeStandPos(level, cursor)) {
                return new Vec3(px + 0.5, py + dy, pz + 0.5);
            }
        }
        for (int[] o : SNAP_LATERAL) {
            int cx = px + o[0];
            int cz = pz + o[1];
            for (int dy = 2; dy >= -3; dy--) {
                cursor.set(cx, py + dy, cz);
                if (isSafeStandPos(level, cursor)) {
                    return new Vec3(cx + 0.5, py + dy, cz + 0.5);
                }
            }
        }
        return null;
    }

    private static boolean isHazardAhead(OalgoCompanionEntity companion, double targetX, double targetZ) {
        if (!(companion.level() instanceof ServerLevel level)) {
            return false;
        }
        double dx = targetX - companion.getX();
        double dz = targetZ - companion.getZ();
        double horizLen = Math.hypot(dx, dz);
        if (horizLen < 0.1) {
            return false;
        }
        double nx = dx / horizLen;
        double nz = dz / horizLen;
        int ax = (int) Math.floor(companion.getX() + nx * 1.1);
        int ay = (int) Math.floor(companion.getY());
        int az = (int) Math.floor(companion.getZ() + nz * 1.1);
        BlockPos.MutableBlockPos cursor = PROBE_CURSOR.get().set(ax, ay, az);
        if (!level.isLoaded(cursor)) {
            return false;
        }
        BlockState feet = level.getBlockState(cursor);
        cursor.setY(ay - 1);
        BlockState below = level.getBlockState(cursor);
        if (isHazardBlock(feet) || isLavaFluid(below.getFluidState()) || below.is(Blocks.MAGMA_BLOCK)) {
            return true;
        }
        if (!below.getFluidState().isEmpty()) {
            cursor.setY(ay - 2);
            if (!level.getFluidState(cursor).isEmpty()) {
                return true;
            }
        }
        return false;
    }

    private static boolean isLavaFluid(FluidState fs) {
        return fs != null && !fs.isEmpty()
                && (fs.is(FluidTags.LAVA) || fs.getType() == Fluids.LAVA);
    }

    private static void openAdjacentDoorsAndTrapdoors(
            OalgoCompanionEntity companion, NavState state, double tx, double ty, double tz) {
        if (!(companion.level() instanceof ServerLevel level)) {
            return;
        }
        double dx = tx - companion.getX();
        double dy = ty - companion.getY();
        double dz = tz - companion.getZ();
        Direction facing = Direction.getApproximateNearest(dx, 0.0, dz);
        int bx = companion.getBlockX();
        int by = companion.getBlockY();
        int bz = companion.getBlockZ();
        int fx = bx + facing.getStepX();
        int fz = bz + facing.getStepZ();

        // Check current feet, ahead feet, ahead head (doors/gates + head trapdoors)
        tryOpenDoorOrTrapdoorAt(companion, state, level, bx, by, bz, false);
        tryOpenDoorOrTrapdoorAt(companion, state, level, fx, by, fz, false);
        tryOpenDoorOrTrapdoorAt(companion, state, level, fx, by + 1, fz, true);

        // When climbing up or down a ladder shaft, open capping trapdoor hatches cleanly
        if (companion.onClimbable() || Math.abs(dy) > 0.75) {
            if (dy > 0.5) {
                tryOpenDoorOrTrapdoorAt(companion, state, level, bx, by + 1, bz, true);
                tryOpenDoorOrTrapdoorAt(companion, state, level, bx, by + 2, bz, true);
            } else if (dy < -0.5) {
                // Only open a floor trapdoor below if there is a climbable directly beneath it
                BlockPos.MutableBlockPos below2 = AUX_CURSOR.get().set(bx, by - 2, bz);
                if (level.isLoaded(below2) && level.getBlockState(below2).is(BlockTags.CLIMBABLE)) {
                    tryOpenDoorOrTrapdoorAt(companion, state, level, bx, by - 1, bz, true);
                }
            }
        }
    }

    private static void tryOpenDoorOrTrapdoorAt(
            OalgoCompanionEntity companion,
            NavState state,
            ServerLevel level,
            int x, int y, int z,
            boolean allowTrapdoor
    ) {
        long posLong = BlockPos.asLong(x, y, z);
        if (state.doorCooldownTicks > 0 && state.lastDoorPosLong == posLong) {
            return;
        }
        BlockPos.MutableBlockPos cursor = PROBE_CURSOR.get().set(x, y, z);
        if (!level.isLoaded(cursor)) {
            return;
        }
        BlockState blockState = level.getBlockState(cursor);
        Block block = blockState.getBlock();
        if (DoorBlock.isWoodenDoor(blockState) && block instanceof DoorBlock door && !door.isOpen(blockState)) {
            door.setOpen(companion, level, blockState, cursor.immutable(), true);
            state.lastDoorPosLong = posLong;
            state.doorCooldownTicks = DOOR_TOGGLE_COOLDOWN_TICKS;
        } else if (block instanceof FenceGateBlock && blockState.hasProperty(FenceGateBlock.OPEN)
                && !Boolean.TRUE.equals(blockState.getValue(FenceGateBlock.OPEN))) {
            level.setBlock(cursor.immutable(), blockState.setValue(FenceGateBlock.OPEN, true), Block.UPDATE_ALL);
            state.lastDoorPosLong = posLong;
            state.doorCooldownTicks = DOOR_TOGGLE_COOLDOWN_TICKS;
        } else if (allowTrapdoor && block instanceof TrapDoorBlock && !blockState.is(Blocks.IRON_TRAPDOOR)
                && blockState.hasProperty(TrapDoorBlock.OPEN)
                && !Boolean.TRUE.equals(blockState.getValue(TrapDoorBlock.OPEN))) {
            // Never open a bottom floor trapdoor sitting over an unsafe non-climbable void drop
            if (blockState.hasProperty(TrapDoorBlock.HALF) && blockState.getValue(TrapDoorBlock.HALF) == Half.BOTTOM) {
                BlockPos.MutableBlockPos under = AUX_CURSOR.get().set(x, y - 1, z);
                if (level.isLoaded(under)) {
                    BlockState underState = level.getBlockState(under);
                    if (underState.getCollisionShape(level, under).isEmpty()
                            && !underState.is(BlockTags.CLIMBABLE)) {
                        return;
                    }
                }
            }
            level.setBlock(cursor.immutable(), blockState.setValue(TrapDoorBlock.OPEN, true), Block.UPDATE_ALL);
            state.lastDoorPosLong = posLong;
            state.doorCooldownTicks = DOOR_TOGGLE_COOLDOWN_TICKS;
        }
    }

    /**
     * Gently clears fragile non-solid foliage (tall grass, ferns, flowers, vines, snow layers)
     * directly blocking movement when stuck recovery triggers. Never breaks player-built solid blocks.
     */
    private static void clearObstructingFoliage(OalgoCompanionEntity companion, double tx, double tz) {
        if (!(companion.level() instanceof ServerLevel level)) {
            return;
        }
        Direction facing = Direction.getApproximateNearest(tx - companion.getX(), 0.0, tz - companion.getZ());
        int bx = companion.getBlockX();
        int by = companion.getBlockY();
        int bz = companion.getBlockZ();
        int fx = bx + facing.getStepX();
        int fz = bz + facing.getStepZ();

        clearFoliageIfFragile(companion, level, bx, by, bz);
        clearFoliageIfFragile(companion, level, bx, by + 1, bz);
        clearFoliageIfFragile(companion, level, fx, by, fz);
        clearFoliageIfFragile(companion, level, fx, by + 1, fz);
    }

    private static void clearFoliageIfFragile(
            OalgoCompanionEntity companion, ServerLevel level, int x, int y, int z) {
        BlockPos.MutableBlockPos pos = PROBE_CURSOR.get().set(x, y, z);
        if (!level.isLoaded(pos)) {
            return;
        }
        BlockState st = level.getBlockState(pos);
        if (st.isAir() || !st.getFluidState().isEmpty()) {
            return;
        }
        boolean fragileFoliage = (st.canBeReplaced() && st.getCollisionShape(level, pos).isEmpty())
                || st.is(BlockTags.FLOWERS)
                || st.is(Blocks.VINE)
                || st.is(Blocks.COBWEB)
                || st.is(Blocks.SHORT_GRASS)
                || st.is(Blocks.TALL_GRASS)
                || st.is(Blocks.FERN)
                || st.is(Blocks.LARGE_FERN);
        if (fragileFoliage) {
            level.destroyBlock(pos.immutable(), true, companion);
        }
    }

    private static void applySideStrafeNudge(
            OalgoCompanionEntity companion,
            double tx, double ty, double tz,
            double speed,
            int flankIndex
    ) {
        double angle = FLANK_ANGLES_DEG[flankIndex % FLANK_ANGLES_DEG.length];
        double[] wp = computeSteppedWaypoint(
                companion.getX(), companion.getY(), companion.getZ(),
                tx, ty, tz, 3.0, angle);
        if (!isHazardAhead(companion, wp[0], wp[2])) {
            companion.getMoveControl().setWantedPosition(wp[0], wp[1], wp[2], Math.max(1.0, speed));
        }
    }

    private static void assistFluidLadderAndBelt(
            OalgoCompanionEntity companion,
            NavState state,
            double targetX, double targetY, double targetZ,
            double speed,
            boolean inFluid
    ) {
        if (inFluid) {
            companion.getJumpControl().jump();
            Vec3 v = companion.getDeltaMovement();
            double minUp = (companion.isUnderWater() || companion.isInLava() || targetY > companion.getY() + 0.2)
                    ? 0.14
                    : 0.09;
            if (v.y < minUp) {
                companion.setDeltaMovement(v.x, minUp, v.z);
            }
            return;
        }

        // Smooth ladder / vine / scaffolding climbing assist without jumping sideways off the shaft
        if (companion.onClimbable()) {
            Vec3 v = companion.getDeltaMovement();
            double dy = targetY - companion.getY();
            if (dy > 0.35) {
                if (v.y < 0.18) {
                    companion.setDeltaMovement(v.x * 0.6, 0.18, v.z * 0.6);
                }
            } else if (dy < -0.5) {
                if (v.y > -0.12) {
                    companion.setDeltaMovement(v.x * 0.6, -0.12, v.z * 0.6);
                }
            }
            return;
        }

        // Create conveyor belt hop-escape: jumping breaks belt surface friction so Azy never gets dragged backward
        if (companion.onGround() && companion.level() instanceof ServerLevel sl) {
            BlockPos.MutableBlockPos below = AUX_CURSOR.get().set(
                    companion.getBlockX(), companion.getBlockY() - 1, companion.getBlockZ());
            if (sl.isLoaded(below) && isConveyorBeltState(sl.getBlockState(below))) {
                if (state.beltHopCooldown <= 0) {
                    companion.getJumpControl().jump();
                    double dx = targetX - companion.getX();
                    double dz = targetZ - companion.getZ();
                    double horiz = Math.hypot(dx, dz);
                    if (horiz > 0.2) {
                        double push = Math.min(0.24, 0.16 * Math.max(1.0, speed));
                        Vec3 v = companion.getDeltaMovement();
                        companion.setDeltaMovement(
                                v.x + (dx / horiz) * push,
                                Math.max(v.y, 0.36),
                                v.z + (dz / horiz) * push);
                    }
                    state.beltHopCooldown = 8;
                }
                return;
            }
        }

        if (companion.horizontalCollision && companion.onGround()) {
            companion.getJumpControl().jump();
        }
    }

    private static RecoveryAction updateStuckState(OalgoCompanionEntity companion, NavState state) {
        double cx = companion.getX();
        double cy = companion.getY();
        double cz = companion.getZ();

        // Record position into fixed-size oscillation ring buffer (0 allocations)
        state.histX[state.histCursor] = cx;
        state.histY[state.histCursor] = cy;
        state.histZ[state.histCursor] = cz;
        int oldestIdx = state.histCount < OSC_WINDOW ? 0 : (state.histCursor + 1) % OSC_WINDOW;
        state.histCursor = (state.histCursor + 1) % OSC_WINDOW;
        if (state.histCount < OSC_WINDOW) {
            state.histCount++;
        }

        if (!state.initialized) {
            state.lastX = cx;
            state.lastY = cy;
            state.lastZ = cz;
            state.initialized = true;
            state.stuckTicks = 0;
            return RecoveryAction.NONE;
        }

        boolean oscillating = state.histCount >= OSC_WINDOW
                && isOscillatingInBox(state.histX, state.histY, state.histZ, OSC_WINDOW, oldestIdx,
                        OSC_MAX_SPAN, OSC_MIN_TRAVEL);
        double movedSq = distanceSq3D(cx, cy, cz, state.lastX, state.lastY, state.lastZ);
        if (movedSq > 0.04 && !oscillating) {
            state.lastX = cx;
            state.lastY = cy;
            state.lastZ = cz;
            state.stuckTicks = 0;
            if (state.recoveryCycles > 0 && movedSq > 0.36) {
                state.recoveryCycles = 0;
                state.flankIndex = 0;
            }
            return RecoveryAction.NONE;
        }

        state.stuckTicks++;
        RecoveryAction action = evaluateStuckRecovery(state.stuckTicks, state.recoveryCycles);
        if (action == RecoveryAction.NEXT_CYCLE_FLANK) {
            state.stuckTicks = 0;
            state.recoveryCycles++;
        }
        return action;
    }

    // ---- Pure-Java unit-testable helpers ----

    public static double distanceSq3D(double x1, double y1, double z1, double x2, double y2, double z2) {
        double dx = x1 - x2;
        double dy = y1 - y2;
        double dz = z1 - z2;
        return dx * dx + dy * dy + dz * dz;
    }

    public static boolean shouldTeleportFollow(double distance, double teleportThreshold, boolean sameDimension) {
        if (!sameDimension) {
            return true;
        }
        return Double.isFinite(distance) && distance > Math.max(8.0, teleportThreshold);
    }

    public static boolean isTargetChanged(
            double prevX, double prevY, double prevZ,
            double nextX, double nextY, double nextZ,
            double threshold
    ) {
        double r = Math.max(0.25, threshold);
        return distanceSq3D(prevX, prevY, prevZ, nextX, nextY, nextZ) > r * r;
    }

    /**
     * Detects ping-pong oscillation stuck loops (e.g. belt drag, door flaps, slab lips, riverbank bounce)
     * where an entity moves back and forth inside a tight bounding box without real net displacement.
     */
    public static boolean isOscillatingInBox(
            double[] xs, double[] ys, double[] zs, int count, double maxSpan, double minTravel) {
        return isOscillatingInBox(xs, ys, zs, count, 0, maxSpan, minTravel);
    }

    public static boolean isOscillatingInBox(
            double[] xs, double[] ys, double[] zs, int count, int oldestIndex, double maxSpan, double minTravel) {
        if (xs == null || ys == null || zs == null || count < 4) {
            return false;
        }
        int n = Math.min(count, Math.min(xs.length, Math.min(ys.length, zs.length)));
        int start = Math.floorMod(oldestIndex, n);
        double minX = xs[start], maxX = xs[start];
        double minY = ys[start], maxY = ys[start];
        double minZ = zs[start], maxZ = zs[start];
        double travel = 0.0;
        int prev = start;
        for (int k = 1; k < n; k++) {
            int i = (start + k) % n;
            double x = xs[i], y = ys[i], z = zs[i];
            if (x < minX) minX = x;
            if (x > maxX) maxX = x;
            if (y < minY) minY = y;
            if (y > maxY) maxY = y;
            if (z < minZ) minZ = z;
            if (z > maxZ) maxZ = z;
            travel += Math.sqrt(distanceSq3D(xs[prev], ys[prev], zs[prev], x, y, z));
            prev = i;
        }
        return (maxX - minX) <= maxSpan
                && (maxY - minY) <= maxSpan
                && (maxZ - minZ) <= maxSpan
                && travel >= minTravel;
    }

    /**
     * Scores a candidate dry-bank landing spot when exiting water/fluid (lower is better).
     * When {@code urgentEscape} is true (lava or low air), prioritizes absolute shortest distance;
     * otherwise balances distance to bank with forward progress toward the navigation target to prevent
     * riverbank bounce loops.
     */
    public static double scoreDryBankCandidate(
            double originX, double originZ,
            double bankX, double bankZ,
            double targetX, double targetZ,
            boolean urgentEscape
    ) {
        double distFromOriginSq = (bankX - originX) * (bankX - originX) + (bankZ - originZ) * (bankZ - originZ);
        if (urgentEscape) {
            return distFromOriginSq;
        }
        double distFromOrigin = Math.sqrt(distFromOriginSq);
        double distToTarget = Math.hypot(targetX - bankX, targetZ - bankZ);
        return distFromOrigin * 1.15 + distToTarget * 0.85;
    }

    /**
     * Pure-Java multi-tier stuck recovery state machine. Ensures navigation tries foliage clearing,
     * strafing, and flanking waypoints across {@link #MAX_RECOVERY_CYCLES} cycles before giving up.
     */
    public static RecoveryAction evaluateStuckRecovery(int stuckTicks, int recoveryCycles) {
        if (stuckTicks < STUCK_TIER1_TICKS) {
            return RecoveryAction.NONE;
        }
        if (stuckTicks == STUCK_TIER1_TICKS) {
            return RecoveryAction.JUMP_AND_CLEAR_FOLIAGE;
        }
        if (stuckTicks == STUCK_TIER2_TICKS) {
            return RecoveryAction.STRAFE_AND_REPATH;
        }
        if (stuckTicks == STUCK_TIER3_TICKS) {
            return RecoveryAction.FLANK_WAYPOINT;
        }
        if (stuckTicks >= STUCK_CYCLE_LIMIT_TICKS) {
            return recoveryCycles + 1 >= MAX_RECOVERY_CYCLES
                    ? RecoveryAction.GIVE_UP
                    : RecoveryAction.NEXT_CYCLE_FLANK;
        }
        return RecoveryAction.NONE;
    }

    /**
     * Projects an intermediate waypoint {@code stepDist} blocks along the direction from
     * {@code (cx, cy, cz)} toward {@code (tx, ty, tz)}, rotated horizontally by {@code angleOffsetDeg}.
     */
    public static double[] computeSteppedWaypoint(
            double cx, double cy, double cz,
            double tx, double ty, double tz,
            double stepDist,
            double angleOffsetDeg
    ) {
        double dx = tx - cx;
        double dz = tz - cz;
        double horiz = Math.hypot(dx, dz);
        if (horiz < 1.0e-4) {
            return new double[]{tx, ty, tz};
        }
        double dist = Math.min(Math.max(1.0, stepDist), horiz);
        double ux = dx / horiz;
        double uz = dz / horiz;
        if (Math.abs(angleOffsetDeg) > 1.0e-3) {
            double rad = Math.toRadians(angleOffsetDeg);
            double cos = Math.cos(rad);
            double sin = Math.sin(rad);
            double rx = ux * cos - uz * sin;
            double rz = ux * sin + uz * cos;
            ux = rx;
            uz = rz;
        }
        double ratio = Math.min(1.0, dist / horiz);
        double wy = cy + (ty - cy) * ratio;
        return new double[]{cx + ux * dist, wy, cz + uz * dist};
    }
}
