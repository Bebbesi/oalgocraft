package com.oalgocraft.mind.companion.ai;

import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.ai.navigation.GroundPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.Vec3;

/**
 * Smart 3D navigation and stuck-recovery controller for {@link OalgoCompanionEntity}:
 * door opening, jump/swim assist, periodic path recompute, and follow-mode teleport fallback
 * when farther than {@link #DEFAULT_TELEPORT_DISTANCE} (48 blocks) or across dimensions.
 */
public final class CompanionPathNavigator {
    public static final double DEFAULT_MOVE_SPEED = 1.15;
    public static final double DEFAULT_TELEPORT_DISTANCE = 48.0;
    private static final int STUCK_JUMP_TICKS = 16;
    private static final int STUCK_RECOMPUTE_TICKS = 36;
    private static final int STUCK_ABORT_TICKS = 100;

    private static final ConcurrentHashMap<UUID, NavState> STATES = new ConcurrentHashMap<>();

    public enum NavResult {
        ARRIVED,
        MOVING,
        TELEPORTED,
        STUCK_RECOVERED,
        FAILED
    }

    private static final class NavState {
        double lastX;
        double lastY;
        double lastZ;
        int stuckTicks;
        int repathCooldown;
        boolean initialized;
    }

    private CompanionPathNavigator() {
    }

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
    }

    public static void clearState(UUID companionId) {
        if (companionId != null) {
            STATES.remove(companionId);
        }
    }

    public static void stop(OalgoCompanionEntity companion) {
        if (companion == null) {
            return;
        }
        companion.getNavigation().stop();
        STATES.remove(companion.getUUID());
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
        double distSq = distanceSq3D(companion.getX(), companion.getY(), companion.getZ(), x, y, z);
        if (distSq <= arrivalRadius * arrivalRadius) {
            stop(companion);
            return NavResult.ARRIVED;
        }

        configure(companion);
        openAdjacentWoodenDoors(companion, new Vec3(x, y, z));
        assistSwimAndJump(companion, y);

        NavState state = STATES.computeIfAbsent(companion.getUUID(), id -> new NavState());
        double moveSpeed = speed > 0.0 ? speed : DEFAULT_MOVE_SPEED;
        boolean recovered = updateStuckState(companion, state);

        if (state.repathCooldown > 0) {
            state.repathCooldown--;
        }
        PathNavigation nav = companion.getNavigation();
        if (nav.isDone() || state.repathCooldown == 0 || recovered) {
            boolean started = nav.moveTo(x, y, z, moveSpeed);
            state.repathCooldown = started ? 12 : 20;
            if (!started && nav.isDone()) {
                // Direct gentle steering nudge toward target if A* couldn't resolve a multi-block ledge.
                companion.getMoveControl().setWantedPosition(x, y, z, moveSpeed * 0.9);
            }
        }

        if (state.stuckTicks >= STUCK_ABORT_TICKS) {
            state.stuckTicks = 0;
            nav.recomputePath();
            return NavResult.FAILED;
        }
        return recovered ? NavResult.STUCK_RECOVERED : NavResult.MOVING;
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
                STATES.remove(companion.getUUID());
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
        }
        return ok;
    }

    /**
     * Finds a safe 2-block-tall open spot with solid ground underneath near {@code anchor}.
     */
    public static Vec3 findSafeLandingPos(ServerLevel level, BlockPos anchor) {
        int[][] offsets = {
                {2, 0}, {-2, 0}, {0, 2}, {0, -2},
                {2, 2}, {-2, 2}, {2, -2}, {-2, -2},
                {1, 0}, {-1, 0}, {0, 1}, {0, -1},
                {3, 0}, {-3, 0}, {0, 3}, {0, -3}
        };
        for (int[] off : offsets) {
            for (int dy = 2; dy >= -2; dy--) {
                BlockPos candidate = anchor.offset(off[0], dy, off[1]);
                if (isSafeStandPos(level, candidate)) {
                    return new Vec3(candidate.getX() + 0.5, candidate.getY(), candidate.getZ() + 0.5);
                }
            }
        }
        return new Vec3(anchor.getX() + 0.5, anchor.getY(), anchor.getZ() + 0.5);
    }

    private static boolean isSafeStandPos(ServerLevel level, BlockPos feet) {
        if (!level.isLoaded(feet)) {
            return false;
        }
        BlockPos belowPos = feet.below();
        BlockState below = level.getBlockState(belowPos);
        if (below.getCollisionShape(level, belowPos).isEmpty() || !below.getFluidState().isEmpty()) {
            return false;
        }
        BlockPos headPos = feet.above();
        BlockState body = level.getBlockState(feet);
        BlockState head = level.getBlockState(headPos);
        return body.getCollisionShape(level, feet).isEmpty() && body.getFluidState().isEmpty()
                && head.getCollisionShape(level, headPos).isEmpty() && head.getFluidState().isEmpty();
    }

    private static void openAdjacentWoodenDoors(OalgoCompanionEntity companion, Vec3 target) {
        if (!(companion.level() instanceof ServerLevel level)) {
            return;
        }
        Vec3 dirVec = target.subtract(companion.position());
        Direction facing = Direction.getApproximateNearest(dirVec.x, 0.0, dirVec.z);
        BlockPos base = companion.blockPosition();
        BlockPos[] checks = {base, base.relative(facing), base.relative(facing).above()};
        for (BlockPos pos : checks) {
            if (!level.isLoaded(pos)) {
                continue;
            }
            BlockState state = level.getBlockState(pos);
            if (DoorBlock.isWoodenDoor(state) && state.getBlock() instanceof DoorBlock door && !door.isOpen(state)) {
                door.setOpen(companion, level, state, pos, true);
            }
        }
    }

    private static void assistSwimAndJump(OalgoCompanionEntity companion, double targetY) {
        if (companion.isInWater() || companion.isUnderWater()) {
            companion.getJumpControl().jump();
            if (companion.isUnderWater() || targetY > companion.getY() + 0.3) {
                Vec3 v = companion.getDeltaMovement();
                if (v.y < 0.08) {
                    companion.setDeltaMovement(v.x, 0.08, v.z);
                }
            }
        } else if (companion.horizontalCollision && companion.onGround()) {
            companion.getJumpControl().jump();
        }
    }

    private static boolean updateStuckState(OalgoCompanionEntity companion, NavState state) {
        double cx = companion.getX();
        double cy = companion.getY();
        double cz = companion.getZ();
        if (!state.initialized) {
            state.lastX = cx;
            state.lastY = cy;
            state.lastZ = cz;
            state.initialized = true;
            state.stuckTicks = 0;
            return false;
        }
        double movedSq = distanceSq3D(cx, cy, cz, state.lastX, state.lastY, state.lastZ);
        if (movedSq > 0.04) {
            state.lastX = cx;
            state.lastY = cy;
            state.lastZ = cz;
            state.stuckTicks = 0;
            return false;
        }
        state.stuckTicks++;
        if (state.stuckTicks == STUCK_JUMP_TICKS) {
            companion.getJumpControl().jump();
            return false;
        }
        if (state.stuckTicks == STUCK_RECOMPUTE_TICKS) {
            companion.getJumpControl().jump();
            companion.getNavigation().recomputePath();
            return true;
        }
        return false;
    }

    // ---- Pure-Java helpers ----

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
}
