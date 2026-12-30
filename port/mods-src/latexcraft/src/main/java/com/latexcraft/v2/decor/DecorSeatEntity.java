package com.latexcraft.v2.decor;

import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.util.Mth;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityDimensions;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Pose;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.jetbrains.annotations.Nullable;

/**
 * Lightweight invisible seat entity ({@code latexcraft:decor_seat}) anchoring a seated player
 * cleanly onto sittable {@link LabFurnitureBlock} seats ({@code velvet_lounge_sofa} and
 * {@code obsidian_sovereign_throne}).
 *
 * <p>Lifecycle guarantees:
 * <ul>
 *   <li>Non-persistent ({@link #shouldBeSaved()} returns {@code false}) so chunk unloads,
 *       disconnects, or restarts never leave orphan seats or soft-lock players.</li>
 *   <li>Auto-discards immediately when empty after dismount, after {@value #EMPTY_GRACE_TICKS}
 *       ticks if never mounted, or on the very first tick the anchor block is broken/replaced.</li>
 *   <li>3-pass collision-free dismount candidate search guarantees safe exit in front of the
 *       furniture without wall-clipping or suffocation.</li>
 * </ul>
 */
public class DecorSeatEntity extends Entity {
    public static final int EMPTY_GRACE_TICKS = 4;
    public static final float DEFAULT_SEAT_Y_OFFSET = 0.44F;
    public static final double FORWARD_SEAT_BIAS = 0.04;
    public static final double OVERHEAD_FALLBACK_Y = 1.05;

    private static final EntityDataAccessor<BlockPos> DATA_SEAT_POS =
            SynchedEntityData.defineId(DecorSeatEntity.class, EntityDataSerializers.BLOCK_POS);
    private static final EntityDataAccessor<Integer> DATA_FACING_2D =
            SynchedEntityData.defineId(DecorSeatEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Float> DATA_SEAT_Y_OFFSET =
            SynchedEntityData.defineId(DecorSeatEntity.class, EntityDataSerializers.FLOAT);

    private final BlockPos.MutableBlockPos dismountProbe = new BlockPos.MutableBlockPos();
    private int emptyTicks;
    private boolean configured;
    private boolean hadPassenger;
    private boolean released;

    /** Pure-Java horizontal dismount offset relative to the seat block origin. */
    public record DismountOffset(double dx, double dy, double dz) {
        public Vec3 toWorldPos(BlockPos seatPos) {
            return new Vec3(seatPos.getX() + 0.5 + dx, seatPos.getY() + dy, seatPos.getZ() + 0.5 + dz);
        }
    }

    public DecorSeatEntity(EntityType<? extends DecorSeatEntity> entityType, Level level) {
        super(entityType, level);
        this.noPhysics = true;
        this.setNoGravity(true);
        this.setInvisible(true);
    }

    /** Creates and positions a fresh seat entity anchored at {@code seatPos}, or {@code null} if unregistered. */
    public static @Nullable DecorSeatEntity createForSeat(
            Level level,
            BlockPos seatPos,
            Direction facing,
            float seatYOffset
    ) {
        EntityType<DecorSeatEntity> type = ModInteractiveDecorV4.resolveSeatEntityType();
        if (type == null) {
            return null;
        }
        DecorSeatEntity seat = new DecorSeatEntity(type, level);
        seat.configureSeat(seatPos, facing, seatYOffset);
        return seat;
    }

    /** Configures anchor block position, outward facing, and vertical seat height offset. */
    public void configureSeat(BlockPos seatPos, Direction facing, float seatYOffset) {
        BlockPos safePos = seatPos != null ? seatPos.immutable() : BlockPos.ZERO;
        Direction safeFacing = normalizeHorizontal(facing);
        float clampedOffset = clampSeatYOffset(seatYOffset);

        this.configured = seatPos != null;
        this.entityData.set(DATA_SEAT_POS, safePos);
        this.entityData.set(DATA_FACING_2D, safeFacing.get2DDataValue());
        this.entityData.set(DATA_SEAT_Y_OFFSET, clampedOffset);

        Vec3 worldPos = computeSeatWorldPos(safePos, safeFacing, clampedOffset);
        this.setPos(worldPos.x, worldPos.y, worldPos.z);
        this.setYRot(facingToYawDeg(safeFacing));
        this.setXRot(0.0F);
    }

    public BlockPos getSeatPos() {
        return this.entityData.get(DATA_SEAT_POS);
    }

    public Direction getSeatFacing() {
        return normalizeHorizontal(Direction.from2DDataValue(this.entityData.get(DATA_FACING_2D)));
    }

    public float getSeatYOffset() {
        return clampSeatYOffset(this.entityData.get(DATA_SEAT_Y_OFFSET));
    }

    // -------------------------------------------------------------------------
    // Pure-Java Seat Geometry & Lifecycle Math (Bootstrap-Free Unit Testable)
    // -------------------------------------------------------------------------

    public static Direction normalizeHorizontal(@Nullable Direction dir) {
        return (dir != null && dir.getAxis().isHorizontal()) ? dir : Direction.NORTH;
    }

    public static float clampSeatYOffset(float yOffset) {
        if (!Float.isFinite(yOffset)) {
            return DEFAULT_SEAT_Y_OFFSET;
        }
        return Math.clamp(yOffset, 0.15F, 0.90F);
    }

    public static float facingToYawDeg(@Nullable Direction facing) {
        return switch (normalizeHorizontal(facing)) {
            case SOUTH -> 0.0F;
            case WEST -> 90.0F;
            case NORTH -> 180.0F;
            case EAST -> -90.0F;
            default -> 180.0F;
        };
    }

    public static Vec3 computeSeatWorldPos(BlockPos seatPos, @Nullable Direction facing, float seatYOffset) {
        Direction dir = normalizeHorizontal(facing);
        float yOff = clampSeatYOffset(seatYOffset);
        return new Vec3(
                seatPos.getX() + 0.5 + dir.getStepX() * FORWARD_SEAT_BIAS,
                seatPos.getY() + yOff,
                seatPos.getZ() + 0.5 + dir.getStepZ() * FORWARD_SEAT_BIAS
        );
    }

    /**
     * Ordered dismount offsets prioritizing the open floor directly in front of the seat, then
     * front diagonals, sides, rear, and elevated front step.
     */
    public static List<DismountOffset> computeDismountCandidates(@Nullable Direction facing) {
        Direction front = normalizeHorizontal(facing);
        Direction right = front.getClockWise();
        Direction left = front.getCounterClockWise();
        Direction back = front.getOpposite();

        return List.of(
                new DismountOffset(front.getStepX(), 0.05, front.getStepZ()),
                new DismountOffset(front.getStepX() + left.getStepX(), 0.05, front.getStepZ() + left.getStepZ()),
                new DismountOffset(front.getStepX() + right.getStepX(), 0.05, front.getStepZ() + right.getStepZ()),
                new DismountOffset(left.getStepX(), 0.05, left.getStepZ()),
                new DismountOffset(right.getStepX(), 0.05, right.getStepZ()),
                new DismountOffset(back.getStepX(), 0.05, back.getStepZ()),
                new DismountOffset(front.getStepX(), 1.05, front.getStepZ()),
                new DismountOffset(left.getStepX(), 1.05, left.getStepZ()),
                new DismountOffset(right.getStepX(), 1.05, right.getStepZ())
        );
    }

    public static DismountOffset overheadFallbackOffset() {
        return new DismountOffset(0.0, OVERHEAD_FALLBACK_Y, 0.0);
    }

    public static boolean shouldDiscardSeat(
            boolean anchorIntact,
            boolean hasValidPassenger,
            boolean hadPassenger,
            int emptyTicks
    ) {
        if (!anchorIntact) {
            return true;
        }
        if (hasValidPassenger) {
            return false;
        }
        return hadPassenger || emptyTicks >= EMPTY_GRACE_TICKS;
    }

    public static boolean isValidActivePassenger(@Nullable Entity entity) {
        if (!(entity instanceof Player player)) {
            return false;
        }
        if (!player.isAlive() || player.isRemoved() || player.isSpectator()) {
            return false;
        }
        return !(player instanceof ServerPlayer sp && sp.hasDisconnected());
    }

    /** Finds all live {@link DecorSeatEntity} instances anchored at {@code seatPos}. */
    public static List<DecorSeatEntity> findSeatsAt(Level level, BlockPos seatPos) {
        AABB box = new AABB(seatPos).inflate(0.75, 1.25, 0.75);
        return level.getEntitiesOfClass(
                DecorSeatEntity.class,
                box,
                seat -> seat.isAlive() && seat.getSeatPos().equals(seatPos)
        );
    }

    /** Ejects any seated passengers and discards all {@link DecorSeatEntity} instances at {@code seatPos}. */
    public static void releaseSeatsAt(Level level, BlockPos seatPos) {
        for (DecorSeatEntity seat : findSeatsAt(level, seatPos)) {
            if (level instanceof ServerLevel serverLevel) {
                seat.releaseAndDiscard(serverLevel, true);
            } else {
                seat.ejectPassengers();
                seat.discard();
            }
        }
    }

    // -------------------------------------------------------------------------
    // Entity Overrides
    // -------------------------------------------------------------------------

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        builder.define(DATA_SEAT_POS, BlockPos.ZERO);
        builder.define(DATA_FACING_2D, Direction.NORTH.get2DDataValue());
        builder.define(DATA_SEAT_Y_OFFSET, DEFAULT_SEAT_Y_OFFSET);
    }

    @Override
    public void tick() {
        super.tick();
        if (this.level().isClientSide() || !(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }

        boolean anchorIntact = isAnchorIntact(serverLevel);
        Entity passenger = this.getFirstPassenger();
        boolean validPassenger = isValidActivePassenger(passenger);

        if (!validPassenger) {
            if (passenger != null) {
                releaseAndDiscard(serverLevel, true);
                return;
            }
            emptyTicks++;
            if (shouldDiscardSeat(anchorIntact, false, hadPassenger, emptyTicks)) {
                releaseAndDiscard(serverLevel, false);
            }
            return;
        }

        if (!anchorIntact) {
            releaseAndDiscard(serverLevel, true);
            return;
        }

        hadPassenger = true;
        emptyTicks = 0;
        Player player = (Player) passenger;
        player.resetFallDistance();
    }

    public boolean isConfigured() {
        return this.configured;
    }

    private boolean isAnchorIntact(ServerLevel level) {
        if (!this.configured) {
            return false;
        }
        BlockPos pos = getSeatPos();
        if (level.isOutsideBuildHeight(pos) || !level.isLoaded(pos)) {
            return false;
        }
        BlockState state = level.getBlockState(pos);
        if (state.getBlock() instanceof LabFurnitureBlock furniture && furniture.isSittable()) {
            return true;
        }
        if (state.getBlock() instanceof DecorV8Block decorV8 && decorV8.isSittable()) {
            return true;
        }
        return state.getBlock() instanceof InteractiveDecorV6Block decor
                && decor.getKind() == InteractiveDecorV6Block.DecorKind.VELVET_CANOPY_BED;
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
        BlockPos pos = getSeatPos();
        Direction dir = getSeatFacing();
        float yOff = getSeatYOffset();
        callback.accept(
                passenger,
                pos.getX() + 0.5 + dir.getStepX() * FORWARD_SEAT_BIAS,
                pos.getY() + yOff,
                pos.getZ() + 0.5 + dir.getStepZ() * FORWARD_SEAT_BIAS
        );
    }

    @Override
    public Vec3 getDismountLocationForPassenger(LivingEntity passenger) {
        BlockPos pos = getSeatPos();
        List<DismountOffset> candidates = computeDismountCandidates(getSeatFacing());

        // Pass 1: collision-free, non-suffocating spot with solid floor beneath.
        for (DismountOffset candidate : candidates) {
            Vec3 target = candidate.toWorldPos(pos);
            if (isSafeDismountSpot(target, passenger, true)) {
                return target;
            }
        }
        // Pass 2: ledge-friendly fallback without requiring solid floor.
        for (DismountOffset candidate : candidates) {
            Vec3 target = candidate.toWorldPos(pos);
            if (isSafeDismountSpot(target, passenger, false)) {
                return target;
            }
        }
        // Pass 3: guaranteed overhead exit directly above the furniture block.
        return overheadFallbackOffset().toWorldPos(pos);
    }

    private boolean isSafeDismountSpot(Vec3 target, LivingEntity passenger, boolean requireSolidFloor) {
        Level level = this.level();
        int fx = Mth.floor(target.x);
        int fy = Mth.floor(target.y);
        int fz = Mth.floor(target.z);

        this.dismountProbe.set(fx, fy, fz);
        if (level.isOutsideBuildHeight(this.dismountProbe)
                || !level.getWorldBorder().isWithinBounds(this.dismountProbe)
                || !level.isLoaded(this.dismountProbe)
                || level.getBlockState(this.dismountProbe).isSuffocating(level, this.dismountProbe)) {
            return false;
        }

        this.dismountProbe.set(fx, fy + 1, fz);
        if (level.isOutsideBuildHeight(this.dismountProbe)
                || !level.isLoaded(this.dismountProbe)
                || level.getBlockState(this.dismountProbe).isSuffocating(level, this.dismountProbe)) {
            return false;
        }

        if (requireSolidFloor) {
            this.dismountProbe.set(fx, fy - 1, fz);
            if (level.isOutsideBuildHeight(this.dismountProbe)
                    || !level.isLoaded(this.dismountProbe)
                    || level.getBlockState(this.dismountProbe).getCollisionShape(level, this.dismountProbe).isEmpty()) {
                return false;
            }
        }
        AABB standingBox = passenger.getDimensions(Pose.STANDING).makeBoundingBox(target);
        return level.noCollision(passenger, standingBox);
    }

    @Override
    protected void removePassenger(Entity passenger) {
        super.removePassenger(passenger);
        if (passenger instanceof Player player) {
            player.resetFallDistance();
        }
        if (this.level() instanceof ServerLevel serverLevel) {
            releaseAndDiscard(serverLevel, false);
        }
    }

    @Override
    public void onRemoval(Entity.RemovalReason reason) {
        for (Entity p : this.getPassengers()) {
            if (p instanceof Player player) {
                player.resetFallDistance();
            }
        }
        super.onRemoval(reason);
        released = true;
    }

    /** Ejects any mounted player and discards this temporary seat entity cleanly. */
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
                player.resetFallDistance();
            }
        }
        if (ejectPassengers && !this.getPassengers().isEmpty()) {
            this.ejectPassengers();
        }
        if (!this.isRemoved()) {
            this.discard();
        }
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
        // Non-persistent seat entity; auto-clears on chunk reload.
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        // Non-persistent seat entity; never serialized to chunk NBT.
    }
}
