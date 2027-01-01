package com.oalgocraft.mind.companion.ai;

import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.Collections;
import java.util.Comparator;
import java.util.EnumSet;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.WeakHashMap;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.goal.FloatGoal;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.OpenDoorGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.phys.AABB;

/**
 * Lightweight vanilla {@link Goal} wiring for {@link OalgoCompanionEntity}:
 * floating, door opening, budgeted task queue ticking, follow/guard/patrol behavior,
 * owner defense against hostile attackers, and looking at nearby players.
 */
public final class CompanionGoals {
    public static final int TASK_TICK_BUDGET_MS = 2;
    private static final double[][] PATROL_OFFSETS = {
            {1.0, 0.0}, {0.7, 0.7}, {0.0, 1.0}, {-0.7, 0.7},
            {-1.0, 0.0}, {-0.7, -0.7}, {0.0, -1.0}, {0.7, -0.7}
    };

    private static final Map<OalgoCompanionEntity, Boolean> INSTALLED =
            Collections.synchronizedMap(new WeakHashMap<>());
    private static volatile long lastFallbackCheckTick = -1L;

    private CompanionGoals() {
    }

    /**
     * Installs {@link CompanionManager} init &amp; tick hooks so every spawned or reloaded
     * companion automatically receives its goal suite and task ticking.
     */
    public static void installHooks() {
        CompanionManager.setOnEntityInit(CompanionGoals::installGoals);
        CompanionManager.setOnEntityTick(CompanionGoals::tickCompanion);
    }

    /**
     * Idempotently attaches goals to {@code companion}.
     */
    public static void installGoals(OalgoCompanionEntity companion) {
        if (companion == null || INSTALLED.put(companion, Boolean.TRUE) != null) {
            return;
        }
        CompanionPathNavigator.configure(companion);
        companion.goalSelector.addGoal(0, new FloatGoal(companion));
        companion.goalSelector.addGoal(1, new OpenDoorGoal(companion, true));
        companion.goalSelector.addGoal(2, new CompanionTaskTickGoal(companion));
        companion.goalSelector.addGoal(3, new CompanionBehaviorGoal(companion));
        companion.goalSelector.addGoal(5, new LookAtPlayerGoal(companion, Player.class, 8.0F));
        companion.goalSelector.addGoal(6, new RandomLookAroundGoal(companion));
    }

    private static void tickCompanion(OalgoCompanionEntity companion) {
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return;
        }
        CompanionAutoEmoteController.tick(companion);
        // Throttle pending hybrid chat fallback checks to once per server tick.
        long gameTime = level.getServer().getTickCount();
        if (gameTime != lastFallbackCheckTick) {
            lastFallbackCheckTick = gameTime;
            CompanionChatRouter.tickPendingFallbacks(System.currentTimeMillis());
        }
    }

    /**
     * Runs {@link CompanionTaskQueue#tick(OalgoCompanionEntity, int)} capped at
     * {@link #TASK_TICK_BUDGET_MS} ms so server TPS remains 20.0.
     */
    private static final class CompanionTaskTickGoal extends Goal {
        private final OalgoCompanionEntity companion;

        CompanionTaskTickGoal(OalgoCompanionEntity companion) {
            this.companion = companion;
            setFlags(EnumSet.noneOf(Flag.class));
        }

        @Override
        public boolean canUse() {
            return companion.isAlive() && CompanionTaskQueue.get(companion).hasActiveTask();
        }

        @Override
        public boolean canContinueToUse() {
            return canUse();
        }

        @Override
        public boolean requiresUpdateEveryTick() {
            return true;
        }

        @Override
        public void tick() {
            CompanionTaskQueue.get(companion).tick(companion, TASK_TICK_BUDGET_MS);
        }
    }

    /**
     * Handles continuous {@code FOLLOW}, {@code GUARD} (defending owner against hostiles/attackers),
     * {@code PATROL}, and {@code STAY} modes whenever no higher-priority task queue job is running.
     */
    private static final class CompanionBehaviorGoal extends Goal {
        private final OalgoCompanionEntity companion;
        private int guardAttackCooldown = 0;

        CompanionBehaviorGoal(OalgoCompanionEntity companion) {
            this.companion = companion;
            setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            if (!companion.isAlive()) {
                return false;
            }
            if (CompanionTaskQueue.get(companion).hasActiveTask()
                    && !CompanionTaskQueue.get(companion).isPaused()) {
                return false;
            }
            CompanionActionExecutor.BehaviorMode mode = CompanionActionExecutor.getBehavior(companion.getUUID()).mode;
            return mode != CompanionActionExecutor.BehaviorMode.IDLE
                    && mode != CompanionActionExecutor.BehaviorMode.STAY;
        }

        @Override
        public boolean canContinueToUse() {
            return canUse();
        }

        @Override
        public boolean requiresUpdateEveryTick() {
            return true;
        }

        @Override
        public void tick() {
            if (!(companion.level() instanceof ServerLevel level)) {
                return;
            }
            CompanionActionExecutor.BehaviorState state = CompanionActionExecutor.getBehavior(companion.getUUID());
            if (guardAttackCooldown > 0) {
                guardAttackCooldown--;
            }

            switch (state.mode) {
                case FOLLOW -> tickFollow(level, state);
                case GUARD -> tickGuard(level, state);
                case PATROL -> tickPatrol(state);
                default -> {
                }
            }
        }

        private void tickFollow(ServerLevel level, CompanionActionExecutor.BehaviorState state) {
            ServerPlayer owner = resolvePlayer(level, state.targetPlayerUuid, companion.getOwnerUuid());
            if (owner == null) {
                return;
            }
            CompanionPathNavigator.followEntity(companion, owner, state.minDist, state.maxDist,
                    CompanionPathNavigator.DEFAULT_TELEPORT_DISTANCE);
        }

        private void tickGuard(ServerLevel level, CompanionActionExecutor.BehaviorState state) {
            ServerPlayer protectedPlayer = resolvePlayer(level, state.targetPlayerUuid, companion.getOwnerUuid());
            if (protectedPlayer == null) {
                return;
            }
            LivingEntity threat = findGuardThreat(level, protectedPlayer, state.radius);
            if (threat != null) {
                companion.setTarget(threat);
                companion.setStatusText("Defending vs " + threat.getName().getString());
                double distSq = companion.distanceToSqr(threat);
                if (distSq > 8.5) {
                    CompanionPathNavigator.moveToEntity(companion, threat, 1.35);
                } else if (guardAttackCooldown <= 0) {
                    companion.getLookControl().setLookAt(threat, 35.0F, 35.0F);
                    companion.getFakePlayerBridge().attackEntity(companion, threat);
                    CompanionAutoEmoteController.notifyCombatAction(companion);
                    guardAttackCooldown = 14;
                }
                return;
            }
            companion.setTarget(null);
            CompanionPathNavigator.followEntity(companion, protectedPlayer, state.minDist, state.maxDist,
                    CompanionPathNavigator.DEFAULT_TELEPORT_DISTANCE);
            if (companion.getStatusText().startsWith("Defending")) {
                companion.setStatusText("Guarding owner");
            }
        }

        private void tickPatrol(CompanionActionExecutor.BehaviorState state) {
            BlockPos anchor = state.anchorPos;
            if (anchor == null) {
                return;
            }
            if (state.patrolWaitTicks > 0) {
                state.patrolWaitTicks--;
                return;
            }
            double[] dir = PATROL_OFFSETS[state.patrolAngleIdx % PATROL_OFFSETS.length];
            double tx = anchor.getX() + 0.5 + dir[0] * state.radius;
            double ty = anchor.getY();
            double tz = anchor.getZ() + 0.5 + dir[1] * state.radius;
            CompanionPathNavigator.NavResult res = CompanionPathNavigator.moveTo(companion, tx, ty, tz, 1.05, 2.2);
            if (res == CompanionPathNavigator.NavResult.ARRIVED || res == CompanionPathNavigator.NavResult.FAILED) {
                state.patrolAngleIdx = (state.patrolAngleIdx + 1) % PATROL_OFFSETS.length;
                state.patrolWaitTicks = 40;
            }
        }

        private LivingEntity findGuardThreat(ServerLevel level, ServerPlayer player, double radius) {
            LivingEntity lastHurtBy = player.getLastHurtByMob();
            if (lastHurtBy != null && lastHurtBy.isAlive()
                    && lastHurtBy != companion && !companion.isOwner(lastHurtBy)
                    && !(lastHurtBy instanceof OalgoCompanionEntity)
                    && lastHurtBy.distanceToSqr(player) <= (radius + 6.0) * (radius + 6.0)) {
                return lastHurtBy;
            }
            AABB box = player.getBoundingBox().inflate(radius, 6.0, radius);
            List<LivingEntity> hostiles = level.getEntitiesOfClass(LivingEntity.class, box, e ->
                    e.isAlive() && e != companion && !(e instanceof OalgoCompanionEntity)
                            && !companion.isOwner(e) && e instanceof Enemy);
            hostiles.sort(Comparator.comparingDouble(e -> e.distanceToSqr(player)));
            return hostiles.isEmpty() ? null : hostiles.getFirst();
        }

        private static ServerPlayer resolvePlayer(ServerLevel level, UUID preferred, UUID fallback) {
            UUID id = preferred != null ? preferred : fallback;
            if (id == null) {
                return null;
            }
            return level.getServer().getPlayerList().getPlayer(id);
        }
    }
}
