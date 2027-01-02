package com.oalgocraft.mind.autonomy;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindTask;
import com.oalgocraft.mind.api.MovementGoal;
import com.oalgocraft.mind.autonomy.PathNode.Action;
import com.oalgocraft.mind.autonomy.PathNode.BlockPos3;
import com.oalgocraft.mind.autonomy.Pathfinder3D.PlanOptions;
import com.oalgocraft.mind.autonomy.Pathfinder3D.PlanResult;
import com.oalgocraft.mind.core.TaskManager;
import com.oalgocraft.mind.motor.AimController;
import com.oalgocraft.mind.motor.VirtualInputController;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.Fallable;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.LadderBlock;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.TrapDoorBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Half;
import net.minecraft.world.level.block.state.properties.SlabType;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Tick-driven {@link MindTask} executor for {@link Pathfinder3D} paths using
 * {@link VirtualInputController} and {@link AimController} discovered via {@link MindContext}.
 *
 * <p>Supports smooth waypoint following, sprinting, jumping, dropping, parkour, ladder/vine/scaffolding
 * climbing, water swimming, flight, automatic door/fence-gate opening, sneak-edge bridging,
 * pillaring, block digging via {@code startDestroyBlock/continueDestroyBlock}, rolling 25-tick stuck
 * detection with jump/side-step recovery and up to 4 dynamic replans, entity following, and
 * guaranteed virtual-input cleanup on finish/cancel/fail.
 */
public final class NavigationTask implements MindTask {
    public static final String TASK_TYPE = "navigation";
    public static final int STUCK_WINDOW_TICKS = 25;
    public static final double STUCK_DISPLACEMENT_THRESHOLD = 0.35;
    public static final int MAX_REPLANS = 4;
    public static final int DEFAULT_MAX_TICKS = 600;
    public static final double DEFAULT_FOLLOW_DISTANCE = 2.5;

    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.nav");
    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);
    private static final AtomicInteger ID_COUNTER = new AtomicInteger(1);

    private static final int MOVE_LEASE_TICKS = 4;
    private static final double TURN_SPEED_DEG_PER_TICK = 32.0;
    private static final double ACTION_TURN_SPEED_DEG_PER_TICK = 48.0;
    private static final int DOOR_INTERACT_COOLDOWN_TICKS = 6;
    private static final int MAX_DOOR_INTERACT_ATTEMPTS = 3;
    private static final int DOOR_BLACKLIST_DURATION_TICKS = 60;
    private static final double OSCILLATION_MAX_SPAN = 0.72;
    private static final double OSCILLATION_MIN_TRAVEL = 0.55;
    private static final long INCREMENTAL_BUDGET_NANOS = Pathfinder3D.DEFAULT_TIME_SLICE_NANOS;
    private static final double INCREMENTAL_DISTANCE_THRESHOLD = 20.0;
    private static final int PLACE_VERIFY_WAIT_TICKS = 2;
    private static final int MAX_PLACE_ATTEMPTS_PER_BLOCK = 6;
    private static final int MAX_DIG_TICKS_PER_BLOCK = 200;
    private static final int SIDESTEP_TICKS = 8;
    private static final int FOLLOW_REPLAN_INTERVAL_TICKS = 10;
    private static final double FOLLOW_REPLAN_MOVE_SQ = 4.0;
    private static final double OFF_PATH_REPLAN_DIST = 3.5;
    private static final int MAX_CONSECUTIVE_EMPTY_PLANS = 2;
    private static final double VOXEL_ARRIVAL_SLACK = 0.75;
    private static final double FINAL_WAYPOINT_REACH_XZ = 0.28;
    private static final double FINAL_WAYPOINT_NO_SPRINT_DIST = 1.25;
    private static final long MAIN_THREAD_TIMEOUT_MS = 3_000L;
    private static final int[] CARDINAL_OFFSETS_X = {1, -1, 0, 0};
    private static final int[] CARDINAL_OFFSETS_Z = {0, 0, 1, -1};
    private static final Direction[] PLACE_SUPPORT_DIRS = {
            Direction.DOWN, Direction.NORTH, Direction.SOUTH, Direction.WEST, Direction.EAST, Direction.UP
    };

    private final MindContext context;
    private final String id;
    private final int maxExpansions;
    private final boolean allowSprint;
    private final boolean followMode;
    private final int targetEntityId;
    private final UUID targetEntityUuid;
    private final double followDistance;
    private final boolean stopOnReach;
    private final int maxTicks;

    // Mutable task state (updated on client thread; status/error/result volatile for RPC reads)
    private volatile Status status = Status.PENDING;
    private volatile String errorMessage = "";
    private volatile double progress = 0.0;
    private volatile JsonObject lastResult = new JsonObject();

    private volatile MovementGoal goal;
    private List<PathNode> waypoints = List.of();
    private int waypointIndex = 0;
    private double initialDistToGoal = 0.0;
    private boolean lastPlanPartial = false;
    private boolean initialPlanAttempted = false;

    private int ticksElapsed = 0;
    private int replanCount = 0;
    private int consecutiveEmptyPlans = 0;
    private int lastFollowReplanTick = -FOLLOW_REPLAN_INTERVAL_TICKS;
    private Vec3 lastFollowTargetPos = null;
    private boolean reachedFollowHold = false;

    // Rolling displacement ring buffer for stuck detection
    private final double[] histX = new double[STUCK_WINDOW_TICKS];
    private final double[] histY = new double[STUCK_WINDOW_TICKS];
    private final double[] histZ = new double[STUCK_WINDOW_TICKS];
    private int histCursor = 0;
    private int histCount = 0;
    private int stuckStage = 0;
    private int recoveryTicksRemaining = 0;
    private boolean recoveryLeft = true;
    private int recoveryCooldownTicks = 0;

    // Per-action sub-state
    private int doorCooldownTicks = 0;
    private long lastDoorPosLong = Long.MIN_VALUE;
    private int doorInteractAttempts = 0;
    private long blacklistedDoorPosLong = Long.MIN_VALUE;
    private int doorBlacklistTicks = 0;
    private Pathfinder3D.IncrementalSearch activeSearch = null;
    private boolean activeSearchIsReplan = false;
    private String activeSearchReason = "";
    private BlockPos activeDigPos = null;
    private Direction activeDigFace = null;
    private int activeDigTicks = 0;
    private int digSubIndex = 0;
    private int placeSubIndex = 0;
    private int placeCooldownTicks = 0;
    private BlockPos pendingPlacedPos = null;
    private int pendingPlaceVerifyTicks = 0;
    private int placeAttempts = 0;
    private int blocksDug = 0;
    private int blocksPlaced = 0;
    private int doorsOpened = 0;
    private boolean cleanupDone = false;

    private NavigationTask(
            MindContext context,
            String id,
            MovementGoal goal,
            int maxExpansions,
            boolean allowSprint,
            boolean followMode,
            int targetEntityId,
            UUID targetEntityUuid,
            double followDistance,
            boolean stopOnReach
    ) {
        this.context = context != null ? context : MindContext.get();
        this.id = id;
        this.goal = goal;
        this.maxExpansions = Math.max(100, Math.min(Pathfinder3D.MAX_ALLOWED_EXPANSIONS, maxExpansions));
        this.allowSprint = allowSprint;
        this.followMode = followMode;
        this.targetEntityId = targetEntityId;
        this.targetEntityUuid = targetEntityUuid;
        this.followDistance = Math.max(0.5, followDistance);
        this.stopOnReach = stopOnReach;
        this.maxTicks = goal.maxTicks() > 0 ? goal.maxTicks() : DEFAULT_MAX_TICKS;
    }

    public static NavigationTask gotoGoal(MovementGoal goal) {
        return gotoGoal(MindContext.get(), goal, Pathfinder3D.DEFAULT_MAX_EXPANSIONS, true);
    }

    public static NavigationTask gotoGoal(
            MindContext ctx, MovementGoal goal, int maxExpansions, boolean allowSprint) {
        if (goal == null) {
            throw new IllegalArgumentException("goal must not be null");
        }
        String taskId = "nav-" + ID_COUNTER.getAndIncrement();
        return new NavigationTask(
                ctx, taskId, goal, maxExpansions, allowSprint,
                false, -1, null, Math.max(0.25, goal.tolerance()), true
        );
    }

    public static NavigationTask followEntity(
            MindContext ctx,
            int entityId,
            UUID entityUuid,
            MovementGoal policyGoal,
            double followDistance,
            boolean stopOnReach,
            int maxExpansions,
            boolean allowSprint
    ) {
        if (entityId < 0 && entityUuid == null) {
            throw new IllegalArgumentException("entityId or entityUuid is required");
        }
        String taskId = "nav-follow-" + ID_COUNTER.getAndIncrement();
        MovementGoal base = policyGoal != null ? policyGoal : MovementGoal.of(0.0, 0.0, 0.0);
        return new NavigationTask(
                ctx, taskId, base, maxExpansions, allowSprint,
                true, entityId, entityUuid, followDistance, stopOnReach
        );
    }

    // ------------------------------------------------------------------
    // Registration & RPCs (auto-discovered by OalgoMindMod via register())
    // ------------------------------------------------------------------

    public static void register() {
        registerRpcs(MindContext.get());
    }

    public static void registerRpcs() {
        registerRpcs(MindContext.get());
    }

    public static void registerRpcs(MindContext ctx) {
        if (ctx == null) {
            return;
        }
        if (ctx == MindContext.get() && !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ctx.registerRpc("nav.goto", params -> handleGotoRpc(ctx, params));
        ctx.registerRpc("nav.follow_entity", params -> handleFollowEntityRpc(ctx, params));
        ctx.registerRpc("nav.stop", params -> handleStopRpc(ctx, params));
        LOG.info("[oalgomind] NavigationTask RPCs registered (nav.goto, nav.follow_entity, nav.stop)");
    }

    private static JsonObject handleGotoRpc(MindContext ctx, JsonObject params) {
        JsonObject p = params != null ? params : new JsonObject();
        MovementGoal parsedGoal;
        try {
            if (p.has("goal") && p.get("goal").isJsonObject()) {
                JsonObject g = p.getAsJsonObject("goal").deepCopy();
                copyGoalPolicyDefaults(p, g);
                parsedGoal = MovementGoal.fromJson(g);
            } else if (p.has("target") && p.get("target").isJsonObject()) {
                JsonObject t = p.getAsJsonObject("target").deepCopy();
                copyGoalPolicyDefaults(p, t);
                parsedGoal = MovementGoal.fromJson(t);
            } else if (p.has("x") && p.has("y") && p.has("z")) {
                parsedGoal = MovementGoal.fromJson(p);
            } else {
                return JsonUtil.err("INVALID_PARAMS", "Expected MovementGoal fields {x,y,z,...} or goal:{...}");
            }
        } catch (Exception e) {
            return JsonUtil.err("INVALID_PARAMS", "Invalid MovementGoal JSON: " + e.getMessage());
        }

        if (!Double.isFinite(parsedGoal.x()) || !Double.isFinite(parsedGoal.y()) || !Double.isFinite(parsedGoal.z())) {
            return JsonUtil.err("INVALID_PARAMS", "Goal coordinates must be finite numbers");
        }
        if (parsedGoal.tolerance() < 0.0 || !Double.isFinite(parsedGoal.tolerance())) {
            return JsonUtil.err("INVALID_PARAMS", "tolerance must be >= 0");
        }

        Optional<TaskManager> tmOpt = ctx.findService(TaskManager.class);
        if (tmOpt.isEmpty()) {
            return JsonUtil.err("NO_TASK_MANAGER", "TaskManager service is not registered");
        }

        int maxExp = JsonUtil.getInt(p, "maxExpansions", Pathfinder3D.DEFAULT_MAX_EXPANSIONS);
        boolean allowSprint = JsonUtil.getBool(p, "allowSprint", true);

        return runOnClientThread(() -> {
            Minecraft mc = getClientSafe();
            if (mc == null || mc.player == null || mc.level == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not in a world");
            }
            NavigationTask task = gotoGoal(ctx, parsedGoal, maxExp, allowSprint);
            PlanResult preview = task.planInitialTimeSliced(mc);
            if (preview == null) {
                return JsonUtil.err("PLAN_FAILED", "Could not compute initial path");
            }
            if (task.activeSearch == null) {
                task.applyPlan(mc.player.position(), preview, false);
            }

            String taskId = tmOpt.get().submit(task, true);
            JsonObject res = JsonUtil.ok();
            res.addProperty("taskId", taskId);
            res.addProperty("id", taskId);
            res.addProperty("type", TASK_TYPE);
            res.add("goal", parsedGoal.toJson());
            res.addProperty("reached", preview.reached());
            res.addProperty("partial", preview.partial());
            res.addProperty("waypointCount", preview.waypoints().size());
            res.addProperty("totalCost", PathNode.round3(preview.totalCost()));
            res.addProperty("nodesExpanded", preview.nodesExpanded());
            return res;
        });
    }

    private static JsonObject handleFollowEntityRpc(MindContext ctx, JsonObject params) {
        JsonObject p = params != null ? params : new JsonObject();
        int entityId = p.has("entityId")
                ? JsonUtil.getInt(p, "entityId", -1)
                : JsonUtil.getInt(p, "id", -1);
        UUID uuid = null;
        if (p.has("uuid") && !p.get("uuid").isJsonNull()) {
            String raw = JsonUtil.getString(p, "uuid", "").trim();
            if (!raw.isEmpty()) {
                try {
                    uuid = UUID.fromString(raw);
                } catch (IllegalArgumentException e) {
                    return JsonUtil.err("INVALID_UUID", "Malformed entity uuid: " + raw);
                }
            }
        }
        if (entityId < 0 && uuid == null) {
            return JsonUtil.err("INVALID_PARAMS", "Expected uuid or entityId/id");
        }

        Optional<TaskManager> tmOpt = ctx.findService(TaskManager.class);
        if (tmOpt.isEmpty()) {
            return JsonUtil.err("NO_TASK_MANAGER", "TaskManager service is not registered");
        }

        double distance = p.has("distance")
                ? JsonUtil.getDouble(p, "distance", DEFAULT_FOLLOW_DISTANCE)
                : JsonUtil.getDouble(p, "tolerance", DEFAULT_FOLLOW_DISTANCE);
        boolean stopOnReach = JsonUtil.getBool(p, "stopOnReach", false);
        boolean allowDig = JsonUtil.getBool(p, "allowDig", false);
        boolean allowPlace = JsonUtil.getBool(p, "allowPlace", false);
        boolean allowFly = JsonUtil.getBool(p, "allowFly", false);
        boolean allowParkour = JsonUtil.getBool(p, "allowParkour", true);
        boolean avoidHazards = JsonUtil.getBool(p, "avoidHazards", true);
        int maxTicks = JsonUtil.getInt(p, "maxTicks", 1200);
        int maxExp = JsonUtil.getInt(p, "maxExpansions", Pathfinder3D.DEFAULT_MAX_EXPANSIONS);
        boolean allowSprint = JsonUtil.getBool(p, "allowSprint", true);

        final UUID finalUuid = uuid;
        return runOnClientThread(() -> {
            Minecraft mc = getClientSafe();
            if (mc == null || mc.player == null || mc.level == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not in a world");
            }
            Entity target = findEntity(mc.level, entityId, finalUuid);
            if (target == null || target.isRemoved() || !target.isAlive()) {
                return JsonUtil.err("ENTITY_NOT_FOUND", "Target entity not found or dead");
            }
            Vec3 tp = target.position();
            MovementGoal policyGoal = new MovementGoal(
                    tp.x, tp.y, tp.z, Math.max(0.5, distance),
                    allowDig, allowPlace, allowFly, allowParkour, avoidHazards, maxTicks
            );
            NavigationTask task = followEntity(
                    ctx, target.getId(), target.getUUID(), policyGoal,
                    distance, stopOnReach, maxExp, allowSprint
            );
            String taskId = tmOpt.get().submit(task, true);
            JsonObject res = JsonUtil.ok();
            res.addProperty("taskId", taskId);
            res.addProperty("id", taskId);
            res.addProperty("type", TASK_TYPE);
            res.addProperty("entityId", target.getId());
            res.addProperty("uuid", target.getUUID().toString());
            res.addProperty("distance", Math.max(0.5, distance));
            res.addProperty("stopOnReach", stopOnReach);
            return res;
        });
    }

    private static JsonObject handleStopRpc(MindContext ctx, JsonObject params) {
        int cancelled = 0;
        Optional<TaskManager> tmOpt = ctx.findService(TaskManager.class);
        if (tmOpt.isPresent()) {
            cancelled = tmOpt.get().cancelByType(TASK_TYPE);
        }
        // Defensively release virtual inputs and aim even if no NavigationTask was tracked.
        ctx.findService(VirtualInputController.class).ifPresent(VirtualInputController::stopAll);
        ctx.findService(AimController.class).ifPresent(AimController::stop);
        Minecraft mc = getClientSafe();
        if (mc != null) {
            if (mc.isSameThread()) {
                if (mc.player != null && mc.gameMode != null && mc.gameMode.isDestroying()) {
                    mc.gameMode.stopDestroyBlock();
                }
            } else {
                mc.execute(() -> {
                    if (mc.player != null && mc.gameMode != null && mc.gameMode.isDestroying()) {
                        mc.gameMode.stopDestroyBlock();
                    }
                });
            }
        }
        JsonObject res = JsonUtil.ok();
        res.addProperty("stopped", true);
        res.addProperty("cancelledCount", cancelled);
        return res;
    }

    private static void copyGoalPolicyDefaults(JsonObject from, JsonObject to) {
        String[] keys = {"tolerance", "allowDig", "allowPlace", "allowFly", "allowParkour", "avoidHazards", "maxTicks"};
        for (String key : keys) {
            if (!to.has(key) && from.has(key)) {
                to.add(key, from.get(key));
            }
        }
    }

    private enum ReplanOutcome {
        REPLANNED,
        ARRIVED,
        NO_PATH
    }

    // ------------------------------------------------------------------
    // MindTask contract
    // ------------------------------------------------------------------

    @Override
    public String id() {
        return id;
    }

    @Override
    public String type() {
        return TASK_TYPE;
    }

    @Override
    public Status status() {
        return status;
    }

    @Override
    public double progress() {
        return progress;
    }

    @Override
    public String errorMessage() {
        return errorMessage;
    }

    @Override
    public JsonObject resultJson() {
        return lastResult != null ? lastResult.deepCopy() : new JsonObject();
    }

    @Override
    public void cancel() {
        if (isDone()) {
            return;
        }
        this.errorMessage = "Cancelled";
        this.status = Status.CANCELLED;
        cleanupMotors(getClientSafe(), "cancelled");
    }

    @Override
    public void tick(Minecraft mc) {
        if (isDone()) {
            return;
        }
        if (mc == null || mc.player == null || mc.level == null) {
            fail(mc, "Player or client level unavailable");
            return;
        }
        if (status == Status.PENDING) {
            status = Status.RUNNING;
            publishNavEvent("start", "INFO", buildTelemetry(mc.player.position()));
        }

        ticksElapsed++;
        if (doorCooldownTicks > 0) {
            doorCooldownTicks--;
        }
        if (doorBlacklistTicks > 0) {
            doorBlacklistTicks--;
            if (doorBlacklistTicks == 0) {
                blacklistedDoorPosLong = Long.MIN_VALUE;
            }
        }
        if (placeCooldownTicks > 0) {
            placeCooldownTicks--;
        }
        if (recoveryCooldownTicks > 0) {
            recoveryCooldownTicks--;
        }

        if (ticksElapsed > maxTicks) {
            fail(mc, "Navigation timed out after " + maxTicks + " ticks");
            return;
        }

        LocalPlayer player = mc.player;
        Level level = mc.level;
        Vec3 pos = player.position();

        // Update dynamic entity goal when following an entity
        if (followMode) {
            if (!updateFollowGoal(mc, pos)) {
                return;
            }
            if (reachedFollowHold) {
                updateTelemetry(pos);
                return;
            }
        }

        // Check clean arrival within goal.tolerance()
        double distToGoal = distanceToGoal(pos);
        if (initialDistToGoal <= 0.0) {
            initialDistToGoal = Math.max(0.001, distToGoal);
        }
        if (!followMode && distToGoal <= effectiveTolerance()) {
            succeed(mc, pos);
            return;
        }

        // Handle active temporary side-step recovery before resuming waypoint following
        if (recoveryTicksRemaining > 0) {
            tickSideStepRecovery(mc);
            updateTelemetry(pos);
            return;
        }

        // Advance any active <= 1.5 ms/tick incremental A* search without spiking TPS
        if (activeSearch != null) {
            if (!tickIncrementalSearch(mc, pos, distToGoal)) {
                updateTelemetry(pos);
                return;
            }
            if (isDone()) {
                return;
            }
        }

        // Ensure we have a plan (using <= 1.5 ms/tick incremental A* for long routes)
        if (!initialPlanAttempted || waypoints.isEmpty()) {
            if (shouldUseIncrementalSearch(distToGoal)) {
                startIncrementalSearch(mc, this.goal, false, "initial path");
                if (!tickIncrementalSearch(mc, pos, distToGoal)) {
                    updateTelemetry(pos);
                    return;
                }
                if (isDone()) {
                    return;
                }
            } else {
                PlanResult raw = rawPlanFromCurrent(mc, this.goal);
                PlanResult plan = maybeRefineReachedPlan(mc, raw, pos, distToGoal);
                if (plan == null || plan.waypoints().size() <= 1) {
                    if (!followMode && raw != null && raw.reached()
                            && isWithinArrivalTolerance(distToGoal, effectiveTolerance(), true, false)) {
                        succeed(mc, pos);
                        return;
                    }
                    consecutiveEmptyPlans++;
                    ReplanOutcome outcome = consecutiveEmptyPlans >= MAX_CONSECUTIVE_EMPTY_PLANS
                            ? ReplanOutcome.NO_PATH
                            : attemptReplanOrArrive(mc, "initial path unavailable");
                    if (outcome == ReplanOutcome.NO_PATH) {
                        fail(mc, "No reachable path to goal (" + fmtPos(goalTargetVec()) + ")");
                    }
                    return;
                }
                consecutiveEmptyPlans = 0;
                applyPlan(pos, plan, false);
            }
        }

        // Advance past waypoints already satisfied (plus safe skipping on plain WALK/SPRINT)
        advanceCompletedWaypoints(player, level);

        if (waypointIndex >= waypoints.size()) {
            double rem = distanceToGoal(pos);
            if (!followMode && rem <= effectiveTolerance()) {
                succeed(mc, pos);
                return;
            }
            if (followMode) {
                if (rem <= followDistance) {
                    onFollowReached(mc);
                    return;
                }
                if (!attemptReplan(mc, "follow target moved beyond path end")) {
                    fail(mc, "Lost path to followed entity after " + MAX_REPLANS + " replans");
                }
                return;
            }
            // Partial path ended short of goal — attempt replan in case chunks/world changed
            String reason = lastPlanPartial
                    ? "goal unreachable (partial path ended " + round2(rem) + "m away)"
                    : "path exhausted " + round2(rem) + "m from goal";
            if (attemptReplanOrArrive(mc, reason) == ReplanOutcome.NO_PATH) {
                fail(mc, "Failed to reach goal: " + reason);
            }
            return;
        }

        PathNode node = waypoints.get(waypointIndex);

        // Opportunistic replan if player drifted far off the current waypoint (e.g. knockback)
        double distToWp = dist3(pos.x, pos.y, pos.z, node.x() + 0.5, node.y(), node.z() + 0.5);
        if (distToWp > OFF_PATH_REPLAN_DIST && !followMode && activeDigPos == null && pendingPlacedPos == null) {
            ReplanOutcome outcome = attemptReplanOrArrive(mc, "drifted " + round2(distToWp) + "m off path");
            if (outcome == ReplanOutcome.ARRIVED) {
                return;
            }
            if (outcome == ReplanOutcome.NO_PATH) {
                fail(mc, "Drifted off path and failed after " + MAX_REPLANS + " replans");
                return;
            }
            node = waypoints.get(Math.min(waypointIndex, waypoints.size() - 1));
        }

        // Execute current waypoint action
        boolean pauseStuckCheck = executeWaypoint(mc, node);
        if (isDone()) {
            return;
        }

        // Rolling 25-tick stuck detection (paused during active digging or placement verification)
        if (pauseStuckCheck) {
            resetStuckHistory();
        } else {
            if (checkStuck(mc, pos)) {
                return;
            }
        }

        updateProgress(pos);
        updateTelemetry(pos);
    }

    // ------------------------------------------------------------------
    // Follow-entity dynamic retargeting
    // ------------------------------------------------------------------

    private boolean updateFollowGoal(Minecraft mc, Vec3 playerPos) {
        Entity entity = findEntity(mc.level, targetEntityId, targetEntityUuid);
        if (entity == null || entity.isRemoved() || !entity.isAlive()) {
            fail(mc, "Target entity lost or died");
            return false;
        }
        Vec3 targetPos = entity.position();
        double dist = playerPos.distanceTo(targetPos);

        MovementGoal cur = this.goal;
        this.goal = new MovementGoal(
                targetPos.x, targetPos.y, targetPos.z, followDistance,
                cur.allowDig(), cur.allowPlace(), cur.allowFly(),
                cur.allowParkour(), cur.avoidHazards(), cur.maxTicks()
        );

        if (dist <= followDistance) {
            onFollowReached(mc);
            return true;
        }

        if (reachedFollowHold && dist <= followDistance + 1.0) {
            aimLookAt(targetPos.x, targetPos.y + entity.getBbHeight() * 0.65, targetPos.z, TURN_SPEED_DEG_PER_TICK, false);
            return true;
        }
        reachedFollowHold = false;

        boolean movedFar = lastFollowTargetPos == null
                || lastFollowTargetPos.distanceToSqr(targetPos) > FOLLOW_REPLAN_MOVE_SQ;
        boolean intervalElapsed = (ticksElapsed - lastFollowReplanTick) >= FOLLOW_REPLAN_INTERVAL_TICKS;
        if (waypoints.isEmpty() || (movedFar && intervalElapsed)) {
            PlanResult plan = planFromCurrent(mc);
            lastFollowReplanTick = ticksElapsed;
            lastFollowTargetPos = targetPos;
            if (plan != null && plan.waypoints().size() > 1) {
                applyPlan(playerPos, plan, false);
                replanCount = 0;
                consecutiveEmptyPlans = 0;
            } else if (waypoints.isEmpty()) {
                consecutiveEmptyPlans++;
                if (consecutiveEmptyPlans >= 4) {
                    fail(mc, "Cannot find path to followed entity");
                    return false;
                }
            }
        }
        return true;
    }

    private void onFollowReached(Minecraft mc) {
        if (stopOnReach) {
            succeed(mc, mc.player.position());
            return;
        }
        reachedFollowHold = true;
        clearMovementInput();
        stopDigging(mc);
        resetStuckHistory();
        Entity entity = findEntity(mc.level, targetEntityId, targetEntityUuid);
        if (entity != null) {
            Vec3 tp = entity.position();
            aimLookAt(tp.x, tp.y + entity.getBbHeight() * 0.65, tp.z, TURN_SPEED_DEG_PER_TICK, false);
        }
    }

    // ------------------------------------------------------------------
    // Waypoint execution primitives
    // ------------------------------------------------------------------

    /**
     * @return {@code true} if stuck detection should pause this tick (e.g. active block break or placement wait).
     */
    private boolean executeWaypoint(Minecraft mc, PathNode node) {
        LocalPlayer player = mc.player;
        Level level = mc.level;

        // Opportunistically open any closed hand-openable door or fence gate in our way
        tryOpenDoorOnNode(mc, node);

        return switch (node.action()) {
            case START -> {
                waypointIndex++;
                yield false;
            }
            case WALK, SPRINT -> {
                boolean allowNodeSprint = node.action() == Action.SPRINT
                        && allowSprint
                        && !shouldAvoidFinalSprint(mc.player, node);
                executeWalkOrSprint(mc, node, allowNodeSprint);
                yield false;
            }
            case JUMP_UP -> {
                executeJumpUp(mc, node);
                yield false;
            }
            case DROP -> {
                executeDrop(mc, node);
                yield false;
            }
            case PARKOUR -> {
                executeParkour(mc, node);
                yield false;
            }
            case CLIMB -> {
                executeClimb(mc, node);
                yield false;
            }
            case SWIM -> {
                executeSwim(mc, node);
                yield false;
            }
            case DOOR -> {
                executeDoor(mc, node);
                yield false;
            }
            case BRIDGE -> executeBridge(mc, node);
            case PILLAR -> executePillar(mc, node);
            case DIG -> executeDig(mc, node);
            case FLY -> {
                executeFly(mc, node);
                yield false;
            }
        };
    }

    private boolean shouldAvoidFinalSprint(LocalPlayer player, PathNode node) {
        return !followMode
                && waypointIndex == waypoints.size() - 1
                && Math.hypot(node.x() + 0.5 - player.getX(), node.z() + 0.5 - player.getZ()) < FINAL_WAYPOINT_NO_SPRINT_DIST;
    }

    private void executeWalkOrSprint(Minecraft mc, PathNode node, boolean sprint) {
        LocalPlayer player = mc.player;
        Level level = mc.level;
        double wx = node.x() + 0.5;
        double wy = effectiveStandY(level, node);
        double wz = node.z() + 0.5;
        Vec3 eye = player.getEyePosition();
        float[] yp = AimController.computeYawPitch(eye.x, eye.y, eye.z, wx, wy + player.getBbHeight() * 0.55, wz);
        float yawDiff = Math.abs(AimController.shortestAngleDelta(player.getYRot(), yp[0]));
        double horiz = Math.hypot(wx - player.getX(), wz - player.getZ());

        aimLookAt(wx, wy + player.getBbHeight() * 0.55, wz, TURN_SPEED_DEG_PER_TICK, false);

        String note = node.note();
        boolean isSlabStep = "slab".equals(note);
        boolean onBelt = isConveyorBeltAt(level, player.blockPosition().below())
                || note.startsWith("belt");
        boolean beltOpposeOrCross = onBelt && !"belt_with".equals(note);

        boolean isFinalWp = !followMode && waypointIndex == waypoints.size() - 1;
        boolean goForward = isFinalWp ? yawDiff < 60.0f : (yawDiff < 85.0f || horiz < 0.7);
        boolean doSprint = sprint && !onBelt && !isSlabStep && yawDiff < 35.0f && !player.isInWater();
        // Hop cleanly across/against Create belts (jumping breaks conveyor drag), smooth auto-step on slabs.
        boolean jump = (player.horizontalCollision && player.onGround())
                || (beltOpposeOrCross && player.onGround() && goForward);

        setMovementInput(goForward, false, false, false, jump, false, doSprint);
    }

    private void executeJumpUp(Minecraft mc, PathNode node) {
        LocalPlayer player = mc.player;
        double wx = node.x() + 0.5;
        double wy = effectiveStandY(mc.level, node);
        double wz = node.z() + 0.5;
        Vec3 eye = player.getEyePosition();
        float[] yp = AimController.computeYawPitch(eye.x, eye.y, eye.z, wx, wy + 1.0, wz);
        float yawDiff = Math.abs(AimController.shortestAngleDelta(player.getYRot(), yp[0]));

        aimLookAt(wx, wy + 1.0, wz, TURN_SPEED_DEG_PER_TICK, false);

        double horiz = Math.hypot(wx - player.getX(), wz - player.getZ());
        boolean jump = (player.onGround() && player.getY() < wy - 0.08 && horiz < 1.9)
                || player.horizontalCollision;
        boolean goForward = yawDiff < 75.0f || horiz < 0.8;
        setMovementInput(goForward, false, false, false, jump, false, allowSprint && yawDiff < 30.0f);
    }

    private void executeDrop(Minecraft mc, PathNode node) {
        LocalPlayer player = mc.player;
        double wx = node.x() + 0.5;
        double wz = node.z() + 0.5;
        aimLookAt(wx, player.getEyeY() - 0.35, wz, TURN_SPEED_DEG_PER_TICK, false);
        setMovementInput(true, false, false, false, false, false, false);
    }

    private void executeParkour(Minecraft mc, PathNode node) {
        LocalPlayer player = mc.player;
        Level level = mc.level;
        double wx = node.x() + 0.5;
        double wy = node.y();
        double wz = node.z() + 0.5;
        Vec3 eye = player.getEyePosition();
        float[] yp = AimController.computeYawPitch(eye.x, eye.y, eye.z, wx, wy + 0.8, wz);
        float yawDiff = Math.abs(AimController.shortestAngleDelta(player.getYRot(), yp[0]));

        aimLookAt(wx, wy + 0.8, wz, ACTION_TURN_SPEED_DEG_PER_TICK, false);

        // Wait until reasonably aligned before sprinting off the edge
        if (player.onGround() && yawDiff > 30.0f) {
            clearMovementInput();
            return;
        }

        double horiz = Math.hypot(wx - player.getX(), wz - player.getZ());
        boolean nearGapEdge = false;
        if (player.onGround() && horiz > 0.75) {
            double ux = (wx - player.getX()) / horiz;
            double uz = (wz - player.getZ()) / horiz;
            BlockPos aheadFloor = BlockPos.containing(
                    player.getX() + ux * 0.55,
                    Math.floor(player.getY()) - 1.0,
                    player.getZ() + uz * 0.55
            );
            nearGapEdge = !isSolidBlock(level, aheadFloor);
        }
        boolean jump = nearGapEdge || player.horizontalCollision;
        setMovementInput(true, false, false, false, jump, false, true);
    }

    private void executeClimb(Minecraft mc, PathNode node) {
        LocalPlayer player = mc.player;
        Level level = mc.level;

        // Open any closed trapdoor hatch capping or blocking the ladder shaft before climbing through
        for (BlockPos3 ip : node.interactBlocks()) {
            BlockPos bp = new BlockPos(ip.x(), ip.y(), ip.z());
            if (isClosedOpenableDoorOrTrapdoor(level.getBlockState(bp))) {
                interactDoorBlock(mc, bp);
                clearMovementInput();
                return;
            }
        }

        double wx = node.x() + 0.5;
        double wy = node.y();
        double wz = node.z() + 0.5;
        double dy = wy - player.getY();

        if (dy > 0.15) {
            // Check for an unannounced closed trapdoor directly above head while climbing up
            BlockPos headAbove = player.blockPosition().above(2);
            if (isClosedOpenableTrapdoor(level.getBlockState(headAbove))) {
                interactDoorBlock(mc, headAbove);
            }
            // Climbing UP: hug the ladder's attached wall face so forward + jump never pushes us off
            BlockPos ladderPos = new BlockPos(node.x(), Math.max(node.y() - 1, player.blockPosition().getY()), node.z());
            BlockState ladderState = level.getBlockState(ladderPos);
            if (!ladderState.hasProperty(LadderBlock.FACING)) {
                ladderState = level.getBlockState(player.blockPosition());
            }
            double aimX = wx;
            double aimZ = wz;
            if (ladderState.hasProperty(LadderBlock.FACING)) {
                Direction wallDir = ladderState.getValue(LadderBlock.FACING).getOpposite();
                aimX = wx + wallDir.getStepX() * 0.45;
                aimZ = wz + wallDir.getStepZ() * 0.45;
            }
            aimLookAt(aimX, wy + 1.0, aimZ, TURN_SPEED_DEG_PER_TICK, false);
            setMovementInput(true, false, false, false, true, false, false);
        } else if (dy < -0.25) {
            // Climbing DOWN: center cleanly into the shaft; sneak ONLY on scaffolding (never hover-stuck on ladders)
            BlockPos belowPos = player.blockPosition().below();
            if (isClosedOpenableTrapdoor(level.getBlockState(belowPos))) {
                interactDoorBlock(mc, belowPos);
            }
            BlockState atFeet = level.getBlockState(player.blockPosition());
            boolean scaffolding = atFeet.is(Blocks.SCAFFOLDING)
                    || level.getBlockState(BlockPos.containing(wx, wy, wz)).is(Blocks.SCAFFOLDING);
            aimLookAt(wx, wy, wz, TURN_SPEED_DEG_PER_TICK, false);
            double horiz = Math.hypot(wx - player.getX(), wz - player.getZ());
            setMovementInput(horiz > 0.22, false, false, false, false, scaffolding, false);
        } else {
            aimLookAt(wx, wy + 1.0, wz, TURN_SPEED_DEG_PER_TICK, false);
            setMovementInput(true, false, false, false, false, false, false);
        }
    }

    private void executeSwim(Minecraft mc, PathNode node) {
        LocalPlayer player = mc.player;
        double wx = node.x() + 0.5;
        double wy = effectiveStandY(mc.level, node);
        double wz = node.z() + 0.5;
        double dy = wy - player.getY();
        boolean exitingBank = "exit".equals(node.note()) || dy > 0.25;
        boolean wantSurface = exitingBank || dy >= -0.2 || player.isUnderWater() || player.horizontalCollision;

        aimLookAt(wx, wy + 0.65, wz, TURN_SPEED_DEG_PER_TICK, false);
        setMovementInput(true, false, false, false, wantSurface, false, false);
    }

    private void executeDoor(Minecraft mc, PathNode node) {
        boolean allOpen = true;
        for (BlockPos3 dp : node.interactBlocks()) {
            BlockPos bp = new BlockPos(dp.x(), dp.y(), dp.z());
            BlockState state = mc.level.getBlockState(bp);
            if (isClosedOpenableDoorOrTrapdoor(state)) {
                if (bp.asLong() == blacklistedDoorPosLong) {
                    if (attemptReplanOrArrive(mc, "door/trapdoor blocked or locked at " + bp.toShortString())
                            == ReplanOutcome.NO_PATH) {
                        fail(mc, "Door or trapdoor at " + bp.toShortString() + " failed to open");
                    }
                    return;
                }
                allOpen = false;
                interactDoorBlock(mc, bp);
                break;
            }
        }
        double wx = node.x() + 0.5;
        double wy = effectiveStandY(mc.level, node);
        double wz = node.z() + 0.5;
        if (allOpen) {
            aimLookAt(wx, wy + mc.player.getBbHeight() * 0.55, wz, TURN_SPEED_DEG_PER_TICK, false);
            setMovementInput(true, false, false, false, false, false, false);
        } else {
            clearMovementInput();
        }
    }

    private boolean executeBridge(Minecraft mc, PathNode node) {
        LocalPlayer player = mc.player;
        Level level = mc.level;

        // Verify any placement from previous tick
        if (pendingPlacedPos != null) {
            if (isSolidBlock(level, pendingPlacedPos)) {
                blocksPlaced++;
                pendingPlacedPos = null;
                pendingPlaceVerifyTicks = 0;
                placeAttempts = 0;
                placeSubIndex++;
            } else if (++pendingPlaceVerifyTicks <= PLACE_VERIFY_WAIT_TICKS) {
                setMovementInput(false, false, false, false, false, true, false);
                return true;
            } else {
                pendingPlacedPos = null;
                pendingPlaceVerifyTicks = 0;
                if (++placeAttempts >= MAX_PLACE_ATTEMPTS_PER_BLOCK) {
                    placeAttempts = 0;
                    if (!attemptReplan(mc, "bridge placement repeatedly failed")) {
                        fail(mc, "Failed to place BRIDGE block after " + MAX_PLACE_ATTEMPTS_PER_BLOCK + " attempts");
                    }
                    return true;
                }
            }
        }

        List<BlockPos3> toPlace = node.placeBlocks();
        if (placeSubIndex < toPlace.size()) {
            BlockPos3 p3 = toPlace.get(placeSubIndex);
            BlockPos placePos = new BlockPos(p3.x(), p3.y(), p3.z());
            if (isSolidBlock(level, placePos)) {
                placeSubIndex++;
            } else {
                int slot = ensureBuildingBlockSelected(mc);
                if (slot < 0) {
                    if (!attemptReplan(mc, "no safe building blocks for bridging")) {
                        fail(mc, "Out of safe building blocks required for BRIDGE");
                    }
                    return true;
                }
                PlacementTarget pt = findPlacementSupport(level, placePos);
                if (pt == null) {
                    if (!attemptReplan(mc, "no support face for bridge block at " + placePos.toShortString())) {
                        fail(mc, "Cannot bridge at " + placePos.toShortString() + ": no support face");
                    }
                    return true;
                }
                double tx = pt.hitVec.x;
                double ty = pt.hitVec.y;
                double tz = pt.hitVec.z;
                Vec3 eye = player.getEyePosition();
                double distToPlace = eye.distanceTo(Vec3.atCenterOf(placePos));
                if (distToPlace > 4.4) {
                    // Sneak safely closer to edge
                    aimLookAt(placePos.getX() + 0.5, placePos.getY() + 0.8, placePos.getZ() + 0.5,
                            TURN_SPEED_DEG_PER_TICK, false);
                    setMovementInput(true, false, false, false, false, true, false);
                    return false;
                }
                aimLookAt(tx, ty, tz, ACTION_TURN_SPEED_DEG_PER_TICK, false);
                float[] yp = AimController.computeYawPitch(eye.x, eye.y, eye.z, tx, ty, tz);
                boolean aimed = Math.abs(AimController.shortestAngleDelta(player.getYRot(), yp[0])) < 18.0f
                        && Math.abs(player.getXRot() - yp[1]) < 18.0f;

                setMovementInput(false, false, false, false, false, true, false);
                if (aimed && placeCooldownTicks == 0 && mc.gameMode != null) {
                    BlockHitResult hit = new BlockHitResult(pt.hitVec, pt.face, pt.supportPos, false);
                    mc.gameMode.useItemOn(player, InteractionHand.MAIN_HAND, hit);
                    player.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, true);
                    pendingPlacedPos = placePos;
                    pendingPlaceVerifyTicks = 0;
                    placeCooldownTicks = 3;
                }
                return true;
            }
        }

        // All bridge blocks in place; walk smoothly onto the new block
        double wx = node.x() + 0.5;
        double wy = node.y();
        double wz = node.z() + 0.5;
        aimLookAt(wx, wy + player.getBbHeight() * 0.55, wz, TURN_SPEED_DEG_PER_TICK, false);
        setMovementInput(true, false, false, false, false, false, false);
        return false;
    }

    private boolean executePillar(Minecraft mc, PathNode node) {
        LocalPlayer player = mc.player;
        Level level = mc.level;

        if (pendingPlacedPos != null) {
            if (isSolidBlock(level, pendingPlacedPos)) {
                blocksPlaced++;
                pendingPlacedPos = null;
                pendingPlaceVerifyTicks = 0;
                placeAttempts = 0;
                placeSubIndex++;
            } else if (++pendingPlaceVerifyTicks <= PLACE_VERIFY_WAIT_TICKS) {
                setMovementInput(false, false, false, false, false, false, false);
                return true;
            } else {
                pendingPlacedPos = null;
                pendingPlaceVerifyTicks = 0;
                if (++placeAttempts >= MAX_PLACE_ATTEMPTS_PER_BLOCK) {
                    placeAttempts = 0;
                    if (!attemptReplan(mc, "pillar placement repeatedly failed")) {
                        fail(mc, "Failed to place PILLAR block after " + MAX_PLACE_ATTEMPTS_PER_BLOCK + " attempts");
                    }
                    return true;
                }
            }
        }

        List<BlockPos3> toPlace = node.placeBlocks();
        if (placeSubIndex < toPlace.size()) {
            BlockPos3 p3 = toPlace.get(placeSubIndex);
            BlockPos placePos = new BlockPos(p3.x(), p3.y(), p3.z());
            if (isSolidBlock(level, placePos)) {
                placeSubIndex++;
            } else {
                int slot = ensureBuildingBlockSelected(mc);
                if (slot < 0) {
                    if (!attemptReplan(mc, "no safe building blocks for pillaring")) {
                        fail(mc, "Out of safe building blocks required for PILLAR");
                    }
                    return true;
                }
                double cx = placePos.getX() + 0.5;
                double cz = placePos.getZ() + 0.5;
                double horiz = Math.hypot(cx - player.getX(), cz - player.getZ());
                if (horiz > 0.35) {
                    aimLookAt(cx, player.getEyeY() - 0.5, cz, ACTION_TURN_SPEED_DEG_PER_TICK, false);
                    setMovementInput(true, false, false, false, false, true, false);
                    return false;
                }

                // Aim straight down onto the block below placePos
                BlockPos support = placePos.below();
                Vec3 hitVec = new Vec3(cx, support.getY() + 1.0, cz);
                aimLookAt(hitVec.x, hitVec.y, hitVec.z, 0.0, false);

                boolean feetCleared = player.getBoundingBox().minY >= placePos.getY() + 1.005;
                setMovementInput(false, false, false, false, !feetCleared || player.onGround(), false, false);

                if (feetCleared && placeCooldownTicks == 0 && mc.gameMode != null) {
                    BlockHitResult hit = new BlockHitResult(hitVec, Direction.UP, support, false);
                    mc.gameMode.useItemOn(player, InteractionHand.MAIN_HAND, hit);
                    player.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, true);
                    pendingPlacedPos = placePos;
                    pendingPlaceVerifyTicks = 0;
                    placeCooldownTicks = 3;
                }
                return true;
            }
        }

        clearMovementInput();
        return false;
    }

    private boolean executeDig(Minecraft mc, PathNode node) {
        LocalPlayer player = mc.player;
        Level level = mc.level;
        List<BlockPos3> toDig = node.breakBlocks();

        while (digSubIndex < toDig.size()) {
            BlockPos3 d3 = toDig.get(digSubIndex);
            BlockPos digPos = new BlockPos(d3.x(), d3.y(), d3.z());
            BlockState state = level.getBlockState(digPos);

            if (isDigComplete(level, digPos, state)) {
                if (digPos.equals(activeDigPos)) {
                    blocksDug++;
                    stopDigging(mc);
                }
                digSubIndex++;
                continue;
            }

            if (state.is(Blocks.BEDROCK) || state.getDestroySpeed(level, digPos) < 0.0f) {
                stopDigging(mc);
                if (!attemptReplan(mc, "unbreakable block at " + digPos.toShortString())) {
                    fail(mc, "Encountered unbreakable block at " + digPos.toShortString());
                }
                return true;
            }

            if (goal.avoidHazards() && hasAdjacentLava(level, digPos)) {
                stopDigging(mc);
                if (!attemptReplan(mc, "lava adjacent to dig block " + digPos.toShortString())) {
                    fail(mc, "Refused to dig into adjacent lava at " + digPos.toShortString());
                }
                return true;
            }

            Vec3 eye = player.getEyePosition();
            Vec3 center = Vec3.atCenterOf(digPos);
            if (eye.distanceTo(center) > 4.6) {
                // Step closer to dig target
                if (digPos.equals(activeDigPos)) {
                    stopDigging(mc);
                }
                aimLookAt(center.x, center.y, center.z, TURN_SPEED_DEG_PER_TICK, false);
                setMovementInput(true, false, false, false, false, false, false);
                return false;
            }

            clearMovementInput();
            Direction face = closestFaceTowardEye(eye, digPos);
            aimLookAt(center.x, center.y, center.z, ACTION_TURN_SPEED_DEG_PER_TICK, false);
            float[] yp = AimController.computeYawPitch(eye.x, eye.y, eye.z, center.x, center.y, center.z);
            boolean aimed = Math.abs(AimController.shortestAngleDelta(player.getYRot(), yp[0])) < 25.0f
                    && Math.abs(player.getXRot() - yp[1]) < 25.0f;
            if (!aimed) {
                return true;
            }

            if (mc.gameMode != null) {
                if (!digPos.equals(activeDigPos)) {
                    activeDigPos = digPos;
                    activeDigFace = face;
                    activeDigTicks = 0;
                    mc.gameMode.startDestroyBlock(digPos, face);
                    player.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, true);
                } else {
                    activeDigTicks++;
                    if (activeDigTicks > MAX_DIG_TICKS_PER_BLOCK) {
                        stopDigging(mc);
                        if (!attemptReplan(mc, "dig timeout at " + digPos.toShortString())) {
                            fail(mc, "Timed out breaking block at " + digPos.toShortString());
                        }
                        return true;
                    }
                    mc.gameMode.continueDestroyBlock(digPos, activeDigFace != null ? activeDigFace : face);
                    player.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, true);
                }
            }
            return true;
        }

        // All dig blocks cleared: walk into the waypoint cleanly
        stopDigging(mc);
        double dy = node.y() - player.getY();
        if (dy > 0.45) {
            executeJumpUp(mc, node);
        } else if (dy < -0.45) {
            executeDrop(mc, node);
        } else {
            executeWalkOrSprint(mc, node, false);
        }
        return false;
    }

    private void executeFly(Minecraft mc, PathNode node) {
        LocalPlayer player = mc.player;
        if (player.getAbilities().mayfly && !player.getAbilities().flying) {
            player.getAbilities().flying = true;
            player.onUpdateAbilities();
        }
        double wx = node.x() + 0.5;
        double wy = node.y();
        double wz = node.z() + 0.5;
        double dy = wy - player.getY();

        aimLookAt(wx, wy + player.getBbHeight() * 0.5, wz, TURN_SPEED_DEG_PER_TICK, false);
        boolean jump = dy > 0.25;
        boolean sneak = dy < -0.25;
        double horiz = Math.hypot(wx - player.getX(), wz - player.getZ());
        setMovementInput(horiz > 0.35, false, false, false, jump, sneak, allowSprint && horiz > 1.2);
    }

    // ------------------------------------------------------------------
    // Doors / Placement / Digging helpers
    // ------------------------------------------------------------------

    private void tryOpenDoorOnNode(Minecraft mc, PathNode node) {
        if (doorCooldownTicks > 0 || mc.gameMode == null || mc.player == null || mc.level == null) {
            return;
        }
        // 1. Check doors / trapdoors explicitly attached to this node
        for (BlockPos3 ip : node.interactBlocks()) {
            BlockPos bp = new BlockPos(ip.x(), ip.y(), ip.z());
            if (isClosedOpenableDoorOrTrapdoor(mc.level.getBlockState(bp))) {
                interactDoorBlock(mc, bp);
                return;
            }
        }
        // 2. Check immediate door/gate along the horizontal ray toward this waypoint
        double wx = node.x() + 0.5;
        double wz = node.z() + 0.5;
        double dx = wx - mc.player.getX();
        double dz = wz - mc.player.getZ();
        double horiz = Math.hypot(dx, dz);
        if (horiz > 0.2 && horiz < 3.0) {
            double ux = dx / horiz;
            double uz = dz / horiz;
            BlockPos aheadFeet = BlockPos.containing(
                    mc.player.getX() + ux * 0.9,
                    Math.floor(mc.player.getY()),
                    mc.player.getZ() + uz * 0.9
            );
            if (isClosedOpenableDoor(mc.level.getBlockState(aheadFeet))) {
                interactDoorBlock(mc, aheadFeet);
            } else if (isClosedOpenableDoor(mc.level.getBlockState(aheadFeet.above()))) {
                interactDoorBlock(mc, aheadFeet.above());
            }
        }
    }

    private void interactDoorBlock(Minecraft mc, BlockPos bp) {
        if (doorCooldownTicks > 0 || mc.gameMode == null || mc.player == null) {
            return;
        }
        long bpLong = bp.asLong();
        if (bpLong == blacklistedDoorPosLong) {
            return;
        }
        Vec3 eye = mc.player.getEyePosition();
        Vec3 center = Vec3.atCenterOf(bp);
        if (eye.distanceTo(center) > 4.2) {
            return;
        }
        if (bpLong == lastDoorPosLong) {
            doorInteractAttempts++;
            if (doorInteractAttempts > MAX_DOOR_INTERACT_ATTEMPTS) {
                blacklistedDoorPosLong = bpLong;
                doorBlacklistTicks = DOOR_BLACKLIST_DURATION_TICKS;
                doorInteractAttempts = 0;
                LOG.debug("[oalgomind] Nav {} blacklisting stuck door/trapdoor at {}", id, bp.toShortString());
                return;
            }
        } else {
            lastDoorPosLong = bpLong;
            doorInteractAttempts = 1;
        }
        Direction face = closestFaceTowardEye(eye, bp);
        Vec3 hitVec = new Vec3(
                bp.getX() + 0.5 + face.getStepX() * 0.5,
                bp.getY() + 0.5 + face.getStepY() * 0.5,
                bp.getZ() + 0.5 + face.getStepZ() * 0.5
        );
        aimLookAt(center.x, center.y, center.z, ACTION_TURN_SPEED_DEG_PER_TICK, false);
        BlockHitResult hit = new BlockHitResult(hitVec, face, bp, false);
        if (mc.gameMode.useItemOn(mc.player, InteractionHand.MAIN_HAND, hit).consumesAction()) {
            mc.player.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, true);
            doorsOpened++;
        }
        doorCooldownTicks = DOOR_INTERACT_COOLDOWN_TICKS;
    }

    private static boolean isClosedOpenableDoor(BlockState state) {
        if (state == null || state.isAir()) {
            return false;
        }
        Block block = state.getBlock();
        if (block instanceof DoorBlock db) {
            return db.type().canOpenByHand() && !db.isOpen(state);
        }
        if (block instanceof FenceGateBlock) {
            return state.hasProperty(FenceGateBlock.OPEN)
                    && !Boolean.TRUE.equals(state.getValue(FenceGateBlock.OPEN));
        }
        return false;
    }

    private static boolean isClosedOpenableTrapdoor(BlockState state) {
        if (state == null || state.isAir()) {
            return false;
        }
        return state.getBlock() instanceof TrapDoorBlock
                && !state.is(Blocks.IRON_TRAPDOOR)
                && state.hasProperty(TrapDoorBlock.OPEN)
                && !Boolean.TRUE.equals(state.getValue(TrapDoorBlock.OPEN));
    }

    private static boolean isClosedOpenableDoorOrTrapdoor(BlockState state) {
        return isClosedOpenableDoor(state) || isClosedOpenableTrapdoor(state);
    }

    private static boolean isConveyorBeltAt(Level level, BlockPos pos) {
        if (level == null || pos == null || !level.isLoaded(pos)) {
            return false;
        }
        Block block = level.getBlockState(pos).getBlock();
        Identifier id = BuiltInRegistries.BLOCK.getKey(block);
        return id != null && Pathfinder3D.isConveyorBeltBlockId(id.getNamespace(), id.getPath());
    }

    private static double effectiveStandY(Level level, PathNode node) {
        double base = node.y();
        if (level == null) {
            return base;
        }
        BlockPos floorPos = new BlockPos(node.x(), node.y() - 1, node.z());
        if (!level.isLoaded(floorPos)) {
            return base;
        }
        BlockState floor = level.getBlockState(floorPos);
        Block b = floor.getBlock();
        if (b instanceof SlabBlock && floor.hasProperty(SlabBlock.TYPE)
                && floor.getValue(SlabBlock.TYPE) == SlabType.BOTTOM) {
            return (node.y() - 1) + 0.5;
        }
        if (b instanceof StairBlock && floor.hasProperty(StairBlock.HALF)
                && floor.getValue(StairBlock.HALF) == Half.BOTTOM) {
            return (node.y() - 1) + 0.5;
        }
        if (b instanceof TrapDoorBlock && floor.hasProperty(TrapDoorBlock.OPEN)
                && !Boolean.TRUE.equals(floor.getValue(TrapDoorBlock.OPEN))
                && floor.hasProperty(TrapDoorBlock.HALF)
                && floor.getValue(TrapDoorBlock.HALF) == Half.BOTTOM) {
            return (node.y() - 1) + 0.1875;
        }
        if (!floor.isAir() && floor.getFluidState().isEmpty()) {
            VoxelShape shape = floor.getCollisionShape(level, floorPos, CollisionContext.empty());
            if (!shape.isEmpty()) {
                double maxY = shape.max(Direction.Axis.Y);
                if (maxY > 0.125 && maxY < 0.95) {
                    return (node.y() - 1) + maxY;
                }
            }
        }
        return base;
    }

    private record PlacementTarget(BlockPos supportPos, Direction face, Vec3 hitVec) {
    }

    private static PlacementTarget findPlacementSupport(Level level, BlockPos targetPos) {
        for (Direction offsetDir : PLACE_SUPPORT_DIRS) {
            BlockPos supportPos = targetPos.relative(offsetDir);
            if (isSolidBlock(level, supportPos)) {
                Direction hitFace = offsetDir.getOpposite();
                Vec3 hitVec = new Vec3(
                        supportPos.getX() + 0.5 + hitFace.getStepX() * 0.5,
                        supportPos.getY() + 0.5 + hitFace.getStepY() * 0.5,
                        supportPos.getZ() + 0.5 + hitFace.getStepZ() * 0.5
                );
                return new PlacementTarget(supportPos, hitFace, hitVec);
            }
        }
        return null;
    }

    private int ensureBuildingBlockSelected(Minecraft mc) {
        LocalPlayer player = mc.player;
        Inventory inv = player.getInventory();
        int cur = inv.getSelectedSlot();
        if (isSafeBuildingBlock(inv.getItem(cur), mc.level)) {
            return cur;
        }
        for (int i = 0; i < 9; i++) {
            if (isSafeBuildingBlock(inv.getItem(i), mc.level)) {
                inv.setSelectedSlot(i);
                return i;
            }
        }
        // Try swapping from main inventory (9..35) into a spare hotbar slot
        if (mc.gameMode != null && player.containerMenu == player.inventoryMenu) {
            int maxSlot = Math.min(36, inv.getContainerSize());
            for (int i = 9; i < maxSlot; i++) {
                if (isSafeBuildingBlock(inv.getItem(i), mc.level)) {
                    int targetHotbar = inv.getSuitableHotbarSlot();
                    if (targetHotbar < 0 || targetHotbar > 8) {
                        targetHotbar = cur;
                    }
                    mc.gameMode.handleContainerInput(
                            player.inventoryMenu.containerId, i, targetHotbar, ContainerInput.SWAP, player
                    );
                    inv.setSelectedSlot(targetHotbar);
                    return targetHotbar;
                }
            }
        }
        return -1;
    }

    private static boolean isSafeBuildingBlock(ItemStack stack, Level level) {
        if (stack == null || stack.isEmpty() || !(stack.getItem() instanceof BlockItem bi)) {
            return false;
        }
        Block block = bi.getBlock();
        if (block == Blocks.TNT || block == Blocks.MAGMA_BLOCK || block == Blocks.CACTUS
                || block == Blocks.POWDER_SNOW || block == Blocks.SCAFFOLDING
                || block == Blocks.ICE || block == Blocks.PACKED_ICE
                || block == Blocks.BLUE_ICE || block == Blocks.FROSTED_ICE
                || block instanceof Fallable) {
            return false;
        }
        BlockState state = block.defaultBlockState();
        if (state.is(BlockTags.SAND) || state.is(BlockTags.CONCRETE_POWDERS)) {
            return false;
        }
        return state.isCollisionShapeFullBlock(level, BlockPos.ZERO);
    }

    private static boolean isSolidBlock(Level level, BlockPos pos) {
        BlockState s = level.getBlockState(pos);
        if (s.isAir() || !s.getFluidState().isEmpty()) {
            return false;
        }
        if (s.getBlock() instanceof DoorBlock db && db.isOpen(s)) {
            return false;
        }
        if (s.getBlock() instanceof FenceGateBlock
                && s.hasProperty(FenceGateBlock.OPEN)
                && Boolean.TRUE.equals(s.getValue(FenceGateBlock.OPEN))) {
            return false;
        }
        VoxelShape shape = s.getCollisionShape(level, pos, CollisionContext.empty());
        return !shape.isEmpty() && shape.max(Direction.Axis.Y) > 0.125;
    }

    private static boolean isDigComplete(Level level, BlockPos pos, BlockState state) {
        if (state.isAir()) {
            return true;
        }
        VoxelShape shape = state.getCollisionShape(level, pos, CollisionContext.empty());
        return shape.isEmpty() || shape.max(Direction.Axis.Y) <= 0.125;
    }

    private static boolean hasAdjacentLava(Level level, BlockPos pos) {
        if (isLavaAt(level, pos.above())) {
            return true;
        }
        for (int i = 0; i < 4; i++) {
            if (isLavaAt(level, pos.offset(CARDINAL_OFFSETS_X[i], 0, CARDINAL_OFFSETS_Z[i]))) {
                return true;
            }
        }
        return isLavaAt(level, pos.below());
    }

    private static boolean isLavaAt(Level level, BlockPos pos) {
        BlockState s = level.getBlockState(pos);
        FluidState fs = s.getFluidState();
        return (!fs.isEmpty() && fs.is(FluidTags.LAVA)) || s.is(Blocks.LAVA) || s.is(Blocks.LAVA_CAULDRON);
    }

    private static Direction closestFaceTowardEye(Vec3 eye, BlockPos pos) {
        double dx = eye.x - (pos.getX() + 0.5);
        double dy = eye.y - (pos.getY() + 0.5);
        double dz = eye.z - (pos.getZ() + 0.5);
        double ax = Math.abs(dx);
        double ay = Math.abs(dy);
        double az = Math.abs(dz);
        if (ay >= ax && ay >= az) {
            return dy >= 0.0 ? Direction.UP : Direction.DOWN;
        }
        if (ax >= az) {
            return dx >= 0.0 ? Direction.EAST : Direction.WEST;
        }
        return dz >= 0.0 ? Direction.SOUTH : Direction.NORTH;
    }

    // ------------------------------------------------------------------
    // Waypoint advancement & stuck detection
    // ------------------------------------------------------------------

    private void advanceCompletedWaypoints(LocalPlayer player, Level level) {
        while (waypointIndex < waypoints.size()) {
            PathNode node = waypoints.get(waypointIndex);
            double wx = node.x() + 0.5;
            double wy = effectiveStandY(level, node);
            double wz = node.z() + 0.5;
            double horiz = Math.hypot(wx - player.getX(), wz - player.getZ());
            double dy = player.getY() - wy;
            boolean isFinal = !followMode && waypointIndex == waypoints.size() - 1;
            double walkReachXZ = waypointReachThresholdXZ(
                    node.action(), isFinal, followMode, distanceToGoal(player.position()), effectiveTolerance());

            boolean reached = switch (node.action()) {
                case START -> true;
                case WALK, SPRINT, DOOR -> horiz < walkReachXZ && Math.abs(dy) <= 1.25;
                case JUMP_UP -> horiz < 0.65 && player.getY() >= wy - 0.22 && player.getY() <= wy + 1.5;
                case DROP -> horiz < 0.6 && player.getY() <= wy + 0.35;
                case PARKOUR -> horiz < 0.7 && Math.abs(dy) <= 1.1;
                case CLIMB -> horiz < 0.75 && Math.abs(dy) <= 0.45;
                case SWIM -> horiz < 0.75 && Math.abs(dy) <= 1.0;
                case BRIDGE -> pendingPlacedPos == null && placeSubIndex >= node.placeBlocks().size()
                        && horiz < 0.6 && Math.abs(dy) <= 1.1;
                case PILLAR -> pendingPlacedPos == null && placeSubIndex >= node.placeBlocks().size()
                        && player.getY() >= wy - 0.15 && horiz < 0.75;
                case DIG -> activeDigPos == null && digSubIndex >= node.breakBlocks().size()
                        && horiz < 0.6 && Math.abs(dy) <= 1.2;
                case FLY -> horiz < 0.7 && Math.abs(dy) <= 0.65;
            };

            if (reached) {
                advanceIndex();
                continue;
            }

            // Safe lookahead skip for consecutive plain WALK/SPRINT nodes
            if ((node.action() == Action.WALK || node.action() == Action.SPRINT)
                    && waypointIndex + 1 < waypoints.size()) {
                PathNode next = waypoints.get(waypointIndex + 1);
                if ((next.action() == Action.WALK || next.action() == Action.SPRINT)
                        && Math.abs(next.y() - player.getY()) <= 0.6
                        && Math.abs(node.y() - player.getY()) <= 0.6) {
                    double dNext = Math.hypot(next.x() + 0.5 - player.getX(), next.z() + 0.5 - player.getZ());
                    if (horiz < 1.25 && dNext < horiz && !isClosedOpenableDoor(level.getBlockState(new BlockPos(node.x(), node.y(), node.z())))) {
                        advanceIndex();
                        continue;
                    }
                }
            }
            break;
        }
    }

    private void advanceIndex() {
        waypointIndex++;
        digSubIndex = 0;
        placeSubIndex = 0;
        pendingPlacedPos = null;
        pendingPlaceVerifyTicks = 0;
        placeAttempts = 0;
        stuckStage = 0;
    }

    /**
     * Tracks rolling displacement over {@link #STUCK_WINDOW_TICKS}. Triggers auto-jump,
     * side-step, then dynamic replans (up to {@link #MAX_REPLANS}).
     *
     * @return {@code true} if the task terminated (failed) this tick.
     */
    private boolean checkStuck(Minecraft mc, Vec3 pos) {
        if (recoveryCooldownTicks > 0) {
            return false;
        }
        histX[histCursor] = pos.x;
        histY[histCursor] = pos.y;
        histZ[histCursor] = pos.z;
        int oldestIndex = histCount < STUCK_WINDOW_TICKS ? 0 : (histCursor + 1) % STUCK_WINDOW_TICKS;
        histCursor = (histCursor + 1) % STUCK_WINDOW_TICKS;
        if (histCount < STUCK_WINDOW_TICKS) {
            histCount++;
            return false;
        }

        double disp = dist3(pos.x, pos.y, pos.z, histX[oldestIndex], histY[oldestIndex], histZ[oldestIndex]);
        boolean oscillating = isOscillationStuck(
                histX, histY, histZ, STUCK_WINDOW_TICKS, oldestIndex, OSCILLATION_MAX_SPAN, OSCILLATION_MIN_TRAVEL);
        if (disp >= STUCK_DISPLACEMENT_THRESHOLD && !oscillating) {
            if (stuckStage > 0) {
                stuckStage = 0;
            }
            return false;
        }

        // Stuck detected!
        resetStuckHistory();
        stuckStage++;
        if (stuckStage == 1) {
            // Stage 1: auto-jump + brief forward nudge
            context.findService(VirtualInputController.class).ifPresent(v -> v.tapJump(3));
            recoveryCooldownTicks = 10;
            LOG.debug("[oalgomind] Nav {} stuck (stage 1) at {} -> auto-jump", id, fmtPos(pos));
            publishNavEvent("stuck_jump", "WARN", buildTelemetry(pos));
            return false;
        }
        if (stuckStage == 2) {
            // Stage 2: side-step left or right + jump
            recoveryTicksRemaining = SIDESTEP_TICKS;
            recoveryLeft = !recoveryLeft;
            recoveryCooldownTicks = SIDESTEP_TICKS + 8;
            LOG.debug("[oalgomind] Nav {} stuck (stage 2) at {} -> side-step {}",
                    id, fmtPos(pos), recoveryLeft ? "left" : "right");
            publishNavEvent("stuck_sidestep", "WARN", buildTelemetry(pos));
            return false;
        }

        // Stage 3+: dynamic replan (up to MAX_REPLANS)
        ReplanOutcome outcome = attemptReplanOrArrive(mc, "stuck near " + fmtPos(pos) + " (displacement=" + round2(disp) + "m/25t)");
        if (outcome == ReplanOutcome.ARRIVED) {
            return true;
        }
        if (outcome == ReplanOutcome.NO_PATH) {
            fail(mc, "Stuck near " + fmtPos(pos) + " after " + replanCount + " replans (displacement < "
                    + STUCK_DISPLACEMENT_THRESHOLD + "m over " + STUCK_WINDOW_TICKS + " ticks)");
            return true;
        }
        return false;
    }

    private void tickSideStepRecovery(Minecraft mc) {
        recoveryTicksRemaining--;
        boolean jump = recoveryTicksRemaining == SIDESTEP_TICKS - 1 || mc.player.horizontalCollision;
        setMovementInput(true, false, recoveryLeft, !recoveryLeft, jump, false, false);
        if (recoveryTicksRemaining <= 0) {
            clearMovementInput();
        }
    }

    private void resetStuckHistory() {
        histCursor = 0;
        histCount = 0;
    }

    /**
     * Detects ping-pong oscillation stuck loops (e.g. door flaps, slab lips, belt drag, water-bank bounce)
     * where the player keeps moving back and forth within a tiny bounding box over the stuck window.
     */
    static boolean isOscillationStuck(
            double[] xs, double[] ys, double[] zs, int count, double maxSpan, double minTravel) {
        return isOscillationStuck(xs, ys, zs, count, 0, maxSpan, minTravel);
    }

    static boolean isOscillationStuck(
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
            travel += dist3(xs[prev], ys[prev], zs[prev], x, y, z);
            prev = i;
        }
        return (maxX - minX) <= maxSpan
                && (maxY - minY) <= maxSpan
                && (maxZ - minZ) <= maxSpan
                && travel >= minTravel;
    }

    // ------------------------------------------------------------------
    // Planning & replanning (with <= 1.5 ms/tick incremental time-slicing)
    // ------------------------------------------------------------------

    private boolean shouldUseIncrementalSearch(double distToGoal) {
        return !followMode && (distToGoal >= INCREMENTAL_DISTANCE_THRESHOLD || maxExpansions > 2000);
    }

    private PlanResult planInitialTimeSliced(Minecraft mc) {
        if (mc == null || mc.player == null || mc.level == null) {
            return null;
        }
        Vec3 pos = mc.player.position();
        double distToGoal = distanceToGoal(pos);
        if (!shouldUseIncrementalSearch(distToGoal)) {
            return planFromCurrent(mc);
        }
        BlockPos start = mc.player.blockPosition();
        Pathfinder3D.IncrementalSearch search = Pathfinder3D.beginIncremental(
                Pathfinder3D.fromLevel(mc.level),
                start.getX(), start.getY(), start.getZ(),
                this.goal,
                new PlanOptions(maxExpansions, allowSprint)
        );
        if (search.step(INCREMENTAL_BUDGET_NANOS)) {
            PlanResult raw = search.result();
            return maybeRefineReachedPlan(mc, raw, pos, distToGoal);
        }
        this.activeSearch = search;
        this.activeSearchIsReplan = false;
        this.activeSearchReason = "initial incremental path";
        this.initialPlanAttempted = true;
        return search.peekBestPartial();
    }

    private void startIncrementalSearch(Minecraft mc, MovementGoal planGoal, boolean isReplan, String reason) {
        releaseActiveSearch();
        BlockPos start = mc.player.blockPosition();
        this.activeSearch = Pathfinder3D.beginIncremental(
                Pathfinder3D.fromLevel(mc.level),
                start.getX(), start.getY(), start.getZ(),
                planGoal,
                new PlanOptions(maxExpansions, allowSprint)
        );
        this.activeSearchIsReplan = isReplan;
        this.activeSearchReason = reason != null ? reason : "";
        this.initialPlanAttempted = true;
    }

    /**
     * Advances {@link #activeSearch} by one {@code <= 1.5 ms} slice.
     *
     * @return {@code true} if planning finished this tick (task may continue executing waypoints or finished),
     *         {@code false} if more time-slices are needed on subsequent ticks.
     */
    private boolean tickIncrementalSearch(Minecraft mc, Vec3 pos, double distToGoal) {
        Pathfinder3D.IncrementalSearch search = this.activeSearch;
        if (search == null) {
            return true;
        }
        if (!search.step(INCREMENTAL_BUDGET_NANOS)) {
            clearMovementInput();
            return false;
        }
        PlanResult raw = search.result();
        boolean isReplan = this.activeSearchIsReplan;
        String reason = this.activeSearchReason;
        releaseActiveSearch();

        PlanResult plan = maybeRefineReachedPlan(mc, raw, pos, distToGoal);
        if (plan != null && plan.waypoints().size() > 1) {
            consecutiveEmptyPlans = 0;
            applyPlan(pos, plan, isReplan);
            if (isReplan) {
                LOG.info("[oalgomind] Nav {} incremental replan {}/{} ({}) -> {} waypoints (partial={})",
                        id, replanCount, MAX_REPLANS, reason, plan.waypoints().size(), plan.partial());
            }
            return true;
        }
        if (!followMode && raw != null && raw.reached()
                && isWithinArrivalTolerance(distToGoal, effectiveTolerance(), true, false)) {
            succeed(mc, pos);
            return true;
        }
        consecutiveEmptyPlans++;
        if (isReplan || consecutiveEmptyPlans >= MAX_CONSECUTIVE_EMPTY_PLANS) {
            fail(mc, "No reachable path to goal (" + fmtPos(goalTargetVec()) + ")");
            return true;
        }
        ReplanOutcome outcome = attemptReplanOrArrive(mc, reason.isEmpty() ? "incremental plan empty" : reason);
        if (outcome == ReplanOutcome.NO_PATH) {
            fail(mc, "No reachable path to goal (" + fmtPos(goalTargetVec()) + ")");
        }
        return true;
    }

    private void releaseActiveSearch() {
        if (activeSearch != null) {
            activeSearch.release();
            activeSearch = null;
        }
        activeSearchIsReplan = false;
        activeSearchReason = "";
    }

    private PlanResult planFromCurrent(Minecraft mc) {
        if (mc == null || mc.player == null || mc.level == null) {
            return null;
        }
        PlanResult raw = rawPlanFromCurrent(mc, this.goal);
        return maybeRefineReachedPlan(mc, raw, mc.player.position(), distanceToGoal(mc.player.position()));
    }

    private PlanResult rawPlanFromCurrent(Minecraft mc, MovementGoal planGoal) {
        if (mc == null || mc.player == null || mc.level == null || planGoal == null) {
            return null;
        }
        BlockPos start = mc.player.blockPosition();
        Pathfinder3D.VoxelWorldView view = Pathfinder3D.fromLevel(mc.level);
        return Pathfinder3D.findPathWithBudget(
                view,
                start.getX(), start.getY(), start.getZ(),
                planGoal,
                new PlanOptions(maxExpansions, allowSprint),
                INCREMENTAL_BUDGET_NANOS
        );
    }

    /**
     * {@link Pathfinder3D} evaluates tolerance on floored integer block coordinates, whereas
     * {@link NavigationTask} evaluates arrival on continuous player coordinates. When the planner
     * reports {@code reached=true} with only a {@code START} node while continuous distance still
     * exceeds {@link #effectiveTolerance()}, re-plan with a tighter tolerance so the player steps
     * safely closer (preserving all wall/hazard avoidance) instead of failing with no path.
     */
    private PlanResult maybeRefineReachedPlan(Minecraft mc, PlanResult raw, Vec3 pos, double distToGoal) {
        if (followMode || raw == null || !raw.reached() || raw.waypoints().size() > 1) {
            return raw;
        }
        double effTol = effectiveTolerance();
        if (distToGoal <= effTol) {
            return raw;
        }
        MovementGoal refined = refinedToleranceGoal(this.goal, goalTargetVec());
        if (refined == null) {
            return raw;
        }
        BlockPos start = mc.player.blockPosition();
        if (raw.goal() != null
                && start.getX() == raw.goal().x()
                && start.getY() == raw.goal().y()
                && start.getZ() == raw.goal().z()) {
            return raw;
        }
        PlanResult refinedPlan = rawPlanFromCurrent(mc, refined);
        if (refinedPlan != null && refinedPlan.waypoints().size() > 1) {
            return refinedPlan;
        }
        return raw;
    }

    private boolean attemptReplan(Minecraft mc, String reason) {
        return attemptReplanOrArrive(mc, reason) != ReplanOutcome.NO_PATH;
    }

    private ReplanOutcome attemptReplanOrArrive(Minecraft mc, String reason) {
        if (replanCount >= MAX_REPLANS) {
            return ReplanOutcome.NO_PATH;
        }
        replanCount++;
        stopDigging(mc);
        clearMovementInput();
        resetStuckHistory();
        stuckStage = 0;

        Vec3 pos = mc.player.position();
        double distToGoal = distanceToGoal(pos);
        PlanResult raw = rawPlanFromCurrent(mc, this.goal);
        PlanResult plan = maybeRefineReachedPlan(mc, raw, pos, distToGoal);
        if (plan != null && plan.waypoints().size() > 1) {
            applyPlan(pos, plan, true);
            boolean refinedUsed = raw != null && raw.reached() && plan != raw;
            LOG.info("[oalgomind] Nav {} replan {}/{} ({}) -> {} waypoints (partial={}, refined={})",
                    id, replanCount, MAX_REPLANS, reason, plan.waypoints().size(), plan.partial(), refinedUsed);
            JsonObject payload = buildTelemetry(pos);
            payload.addProperty("reason", reason);
            payload.addProperty("refined", refinedUsed);
            publishNavEvent("replan", "INFO", payload);
            return ReplanOutcome.REPLANNED;
        }
        if (!followMode && raw != null && raw.reached()
                && isWithinArrivalTolerance(distToGoal, effectiveTolerance(), true, false)) {
            LOG.info("[oalgomind] Nav {} replan {}/{} ({}) already within voxel tolerance ({}m vs tol={}m) -> arrived",
                    id, replanCount, MAX_REPLANS, reason, round2(distToGoal), round2(effectiveTolerance()));
            succeed(mc, pos);
            return ReplanOutcome.ARRIVED;
        }
        LOG.warn("[oalgomind] Nav {} replan {}/{} ({}) yielded no path", id, replanCount, MAX_REPLANS, reason);
        publishNavEvent("replan_empty", "WARN", buildTelemetry(pos));
        return ReplanOutcome.NO_PATH;
    }

    static double waypointReachThresholdXZ(
            Action action,
            boolean isFinalWaypoint,
            boolean followMode,
            double distToGoal,
            double effectiveTolerance
    ) {
        if (isFinalWaypoint && !followMode && distToGoal > effectiveTolerance
                && (action == Action.WALK || action == Action.SPRINT || action == Action.DOOR)) {
            return FINAL_WAYPOINT_REACH_XZ;
        }
        return 0.55;
    }

    static MovementGoal refinedToleranceGoal(MovementGoal goal, Vec3 goalTarget) {
        if (goal == null || goalTarget == null) {
            return null;
        }
        double effTol = Math.max(0.25, goal.tolerance());
        if (effTol < 1.0) {
            return null;
        }
        double tighterTol = Math.max(0.0, Math.min(0.5, effTol - 1.0));
        return new MovementGoal(
                goalTarget.x, goalTarget.y, goalTarget.z, tighterTol,
                goal.allowDig(), goal.allowPlace(), goal.allowFly(),
                goal.allowParkour(), goal.avoidHazards(), goal.maxTicks()
        );
    }

    static boolean isWithinArrivalTolerance(
            double distToGoal,
            double effectiveTolerance,
            boolean planReached,
            boolean hasCloserRefinedPath
    ) {
        if (distToGoal <= effectiveTolerance) {
            return true;
        }
        return planReached && !hasCloserRefinedPath && distToGoal <= effectiveTolerance + VOXEL_ARRIVAL_SLACK;
    }

    private void applyPlan(Vec3 playerPos, PlanResult plan, boolean keepProgressBase) {
        this.waypoints = plan.waypoints();
        this.waypointIndex = waypoints.size() > 1 ? 1 : 0;
        this.lastPlanPartial = plan.partial();
        this.initialPlanAttempted = true;
        this.digSubIndex = 0;
        this.placeSubIndex = 0;
        this.pendingPlacedPos = null;
        this.pendingPlaceVerifyTicks = 0;
        this.placeAttempts = 0;
        if (!keepProgressBase || this.initialDistToGoal <= 0.0) {
            this.initialDistToGoal = Math.max(0.001, distanceToGoal(playerPos));
        }
        updateTelemetry(playerPos);
    }

    // ------------------------------------------------------------------
    // Terminal state transitions & guaranteed motor cleanup
    // ------------------------------------------------------------------

    private void succeed(Minecraft mc, Vec3 pos) {
        if (isDone()) {
            return;
        }
        this.progress = 1.0;
        this.errorMessage = "";
        this.status = Status.SUCCEEDED;
        updateTelemetry(pos);
        cleanupMotors(mc, "succeeded");
    }

    private void fail(Minecraft mc, String reason) {
        if (isDone()) {
            return;
        }
        this.errorMessage = reason != null ? reason : "Navigation failed";
        this.status = Status.FAILED;
        Vec3 pos = mc != null && mc.player != null ? mc.player.position() : Vec3.ZERO;
        updateTelemetry(pos);
        cleanupMotors(mc, "failed");
    }

    private void cleanupMotors(Minecraft mc, String eventName) {
        if (cleanupDone) {
            return;
        }
        cleanupDone = true;
        releaseActiveSearch();
        context.findService(VirtualInputController.class).ifPresent(VirtualInputController::stopAll);
        context.findService(AimController.class).ifPresent(AimController::stop);
        stopDiggingSafe(mc);
        Vec3 pos = mc != null && mc.player != null ? mc.player.position() : null;
        JsonObject payload = buildTelemetry(pos);
        if (!errorMessage.isEmpty()) {
            payload.addProperty("error", errorMessage);
        }
        String sev = status == Status.FAILED ? "ERROR" : (status == Status.CANCELLED ? "WARN" : "INFO");
        publishNavEvent(eventName, sev, payload);
    }

    private void stopDigging(Minecraft mc) {
        if (activeDigPos != null) {
            if (mc != null && mc.gameMode != null && mc.isSameThread()) {
                mc.gameMode.stopDestroyBlock();
            }
            activeDigPos = null;
            activeDigFace = null;
            activeDigTicks = 0;
        }
    }

    private void stopDiggingSafe(Minecraft mc) {
        if (activeDigPos == null && (mc == null || mc.gameMode == null || !mc.gameMode.isDestroying())) {
            return;
        }
        activeDigPos = null;
        activeDigFace = null;
        activeDigTicks = 0;
        if (mc == null) {
            return;
        }
        if (mc.isSameThread()) {
            if (mc.gameMode != null) {
                mc.gameMode.stopDestroyBlock();
            }
        } else {
            mc.execute(() -> {
                if (mc.gameMode != null) {
                    mc.gameMode.stopDestroyBlock();
                }
            });
        }
    }

    // ------------------------------------------------------------------
    // Motor service adapters (via MindContext)
    // ------------------------------------------------------------------

    private void setMovementInput(
            boolean forward, boolean backward, boolean left, boolean right,
            boolean jump, boolean sneak, boolean sprint) {
        context.findService(VirtualInputController.class).ifPresent(
                v -> v.setMovement(forward, backward, left, right, jump, sneak, sprint, MOVE_LEASE_TICKS)
        );
    }

    private void clearMovementInput() {
        context.findService(VirtualInputController.class).ifPresent(VirtualInputController::clearMovement);
    }

    private void aimLookAt(double tx, double ty, double tz, double speedDegPerTick, boolean hold) {
        context.findService(AimController.class).ifPresent(
                a -> a.lookAt(tx, ty, tz, speedDegPerTick, 0.0, 0.0, hold)
        );
    }

    // ------------------------------------------------------------------
    // Geometry, telemetry, and entity lookup helpers
    // ------------------------------------------------------------------

    private Vec3 goalTargetVec() {
        MovementGoal g = this.goal;
        double tx = isExactInt(g.x()) ? g.x() + 0.5 : g.x();
        double tz = isExactInt(g.z()) ? g.z() + 0.5 : g.z();
        return new Vec3(tx, g.y(), tz);
    }

    private double distanceToGoal(Vec3 playerPos) {
        Vec3 target = goalTargetVec();
        return playerPos.distanceTo(target);
    }

    private double effectiveTolerance() {
        return Math.max(0.25, goal.tolerance());
    }

    private void updateProgress(Vec3 pos) {
        if (followMode) {
            double d = distanceToGoal(pos);
            progress = Math.max(0.0, Math.min(1.0, 1.0 - Math.max(0.0, d - followDistance) / Math.max(1.0, initialDistToGoal)));
            return;
        }
        double distFrac = 1.0 - (distanceToGoal(pos) / Math.max(0.001, initialDistToGoal));
        double wpFrac = waypoints.isEmpty() ? 0.0 : (double) waypointIndex / waypoints.size();
        progress = Math.max(0.0, Math.min(0.99, Math.max(distFrac, wpFrac)));
    }

    private void updateTelemetry(Vec3 pos) {
        this.lastResult = buildTelemetry(pos);
    }

    private JsonObject buildTelemetry(Vec3 pos) {
        JsonObject o = new JsonObject();
        o.addProperty("id", id);
        o.addProperty("status", status.name());
        o.addProperty("followMode", followMode);
        o.addProperty("ticks", ticksElapsed);
        o.addProperty("waypointIndex", waypointIndex);
        o.addProperty("waypointCount", waypoints.size());
        o.addProperty("replans", replanCount);
        o.addProperty("maxReplans", MAX_REPLANS);
        o.addProperty("partial", lastPlanPartial);
        o.addProperty("blocksDug", blocksDug);
        o.addProperty("blocksPlaced", blocksPlaced);
        o.addProperty("doorsOpened", doorsOpened);
        o.add("goal", goal.toJson());
        if (pos != null) {
            JsonObject pObj = new JsonObject();
            pObj.addProperty("x", round2(pos.x));
            pObj.addProperty("y", round2(pos.y));
            pObj.addProperty("z", round2(pos.z));
            o.add("position", pObj);
            o.addProperty("distanceToGoal", round2(distanceToGoal(pos)));
        }
        if (waypointIndex >= 0 && waypointIndex < waypoints.size()) {
            o.add("currentWaypoint", waypoints.get(waypointIndex).toJson());
        }
        if (followMode && targetEntityUuid != null) {
            o.addProperty("targetEntityUuid", targetEntityUuid.toString());
            o.addProperty("followDistance", followDistance);
        }
        if (activeDigPos != null) {
            JsonArray arr = new JsonArray();
            arr.add(activeDigPos.getX());
            arr.add(activeDigPos.getY());
            arr.add(activeDigPos.getZ());
            o.add("diggingBlock", arr);
        }
        return o;
    }

    private void publishNavEvent(String eventName, String severity, JsonObject payload) {
        JsonObject ev = payload != null ? payload.deepCopy() : new JsonObject();
        ev.addProperty("event", eventName);
        try {
            context.publish("nav", severity, ev);
        } catch (Throwable ignored) {
            // Event sink failure must not disrupt navigation tick or cleanup.
        }
    }

    private static Entity findEntity(Level level, int entityId, UUID uuid) {
        if (level == null) {
            return null;
        }
        if (entityId >= 0) {
            Entity e = level.getEntity(entityId);
            if (e != null) {
                return e;
            }
        }
        if (uuid != null && level instanceof net.minecraft.client.multiplayer.ClientLevel clientLevel) {
            for (Entity e : clientLevel.entitiesForRendering()) {
                if (uuid.equals(e.getUUID())) {
                    return e;
                }
            }
        }
        return null;
    }

    private static boolean isExactInt(double v) {
        return Double.isFinite(v) && Math.abs(v - Math.rint(v)) < 1e-6;
    }

    private static double dist3(double x1, double y1, double z1, double x2, double y2, double z2) {
        double dx = x2 - x1;
        double dy = y2 - y1;
        double dz = z2 - z1;
        return Math.sqrt(dx * dx + dy * dy + dz * dz);
    }

    private static double round2(double v) {
        return Double.isFinite(v) ? Math.rint(v * 100.0) / 100.0 : v;
    }

    private static String fmtPos(Vec3 v) {
        return "(" + round2(v.x) + "," + round2(v.y) + "," + round2(v.z) + ")";
    }

    private static Minecraft getClientSafe() {
        try {
            return Minecraft.getInstance();
        } catch (Throwable t) {
            return null;
        }
    }

    private static JsonObject runOnClientThread(Supplier<JsonObject> supplier) {
        Minecraft mc = getClientSafe();
        if (mc == null) {
            return JsonUtil.err("NO_CLIENT", "Minecraft client not available");
        }
        if (mc.isSameThread()) {
            try {
                return supplier.get();
            } catch (Throwable t) {
                return JsonUtil.err("CLIENT_ERROR", String.valueOf(t.getMessage()));
            }
        }
        CompletableFuture<JsonObject> future = new CompletableFuture<>();
        mc.execute(() -> {
            try {
                future.complete(supplier.get());
            } catch (Throwable t) {
                future.complete(JsonUtil.err("CLIENT_ERROR", String.valueOf(t.getMessage())));
            }
        });
        try {
            return future.get(MAIN_THREAD_TIMEOUT_MS, TimeUnit.MILLISECONDS);
        } catch (Exception e) {
            return JsonUtil.err("TIMEOUT", "Timed out waiting for client thread: " + e.getMessage());
        }
    }
}
