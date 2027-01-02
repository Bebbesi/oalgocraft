package com.oalgocraft.mind.companion.ai;

import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.Collections;
import java.util.EnumSet;
import java.util.Map;
import java.util.UUID;
import java.util.WeakHashMap;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.OpenDoorGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.phys.Vec3;

/**
 * Server-safe vanilla {@link Goal} wiring for {@link OalgoCompanionEntity}:
 * fluid/lava upward swim &amp; dry-bank safety (Priority 0), door opening (Priority 1),
 * exclusive MOVE+LOOK budgeted task queue execution (Priority 2), follow/guard/patrol behavior
 * (Priority 3), and ambient looking at nearby players (Priorities 5-6).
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
        companion.goalSelector.addGoal(0, new CompanionHazardSafetyGoal(companion));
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
        CompanionAnimationController.tick(companion);
        CompanionRangedCombat.tickIdleReloads(level, companion);
        // Throttle pending hybrid chat fallback checks to once per server tick.
        long gameTime = level.getServer().getTickCount();
        if (gameTime != lastFallbackCheckTick) {
            lastFallbackCheckTick = gameTime;
            CompanionChatRouter.tickPendingFallbacks(System.currentTimeMillis());
        }
    }

    /**
     * Priority-0 fluid &amp; hazard escape goal: detects vanilla water, lava, AND modded fluids
     * (e.g. LatexCraft liquid latex), swims upward immediately every tick when submerged, and
     * steers toward the nearest dry bank so the companion never drowns or stalls in fluid pools.
     */
    private static final class CompanionHazardSafetyGoal extends Goal {
        private final OalgoCompanionEntity companion;
        private int bankRepathCooldown = 0;

        CompanionHazardSafetyGoal(OalgoCompanionEntity companion) {
            this.companion = companion;
            // Only claims JUMP (not MOVE unless actively rescuing) so active tasks aren't killed by shallow puddles.
            setFlags(EnumSet.of(Flag.JUMP));
        }

        @Override
        public boolean canUse() {
            return companion.isAlive() && CompanionPathNavigator.isInAnyFluid(companion);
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
            companion.getJumpControl().jump();
            Vec3 v = companion.getDeltaMovement();
            double targetVy = (companion.isUnderWater() || companion.isInLava() || companion.getAirSupply() < 180)
                    ? 0.16
                    : 0.10;
            if (v.y < targetVy) {
                companion.setDeltaMovement(v.x, targetVy, v.z);
            }
            if (bankRepathCooldown > 0) {
                bankRepathCooldown--;
            }
            boolean urgentFluidEscape = companion.isInLava()
                    || companion.isUnderWater()
                    || companion.getAirSupply() < 200;
            if (urgentFluidEscape && bankRepathCooldown <= 0
                    && companion.level() instanceof ServerLevel level) {
                BlockPos dryBank = CompanionPathNavigator.findNearestDryBank(level, companion.blockPosition(), 10);
                if (dryBank != null) {
                    companion.getMoveControl().setWantedPosition(
                            dryBank.getX() + 0.5, dryBank.getY() + 0.6, dryBank.getZ() + 0.5, 1.35);
                }
                bankRepathCooldown = 10;
            }
        }
    }

    /**
     * Runs {@link CompanionTaskQueue#tick(OalgoCompanionEntity, int)} capped at
     * {@link #TASK_TICK_BUDGET_MS} ms so server TPS remains 20.0.
     * Claims {@link Flag#MOVE} and {@link Flag#LOOK} while an unpaused task is active so
     * {@link CompanionBehaviorGoal}, {@link LookAtPlayerGoal}, and {@link RandomLookAroundGoal}
     * NEVER interrupt, override movement, or steal aim mid-task!
     */
    private static final class CompanionTaskTickGoal extends Goal {
        private final OalgoCompanionEntity companion;

        CompanionTaskTickGoal(OalgoCompanionEntity companion) {
            this.companion = companion;
            setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            if (!companion.isAlive()) {
                return false;
            }
            CompanionTaskQueue q = CompanionTaskQueue.getIfPresent(companion.getUUID());
            return q != null && q.hasRunnableTask();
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
        public void stop() {
            CompanionTaskQueue q = CompanionTaskQueue.getIfPresent(companion.getUUID());
            if (q == null || !q.hasActiveTask()) {
                if (!companion.getActiveTask().isEmpty()) {
                    companion.setActiveTask("");
                }
                if (CompanionTaskQueue.isTransientTaskStatus(companion.getStatusText())) {
                    companion.setStatusText("Idle");
                }
            } else if (q.isPaused()) {
                CompanionPathNavigator.stop(companion);
                String curType = q.currentTaskType();
                companion.setActiveTask(curType != null ? curType + " (paused)" : "");
                companion.setStatusText("Paused");
            }
        }

        @Override
        public void tick() {
            CompanionTaskQueue q = CompanionTaskQueue.getIfPresent(companion.getUUID());
            if (q != null) {
                q.tick(companion, TASK_TICK_BUDGET_MS);
            }
        }
    }

    /**
     * Handles continuous {@code FOLLOW}, {@code GUARD} (defending owner against hostiles/attackers),
     * {@code PATROL}, and {@code STAY} modes whenever no higher-priority task queue job is running.
     */
    private static final class CompanionBehaviorGoal extends Goal {
        private static final int GUARD_SCAN_INTERVAL_TICKS = 4;
        private static final int STATUS_NONE = 0;
        private static final int STATUS_SHOOTING = 1;
        private static final int STATUS_DEFENDING = 2;
        private static final int STATUS_BLOCKING = 3;

        private final OalgoCompanionEntity companion;
        private boolean hadGuardThreat = false;
        private int guardScanCooldown = 0;
        private LivingEntity lastStatusThreat;
        private int lastStatusKind = STATUS_NONE;
        private String lastStatusText = "";

        CompanionBehaviorGoal(OalgoCompanionEntity companion) {
            this.companion = companion;
            setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            if (!companion.isAlive()) {
                return false;
            }
            CompanionTaskQueue q = CompanionTaskQueue.getIfPresent(companion.getUUID());
            if (q != null && q.hasRunnableTask()) {
                return false;
            }
            CompanionActionExecutor.BehaviorState state =
                    CompanionActionExecutor.getBehaviorIfPresent(companion.getUUID());
            if (state == null) {
                return false;
            }
            CompanionActionExecutor.BehaviorMode mode = state.mode;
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
        public void stop() {
            guardScanCooldown = 0;
            clearCachedThreatStatus();
            if (hadGuardThreat) {
                hadGuardThreat = false;
                CompanionTaskQueue q = CompanionTaskQueue.getIfPresent(companion.getUUID());
                boolean preemptedByAttack = q != null && "attack".equals(q.currentOrNextTaskType());
                if (!preemptedByAttack) {
                    CompanionMeleeCombat.disengage(companion);
                    CompanionRangedCombat.resetCombatState(companion);
                    companion.setTarget(null);
                }
            }
        }

        @Override
        public void tick() {
            if (!(companion.level() instanceof ServerLevel level)) {
                return;
            }
            CompanionActionExecutor.BehaviorState state =
                    CompanionActionExecutor.getBehaviorIfPresent(companion.getUUID());
            if (state == null) {
                return;
            }

            switch (state.mode) {
                case FOLLOW -> tickFollow(level, state);
                case GUARD -> tickGuard(level, state);
                case PATROL -> tickPatrol(state);
                default -> {
                }
            }
        }

        private void clearCachedThreatStatus() {
            lastStatusThreat = null;
            lastStatusKind = STATUS_NONE;
            lastStatusText = "";
        }

        private void setThreatStatus(LivingEntity threat, int kind) {
            if (lastStatusThreat != threat || lastStatusKind != kind) {
                lastStatusThreat = threat;
                lastStatusKind = kind;
                String name = threat.getName().getString();
                lastStatusText = switch (kind) {
                    case STATUS_SHOOTING -> "Shooting " + name;
                    case STATUS_BLOCKING -> "Blocking vs " + name;
                    default -> "Defending vs " + name;
                };
            }
            companion.setStatusText(lastStatusText);
        }

        private void tickFollow(ServerLevel level, CompanionActionExecutor.BehaviorState state) {
            if (CompanionAnimationController.isSocialInteractionActive(companion.getUUID())) {
                return;
            }
            ServerPlayer owner = resolvePlayer(level, state.targetPlayerUuid, companion.getOwnerUuid());
            if (owner == null) {
                return;
            }
            CompanionPathNavigator.NavResult res = CompanionPathNavigator.followEntity(
                    companion, owner, state.minDist, state.maxDist,
                    CompanionPathNavigator.DEFAULT_TELEPORT_DISTANCE);
            if (res == CompanionPathNavigator.NavResult.TELEPORTED) {
                companion.setStatusText("Following owner");
            }
        }

        private void tickGuard(ServerLevel level, CompanionActionExecutor.BehaviorState state) {
            ServerPlayer protectedPlayer = resolvePlayer(level, state.targetPlayerUuid, companion.getOwnerUuid());
            if (protectedPlayer == null) {
                return;
            }
            // Cross-dimension owner jump: follow owner across portals before scanning local threats.
            if (!protectedPlayer.level().dimension().equals(level.dimension())) {
                guardScanCooldown = 0;
                if (hadGuardThreat) {
                    hadGuardThreat = false;
                    CompanionMeleeCombat.disengage(companion);
                    CompanionRangedCombat.resetCombatState(companion);
                }
                companion.setTarget(null);
                CompanionPathNavigator.followEntity(companion, protectedPlayer, state.minDist, state.maxDist,
                        CompanionPathNavigator.DEFAULT_TELEPORT_DISTANCE);
                return;
            }

            String combatStyle = companion.getCombatStyle();
            if (OalgoCompanionEntity.COMBAT_STYLE_PASSIVE.equals(combatStyle)) {
                guardScanCooldown = 0;
                if (hadGuardThreat) {
                    hadGuardThreat = false;
                    CompanionMeleeCombat.disengage(companion);
                    CompanionRangedCombat.resetCombatState(companion);
                }
                companion.setTarget(null);
                if (!CompanionAnimationController.isSocialInteractionActive(companion.getUUID())) {
                    CompanionPathNavigator.followEntity(companion, protectedPlayer, state.minDist, state.maxDist,
                            CompanionPathNavigator.DEFAULT_TELEPORT_DISTANCE);
                }
                if (companion.getStatusText().startsWith("Defending")
                        || companion.getStatusText().startsWith("Shooting")) {
                    companion.setStatusText("Guarding owner");
                }
                return;
            }

            double effectiveRadius = switch (combatStyle) {
                case OalgoCompanionEntity.COMBAT_STYLE_DEFENSIVE -> Math.min(state.radius, 9.0);
                case OalgoCompanionEntity.COMBAT_STYLE_RANGED -> Math.max(state.radius, 18.0);
                default -> state.radius;
            };

            LivingEntity threat = resolveGuardThreat(level, protectedPlayer, effectiveRadius);
            if (threat != null) {
                hadGuardThreat = true;
                companion.setTarget(threat);

                boolean useRanged = CompanionRangedCombat.shouldUseRanged(level, companion, threat);
                if (useRanged) {
                    setThreatStatus(threat, STATUS_SHOOTING);
                    CompanionRangedCombat.RangedStepResult ranged =
                            CompanionRangedCombat.executeRangedStep(level, companion, threat);
                    if (ranged.shouldFallbackToMelee()
                            && !OalgoCompanionEntity.COMBAT_STYLE_RANGED.equals(combatStyle)) {
                        setThreatStatus(threat, STATUS_DEFENDING);
                        CompanionMeleeCombat.MeleeStepResult fallback =
                                CompanionMeleeCombat.executeMeleeStep(companion, threat, protectedPlayer);
                        if (fallback.isTargetDead() || !threat.isAlive()) {
                            companion.setTarget(null);
                            guardScanCooldown = 0;
                            clearCachedThreatStatus();
                            CompanionAutoEmoteController.notifyCombatVictory(companion);
                        }
                    } else if (!threat.isAlive()) {
                        companion.setTarget(null);
                        guardScanCooldown = 0;
                        clearCachedThreatStatus();
                        CompanionAutoEmoteController.notifyCombatVictory(companion);
                    }
                    return;
                }

                CompanionMeleeCombat.MeleeStepResult melee =
                        CompanionMeleeCombat.executeMeleeStep(companion, threat, protectedPlayer);
                setThreatStatus(threat, melee.shieldBlocking() ? STATUS_BLOCKING : STATUS_DEFENDING);
                if (melee.isTargetDead() || !threat.isAlive()) {
                    companion.setTarget(null);
                    guardScanCooldown = 0;
                    clearCachedThreatStatus();
                    CompanionAutoEmoteController.notifyCombatVictory(companion);
                }
                return;
            }

            if (hadGuardThreat) {
                hadGuardThreat = false;
                clearCachedThreatStatus();
                CompanionMeleeCombat.disengage(companion);
                CompanionRangedCombat.resetCombatState(companion);
                CompanionAutoEmoteController.notifyCombatVictory(companion);
            }
            companion.setTarget(null);
            if (!CompanionAnimationController.isSocialInteractionActive(companion.getUUID())) {
                CompanionPathNavigator.followEntity(companion, protectedPlayer, state.minDist, state.maxDist,
                        CompanionPathNavigator.DEFAULT_TELEPORT_DISTANCE);
            }
            if (companion.getStatusText().startsWith("Defending")
                    || companion.getStatusText().startsWith("Shooting")
                    || companion.getStatusText().startsWith("Blocking")) {
                companion.setStatusText("Guarding owner");
            }
        }

        private void tickPatrol(CompanionActionExecutor.BehaviorState state) {
            if (CompanionAnimationController.isSocialInteractionActive(companion.getUUID())) {
                return;
            }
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

        private LivingEntity resolveGuardThreat(ServerLevel level, ServerPlayer protectedPlayer, double effectiveRadius) {
            double maxKeepDistSq = (effectiveRadius + 6.0) * (effectiveRadius + 6.0);

            // O(1) immediate owner-protection fast-path (zero AABB scan when owner was just hurt).
            LivingEntity ownerAttacker = protectedPlayer.getLastHurtByMob();
            if (isValidGuardTarget(level, protectedPlayer, ownerAttacker, maxKeepDistSq)) {
                return ownerAttacker;
            }

            if (guardScanCooldown > 0) {
                guardScanCooldown--;
                LivingEntity locked = companion.getTarget();
                if (isValidGuardTarget(level, protectedPlayer, locked, maxKeepDistSq)) {
                    return locked;
                }
                LivingEntity selfAttacker = companion.getLastHurtByMob();
                if (isValidGuardTarget(level, protectedPlayer, selfAttacker, maxKeepDistSq)) {
                    return selfAttacker;
                }
                return null;
            }

            guardScanCooldown = GUARD_SCAN_INTERVAL_TICKS - 1;
            return CompanionMeleeCombat.selectBestTarget(companion, protectedPlayer, effectiveRadius);
        }

        private boolean isValidGuardTarget(
                ServerLevel level,
                ServerPlayer protectedPlayer,
                LivingEntity candidate,
                double maxDistSq
        ) {
            return candidate != null
                    && candidate.isAlive()
                    && !CompanionMeleeCombat.isProtectedTarget(companion, candidate)
                    && candidate.level().dimension().equals(level.dimension())
                    && candidate.distanceToSqr(protectedPlayer) <= maxDistSq;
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
