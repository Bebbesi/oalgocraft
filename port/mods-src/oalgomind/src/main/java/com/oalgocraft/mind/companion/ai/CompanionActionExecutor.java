package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.SchematicSpec;
import com.oalgocraft.mind.api.SchematicSpec.BlockEntry;
import com.oalgocraft.mind.companion.entity.CompanionFakePlayerBridge;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.schematic.NbtSchematicParser;
import com.oalgocraft.mind.schematic.SchematicData;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Function;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.Container;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.item.equipment.Equippable;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.FallingBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.common.util.FakePlayer;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.item.ItemResource;
import net.neoforged.neoforge.transfer.transaction.Transaction;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Embodied server-side world actions for {@link OalgoCompanionEntity}.
 * <p>
 * Pure server-safe class (no client rendering or optional voice-chat imports).
 * Reuses {@link NbtSchematicParser} and {@link SchematicData} for blueprint building.
 */
public final class CompanionActionExecutor {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind");
    private static final double INTERACT_REACH_SQ = 5.5 * 5.5;
    private static final int MAX_MINE_RADIUS = 32;
    private static final int MAX_MINE_COUNT = 128;

    private static final ConcurrentHashMap<UUID, BehaviorState> BEHAVIORS = new ConcurrentHashMap<>();

    public enum BehaviorMode {
        IDLE,
        FOLLOW,
        STAY,
        GUARD,
        PATROL
    }

    /**
     * Per-companion continuous behavior state read by {@link CompanionGoals}.
     */
    public static final class BehaviorState {
        public volatile BehaviorMode mode = BehaviorMode.IDLE;
        public volatile UUID targetPlayerUuid;
        public volatile double minDist = 2.5;
        public volatile double maxDist = 5.0;
        public volatile double radius = 10.0;
        public volatile BlockPos anchorPos;
        public volatile int patrolAngleIdx = 0;
        public volatile int patrolWaitTicks = 0;
    }

    private CompanionActionExecutor() {
    }

    public static BehaviorState getBehavior(UUID companionId) {
        return BEHAVIORS.computeIfAbsent(companionId, id -> new BehaviorState());
    }

    public static void clearBehavior(UUID companionId) {
        if (companionId != null) {
            BEHAVIORS.remove(companionId);
        }
    }

    // ---- Movement & Behavior Modes ----

    public static JsonObject follow(OalgoCompanionEntity companion, ServerPlayer owner, double minDist, double maxDist) {
        if (companion == null) {
            return err("follow", "Companion is null");
        }
        BehaviorState state = getBehavior(companion.getUUID());
        UUID ownerId = owner != null ? owner.getUUID() : companion.getOwnerUuid();
        if (ownerId == null) {
            return err("follow", "No owner specified to follow");
        }
        state.mode = BehaviorMode.FOLLOW;
        state.targetPlayerUuid = ownerId;
        state.minDist = Math.max(1.5, minDist > 0 ? minDist : 2.5);
        state.maxDist = Math.max(state.minDist + 1.0, maxDist > 0 ? maxDist : 5.0);
        CompanionTaskQueue.get(companion).cancelAll();
        companion.setTarget(null);
        companion.setStatusText("Following owner");

        JsonObject o = ok("follow", "Following owner");
        o.addProperty("ownerUuid", ownerId.toString());
        o.addProperty("minDist", state.minDist);
        o.addProperty("maxDist", state.maxDist);
        return o;
    }

    public static JsonObject stay(OalgoCompanionEntity companion) {
        if (companion == null) {
            return err("stay", "Companion is null");
        }
        BehaviorState state = getBehavior(companion.getUUID());
        state.mode = BehaviorMode.STAY;
        state.anchorPos = companion.blockPosition();
        CompanionTaskQueue.get(companion).cancelAll();
        CompanionPathNavigator.stop(companion);
        companion.setTarget(null);
        companion.setStatusText("Staying here");
        return ok("stay", "Holding position at " + companion.blockPosition().toShortString());
    }

    public static JsonObject come(OalgoCompanionEntity companion, ServerPlayer player) {
        if (companion == null || player == null || !(player.level() instanceof ServerLevel level)) {
            return err("come", "Companion or player missing");
        }
        BehaviorState state = getBehavior(companion.getUUID());
        state.mode = BehaviorMode.FOLLOW;
        state.targetPlayerUuid = player.getUUID();
        state.minDist = 2.0;
        state.maxDist = 4.0;
        CompanionTaskQueue.get(companion).cancelAll();
        boolean sameDim = companion.level().dimension().equals(level.dimension());
        double dist = sameDim ? companion.distanceTo(player) : Double.MAX_VALUE;
        if (dist > 20.0) {
            boolean tp = CompanionPathNavigator.teleportNear(companion, level, player.blockPosition());
            JsonObject o = ok("come", tp ? "Teleported to " + player.getName().getString() : "Failed to teleport");
            o.addProperty("ok", tp);
            o.addProperty("teleported", tp);
            return o;
        }
        CompanionPathNavigator.moveToEntity(companion, player, 1.3);
        JsonObject o = ok("come", "Coming to " + player.getName().getString());
        o.addProperty("teleported", false);
        return o;
    }

    public static JsonObject gotoPos(OalgoCompanionEntity companion, double x, double y, double z) {
        if (companion == null) {
            return err("goto", "Companion is null");
        }
        BehaviorState state = getBehavior(companion.getUUID());
        state.mode = BehaviorMode.IDLE;
        companion.setTarget(null);
        double initialDist = Math.max(1.0, Math.sqrt(CompanionPathNavigator.distanceSq3D(
                companion.getX(), companion.getY(), companion.getZ(), x, y, z)));
        int targetMeters = Math.max(1, (int) Math.round(initialDist));
        long[] startMs = {0L};
        long[] lastProgressMs = {0L};
        double[] bestDist = {initialDist};
        int[] failedAttempts = {0};

        String taskId = CompanionTaskQueue.get(companion).replace("goto", 10, nowMs -> {
            if (companion.isRemoved() || !companion.isAlive()) {
                return CompanionTaskQueue.StepOutcome.failed("Companion removed or dead", "Idle");
            }
            if (startMs[0] == 0L) {
                startMs[0] = nowMs;
                lastProgressMs[0] = nowMs;
            }
            if (nowMs - startMs[0] > 180_000L || nowMs - lastProgressMs[0] > 60_000L) {
                CompanionPathNavigator.stop(companion);
                return CompanionTaskQueue.StepOutcome.failed("Navigation timed out", 0, targetMeters, "Idle");
            }
            double dist = Math.sqrt(CompanionPathNavigator.distanceSq3D(
                    companion.getX(), companion.getY(), companion.getZ(), x, y, z));
            if (dist < bestDist[0] - 0.75) {
                bestDist[0] = dist;
                lastProgressMs[0] = nowMs;
                failedAttempts[0] = 0;
            }
            CompanionPathNavigator.NavResult res = CompanionPathNavigator.moveTo(companion, x, y, z, 1.22, 2.0);
            if (res == CompanionPathNavigator.NavResult.ARRIVED) {
                JsonObject r = ok("goto", "Arrived at " + String.format(Locale.ROOT, "%.1f, %.1f, %.1f", x, y, z));
                return CompanionTaskQueue.StepOutcome.completed(r, targetMeters, targetMeters, "Arrived");
            }
            if (res == CompanionPathNavigator.NavResult.FAILED) {
                failedAttempts[0]++;
                if (failedAttempts[0] >= 2) {
                    CompanionPathNavigator.stop(companion);
                    return CompanionTaskQueue.StepOutcome.failed("Path blocked or unreachable",
                            Math.max(0, targetMeters - (int) Math.round(dist)), targetMeters, "Path blocked");
                }
                // Give one fresh navigation retry after clearing stale NavState.
                CompanionPathNavigator.clearState(companion.getUUID());
            }
            int covered = Math.max(0, Math.min(targetMeters, targetMeters - (int) Math.round(dist)));
            double prog = Math.max(0.05, Math.min(0.95, (double) covered / targetMeters));
            return CompanionTaskQueue.StepOutcome.running(prog, covered, targetMeters,
                    "Going to target (" + (int) Math.round(dist) + "m)");
        });
        JsonObject o = ok("goto", "Navigating to target");
        o.addProperty("taskId", taskId);
        o.addProperty("x", x);
        o.addProperty("y", y);
        o.addProperty("z", z);
        return o;
    }

    public static JsonObject patrol(OalgoCompanionEntity companion, double radius) {
        if (companion == null) {
            return err("patrol", "Companion is null");
        }
        BehaviorState state = getBehavior(companion.getUUID());
        state.mode = BehaviorMode.PATROL;
        state.anchorPos = companion.blockPosition();
        state.radius = Math.max(3.0, Math.min(48.0, radius > 0 ? radius : 10.0));
        state.patrolAngleIdx = 0;
        state.patrolWaitTicks = 0;
        CompanionTaskQueue.get(companion).cancelAll();
        companion.setStatusText("Patrolling (" + (int) state.radius + "m)");
        JsonObject o = ok("patrol", "Patrolling radius " + state.radius);
        o.addProperty("radius", state.radius);
        return o;
    }

    public static JsonObject guard(OalgoCompanionEntity companion, ServerPlayer player, double radius) {
        if (companion == null) {
            return err("guard", "Companion is null");
        }
        BehaviorState state = getBehavior(companion.getUUID());
        UUID targetId = player != null ? player.getUUID() : companion.getOwnerUuid();
        if (targetId == null) {
            return err("guard", "No player specified to guard");
        }
        state.mode = BehaviorMode.GUARD;
        state.targetPlayerUuid = targetId;
        state.radius = Math.max(4.0, Math.min(48.0, radius > 0 ? radius : 12.0));
        state.minDist = 2.5;
        state.maxDist = 5.0;
        CompanionTaskQueue.get(companion).cancelAll();
        companion.setStatusText("Guarding owner");
        JsonObject o = ok("guard", "Guarding radius " + state.radius);
        o.addProperty("playerUuid", targetId.toString());
        o.addProperty("radius", state.radius);
        return o;
    }

    public static JsonObject stop(OalgoCompanionEntity companion) {
        if (companion == null) {
            return err("stop", "Companion is null");
        }
        BehaviorState state = getBehavior(companion.getUUID());
        state.mode = BehaviorMode.IDLE;
        int cancelled = CompanionTaskQueue.get(companion).cancelAll();
        CompanionPathNavigator.stop(companion);
        companion.setTarget(null);
        companion.setActiveTask("");
        companion.setStatusText("Idle");
        JsonObject o = ok("stop", "Stopped all actions");
        o.addProperty("cancelledTasks", cancelled);
        return o;
    }

    // ---- Gathering & World Interactions ----

    public static JsonObject mine(OalgoCompanionEntity companion, String queryOrTag, int count, int radius) {
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return err("mine", "Missing companion or server level");
        }
        String query = (queryOrTag == null || queryOrTag.isBlank()) ? "ore" : queryOrTag.trim().toLowerCase(Locale.ROOT);
        int targetCount = Math.max(1, Math.min(MAX_MINE_COUNT, count > 0 ? count : 8));
        int searchRadius = Math.max(2, Math.min(MAX_MINE_RADIUS, radius > 0 ? radius : 16));

        int[] mined = {0};
        int[] skippedUnsafe = {0};
        int[] rescans = {0};
        int[] breakCooldownTicks = {0};
        BlockPos[] currentTarget = {null};
        BlockPos[] standTarget = {null};
        long[] lastProgressMs = {System.currentTimeMillis()};
        Set<BlockPos> failedPositions = new HashSet<>();
        List<BlockPos> candidates = scanMatchingBlocks(level, companion.blockPosition(), searchRadius,
                state -> matchesBlockQuery(state, query), targetCount * 3 + 16);

        String taskId = CompanionTaskQueue.get(companion).replace("mine", 20, nowMs -> {
            if (companion.isRemoved() || !companion.isAlive()) {
                return CompanionTaskQueue.StepOutcome.failed("Companion removed or dead", mined[0], targetCount, "Idle");
            }
            if (mined[0] >= targetCount) {
                collectNearbyDrops(level, companion, companion.blockPosition(), 3.5);
                JsonObject r = ok("mine", "Mined " + mined[0] + " block(s) matching '" + query + "'");
                r.addProperty("mined", mined[0]);
                r.addProperty("target", targetCount);
                r.addProperty("skippedUnsafe", skippedUnsafe[0]);
                return CompanionTaskQueue.StepOutcome.completed(r, mined[0], targetCount, "Mined " + mined[0]);
            }
            if (breakCooldownTicks[0] > 0) {
                breakCooldownTicks[0]--;
                return CompanionTaskQueue.StepOutcome.running((double) mined[0] / targetCount, mined[0], targetCount,
                        "Mining " + query + " (" + mined[0] + "/" + targetCount + ")");
            }
            if (currentTarget[0] == null) {
                pickNextCandidate(level, companion, candidates, failedPositions, query, skippedUnsafe, currentTarget, standTarget);
                if (currentTarget[0] == null && rescans[0] < 4) {
                    rescans[0]++;
                    int expanded = Math.min(MAX_MINE_RADIUS, searchRadius + rescans[0] * 4);
                    List<BlockPos> fresh = scanMatchingBlocks(level, companion.blockPosition(), expanded,
                            state -> matchesBlockQuery(state, query), targetCount * 3 + 16);
                    for (BlockPos p : fresh) {
                        if (!failedPositions.contains(p)) {
                            candidates.add(p);
                        }
                    }
                    pickNextCandidate(level, companion, candidates, failedPositions, query, skippedUnsafe, currentTarget, standTarget);
                }
                if (currentTarget[0] == null) {
                    collectNearbyDrops(level, companion, companion.blockPosition(), 3.5);
                    if (mined[0] == 0) {
                        return CompanionTaskQueue.StepOutcome.failed(
                                "No safe blocks matching '" + query + "' found within radius " + searchRadius,
                                0, targetCount, "No blocks found");
                    }
                    JsonObject r = ok("mine", "No more safe blocks matching '" + query + "' (mined " + mined[0] + "/" + targetCount + ")");
                    r.addProperty("mined", mined[0]);
                    r.addProperty("target", targetCount);
                    r.addProperty("skippedUnsafe", skippedUnsafe[0]);
                    return CompanionTaskQueue.StepOutcome.completed(r, mined[0], targetCount, "Mined " + mined[0]);
                }
                lastProgressMs[0] = nowMs;
            }

            BlockPos target = currentTarget[0];
            if (!level.isLoaded(target) || level.getBlockState(target).isAir()
                    || !matchesBlockQuery(level.getBlockState(target), query)) {
                currentTarget[0] = null;
                standTarget[0] = null;
                return CompanionTaskQueue.StepOutcome.running((double) mined[0] / targetCount, mined[0], targetCount,
                        "Scanning next " + query + " (" + mined[0] + "/" + targetCount + ")");
            }
            if (nowMs - lastProgressMs[0] > 18_000L) {
                failedPositions.add(target);
                currentTarget[0] = null;
                standTarget[0] = null;
                return CompanionTaskQueue.StepOutcome.running((double) mined[0] / targetCount, mined[0], targetCount,
                        "Skipping unreachable block (" + mined[0] + "/" + targetCount + ")");
            }
            double eyeDistSq = companion.getEyePosition().distanceToSqr(Vec3.atCenterOf(target));
            if (eyeDistSq > INTERACT_REACH_SQ) {
                BlockPos navGoal = standTarget[0] != null ? standTarget[0] : target;
                CompanionPathNavigator.NavResult navRes = CompanionPathNavigator.moveTo(
                        companion, navGoal.getX() + 0.5, navGoal.getY(), navGoal.getZ() + 0.5, 1.25, 1.6);
                if (navRes == CompanionPathNavigator.NavResult.FAILED) {
                    failedPositions.add(target);
                    currentTarget[0] = null;
                    standTarget[0] = null;
                    return CompanionTaskQueue.StepOutcome.running((double) mined[0] / targetCount, mined[0], targetCount,
                            "Rerouting to next " + query + " (" + mined[0] + "/" + targetCount + ")");
                }
                return CompanionTaskQueue.StepOutcome.running((double) mined[0] / targetCount, mined[0], targetCount,
                        "Approaching " + query + " (" + mined[0] + "/" + targetCount + ")");
            }

            CompanionPathNavigator.stop(companion);
            companion.getLookControl().setLookAt(target.getX() + 0.5, target.getY() + 0.5, target.getZ() + 0.5);
            if (!isBlockSafeToMine(level, target, companion.blockPosition())) {
                skippedUnsafe[0]++;
                failedPositions.add(target);
                currentTarget[0] = null;
                standTarget[0] = null;
                return CompanionTaskQueue.StepOutcome.running((double) mined[0] / targetCount, mined[0], targetCount,
                        "Avoided hazard");
            }
            CompanionFakePlayerBridge.ActionResult br = companion.getFakePlayerBridge().breakBlock(companion, target);
            if (br.ok()) {
                mined[0]++;
                lastProgressMs[0] = nowMs;
                breakCooldownTicks[0] = 4;
                collectNearbyDrops(level, companion, target, 3.2);
            } else {
                failedPositions.add(target);
            }
            currentTarget[0] = null;
            standTarget[0] = null;
            return CompanionTaskQueue.StepOutcome.running((double) mined[0] / targetCount, mined[0], targetCount,
                    "Mining " + query + " (" + mined[0] + "/" + targetCount + ")");
        });

        JsonObject o = ok("mine", "Mining up to " + targetCount + " '" + query + "' (radius " + searchRadius + ")");
        o.addProperty("taskId", taskId);
        o.addProperty("query", query);
        o.addProperty("count", targetCount);
        o.addProperty("foundCandidates", candidates.size());
        return o;
    }

    public static JsonObject chop(OalgoCompanionEntity companion, int count, int radius, boolean replant) {
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return err("chop", "Missing companion or server level");
        }
        int targetCount = Math.max(1, Math.min(MAX_MINE_COUNT, count > 0 ? count : 16));
        int searchRadius = Math.max(3, Math.min(MAX_MINE_RADIUS, radius > 0 ? radius : 16));

        List<BlockPos> logs = scanMatchingBlocks(level, companion.blockPosition(), searchRadius,
                CompanionActionExecutor::isLogBlockState, targetCount * 3 + 20);
        sortLogsBottomUp(logs, companion.blockPosition());

        int[] chopped = {0};
        int[] replanted = {0};
        int[] rescans = {0};
        int[] breakCooldownTicks = {0};
        BlockPos[] currentTarget = {null};
        BlockPos[] standTarget = {null};
        long[] lastMs = {System.currentTimeMillis()};
        Set<BlockPos> failedLogs = new HashSet<>();

        String taskId = CompanionTaskQueue.get(companion).replace("chop", 20, nowMs -> {
            if (companion.isRemoved() || !companion.isAlive()) {
                return CompanionTaskQueue.StepOutcome.failed("Companion removed or dead", chopped[0], targetCount, "Idle");
            }
            if (chopped[0] >= targetCount) {
                collectNearbyDrops(level, companion, companion.blockPosition(), 4.0);
                JsonObject r = ok("chop", "Chopped " + chopped[0] + " log(s), replanted " + replanted[0]);
                r.addProperty("chopped", chopped[0]);
                r.addProperty("target", targetCount);
                r.addProperty("replanted", replanted[0]);
                return CompanionTaskQueue.StepOutcome.completed(r, chopped[0], targetCount, "Chopped " + chopped[0]);
            }
            if (breakCooldownTicks[0] > 0) {
                breakCooldownTicks[0]--;
                return CompanionTaskQueue.StepOutcome.running((double) chopped[0] / targetCount, chopped[0], targetCount,
                        "Chopping wood (" + chopped[0] + "/" + targetCount + ")");
            }
            if (currentTarget[0] == null) {
                pickNextLog(level, companion, logs, failedLogs, currentTarget, standTarget);
                if (currentTarget[0] == null && rescans[0] < 4) {
                    rescans[0]++;
                    int expanded = Math.min(MAX_MINE_RADIUS, searchRadius + rescans[0] * 4);
                    List<BlockPos> fresh = scanMatchingBlocks(level, companion.blockPosition(), expanded,
                            CompanionActionExecutor::isLogBlockState, targetCount * 3 + 20);
                    sortLogsBottomUp(fresh, companion.blockPosition());
                    for (BlockPos p : fresh) {
                        if (!failedLogs.contains(p)) {
                            logs.add(p);
                        }
                    }
                    pickNextLog(level, companion, logs, failedLogs, currentTarget, standTarget);
                }
                if (currentTarget[0] == null) {
                    collectNearbyDrops(level, companion, companion.blockPosition(), 4.0);
                    if (chopped[0] == 0) {
                        return CompanionTaskQueue.StepOutcome.failed(
                                "No reachable logs/trees found within radius " + searchRadius,
                                0, targetCount, "No trees found");
                    }
                    JsonObject r = ok("chop", "Finished chopping " + chopped[0] + " log(s), replanted " + replanted[0]);
                    r.addProperty("chopped", chopped[0]);
                    r.addProperty("target", targetCount);
                    r.addProperty("replanted", replanted[0]);
                    return CompanionTaskQueue.StepOutcome.completed(r, chopped[0], targetCount, "Chopped " + chopped[0]);
                }
                lastMs[0] = nowMs;
            }

            BlockPos target = currentTarget[0];
            if (!level.isLoaded(target) || !isLogBlockState(level.getBlockState(target))) {
                currentTarget[0] = null;
                standTarget[0] = null;
                return CompanionTaskQueue.StepOutcome.running((double) chopped[0] / targetCount, chopped[0], targetCount,
                        "Next log (" + chopped[0] + "/" + targetCount + ")");
            }
            if (nowMs - lastMs[0] > 18_000L) {
                failedLogs.add(target);
                currentTarget[0] = null;
                standTarget[0] = null;
                return CompanionTaskQueue.StepOutcome.running((double) chopped[0] / targetCount, chopped[0], targetCount,
                        "Skipping unreachable log (" + chopped[0] + "/" + targetCount + ")");
            }
            double eyeDistSq = companion.getEyePosition().distanceToSqr(Vec3.atCenterOf(target));
            if (eyeDistSq > INTERACT_REACH_SQ) {
                BlockPos navGoal = standTarget[0] != null ? standTarget[0] : target;
                CompanionPathNavigator.NavResult navRes = CompanionPathNavigator.moveTo(
                        companion, navGoal.getX() + 0.5, navGoal.getY(), navGoal.getZ() + 0.5, 1.25, 1.6);
                if (navRes == CompanionPathNavigator.NavResult.FAILED) {
                    failedLogs.add(target);
                    currentTarget[0] = null;
                    standTarget[0] = null;
                    return CompanionTaskQueue.StepOutcome.running((double) chopped[0] / targetCount, chopped[0], targetCount,
                            "Rerouting to next tree (" + chopped[0] + "/" + targetCount + ")");
                }
                return CompanionTaskQueue.StepOutcome.running((double) chopped[0] / targetCount, chopped[0], targetCount,
                        "Moving to tree (" + chopped[0] + "/" + targetCount + ")");
            }

            CompanionPathNavigator.stop(companion);
            companion.getLookControl().setLookAt(target.getX() + 0.5, target.getY() + 0.5, target.getZ() + 0.5);
            BlockState below = level.getBlockState(target.below());
            boolean isStump = isPlantableSoil(below);
            String saplingId = saplingForLog(level.getBlockState(target));
            CompanionFakePlayerBridge.ActionResult br = companion.getFakePlayerBridge().breakBlock(companion, target);
            if (br.ok()) {
                chopped[0]++;
                lastMs[0] = nowMs;
                breakCooldownTicks[0] = 4;
                collectNearbyDrops(level, companion, target, 3.8);
                // Discover connected upper trunk logs so the entire tree is chopped cleanly before moving on.
                enqueueConnectedTrunkLogs(level, target, logs, failedLogs);
                if (replant && isStump && saplingId != null) {
                    int slot = companion.getInventory().findItem(saplingId);
                    if (slot < 0) {
                        slot = companion.getInventory().findItem("sapling");
                    }
                    if (slot >= 0) {
                        swapToSelectedHotbar(companion, slot);
                        companion.syncEquipmentFromInventory();
                        CompanionFakePlayerBridge.ActionResult pr = companion.getFakePlayerBridge()
                                .placeBlock(companion, target, Direction.UP, InteractionHand.MAIN_HAND);
                        if (pr.ok()) {
                            replanted[0]++;
                        }
                    }
                }
            } else {
                failedLogs.add(target);
            }
            currentTarget[0] = null;
            standTarget[0] = null;
            return CompanionTaskQueue.StepOutcome.running((double) chopped[0] / targetCount, chopped[0], targetCount,
                    "Chopping wood (" + chopped[0] + "/" + targetCount + ")");
        });

        JsonObject o = ok("chop", "Chopping up to " + targetCount + " log(s)");
        o.addProperty("taskId", taskId);
        o.addProperty("count", targetCount);
        o.addProperty("foundLogs", logs.size());
        o.addProperty("replant", replant);
        return o;
    }

    public static JsonObject breakBlock(OalgoCompanionEntity companion, BlockPos pos) {
        if (companion == null || pos == null || !(companion.level() instanceof ServerLevel level)) {
            return err("break_block", "Missing companion, level, or pos");
        }
        if (!isBlockSafeToMine(level, pos)) {
            return err("break_block", "Refused unsafe break (lava/void/falling hazard) at " + pos.toShortString());
        }
        return companion.getFakePlayerBridge().breakBlock(companion, pos).toJson();
    }

    public static JsonObject placeBlock(OalgoCompanionEntity companion, BlockPos pos, String itemId, Direction face) {
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return err("place_block", "Missing companion or server level");
        }
        if (itemId != null && !itemId.isBlank()) {
            int slot = companion.getInventory().findItem(itemId);
            if (slot < 0) {
                return err("place_block", "Item not found in companion inventory: " + itemId);
            }
            swapToSelectedHotbar(companion, slot);
            companion.syncEquipmentFromInventory();
        } else if (companion.getInventory().getMainHand().isEmpty()) {
            return err("place_block", "No block in main hand to place");
        }
        BlockPos targetPos = pos != null ? pos : findBestPlacePos(level, companion);
        if (targetPos == null) {
            return err("place_block", "No open ground spot next to companion to place block");
        }
        JsonObject res = companion.getFakePlayerBridge()
                .placeBlock(companion, targetPos, face != null ? face : Direction.UP, InteractionHand.MAIN_HAND)
                .toJson();
        companion.syncEquipmentFromInventory();
        return res;
    }

    private static BlockPos findBestPlacePos(ServerLevel level, OalgoCompanionEntity companion) {
        BlockPos base = companion.blockPosition();
        Direction facing = companion.getDirection();
        List<BlockPos> candidates = List.of(
                base.relative(facing),
                base.relative(facing.getClockWise()),
                base.relative(facing.getCounterClockWise()),
                base.relative(facing.getOpposite()),
                base.relative(facing, 2),
                base.relative(facing).above(),
                base.relative(facing).below()
        );
        AABB selfBox = companion.getBoundingBox();
        for (BlockPos cand : candidates) {
            if (!level.isLoaded(cand)) {
                continue;
            }
            BlockState atCand = level.getBlockState(cand);
            if (!atCand.canBeReplaced()) {
                continue;
            }
            BlockState below = level.getBlockState(cand.below());
            if (below.isAir() || below.canBeReplaced()) {
                continue;
            }
            if (selfBox.intersects(new AABB(cand))) {
                continue;
            }
            return cand;
        }
        return null;
    }

    public static JsonObject dropItem(OalgoCompanionEntity companion, String query, int count) {
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return err("drop", "Missing companion or server level");
        }
        CompanionInventory inv = companion.getInventory();
        String filter = query == null ? "" : query.trim();
        String lower = filter.toLowerCase(Locale.ROOT);
        boolean dropAll = lower.equals("all") || lower.equals("tutto") || lower.equals("everything");
        boolean dropHand = filter.isEmpty() || lower.equals("hand") || lower.equals("held")
                || lower.equals("mano") || lower.equals("mainhand");

        int remaining = count > 0 ? Math.min(count, 2304) : (dropAll ? 2304 : 64);
        int dropped = 0;
        String lastItemId = "";
        String lastItemName = "";
        Vec3 look = companion.getLookAngle();
        double dropX = companion.getX() + look.x * 0.45;
        double dropY = companion.getEyeY() - 0.3;
        double dropZ = companion.getZ() + look.z * 0.45;

        if (dropHand) {
            int slot = inv.getSelectedHotbar();
            ItemStack handStack = inv.getItem(slot);
            if (handStack.isEmpty()) {
                slot = -1;
                for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
                    if (!inv.getItem(i).isEmpty()) {
                        slot = i;
                        handStack = inv.getItem(i);
                        break;
                    }
                }
            }
            if (slot < 0 || handStack.isEmpty()) {
                return err("drop", "Companion has no items to drop");
            }
            int take = count > 0 ? Math.min(remaining, handStack.getCount()) : handStack.getCount();
            lastItemId = BuiltInRegistries.ITEM.getKey(handStack.getItem()).toString();
            lastItemName = handStack.getHoverName().getString();
            ItemStack tossed = inv.removeItem(slot, take);
            if (!tossed.isEmpty()) {
                ItemEntity entity = new ItemEntity(level, dropX, dropY, dropZ, tossed);
                entity.setDeltaMovement(look.x * 0.25, 0.15, look.z * 0.25);
                entity.setPickUpDelay(20);
                level.addFreshEntity(entity);
                dropped += tossed.getCount();
            }
        } else {
            for (int i = 0; i < CompanionInventory.MAIN_SIZE && remaining > 0; i++) {
                ItemStack stack = inv.getItem(i);
                if (stack.isEmpty() || (!dropAll && !matchesStackQuery(stack, filter))) {
                    continue;
                }
                int take = Math.min(remaining, stack.getCount());
                lastItemId = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
                lastItemName = stack.getHoverName().getString();
                ItemStack tossed = inv.removeItem(i, take);
                if (!tossed.isEmpty()) {
                    ItemEntity entity = new ItemEntity(level, dropX, dropY, dropZ, tossed);
                    entity.setDeltaMovement(look.x * 0.25, 0.15, look.z * 0.25);
                    entity.setPickUpDelay(20);
                    level.addFreshEntity(entity);
                    dropped += tossed.getCount();
                    remaining -= tossed.getCount();
                }
            }
        }

        if (dropped > 0) {
            companion.suppressItemPickup(100);
            companion.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, true);
            companion.syncEquipmentFromInventory();
        }

        JsonObject o = ok("drop", dropped > 0
                ? "Dropped " + dropped + "x " + (lastItemName.isEmpty() ? lastItemId : lastItemName)
                : "Item not found in inventory: " + filter);
        o.addProperty("ok", dropped > 0);
        o.addProperty("dropped", dropped);
        o.addProperty("itemId", lastItemId);
        o.addProperty("itemName", lastItemName);
        return o;
    }

    public static JsonObject interactBlock(OalgoCompanionEntity companion, BlockPos pos, Direction face) {
        if (companion == null || pos == null) {
            return err("interact_block", "Missing companion or pos");
        }
        return companion.getFakePlayerBridge()
                .useItemOn(companion, pos, face != null ? face : Direction.UP, InteractionHand.MAIN_HAND, Vec3.atCenterOf(pos))
                .toJson();
    }

    public static JsonObject useItem(OalgoCompanionEntity companion, InteractionHand hand) {
        if (companion == null) {
            return err("use_item", "Missing companion");
        }
        return companion.getFakePlayerBridge()
                .useItem(companion, hand != null ? hand : InteractionHand.MAIN_HAND)
                .toJson();
    }

    public static JsonObject interactEntity(OalgoCompanionEntity companion, UUID entityUuid) {
        if (companion == null || entityUuid == null || !(companion.level() instanceof ServerLevel level)) {
            return err("interact_entity", "Missing companion, level, or entity UUID");
        }
        Entity target = level.getEntity(entityUuid);
        if (target == null) {
            return err("interact_entity", "Entity not found: " + entityUuid);
        }
        try {
            FakePlayer fp = companion.getFakePlayerBridge().getOrCreate(level);
            companion.getFakePlayerBridge().syncFrom(companion, fp);
            InteractionResult res = fp.interactOn(target, InteractionHand.MAIN_HAND, target.position());
            companion.getFakePlayerBridge().syncBackTo(fp, companion);
            JsonObject o = ok("interact_entity", "Interacted with " + target.getName().getString());
            o.addProperty("entityUuid", entityUuid.toString());
            o.addProperty("result", res != null ? res.getClass().getSimpleName() : "null");
            o.addProperty("consumed", res != null && res.consumesAction());
            return o;
        } catch (Exception | LinkageError t) {
            LOG.warn("[oalgomind] interactEntity failed for {}: {}", entityUuid, t.toString());
            return err("interact_entity", t.getClass().getSimpleName() + ": " + t.getMessage());
        }
    }

    public static JsonObject craft(OalgoCompanionEntity companion, String recipeOrItemId, int count) {
        return CompanionCraftingHelper.craft(companion, recipeOrItemId, count);
    }

    // ---- Container Transfer (Vanilla Container + NeoForge Transfer API) ----

    public static JsonObject storeToContainer(OalgoCompanionEntity companion, BlockPos pos, String filter) {
        if (companion == null || pos == null || !(companion.level() instanceof ServerLevel level)) {
            return err("store", "Missing companion, level, or pos");
        }
        if (!level.isLoaded(pos)) {
            return err("store", "Chunk not loaded at " + pos.toShortString());
        }
        String query = filter == null ? "" : filter.trim();
        CompanionInventory inv = companion.getInventory();
        int moved = 0;

        BlockEntity be = level.getBlockEntity(pos);
        if (be instanceof Container container) {
            for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
                ItemStack stack = inv.getItem(i);
                if (stack.isEmpty() || (!query.isEmpty() && !matchesStackQuery(stack, query))) {
                    continue;
                }
                int before = stack.getCount();
                ItemStack leftover = insertIntoVanillaContainer(container, stack.copy());
                int inserted = before - leftover.getCount();
                if (inserted > 0) {
                    inv.setItem(i, leftover);
                    moved += inserted;
                }
            }
            if (moved > 0) {
                container.setChanged();
                companion.syncEquipmentFromInventory();
            }
            JsonObject o = ok("store", "Stored " + moved + " item(s) in container");
            o.addProperty("moved", moved);
            o.addProperty("backend", "vanilla_container");
            return o;
        }

        ResourceHandler<ItemResource> handler = level.getCapability(Capabilities.Item.BLOCK, pos, Direction.UP);
        if (handler == null) {
            handler = level.getCapability(Capabilities.Item.BLOCK, pos, null);
        }
        if (handler != null) {
            for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
                ItemStack stack = inv.getItem(i);
                if (stack.isEmpty() || (!query.isEmpty() && !matchesStackQuery(stack, query))) {
                    continue;
                }
                ItemResource res = ItemResource.of(stack);
                int inserted;
                try (Transaction tx = Transaction.openRoot()) {
                    inserted = handler.insert(res, stack.getCount(), tx);
                    if (inserted > 0) {
                        tx.commit();
                    }
                }
                if (inserted > 0) {
                    stack.shrink(inserted);
                    inv.setItem(i, stack.isEmpty() ? ItemStack.EMPTY : stack);
                    moved += inserted;
                }
            }
            if (moved > 0) {
                companion.syncEquipmentFromInventory();
            }
            JsonObject o = ok("store", "Stored " + moved + " item(s) via item capability");
            o.addProperty("moved", moved);
            o.addProperty("backend", "neoforge_transfer");
            return o;
        }

        return err("store", "No container or item capability at " + pos.toShortString());
    }

    public static JsonObject takeFromContainer(OalgoCompanionEntity companion, BlockPos pos, String query, int count) {
        if (companion == null || pos == null || !(companion.level() instanceof ServerLevel level)) {
            return err("take", "Missing companion, level, or pos");
        }
        if (!level.isLoaded(pos)) {
            return err("take", "Chunk not loaded at " + pos.toShortString());
        }
        int remaining = count > 0 ? Math.min(count, 2304) : 64;
        String filter = query == null ? "" : query.trim();
        CompanionInventory inv = companion.getInventory();
        int moved = 0;

        BlockEntity be = level.getBlockEntity(pos);
        if (be instanceof Container container) {
            for (int i = 0; i < container.getContainerSize() && remaining > 0; i++) {
                ItemStack stack = container.getItem(i);
                if (stack.isEmpty() || (!filter.isEmpty() && !matchesStackQuery(stack, filter))) {
                    continue;
                }
                int want = Math.min(remaining, stack.getCount());
                ItemStack extracted = stack.copyWithCount(want);
                ItemStack leftover = inv.addItem(extracted);
                int accepted = want - leftover.getCount();
                if (accepted > 0) {
                    stack.shrink(accepted);
                    container.setItem(i, stack.isEmpty() ? ItemStack.EMPTY : stack);
                    moved += accepted;
                    remaining -= accepted;
                }
            }
            if (moved > 0) {
                container.setChanged();
                companion.syncEquipmentFromInventory();
            }
            JsonObject o = ok("take", "Took " + moved + " item(s) from container");
            o.addProperty("moved", moved);
            o.addProperty("backend", "vanilla_container");
            return o;
        }

        ResourceHandler<ItemResource> handler = level.getCapability(Capabilities.Item.BLOCK, pos, Direction.UP);
        if (handler == null) {
            handler = level.getCapability(Capabilities.Item.BLOCK, pos, null);
        }
        if (handler != null) {
            for (int slot = 0; slot < handler.size() && remaining > 0; slot++) {
                ItemResource res = handler.getResource(slot);
                if (res.isEmpty()) {
                    continue;
                }
                int available = handler.getAmountAsInt(slot);
                if (available <= 0) {
                    continue;
                }
                ItemStack preview = res.toStack(Math.min(available, Math.max(1, res.getMaxStackSize())));
                if (!filter.isEmpty() && !matchesStackQuery(preview, filter)) {
                    continue;
                }
                int want = Math.min(remaining, available);
                int accepted = 0;
                try (Transaction tx = Transaction.openRoot()) {
                    int got = handler.extract(slot, res, want, tx);
                    if (got > 0) {
                        ItemStack stack = res.toStack(got);
                        ItemStack leftover = inv.addItem(stack);
                        accepted = got - leftover.getCount();
                        if (accepted == got) {
                            tx.commit();
                        }
                    }
                }
                if (accepted > 0) {
                    moved += accepted;
                    remaining -= accepted;
                }
            }
            if (moved > 0) {
                companion.syncEquipmentFromInventory();
            }
            JsonObject o = ok("take", "Took " + moved + " item(s) via item capability");
            o.addProperty("moved", moved);
            o.addProperty("backend", "neoforge_transfer");
            return o;
        }

        return err("take", "No container or item capability at " + pos.toShortString());
    }

    public static JsonObject giveToOwner(OalgoCompanionEntity companion, String query, int count) {
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return err("give", "Missing companion or server level");
        }
        ServerPlayer owner = companion.findOnlineOwner().orElse(null);
        if (owner == null) {
            return err("give", "Owner is not online");
        }
        String filter = query == null ? "" : query.trim();
        String lowerFilter = filter.toLowerCase(Locale.ROOT);
        CompanionInventory inv = companion.getInventory();
        if (filter.isEmpty() || lowerFilter.equals("hand") || lowerFilter.equals("held")
                || lowerFilter.equals("mano") || lowerFilter.equals("mainhand")) {
            ItemStack hand = inv.getMainHand();
            if (hand.isEmpty()) {
                for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
                    if (!inv.getItem(i).isEmpty()) {
                        hand = inv.getItem(i);
                        break;
                    }
                }
            }
            if (hand.isEmpty()) {
                return err("give", "Companion inventory is empty");
            }
            filter = BuiltInRegistries.ITEM.getKey(hand.getItem()).toString();
        }
        int remaining = count > 0 ? Math.min(count, 2304) : 1;
        int given = 0;
        for (int i = 0; i < CompanionInventory.MAIN_SIZE && remaining > 0; i++) {
            ItemStack stack = inv.getItem(i);
            if (stack.isEmpty() || !matchesStackQuery(stack, filter)) {
                continue;
            }
            int take = Math.min(remaining, stack.getCount());
            ItemStack gift = inv.removeItem(i, take);
            if (!owner.addItem(gift) && !gift.isEmpty()) {
                ItemEntity drop = new ItemEntity(level, owner.getX(), owner.getY() + 0.5, owner.getZ(), gift);
                drop.setNoPickUpDelay();
                level.addFreshEntity(drop);
            }
            given += take;
            remaining -= take;
        }
        companion.syncEquipmentFromInventory();
        JsonObject o = ok("give", given > 0
                ? "Gave " + given + "x " + filter + " to " + owner.getName().getString()
                : "Item not found in inventory: " + filter);
        o.addProperty("ok", given > 0);
        o.addProperty("given", given);
        return o;
    }

    public static JsonObject equip(OalgoCompanionEntity companion, String queryOrAuto) {
        if (companion == null) {
            return err("equip", "Missing companion");
        }
        CompanionInventory inv = companion.getInventory();
        String q = (queryOrAuto == null || queryOrAuto.isBlank()) ? "auto" : queryOrAuto.trim();
        if (q.equalsIgnoreCase("auto") || q.equalsIgnoreCase("best")) {
            int armorUp = inv.autoEquipBestArmor();
            int weaponSlot = inv.selectBestWeapon();
            companion.syncEquipmentFromInventory();
            JsonObject o = ok("equip", "Auto-equipped best armor (+" + armorUp + ") and weapon slot " + weaponSlot);
            o.addProperty("armorUpgraded", armorUp);
            o.addProperty("weaponSlot", weaponSlot);
            return o;
        }
        int slot = inv.findItem(q);
        if (slot < 0) {
            return err("equip", "Item not found in inventory: " + q);
        }
        ItemStack stack = inv.getItem(slot);
        Equippable eq = stack.get(net.minecraft.core.component.DataComponents.EQUIPPABLE);
        if (eq != null && CompanionInventory.armorIndexForSlot(eq.slot()) >= 0) {
            EquipmentSlot armorSlot = eq.slot();
            ItemStack prev = inv.getArmor(armorSlot);
            inv.setArmor(armorSlot, stack.copy());
            inv.setItem(slot, prev);
            companion.syncEquipmentFromInventory();
            JsonObject o = ok("equip", "Equipped armor in " + armorSlot.getName());
            o.addProperty("slot", armorSlot.getName());
            return o;
        }
        int hotbar = swapToSelectedHotbar(companion, slot);
        companion.syncEquipmentFromInventory();
        JsonObject o = ok("equip", "Equipped " + stack.getHoverName().getString() + " in main hand");
        o.addProperty("hotbarSlot", hotbar);
        return o;
    }

    public static JsonObject eat(OalgoCompanionEntity companion) {
        if (companion == null) {
            return err("eat", "Missing companion");
        }
        boolean ate = companion.tryAutoEat();
        JsonObject o = ate ? ok("eat", "Ate food (food=" + companion.getFoodLevel() + "/20)")
                : err("eat", "No edible food in inventory");
        o.addProperty("foodLevel", companion.getFoodLevel());
        return o;
    }

    public static JsonObject attack(OalgoCompanionEntity companion, String uuidOrType) {
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return err("attack", "Missing companion or server level");
        }
        String query = uuidOrType == null ? "" : uuidOrType.trim();
        LivingEntity target = resolveAttackTarget(level, companion, query);
        if (target == null) {
            return err("attack", "No valid target found matching '" + query + "'");
        }
        companion.getInventory().autoEquipBestArmor();
        companion.getInventory().selectBestWeapon();
        companion.syncEquipmentFromInventory();
        companion.setTarget(target);
        companion.setStatusText("Attacking " + target.getName().getString());

        UUID targetUuid = target.getUUID();
        float initialHp = Math.max(1.0F, target.getHealth());
        long[] startMs = {System.currentTimeMillis()};
        long[] lastProgressMs = {startMs[0]};
        int[] attackCooldown = {0};
        String taskId = CompanionTaskQueue.get(companion).replace("attack", 30, nowMs -> {
            if (companion.isRemoved() || !companion.isAlive()) {
                return CompanionTaskQueue.StepOutcome.failed("Companion removed or dead", "Idle");
            }
            Entity found = level.getEntity(targetUuid);
            if (!(found instanceof LivingEntity living) || !living.isAlive()) {
                companion.setTarget(null);
                return CompanionTaskQueue.StepOutcome.completed(ok("attack", "Target defeated"), 1, 1, "Idle");
            }
            if (companion.isOwner(living) || living == companion || living instanceof OalgoCompanionEntity) {
                companion.setTarget(null);
                return CompanionTaskQueue.StepOutcome.failed("Protected target", 0, 1, "Idle");
            }
            if (nowMs - startMs[0] > 180_000L || nowMs - lastProgressMs[0] > 45_000L) {
                companion.setTarget(null);
                return CompanionTaskQueue.StepOutcome.failed("Attack timed out", 0, 1, "Idle");
            }
            if (attackCooldown[0] > 0) {
                attackCooldown[0]--;
            }
            double distSq = companion.distanceToSqr(living);
            if (distSq > 9.0) {
                CompanionPathNavigator.NavResult navRes = CompanionPathNavigator.moveToEntity(companion, living, 1.35);
                if (navRes != CompanionPathNavigator.NavResult.FAILED) {
                    lastProgressMs[0] = nowMs;
                }
            } else if (attackCooldown[0] <= 0) {
                companion.getLookControl().setLookAt(living, 35.0F, 35.0F);
                companion.getFakePlayerBridge().attackEntity(companion, living);
                CompanionAutoEmoteController.notifyCombatAction(companion);
                attackCooldown[0] = 10;
                lastProgressMs[0] = nowMs;
            }
            double hpFrac = Math.max(0.05, Math.min(0.95, 1.0 - (living.getHealth() / initialHp)));
            return CompanionTaskQueue.StepOutcome.running(hpFrac, 0, 1, "Attacking " + living.getName().getString());
        });

        JsonObject o = ok("attack", "Engaging " + target.getName().getString());
        o.addProperty("taskId", taskId);
        o.addProperty("targetUuid", targetUuid.toString());
        return o;
    }

    public static JsonObject buildSchematic(
            OalgoCompanionEntity companion,
            String nameOrPath,
            BlockPos originPos,
            boolean dryRun
    ) {
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return err("build_schematic", "Missing companion or server level");
        }
        if (nameOrPath == null || nameOrPath.isBlank()) {
            return err("build_schematic", "Missing schematic name or path");
        }
        SchematicSpec spec;
        try {
            Path resolved = resolveSchematicPath(nameOrPath.trim());
            spec = NbtSchematicParser.parse(resolved);
        } catch (IOException e) {
            return err("build_schematic", "Failed to load schematic '" + nameOrPath + "': " + e.getMessage());
        }

        BlockPos origin = originPos != null ? originPos : companion.blockPosition().offset(2, 0, 2);
        Map<String, Integer> bom = SchematicData.computeBom(spec);
        Map<String, Integer> missing = computeMissingBom(companion.getInventory(), bom);
        List<BlockEntry> ordered = orderSchematicBlocks(spec);

        JsonObject summary = ok("build_schematic", dryRun
                ? "Dry-run plan ready (" + ordered.size() + " blocks)"
                : "Queued schematic build (" + ordered.size() + " blocks)");
        summary.addProperty("name", spec.name());
        summary.addProperty("dryRun", dryRun);
        summary.addProperty("totalBlocks", ordered.size());
        summary.addProperty("originX", origin.getX());
        summary.addProperty("originY", origin.getY());
        summary.addProperty("originZ", origin.getZ());
        summary.add("bom", toJsonIntMap(bom));
        summary.add("missing", toJsonIntMap(missing));
        if (dryRun) {
            return summary;
        }

        int[] cursor = {0};
        int[] placed = {0};
        int[] skipped = {0};
        int[] placeCooldown = {0};
        int[] lastCursorForTimer = {-1};
        long[] blockStartMs = {System.currentTimeMillis()};
        BlockPos[] standSpot = {null};
        int total = ordered.size();
        List<String> palette = spec.palette();

        String taskId = CompanionTaskQueue.get(companion).replace("build_schematic", 15, nowMs -> {
            if (companion.isRemoved() || !companion.isAlive()) {
                return CompanionTaskQueue.StepOutcome.failed("Companion removed or dead", cursor[0], total, "Idle");
            }
            if (cursor[0] >= total) {
                JsonObject r = ok("build_schematic",
                        "Built " + spec.name() + " (placed=" + placed[0] + ", skipped=" + skipped[0] + ")");
                r.addProperty("placed", placed[0]);
                r.addProperty("skipped", skipped[0]);
                r.addProperty("total", total);
                return CompanionTaskQueue.StepOutcome.completed(r, total, total, "Build complete");
            }
            if (placeCooldown[0] > 0) {
                placeCooldown[0]--;
                return CompanionTaskQueue.StepOutcome.running((double) cursor[0] / total, cursor[0], total,
                        "Building " + spec.name() + " (" + cursor[0] + "/" + total + ")");
            }
            BlockEntry entry = ordered.get(cursor[0]);
            String stateStr = palette.get(entry.paletteIndex());
            String baseId = SchematicData.stripProperties(stateStr);
            BlockPos targetPos = origin.offset(entry.x(), entry.y(), entry.z());

            if (lastCursorForTimer[0] != cursor[0]) {
                lastCursorForTimer[0] = cursor[0];
                blockStartMs[0] = nowMs;
                standSpot[0] = CompanionPathNavigator.findBestStandPosNear(level, targetPos, companion.blockPosition(), 4.6);
            }

            if (!level.isLoaded(targetPos)) {
                cursor[0]++;
                skipped[0]++;
                return CompanionTaskQueue.StepOutcome.running((double) cursor[0] / total, cursor[0], total,
                        "Skipping unloaded block");
            }
            BlockState existing = level.getBlockState(targetPos);
            Identifier existingId = BuiltInRegistries.BLOCK.getKey(existing.getBlock());
            if (existingId != null && existingId.toString().equals(baseId)) {
                cursor[0]++;
                skipped[0]++;
                return CompanionTaskQueue.StepOutcome.running((double) cursor[0] / total, cursor[0], total,
                        "Building " + spec.name() + " (" + cursor[0] + "/" + total + ")");
            }

            if (nowMs - blockStartMs[0] > 14_000L) {
                skipped[0]++;
                cursor[0]++;
                return CompanionTaskQueue.StepOutcome.running((double) cursor[0] / total, cursor[0], total,
                        "Skipping unreachable block (" + cursor[0] + "/" + total + ")");
            }

            double eyeDistSq = companion.getEyePosition().distanceToSqr(Vec3.atCenterOf(targetPos));
            if (eyeDistSq > INTERACT_REACH_SQ) {
                BlockPos navGoal = standSpot[0] != null ? standSpot[0] : targetPos;
                CompanionPathNavigator.NavResult navRes = CompanionPathNavigator.moveTo(
                        companion, navGoal.getX() + 0.5, navGoal.getY(), navGoal.getZ() + 0.5, 1.25, 1.6);
                if (navRes == CompanionPathNavigator.NavResult.FAILED) {
                    skipped[0]++;
                    cursor[0]++;
                    return CompanionTaskQueue.StepOutcome.running((double) cursor[0] / total, cursor[0], total,
                            "Skipping blocked spot (" + cursor[0] + "/" + total + ")");
                }
                return CompanionTaskQueue.StepOutcome.running((double) cursor[0] / total, cursor[0], total,
                        "Moving to layer y=" + entry.y() + " (" + cursor[0] + "/" + total + ")");
            }

            int slot = companion.getInventory().findItem(baseId);
            if (slot < 0) {
                skipped[0]++;
                cursor[0]++;
                return CompanionTaskQueue.StepOutcome.running((double) cursor[0] / total, cursor[0], total,
                        "Missing " + baseId + " (" + cursor[0] + "/" + total + ")");
            }
            if (!existing.isAir() && existing.canBeReplaced() && existing.getFluidState().isEmpty()) {
                level.destroyBlock(targetPos, true, companion);
            }
            swapToSelectedHotbar(companion, slot);
            companion.syncEquipmentFromInventory();
            CompanionFakePlayerBridge.ActionResult pr = companion.getFakePlayerBridge()
                    .placeBlock(companion, targetPos, Direction.UP, InteractionHand.MAIN_HAND);
            if (pr.ok()) {
                placed[0]++;
                placeCooldown[0] = 2;
            } else {
                skipped[0]++;
            }
            cursor[0]++;
            return CompanionTaskQueue.StepOutcome.running((double) cursor[0] / total, cursor[0], total,
                    "Building " + spec.name() + " (" + cursor[0] + "/" + total + ")");
        });

        summary.addProperty("taskId", taskId);
        return summary;
    }

    // ---- Pure-Java Helpers ----

    /**
     * Sorts non-air schematic blocks bottom-up by Y layer, serpentine across X/Z rows.
     */
    public static List<BlockEntry> orderSchematicBlocks(SchematicSpec spec) {
        if (spec == null || spec.blocks() == null || spec.palette() == null) {
            return List.of();
        }
        List<String> palette = spec.palette();
        List<BlockEntry> out = new ArrayList<>();
        for (BlockEntry b : spec.blocks()) {
            if (b != null && b.paletteIndex() >= 0 && b.paletteIndex() < palette.size()
                    && !SchematicData.isAir(palette.get(b.paletteIndex()))) {
                out.add(b);
            }
        }
        out.sort((a, b) -> {
            int cy = Integer.compare(a.y(), b.y());
            if (cy != 0) {
                return cy;
            }
            int cz = Integer.compare(a.z(), b.z());
            if (cz != 0) {
                return cz;
            }
            return (a.z() & 1) == 0 ? Integer.compare(a.x(), b.x()) : Integer.compare(b.x(), a.x());
        });
        return out;
    }

    /**
     * Evaluates server-side pre-break safety: checks all 6 adjacent faces for lava/fire,
     * 3 blocks overhead for lava/falling blocks, and guards against void/open-lava drops
     * when breaking blocks at or below the companion's feet.
     */
    public static boolean isBlockSafeToMine(ServerLevel level, BlockPos pos) {
        return isBlockSafeToMine(level, pos, null);
    }

    public static boolean isBlockSafeToMine(ServerLevel level, BlockPos pos, BlockPos companionPos) {
        if (level == null || pos == null || !level.isLoaded(pos)) {
            return false;
        }
        BlockState target = level.getBlockState(pos);
        if (target.isAir() || target.getDestroySpeed(level, pos) < 0.0F) {
            return false;
        }
        for (Direction dir : Direction.values()) {
            BlockPos adj = pos.relative(dir);
            FluidState f = level.getFluidState(adj);
            if (isLavaFluid(f)) {
                return false;
            }
            BlockState adjState = level.getBlockState(adj);
            if (adjState.is(Blocks.FIRE) || adjState.is(Blocks.SOUL_FIRE)) {
                return false;
            }
        }
        for (int dy = 1; dy <= 3; dy++) {
            BlockPos above = pos.above(dy);
            if (isLavaFluid(level.getFluidState(above))) {
                return false;
            }
            if (level.getBlockState(above).getBlock() instanceof FallingBlock) {
                return false;
            }
        }
        // Only check underfoot void/open drop if the target block is near the world floor OR directly underfoot.
        boolean underfoot = companionPos != null
                && pos.getY() < companionPos.getY()
                && Math.abs(pos.getX() - companionPos.getX()) <= 1
                && Math.abs(pos.getZ() - companionPos.getZ()) <= 1;
        boolean nearWorldFloor = pos.getY() <= level.getMinY() + 4;
        if (underfoot || nearWorldFloor) {
            int drop = 0;
            for (int dy = 1; dy <= 4; dy++) {
                BlockPos below = pos.below(dy);
                if (below.getY() < level.getMinY()) {
                    return false;
                }
                if (isLavaFluid(level.getFluidState(below))) {
                    return false;
                }
                BlockState st = level.getBlockState(below);
                if (!st.isAir() && !st.getCollisionShape(level, below).isEmpty()) {
                    return true;
                }
                drop++;
            }
            return drop < 4;
        }
        return true;
    }

    private static boolean isLavaFluid(FluidState state) {
        return state != null && !state.isEmpty()
                && (state.getType() == Fluids.LAVA
                || state.getType().getFogType() == net.minecraft.world.level.material.FogType.LAVA);
    }

    // ---- Pure-Java Modded Log / Ore / Block Query Matchers ----

    /**
     * Pure-Java classifier detecting vanilla and modded log/stem/wood blocks even when a mod
     * (e.g. {@code latexcraft:latex_tree_log}, {@code latexcraft:crimson_resin_log}) omits
     * {@code #minecraft:logs}. Excludes false positives such as {@code catalog}, {@code analog},
     * or {@code waterlogged}.
     */
    public static boolean isModdedLogId(String blockId) {
        if (blockId == null || blockId.isBlank()) {
            return false;
        }
        String lower = blockId.trim().toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        String path = colon >= 0 ? lower.substring(colon + 1) : lower;
        if (path.contains("catalog") || path.contains("analog") || path.contains("dialog")
                || path.contains("waterlogged") || path.contains("slab") || path.contains("stairs")
                || path.contains("fence") || path.contains("door") || path.contains("planks")
                || path.contains("sapling") || path.contains("leaves")) {
            return false;
        }
        return path.equals("log")
                || path.endsWith("_log")
                || path.contains("_log_")
                || path.endsWith("_stem")
                || path.endsWith("_hyphae")
                || path.endsWith("_wood");
    }

    /**
     * Pure-Java classifier detecting vanilla and modded ore blocks (including {@code *_ore},
     * {@code *_ore_*}, {@code ore_*}, {@code ancient_debris}).
     */
    public static boolean isModdedOreId(String blockId) {
        if (blockId == null || blockId.isBlank()) {
            return false;
        }
        String lower = blockId.trim().toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        String path = colon >= 0 ? lower.substring(colon + 1) : lower;
        if (path.contains("storage") || path.contains("core") || path.contains("shore")
                || path.contains("store") || path.contains("spore") || path.contains("fore")) {
            if (!path.endsWith("_ore") && !path.contains("_ore_") && !path.startsWith("ore_")) {
                return false;
            }
        }
        return path.endsWith("_ore")
                || path.contains("_ore_")
                || path.startsWith("ore_")
                || path.equals("ancient_debris");
    }

    /**
     * Pure-Java block matcher supporting tags ({@code #minecraft:logs}, {@code #c:ores}, etc.),
     * bilingual Italian/English aliases, modded logs/ores, and substring matching.
     */
    public static boolean matchesBlockQuery(
            String blockId,
            boolean hasLogsTag,
            boolean hasOresTag,
            Set<String> blockTags,
            String rawQuery
    ) {
        if (blockId == null || blockId.isBlank() || rawQuery == null || rawQuery.isBlank()) {
            return false;
        }
        String full = blockId.trim().toLowerCase(Locale.ROOT);
        int colon = full.indexOf(':');
        String path = colon >= 0 ? full.substring(colon + 1) : full;
        String q = rawQuery.trim().toLowerCase(Locale.ROOT);

        if (q.equals("#minecraft:logs") || q.equals("log") || q.equals("logs") || q.equals("wood")
                || q.equals("tree") || q.equals("legno") || q.equals("legna") || q.equals("tronco") || q.equals("tronchi")) {
            return hasLogsTag || isModdedLogId(full);
        }
        if (q.equals("#minecraft:ores") || q.equals("#c:ores") || q.equals("ore") || q.equals("ores") || q.equals("minerale")) {
            return hasOresTag || isModdedOreId(full);
        }
        if (q.startsWith("#")) {
            String tagTarget = q.substring(1);
            if (blockTags != null) {
                for (String t : blockTags) {
                    if (t != null && (t.equalsIgnoreCase(tagTarget) || t.equalsIgnoreCase(q)
                            || t.toLowerCase(Locale.ROOT).endsWith(":" + tagTarget))) {
                        return true;
                    }
                }
            }
            return false;
        }

        // Bilingual aliases for common resources.
        String aliased = switch (q) {
            case "pietra", "cobble" -> "stone";
            case "ferro" -> "iron_ore";
            case "carbone" -> "coal_ore";
            case "oro" -> "gold_ore";
            case "diamante", "diamanti" -> "diamond_ore";
            case "rame" -> "copper_ore";
            case "smeraldo" -> "emerald_ore";
            case "terra" -> "dirt";
            case "sabbia" -> "sand";
            case "ghiaia" -> "gravel";
            case "basalto" -> "basalt";
            default -> q;
        };

        if (aliased.equals("stone")) {
            return path.equals("stone") || path.equals("cobblestone") || path.equals("deepslate")
                    || path.equals("cobbled_deepslate") || path.endsWith("_stone") || path.equals("andesite")
                    || path.equals("diorite") || path.equals("granite");
        }
        return full.equals(aliased) || path.equals(aliased)
                || path.contains(aliased) || full.contains(aliased);
    }

    // ---- Internal Helpers ----

    private static boolean isLogBlockState(BlockState state) {
        if (state == null || state.isAir()) {
            return false;
        }
        if (state.is(BlockTags.LOGS)) {
            return true;
        }
        Identifier id = BuiltInRegistries.BLOCK.getKey(state.getBlock());
        return id != null && isModdedLogId(id.toString());
    }

    private static boolean isPlantableSoil(BlockState below) {
        if (below == null || below.isAir()) {
            return false;
        }
        if (below.is(BlockTags.DIRT) || below.is(Blocks.DIRT) || below.is(Blocks.GRASS_BLOCK)
                || below.is(Blocks.PODZOL) || below.is(Blocks.COARSE_DIRT)
                || below.is(Blocks.ROOTED_DIRT) || below.is(Blocks.MOSS_BLOCK) || below.is(Blocks.MUD)) {
            return true;
        }
        Identifier id = BuiltInRegistries.BLOCK.getKey(below.getBlock());
        if (id == null) {
            return false;
        }
        String p = id.getPath().toLowerCase(Locale.ROOT);
        return p.contains("dirt") || p.contains("grass") || p.contains("soil") || p.contains("turf") || p.contains("moss");
    }

    private static void sortLogsBottomUp(List<BlockPos> logs, BlockPos origin) {
        logs.sort(Comparator.comparingInt((BlockPos p) -> (int) Math.round(p.distSqr(origin) / 16.0))
                .thenComparingInt(BlockPos::getY));
    }

    private static void pickNextCandidate(
            ServerLevel level,
            OalgoCompanionEntity companion,
            List<BlockPos> candidates,
            Set<BlockPos> failedPositions,
            String query,
            int[] skippedUnsafe,
            BlockPos[] currentTarget,
            BlockPos[] standTarget
    ) {
        while (!candidates.isEmpty()) {
            BlockPos cand = candidates.removeFirst();
            if (failedPositions.contains(cand) || !level.isLoaded(cand)) {
                continue;
            }
            BlockState st = level.getBlockState(cand);
            if (st.isAir() || !matchesBlockQuery(st, query)) {
                continue;
            }
            if (!isBlockSafeToMine(level, cand, companion.blockPosition())) {
                skippedUnsafe[0]++;
                continue;
            }
            currentTarget[0] = cand;
            standTarget[0] = CompanionPathNavigator.findBestStandPosNear(level, cand, companion.blockPosition(), 4.8);
            break;
        }
    }

    private static void pickNextLog(
            ServerLevel level,
            OalgoCompanionEntity companion,
            List<BlockPos> logs,
            Set<BlockPos> failedLogs,
            BlockPos[] currentTarget,
            BlockPos[] standTarget
    ) {
        while (!logs.isEmpty()) {
            BlockPos cand = logs.removeFirst();
            if (failedLogs.contains(cand) || !level.isLoaded(cand)) {
                continue;
            }
            if (!isLogBlockState(level.getBlockState(cand))) {
                continue;
            }
            currentTarget[0] = cand;
            standTarget[0] = CompanionPathNavigator.findBestStandPosNear(level, cand, companion.blockPosition(), 4.8);
            break;
        }
    }

    private static void enqueueConnectedTrunkLogs(
            ServerLevel level,
            BlockPos brokenPos,
            List<BlockPos> logs,
            Set<BlockPos> failedLogs
    ) {
        List<BlockPos> trunkAbove = new ArrayList<>();
        for (int dy = 1; dy <= 7; dy++) {
            for (int dx = -1; dx <= 1; dx++) {
                for (int dz = -1; dz <= 1; dz++) {
                    BlockPos p = brokenPos.offset(dx, dy, dz);
                    if (failedLogs.contains(p) || logs.contains(p) || !level.isLoaded(p)) {
                        continue;
                    }
                    if (isLogBlockState(level.getBlockState(p))) {
                        trunkAbove.add(p);
                    }
                }
            }
        }
        // Prioritize lower connected trunk logs first right at the front of the queue.
        for (int i = trunkAbove.size() - 1; i >= 0; i--) {
            logs.addFirst(trunkAbove.get(i));
        }
    }

    /**
     * Collects dropped {@link ItemEntity} stacks spawned near a freshly broken block into the
     * companion's inventory (respecting {@link OalgoCompanionEntity#isItemPickupSuppressed()}).
     */
    private static void collectNearbyDrops(ServerLevel level, OalgoCompanionEntity companion, BlockPos nearPos, double range) {
        if (level == null || companion == null || nearPos == null || companion.isItemPickupSuppressed()) {
            return;
        }
        AABB box = new AABB(nearPos).inflate(range, range, range);
        List<ItemEntity> drops = level.getEntitiesOfClass(ItemEntity.class, box,
                item -> item.isAlive() && !item.getItem().isEmpty());
        if (drops.isEmpty()) {
            return;
        }
        boolean changed = false;
        CompanionInventory inv = companion.getInventory();
        for (ItemEntity itemEntity : drops) {
            ItemStack before = itemEntity.getItem();
            int prevCount = before.getCount();
            ItemStack leftover = inv.addItem(before);
            if (leftover.getCount() < prevCount) {
                changed = true;
                if (leftover.isEmpty()) {
                    itemEntity.discard();
                } else {
                    itemEntity.setItem(leftover);
                }
            }
        }
        if (changed) {
            inv.autoEquipBestArmor();
            companion.syncEquipmentFromInventory();
        }
    }

    private static List<BlockPos> scanMatchingBlocks(
            ServerLevel level,
            BlockPos center,
            int radius,
            Function<BlockState, Boolean> predicate,
            int limit
    ) {
        List<BlockPos> matches = new ArrayList<>();
        int maxY = Math.min(level.getMaxY() - 1, center.getY() + Math.min(radius, 12));
        int minY = Math.max(level.getMinY(), center.getY() - Math.min(radius, 10));
        for (int dx = -radius; dx <= radius; dx++) {
            for (int dz = -radius; dz <= radius; dz++) {
                for (int y = minY; y <= maxY; y++) {
                    BlockPos p = new BlockPos(center.getX() + dx, y, center.getZ() + dz);
                    if (!level.isLoaded(p)) {
                        continue;
                    }
                    BlockState st = level.getBlockState(p);
                    if (!st.isAir() && Boolean.TRUE.equals(predicate.apply(st))) {
                        matches.add(p);
                    }
                }
            }
        }
        matches.sort(Comparator.comparingDouble(p -> p.distSqr(center)));
        return matches.size() > limit ? new ArrayList<>(matches.subList(0, limit)) : matches;
    }

    private static boolean matchesBlockQuery(BlockState state, String queryLower) {
        if (state == null || state.isAir()) {
            return false;
        }
        Block block = state.getBlock();
        Identifier id = BuiltInRegistries.BLOCK.getKey(block);
        if (id == null) {
            return false;
        }
        Set<String> tags = null;
        if (queryLower != null && queryLower.startsWith("#")
                && !queryLower.equals("#minecraft:logs") && !queryLower.equals("#minecraft:ores")) {
            Set<String> collectedTags = new HashSet<>();
            try {
                state.tags().forEach(t -> collectedTags.add(t.location().toString()));
            } catch (Throwable ignored) {
            }
            tags = collectedTags;
        }
        return matchesBlockQuery(id.toString(), state.is(BlockTags.LOGS), state.is(BlockTags.ORES), tags, queryLower);
    }

    private static String saplingForLog(BlockState logState) {
        Identifier id = BuiltInRegistries.BLOCK.getKey(logState.getBlock());
        if (id == null) {
            return null;
        }
        String path = id.getPath();
        if (path.endsWith("_log")) {
            String wood = path.substring(0, path.length() - 4);
            return id.getNamespace() + ":" + wood + "_sapling";
        }
        return null;
    }

    private static LivingEntity resolveAttackTarget(ServerLevel level, OalgoCompanionEntity companion, String query) {
        if (!query.isEmpty()) {
            try {
                UUID uuid = UUID.fromString(query);
                Entity e = level.getEntity(uuid);
                if (e instanceof LivingEntity living && living.isAlive()
                        && !companion.isOwner(living) && living != companion && !(living instanceof OalgoCompanionEntity)) {
                    return living;
                }
            } catch (IllegalArgumentException ignored) {
            }
        }
        AABB box = companion.getBoundingBox().inflate(24.0, 12.0, 24.0);
        String qLower = query.toLowerCase(Locale.ROOT);
        List<LivingEntity> candidates = level.getEntitiesOfClass(LivingEntity.class, box, entity -> {
            if (!entity.isAlive() || entity == companion || companion.isOwner(entity)
                    || entity instanceof OalgoCompanionEntity) {
                return false;
            }
            if (qLower.isEmpty() || qLower.equals("hostile") || qLower.equals("monster") || qLower.equals("enemy")) {
                return entity instanceof Enemy;
            }
            Identifier typeId = BuiltInRegistries.ENTITY_TYPE.getKey(entity.getType());
            String typeStr = typeId != null ? typeId.toString().toLowerCase(Locale.ROOT) : "";
            String name = entity.getName().getString().toLowerCase(Locale.ROOT);
            return typeStr.contains(qLower) || name.contains(qLower);
        });
        candidates.sort(Comparator.comparingDouble(companion::distanceToSqr));
        return candidates.isEmpty() ? null : candidates.getFirst();
    }

    private static ItemStack insertIntoVanillaContainer(Container container, ItemStack stack) {
        ItemStack remaining = stack.copy();
        for (int i = 0; i < container.getContainerSize() && !remaining.isEmpty(); i++) {
            ItemStack cur = container.getItem(i);
            if (!cur.isEmpty() && ItemStack.isSameItemSameComponents(cur, remaining)) {
                int space = Math.min(cur.getMaxStackSize(), container.getMaxStackSize()) - cur.getCount();
                if (space > 0) {
                    int move = Math.min(space, remaining.getCount());
                    cur.grow(move);
                    remaining.shrink(move);
                    container.setItem(i, cur);
                }
            }
        }
        for (int i = 0; i < container.getContainerSize() && !remaining.isEmpty(); i++) {
            if (container.getItem(i).isEmpty() && container.canPlaceItem(i, remaining)) {
                int move = Math.min(remaining.getMaxStackSize(), container.getMaxStackSize());
                move = Math.min(move, remaining.getCount());
                container.setItem(i, remaining.copyWithCount(move));
                remaining.shrink(move);
            }
        }
        return remaining.isEmpty() ? ItemStack.EMPTY : remaining;
    }

    private static boolean matchesStackQuery(ItemStack stack, String query) {
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        String id = key != null ? key.toString() : "";
        return CompanionInventory.matchesQuery(id, stack.getHoverName().getString(), query);
    }

    private static int swapToSelectedHotbar(OalgoCompanionEntity companion, int slot) {
        CompanionInventory inv = companion.getInventory();
        if (slot < CompanionInventory.HOTBAR_SIZE) {
            inv.setSelectedHotbar(slot);
            return slot;
        }
        int hotbar = inv.getSelectedHotbar();
        ItemStack target = inv.getItem(slot);
        ItemStack prev = inv.getItem(hotbar);
        inv.setItem(hotbar, target);
        inv.setItem(slot, prev);
        return hotbar;
    }

    private static Path resolveSchematicPath(String nameOrPath) throws IOException {
        Path direct = Path.of(nameOrPath);
        if (Files.isRegularFile(direct)) {
            return direct.toAbsolutePath().normalize();
        }
        SchematicData data = new SchematicData();
        data.addSearchDir(Path.of("schematics"));
        data.addSearchDir(Path.of("config", "oalgomind", "schematics"));
        return data.resolve(nameOrPath);
    }

    private static Map<String, Integer> computeMissingBom(CompanionInventory inv, Map<String, Integer> bom) {
        Map<String, Integer> missing = new LinkedHashMap<>();
        for (Map.Entry<String, Integer> e : bom.entrySet()) {
            int have = inv.countItem(e.getKey());
            int diff = e.getValue() - have;
            if (diff > 0) {
                missing.put(e.getKey(), diff);
            }
        }
        return missing;
    }

    private static JsonObject toJsonIntMap(Map<String, Integer> map) {
        JsonObject o = new JsonObject();
        for (Map.Entry<String, Integer> e : map.entrySet()) {
            o.addProperty(e.getKey(), e.getValue());
        }
        return o;
    }

    private static JsonObject ok(String action, String message) {
        JsonObject o = JsonUtil.ok();
        o.addProperty("action", action);
        o.addProperty("message", message);
        return o;
    }

    private static JsonObject err(String action, String message) {
        JsonObject o = JsonUtil.err(message);
        o.addProperty("action", action);
        return o;
    }
}
