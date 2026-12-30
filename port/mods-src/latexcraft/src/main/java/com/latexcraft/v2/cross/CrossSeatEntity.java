package com.latexcraft.v2.cross;

import com.latexcraft.v2.ModSoundsV2;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityDimensions;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Pose;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.jetbrains.annotations.Nullable;

/**
 * Lightweight invisible seat entity ({@code latexcraft:cross_seat}) that anchors a mounted player
 * cleanly against a {@link StAndrewsCrossBlock} in any of the 4 {@link CrossPose} presets and
 * guarantees collision-free dismount in front of the cross.
 *
 * <p>Non-persistent ({@link #shouldBeSaved()} returns {@code false}) so disconnects, deaths, chunk
 * unloads, or block breaks NEVER soft-lock a player or leave orphan seats.
 */
public class CrossSeatEntity extends Entity {
    private static final EntityDataAccessor<BlockPos> DATA_CROSS_POS =
            SynchedEntityData.defineId(CrossSeatEntity.class, EntityDataSerializers.BLOCK_POS);
    private static final EntityDataAccessor<Integer> DATA_POSE_ORDINAL =
            SynchedEntityData.defineId(CrossSeatEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_FACING_2D =
            SynchedEntityData.defineId(CrossSeatEntity.class, EntityDataSerializers.INT);

    private int emptyTicks;
    private boolean configured;
    private boolean hadPassenger;
    private boolean released;

    public CrossSeatEntity(EntityType<? extends CrossSeatEntity> entityType, Level level) {
        super(entityType, level);
        this.noPhysics = true;
        this.setNoGravity(true);
        this.setInvisible(true);
    }

    public CrossSeatEntity(Level level, BlockPos lowerCrossPos, Direction facing, CrossPose pose) {
        this(ModCrossV2.CROSS_SEAT.get(), level);
        setCrossOrigin(lowerCrossPos, facing, pose);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        builder.define(DATA_CROSS_POS, BlockPos.ZERO);
        builder.define(DATA_POSE_ORDINAL, CrossPose.X_SPREAD.ordinal());
        builder.define(DATA_FACING_2D, Direction.NORTH.get2DDataValue());
    }

    /** Configures the seat anchor block position, facing direction, and active {@link CrossPose}. */
    public void setCrossOrigin(BlockPos lowerCrossPos, Direction facing, CrossPose pose) {
        BlockPos safePos = lowerCrossPos != null ? lowerCrossPos.immutable() : BlockPos.ZERO;
        Direction safeFacing = CrossPoseMath.normalizeHorizontal(facing);
        CrossPose safePose = pose != null ? pose : CrossPose.X_SPREAD;

        this.configured = lowerCrossPos != null;
        this.entityData.set(DATA_CROSS_POS, safePos);
        this.entityData.set(DATA_FACING_2D, safeFacing.get2DDataValue());
        this.entityData.set(DATA_POSE_ORDINAL, safePose.ordinal());

        CrossPoseMath.PoseTransform transform = CrossPoseMath.computePoseTransform(safePose, safeFacing);
        Vec3 worldPos = transform.toWorldPos(safePos);
        this.setPos(worldPos.x, worldPos.y, worldPos.z);
        this.setYRot(transform.bodyYawDeg());
        this.setXRot(0.0F);
    }

    /** Live-updates the seat pose and repositions any mounted passenger immediately. */
    public void updatePose(CrossPose newPose, Direction facing) {
        BlockPos lowerPos = getCrossPos();
        setCrossOrigin(lowerPos, facing, newPose);
        for (Entity passenger : this.getPassengers()) {
            this.positionRider(passenger);
        }
    }

    public BlockPos getCrossPos() {
        return this.entityData.get(DATA_CROSS_POS);
    }

    public CrossPose getCrossPose() {
        return CrossPose.byOrdinal(this.entityData.get(DATA_POSE_ORDINAL));
    }

    public Direction getCrossFacing() {
        return CrossPoseMath.normalizeHorizontal(Direction.from2DDataValue(this.entityData.get(DATA_FACING_2D)));
    }

    /** Returns {@code true} only if {@code entity} is a live, connected, non-spectator player. */
    public static boolean isValidActivePassenger(@Nullable Entity entity) {
        if (!(entity instanceof Player player)) {
            return false;
        }
        boolean disconnected = player instanceof ServerPlayer sp && sp.hasDisconnected();
        return CrossPoseMath.isCrossPassengerValid(
                true,
                player.isAlive(),
                player.isRemoved(),
                player.isSpectator(),
                disconnected
        );
    }

    @Override
    public void tick() {
        super.tick();
        if (this.level().isClientSide()) {
            return;
        }
        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }

        if (!isCrossIntact(serverLevel)) {
            releaseAndDiscard(serverLevel, true);
            return;
        }

        BlockPos lowerPos = getCrossPos();
        BlockState state = serverLevel.getBlockState(lowerPos);

        // Keep seat pose and facing synchronized with the cross blockstate.
        CrossPose blockPose = state.getValue(StAndrewsCrossBlock.POSE);
        Direction blockFacing = state.getValue(StAndrewsCrossBlock.FACING);
        if (blockPose != getCrossPose() || blockFacing != getCrossFacing()) {
            updatePose(blockPose, blockFacing);
        }

        Entity passenger = this.getFirstPassenger();
        boolean passengerPresent = passenger != null;
        boolean passengerValid = isValidActivePassenger(passenger);
        if (!passengerValid) {
            if (!passengerPresent) {
                emptyTicks++;
            }
            if (CrossPoseMath.shouldReleaseCrossSeat(
                    true,
                    passengerPresent,
                    false,
                    hadPassenger,
                    emptyTicks,
                    CrossPoseMath.SEAT_EMPTY_GRACE_TICKS
            )) {
                releaseAndDiscard(serverLevel, passengerPresent);
            }
            return;
        }

        Player player = (Player) passenger;
        hadPassenger = true;
        emptyTicks = 0;
        if (player.getForcedPose() != null) {
            player.setForcedPose(null);
        }
        player.resetFallDistance();
    }

    @Override
    protected Vec3 getPassengerAttachmentPoint(Entity entity, EntityDimensions dimensions, float partialTick) {
        return Vec3.ZERO;
    }

    @Override
    protected void positionRider(Entity passenger, Entity.MoveFunction callback) {
        if (!this.hasPassenger(passenger)) {
            return;
        }
        CrossPoseMath.PoseTransform transform = CrossPoseMath.computePoseTransform(getCrossPose(), getCrossFacing());
        Vec3 worldPos = transform.toWorldPos(getCrossPos());
        callback.accept(passenger, worldPos.x, worldPos.y, worldPos.z);

        // Keep passenger body oriented outward from the cross while still permitting head look.
        if (passenger instanceof LivingEntity living) {
            living.setYBodyRot(transform.bodyYawDeg());
        }
    }

    @Override
    public Vec3 getDismountLocationForPassenger(LivingEntity passenger) {
        BlockPos lowerPos = getCrossPos();
        Direction facing = getCrossFacing();
        List<CrossPoseMath.DismountOffset> candidates = CrossPoseMath.computeDismountCandidates(facing);

        // Pass 1: prefer a collision-free, non-suffocating spot with solid floor support.
        for (CrossPoseMath.DismountOffset candidate : candidates) {
            Vec3 target = candidate.toWorldPos(lowerPos);
            if (isSafeCrossDismountSpot(target, passenger, true)) {
                return target;
            }
        }
        // Pass 2: if mounted near a ledge/balcony, accept any collision-free, non-suffocating spot.
        for (CrossPoseMath.DismountOffset candidate : candidates) {
            Vec3 target = candidate.toWorldPos(lowerPos);
            if (isSafeCrossDismountSpot(target, passenger, false)) {
                return target;
            }
        }
        // Guaranteed wall-free overhead fallback (never teleports inside an adjacent wall).
        return CrossPoseMath.overheadFallbackOffset().toWorldPos(lowerPos);
    }

    private boolean isSafeCrossDismountSpot(Vec3 target, LivingEntity passenger, boolean requireSolidFloor) {
        BlockPos feetPos = BlockPos.containing(target);
        BlockPos headPos = feetPos.above();
        Level level = this.level();
        if (level.isOutsideBuildHeight(feetPos)
                || level.isOutsideBuildHeight(headPos)
                || !level.getWorldBorder().isWithinBounds(feetPos)
                || !level.isLoaded(feetPos)
                || !level.isLoaded(headPos)) {
            return false;
        }
        BlockState feetState = level.getBlockState(feetPos);
        BlockState headState = level.getBlockState(headPos);
        if (feetState.isSuffocating(level, feetPos) || headState.isSuffocating(level, headPos)) {
            return false;
        }
        if (requireSolidFloor) {
            BlockPos floorPos = feetPos.below();
            if (!level.isLoaded(floorPos)
                    || level.getBlockState(floorPos).getCollisionShape(level, floorPos).isEmpty()) {
                return false;
            }
        }
        // Always test standing dimensions so a rider dismounting from KNEEL_RESTRAINT never clips into ceilings.
        AABB standingBox = passenger.getDimensions(Pose.STANDING).makeBoundingBox(target);
        return level.noCollision(passenger, standingBox);
    }

    @Override
    protected void removePassenger(Entity passenger) {
        super.removePassenger(passenger);
        if (passenger instanceof Player player) {
            if (player.getForcedPose() != null) {
                player.setForcedPose(null);
            }
            player.resetFallDistance();
        }
        if (this.level() instanceof ServerLevel serverLevel) {
            releaseAndDiscard(serverLevel, false);
        }
    }

    @Override
    public void onRemoval(Entity.RemovalReason reason) {
        super.onRemoval(reason);
        if (!released && this.level() instanceof ServerLevel serverLevel) {
            released = true;
            for (Entity p : this.getPassengers()) {
                if (p instanceof Player player) {
                    if (player.getForcedPose() != null) {
                        player.setForcedPose(null);
                    }
                    player.resetFallDistance();
                }
            }
            // Only updates loaded chunks (StAndrewsCrossBlock.setOccupiedState guards isLoaded),
            // so chunk unload never force-reloads while disconnect / /kill resets OCCUPIED cleanly.
            StAndrewsCrossBlock.setOccupiedState(serverLevel, getCrossPos(), false);
        }
    }

    /** Cleanly ejects any seated player, clears {@code OCCUPIED} on both halves, plays latch SFX, and discards. */
    public void releaseAndDiscard(@Nullable ServerLevel serverLevel, boolean ejectPassengers) {
        if (released) {
            if (!this.isRemoved()) {
                this.discard();
            }
            return;
        }
        released = true;

        for (Entity p : this.getPassengers()) {
            if (p instanceof Player player) {
                if (player.getForcedPose() != null) {
                    player.setForcedPose(null);
                }
                player.resetFallDistance();
            }
        }
        if (ejectPassengers && !this.getPassengers().isEmpty()) {
            this.ejectPassengers();
        }

        if (serverLevel != null) {
            BlockPos lowerPos = getCrossPos();
            StAndrewsCrossBlock.setOccupiedState(serverLevel, lowerPos, false);
            if (serverLevel.isLoaded(lowerPos)) {
                serverLevel.playSound(
                        null,
                        lowerPos,
                        ModSoundsV2.CROSS_LATCH.get(),
                        SoundSource.BLOCKS,
                        0.65F,
                        0.88F
                );
            }
        }
        if (!this.isRemoved()) {
            this.discard();
        }
    }

    public boolean isConfigured() {
        return this.configured;
    }

    private boolean isCrossIntact(ServerLevel level) {
        if (!this.configured) {
            return false;
        }
        BlockPos lowerPos = getCrossPos();
        BlockPos upperPos = lowerPos.above();
        if (level.isOutsideBuildHeight(lowerPos)
                || level.isOutsideBuildHeight(upperPos)
                || !level.isLoaded(lowerPos)
                || !level.isLoaded(upperPos)) {
            return false;
        }
        BlockState lowerState = level.getBlockState(lowerPos);
        BlockState upperState = level.getBlockState(upperPos);
        return lowerState.getBlock() instanceof StAndrewsCrossBlock
                && lowerState.getValue(StAndrewsCrossBlock.PART) == DoubleBlockHalf.LOWER
                && upperState.getBlock() instanceof StAndrewsCrossBlock
                && upperState.getValue(StAndrewsCrossBlock.PART) == DoubleBlockHalf.UPPER;
    }

    @Override
    protected boolean canAddPassenger(Entity passenger) {
        return this.getPassengers().isEmpty() && isValidActivePassenger(passenger);
    }

    @Override
    public boolean shouldBeSaved() {
        return false;
    }

    @Override
    public boolean hurtServer(ServerLevel level, DamageSource damageSource, float amount) {
        return false;
    }

    @Override
    public boolean isPickable() {
        return false;
    }

    @Override
    public boolean isPushable() {
        return false;
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        // Non-persistent seat entity; auto-clears on reload so players can never get soft-locked.
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        // Non-persistent seat entity; never serialized to chunk NBT.
    }
}
