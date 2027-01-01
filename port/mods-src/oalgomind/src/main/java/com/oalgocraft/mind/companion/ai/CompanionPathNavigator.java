package com.oalgocraft.mind.companion.ai;

import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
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
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.pathfinder.PathType;
import net.minecraft.world.phys.Vec3;

/**
 * Smart 3D navigation, fluid avoidance, foliage clearing, long-distance waypoint stepping, and
 * multi-tier stuck-recovery controller for {@link OalgoCompanionEntity}.
 * <p>
 * Pure-Java decision helpers ({@link #distanceSq3D}, {@link #shouldTeleportFollow},
 * {@link #computeSteppedWaypoint}, {@link #evaluateStuckRecovery}, {@link #isTargetChanged}) are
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
    private static final double[] FLANK_ANGLES_DEG = {0.0, 35.0, -35.0, 70.0, -70.0, 110.0, -110.0};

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

        void resetForNewTarget(double tx, double ty, double tz) {
            this.targetX = tx;
            this.targetY = ty;
            this.targetZ = tz;
            this.hasTarget = true;
            this.stuckTicks = 0;
            this.recoveryCycles = 0;
            this.flankIndex = 0;
            this.repathCooldown = 0;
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
        Vec3 targetVec = new Vec3(x, y, z);
        openAdjacentDoorsAndGates(companion, targetVec);

        // Immediate fluid safety: swim up and steer out of any water/lava/modded fluid pool!
        boolean inFluid = isInAnyFluid(companion);
        assistSwimAndJump(companion, y, inFluid);

        NavState state = STATES.computeIfAbsent(companion.getUUID(), id -> new NavState());
        boolean targetChanged = !state.hasTarget
                || isTargetChanged(state.targetX, state.targetY, state.targetZ, x, y, z, 1.5);
        if (targetChanged) {
            state.resetForNewTarget(x, y, z);
        }

        double moveSpeed = speed > 0.0 ? speed : DEFAULT_MOVE_SPEED;
        RecoveryAction recovery = updateStuckState(companion, state, targetVec);

        if (recovery == RecoveryAction.GIVE_UP) {
            state.stuckTicks = 0;
            state.recoveryCycles = 0;
            companion.getNavigation().recomputePath();
            return NavResult.FAILED;
        }

        boolean recovered = false;
        if (recovery == RecoveryAction.JUMP_AND_CLEAR_FOLIAGE) {
            companion.getJumpControl().jump();
            clearObstructingFoliage(companion, targetVec);
            recovered = true;
        } else if (recovery == RecoveryAction.STRAFE_AND_REPATH) {
            companion.getJumpControl().jump();
            clearObstructingFoliage(companion, targetVec);
            state.flankIndex = (state.flankIndex + 1) % FLANK_ANGLES_DEG.length;
            applySideStrafeNudge(companion, targetVec, moveSpeed, state.flankIndex);
            state.repathCooldown = 0;
            recovered = true;
        } else if (recovery == RecoveryAction.FLANK_WAYPOINT || recovery == RecoveryAction.NEXT_CYCLE_FLANK) {
            companion.getJumpControl().jump();
            clearObstructingFoliage(companion, targetVec);
            state.flankIndex = (state.flankIndex + 1) % FLANK_ANGLES_DEG.length;
            state.repathCooldown = 0;
            recovered = true;
        }

        if (state.repathCooldown > 0) {
            state.repathCooldown--;
        }

        PathNavigation nav = companion.getNavigation();
        boolean needsPath = targetChanged || nav.isDone() || state.repathCooldown <= 0 || recovered;
        if (needsPath) {
            double horizDist = Math.hypot(x - companion.getX(), z - companion.getZ());
            boolean started = false;

            // If submerged in fluid, prioritize steering toward nearest dry bank first.
            if (inFluid && companion.level() instanceof ServerLevel sl) {
                BlockPos dryBank = findNearestDryBank(sl, companion.blockPosition(), 8);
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

            // Try direct path first if not actively flanking and within direct range.
            if (state.flankIndex == 0 && horizDist <= LONG_DISTANCE_STEP_THRESHOLD + 6.0) {
                started = nav.moveTo(x, y, z, moveSpeed);
            }

            // Long-distance (>14 blocks) or blocked direct path -> dry stepped / flanking intermediate waypoint!
            if (!started) {
                double angle = FLANK_ANGLES_DEG[state.flankIndex % FLANK_ANGLES_DEG.length];
                double stepDist = Math.min(INTERMEDIATE_STEP_DISTANCE, Math.max(3.5, horizDist * 0.75));
                double[] wp = computeSteppedWaypoint(
                        companion.getX(), companion.getY(), companion.getZ(),
                        x, y, z, stepDist, angle);
                Vec3 dryWp = snapWaypointToDryGround(companion, wp[0], wp[1], wp[2]);
                if (dryWp != null) {
                    started = nav.moveTo(dryWp.x, dryWp.y, dryWp.z, moveSpeed);
                    if (!started && !isHazardAhead(companion, dryWp)) {
                        companion.getMoveControl().setWantedPosition(dryWp.x, dryWp.y, dryWp.z, moveSpeed * 0.95);
                    }
                } else if (state.flankIndex == 0) {
                    // Fallback direct attempt if dry ground snap couldn't find a surface.
                    started = nav.moveTo(x, y, z, moveSpeed);
                    if (!started && !isHazardAhead(companion, targetVec)) {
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
            STATES.remove(companion.getUUID());
        }
        return ok;
    }

    /**
     * Finds the closest dry, solid, 2-block-tall stand position within {@code maxReach} of
     * {@code target} so the companion approaches beside/underneath a block rather than trying
     * to path inside a solid trunk/ore or 4 blocks in mid-air.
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
        BlockPos best = null;
        double bestScore = Double.MAX_VALUE;
        BlockPos ref = fromPos != null ? fromPos : target;

        for (int dx = -r; dx <= r; dx++) {
            for (int dz = -r; dz <= r; dz++) {
                for (int dy = -4; dy <= 2; dy++) {
                    BlockPos cand = target.offset(dx, dy, dz);
                    if (cand.equals(target)) {
                        continue;
                    }
                    // Check reach from companion eye height (cand.y + 1.62) to center of target block.
                    double eyeDistSq = distanceSq3D(
                            cand.getX() + 0.5, cand.getY() + OalgoCompanionEntity.EYE_HEIGHT, cand.getZ() + 0.5,
                            target.getX() + 0.5, target.getY() + 0.5, target.getZ() + 0.5);
                    if (eyeDistSq > maxReachSq) {
                        continue;
                    }
                    if (!isSafeStandPos(level, cand)) {
                        continue;
                    }
                    double score = cand.distSqr(ref) + eyeDistSq * 0.15;
                    if (score < bestScore) {
                        bestScore = score;
                        best = cand;
                    }
                }
            }
        }
        return best;
    }

    /**
     * Finds the nearest dry solid standing block within {@code maxRadius} for emergency fluid/lava escape.
     */
    public static BlockPos findNearestDryBank(ServerLevel level, BlockPos origin, int maxRadius) {
        if (level == null || origin == null) {
            return null;
        }
        int r = Math.max(2, Math.min(16, maxRadius));
        BlockPos best = null;
        double bestDistSq = Double.MAX_VALUE;
        for (int radius = 1; radius <= r; radius++) {
            for (int dx = -radius; dx <= radius; dx++) {
                for (int dz = -radius; dz <= radius; dz++) {
                    if (Math.abs(dx) != radius && Math.abs(dz) != radius) {
                        continue;
                    }
                    for (int dy = 3; dy >= -2; dy--) {
                        BlockPos cand = origin.offset(dx, dy, dz);
                        if (isSafeStandPos(level, cand)) {
                            double dSq = cand.distSqr(origin);
                            if (dSq < bestDistSq) {
                                bestDistSq = dSq;
                                best = cand;
                            }
                            break;
                        }
                    }
                }
            }
            if (best != null) {
                return best;
            }
        }
        return null;
    }

    /**
     * Finds a safe 2-block-tall dry open spot with solid ground underneath near {@code anchor}.
     */
    public static Vec3 findSafeLandingPos(ServerLevel level, BlockPos anchor) {
        int[][] offsets = {
                {2, 0}, {-2, 0}, {0, 2}, {0, -2},
                {2, 2}, {-2, 2}, {2, -2}, {-2, -2},
                {1, 0}, {-1, 0}, {0, 1}, {0, -1},
                {3, 0}, {-3, 0}, {0, 3}, {0, -3},
                {4, 0}, {-4, 0}, {0, 4}, {0, -4}
        };
        for (int[] off : offsets) {
            for (int dy = 3; dy >= -3; dy--) {
                BlockPos candidate = anchor.offset(off[0], dy, off[1]);
                if (isSafeStandPos(level, candidate)) {
                    return new Vec3(candidate.getX() + 0.5, candidate.getY(), candidate.getZ() + 0.5);
                }
            }
        }
        BlockPos bank = findNearestDryBank(level, anchor, 8);
        if (bank != null) {
            return new Vec3(bank.getX() + 0.5, bank.getY(), bank.getZ() + 0.5);
        }
        return new Vec3(anchor.getX() + 0.5, anchor.getY(), anchor.getZ() + 0.5);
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
            BlockPos feet = companion.blockPosition();
            if (level.isLoaded(feet)) {
                if (!level.getFluidState(feet).isEmpty()) {
                    return true;
                }
                BlockPos head = feet.above();
                if (level.isLoaded(head) && !level.getFluidState(head).isEmpty()) {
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
        BlockPos belowPos = feet.below();
        BlockState below = level.getBlockState(belowPos);
        if (below.getCollisionShape(level, belowPos).isEmpty() || !below.getFluidState().isEmpty()) {
            return false;
        }
        if (below.is(Blocks.MAGMA_BLOCK) || below.is(Blocks.CAMPFIRE) || below.is(Blocks.SOUL_CAMPFIRE)
                || below.is(Blocks.CACTUS)) {
            return false;
        }
        BlockPos headPos = feet.above();
        BlockState body = level.getBlockState(feet);
        BlockState head = level.getBlockState(headPos);
        if (isHazardBlock(body) || isHazardBlock(head)) {
            return false;
        }
        return body.getCollisionShape(level, feet).isEmpty() && body.getFluidState().isEmpty()
                && head.getCollisionShape(level, headPos).isEmpty() && head.getFluidState().isEmpty();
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

    private static Vec3 snapWaypointToDryGround(OalgoCompanionEntity companion, double wx, double wy, double wz) {
        if (!(companion.level() instanceof ServerLevel level)) {
            return new Vec3(wx, wy, wz);
        }
        BlockPos probe = BlockPos.containing(wx, wy, wz);
        if (!level.isLoaded(probe)) {
            return null;
        }
        for (int dy = 3; dy >= -4; dy--) {
            BlockPos cand = probe.offset(0, dy, 0);
            if (isSafeStandPos(level, cand)) {
                return new Vec3(cand.getX() + 0.5, cand.getY(), cand.getZ() + 0.5);
            }
        }
        // Try small lateral offsets around the waypoint if the exact cell is a liquid pool or tree trunk.
        int[][] lat = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}, {2, 0}, {-2, 0}, {0, 2}, {0, -2}};
        for (int[] o : lat) {
            for (int dy = 2; dy >= -3; dy--) {
                BlockPos cand = probe.offset(o[0], dy, o[1]);
                if (isSafeStandPos(level, cand)) {
                    return new Vec3(cand.getX() + 0.5, cand.getY(), cand.getZ() + 0.5);
                }
            }
        }
        return null;
    }

    private static boolean isHazardAhead(OalgoCompanionEntity companion, Vec3 target) {
        if (!(companion.level() instanceof ServerLevel level)) {
            return false;
        }
        Vec3 dir = target.subtract(companion.position());
        double horizLen = Math.hypot(dir.x, dir.z);
        if (horizLen < 0.1) {
            return false;
        }
        double nx = dir.x / horizLen;
        double nz = dir.z / horizLen;
        BlockPos ahead = BlockPos.containing(companion.getX() + nx * 1.1, companion.getY(), companion.getZ() + nz * 1.1);
        if (!level.isLoaded(ahead)) {
            return false;
        }
        BlockState feet = level.getBlockState(ahead);
        BlockState below = level.getBlockState(ahead.below());
        if (isHazardBlock(feet) || isLavaFluid(below.getFluidState()) || below.is(Blocks.MAGMA_BLOCK)) {
            return true;
        }
        // Refuse stepping into a >=2-block deep liquid pool.
        if (!below.getFluidState().isEmpty() && !level.getFluidState(ahead.below(2)).isEmpty()) {
            return true;
        }
        return false;
    }

    private static boolean isLavaFluid(FluidState fs) {
        return fs != null && !fs.isEmpty()
                && (fs.is(FluidTags.LAVA) || fs.getType() == Fluids.LAVA);
    }

    private static void openAdjacentDoorsAndGates(OalgoCompanionEntity companion, Vec3 target) {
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
            } else if (state.getBlock() instanceof FenceGateBlock && !state.getValue(FenceGateBlock.OPEN)) {
                level.setBlock(pos, state.setValue(FenceGateBlock.OPEN, true), Block.UPDATE_ALL);
            }
        }
    }

    /**
     * Gently clears fragile non-solid foliage (tall grass, ferns, flowers, vines, snow layers)
     * directly blocking movement when stuck recovery triggers. Never breaks player-built solid blocks.
     */
    private static void clearObstructingFoliage(OalgoCompanionEntity companion, Vec3 target) {
        if (!(companion.level() instanceof ServerLevel level)) {
            return;
        }
        Vec3 dirVec = target.subtract(companion.position());
        Direction facing = Direction.getApproximateNearest(dirVec.x, 0.0, dirVec.z);
        BlockPos base = companion.blockPosition();
        BlockPos[] probes = {
                base,
                base.above(),
                base.relative(facing),
                base.relative(facing).above()
        };
        for (BlockPos pos : probes) {
            if (!level.isLoaded(pos)) {
                continue;
            }
            BlockState st = level.getBlockState(pos);
            if (st.isAir() || !st.getFluidState().isEmpty()) {
                continue;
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
                level.destroyBlock(pos, true, companion);
            }
        }
    }

    private static void applySideStrafeNudge(
            OalgoCompanionEntity companion,
            Vec3 target,
            double speed,
            int flankIndex
    ) {
        double angle = FLANK_ANGLES_DEG[flankIndex % FLANK_ANGLES_DEG.length];
        double[] wp = computeSteppedWaypoint(
                companion.getX(), companion.getY(), companion.getZ(),
                target.x, target.y, target.z, 3.0, angle);
        Vec3 nudge = new Vec3(wp[0], wp[1], wp[2]);
        if (!isHazardAhead(companion, nudge)) {
            companion.getMoveControl().setWantedPosition(wp[0], wp[1], wp[2], Math.max(1.0, speed));
        }
    }

    private static void assistSwimAndJump(OalgoCompanionEntity companion, double targetY, boolean inFluid) {
        if (inFluid) {
            companion.getJumpControl().jump();
            Vec3 v = companion.getDeltaMovement();
            double minUp = (companion.isUnderWater() || companion.isInLava() || targetY > companion.getY() + 0.2)
                    ? 0.14
                    : 0.09;
            if (v.y < minUp) {
                companion.setDeltaMovement(v.x, minUp, v.z);
            }
        } else if (companion.horizontalCollision && companion.onGround()) {
            companion.getJumpControl().jump();
        }
    }

    private static RecoveryAction updateStuckState(
            OalgoCompanionEntity companion,
            NavState state,
            Vec3 targetVec
    ) {
        double cx = companion.getX();
        double cy = companion.getY();
        double cz = companion.getZ();
        if (!state.initialized) {
            state.lastX = cx;
            state.lastY = cy;
            state.lastZ = cz;
            state.initialized = true;
            state.stuckTicks = 0;
            return RecoveryAction.NONE;
        }
        double movedSq = distanceSq3D(cx, cy, cz, state.lastX, state.lastY, state.lastZ);
        if (movedSq > 0.04) {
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
