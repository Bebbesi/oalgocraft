package com.latexcraft.v2.cross;

import com.latexcraft.v2.ModSoundsV2;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Lightweight invisible seat entity ({@code latexcraft:cross_seat}) that anchors a mounted player
 * cleanly against a {@link StAndrewsCrossBlock} in any of the 4 {@link CrossPose} presets and
 * guarantees collision-free dismount in front of the cross.
 */
public class CrossSeatEntity extends Entity {
    private static final String TAG_CROSS_X = "CrossX";
    private static final String TAG_CROSS_Y = "CrossY";
    private static final String TAG_CROSS_Z = "CrossZ";
    private static final String TAG_POSE = "CrossPose";
    private static final String TAG_FACING = "CrossFacing";

    private static final EntityDataAccessor<BlockPos> DATA_CROSS_POS =
            SynchedEntityData.defineId(CrossSeatEntity.class, EntityDataSerializers.BLOCK_POS);
    private static final EntityDataAccessor<Integer> DATA_POSE_ORDINAL =
            SynchedEntityData.defineId(CrossSeatEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Integer> DATA_FACING_2D =
            SynchedEntityData.defineId(CrossSeatEntity.class, EntityDataSerializers.INT);

    private int emptyTicks;
    private Vec3 cachedWorldPos = Vec3.ZERO;
    private float cachedBodyYaw;
    private BlockPos cachedPosKey;
    private int cachedPoseOrd = -1;
    private int cachedFacingOrd = -1;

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

        this.entityData.set(DATA_CROSS_POS, safePos);
        this.entityData.set(DATA_FACING_2D, safeFacing.get2DDataValue());
        this.entityData.set(DATA_POSE_ORDINAL, safePose.ordinal());

        CrossPoseMath.PoseTransform transform = CrossPoseMath.computePoseTransform(safePose, safeFacing);
        Vec3 worldPos = transform.toWorldPos(safePos);
        this.cachedPosKey = safePos;
        this.cachedPoseOrd = safePose.ordinal();
        this.cachedFacingOrd = safeFacing.get2DDataValue();
        this.cachedWorldPos = worldPos;
        this.cachedBodyYaw = transform.bodyYawDeg();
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

    @Override
    public void tick() {
        super.tick();
        if (this.level().isClientSide()) {
            return;
        }

        BlockPos lowerPos = getCrossPos();
        BlockState state = this.level().getBlockState(lowerPos);
        boolean validCross = state.getBlock() instanceof StAndrewsCrossBlock
                && state.getValue(StAndrewsCrossBlock.PART) == DoubleBlockHalf.LOWER;

        if (!validCross) {
            this.ejectPassengers();
            this.discard();
            return;
        }

        // Keep seat pose and facing synchronized with the cross blockstate.
        CrossPose blockPose = state.getValue(StAndrewsCrossBlock.POSE);
        Direction blockFacing = state.getValue(StAndrewsCrossBlock.FACING);
        if (blockPose != getCrossPose() || blockFacing != getCrossFacing()) {
            updatePose(blockPose, blockFacing);
        }

        if (this.getPassengers().isEmpty()) {
            emptyTicks++;
            if (emptyTicks > 2) {
                StAndrewsCrossBlock.setOccupiedState(this.level(), lowerPos, false);
                this.discard();
            }
        } else {
            emptyTicks = 0;
        }
    }

    @Override
    protected void positionRider(Entity passenger, Entity.MoveFunction callback) {
        if (!this.hasPassenger(passenger)) {
            return;
        }
        BlockPos pos = getCrossPos();
        int poseOrd = this.entityData.get(DATA_POSE_ORDINAL);
        int facingOrd = this.entityData.get(DATA_FACING_2D);
        if (cachedPosKey == null || !cachedPosKey.equals(pos) || cachedPoseOrd != poseOrd || cachedFacingOrd != facingOrd) {
            CrossPoseMath.PoseTransform transform = CrossPoseMath.computePoseTransform(
                    CrossPose.byOrdinal(poseOrd),
                    CrossPoseMath.normalizeHorizontal(Direction.from2DDataValue(facingOrd))
            );
            this.cachedPosKey = pos.immutable();
            this.cachedPoseOrd = poseOrd;
            this.cachedFacingOrd = facingOrd;
            this.cachedWorldPos = transform.toWorldPos(this.cachedPosKey);
            this.cachedBodyYaw = transform.bodyYawDeg();
        }
        callback.accept(passenger, cachedWorldPos.x, cachedWorldPos.y, cachedWorldPos.z);

        // Keep passenger body oriented outward from the cross while still permitting head look.
        if (passenger instanceof LivingEntity living) {
            living.setYBodyRot(cachedBodyYaw);
        }
    }

    @Override
    public Vec3 getDismountLocationForPassenger(LivingEntity passenger) {
        BlockPos lowerPos = getCrossPos();
        Direction facing = getCrossFacing();
        List<CrossPoseMath.DismountOffset> candidates = CrossPoseMath.computeDismountCandidates(facing);

        for (CrossPoseMath.DismountOffset candidate : candidates) {
            Vec3 target = candidate.toWorldPos(lowerPos);
            AABB passengerBox = passenger.getDimensions(passenger.getPose()).makeBoundingBox(target);
            if (this.level().noCollision(passenger, passengerBox)) {
                return target;
            }
        }
        return CrossPoseMath.primaryDismountOffset(facing).toWorldPos(lowerPos);
    }

    @Override
    protected void removePassenger(Entity passenger) {
        super.removePassenger(passenger);
        if (!this.level().isClientSide()) {
            BlockPos lowerPos = getCrossPos();
            StAndrewsCrossBlock.setOccupiedState(this.level(), lowerPos, false);
            this.level().playSound(
                    null,
                    lowerPos,
                    ModSoundsV2.CROSS_LATCH.get(),
                    SoundSource.BLOCKS,
                    0.75F,
                    0.85F
            );
            this.discard();
        }
    }

    @Override
    protected boolean canAddPassenger(Entity passenger) {
        return this.getPassengers().isEmpty();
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
        int x = input.getInt(TAG_CROSS_X).orElse(this.blockPosition().getX());
        int y = input.getInt(TAG_CROSS_Y).orElse(this.blockPosition().getY());
        int z = input.getInt(TAG_CROSS_Z).orElse(this.blockPosition().getZ());
        int poseOrd = input.getInt(TAG_POSE).orElse(CrossPose.X_SPREAD.ordinal());
        int facing2d = input.getInt(TAG_FACING).orElse(Direction.NORTH.get2DDataValue());
        setCrossOrigin(
                new BlockPos(x, y, z),
                Direction.from2DDataValue(facing2d),
                CrossPose.byOrdinal(poseOrd)
        );
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        BlockPos crossPos = getCrossPos();
        output.putInt(TAG_CROSS_X, crossPos.getX());
        output.putInt(TAG_CROSS_Y, crossPos.getY());
        output.putInt(TAG_CROSS_Z, crossPos.getZ());
        output.putInt(TAG_POSE, getCrossPose().ordinal());
        output.putInt(TAG_FACING, getCrossFacing().get2DDataValue());
    }
}
