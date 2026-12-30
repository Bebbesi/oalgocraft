package com.latexcraft.v2.cross;

import com.latexcraft.v2.ModSoundsV2;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.pathfinder.PathComputationType;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Tall 2-block 3D St. Andrew's X-frame cross ({@code latexcraft:st_andrews_cross}).
 *
 * <p>Blockstate properties:
 * <ul>
 *   <li>{@code facing}: horizontal ({@code north}, {@code south}, {@code east}, {@code west}) —
 *       front padded face &amp; 4 steel cuffs face this direction.</li>
 *   <li>{@code half}: {@code lower} / {@code upper} ({@link DoubleBlockHalf}, via
 *       {@link BlockStateProperties#DOUBLE_BLOCK_HALF}). Full 2-block X-frame model renders on
 *       {@code lower}; {@code upper} uses an empty/particle-only model for zero seam and clean
 *       full-height interaction.</li>
 *   <li>{@code pose}: {@code x_spread}, {@code high_suspend}, {@code kneel_restraint},
 *       {@code side_lean} ({@link CrossPose}).</li>
 *   <li>{@code occupied}: {@code true} / {@code false}.</li>
 * </ul>
 *
 * <p>Interactions:
 * <ul>
 *   <li>Right-click (empty hand): mounts the player in the active preset pose with
 *       {@code cross_latch} SFX and action-bar feedback.</li>
 *   <li>Sneak + Right-click: cycles through all 4 preset poses with {@code cross_latch} SFX and
 *       action-bar pose label (also updates any currently mounted player live).</li>
 *   <li>Shift / dismount: releases cleanly in front of the cross with zero collision trapping.</li>
 * </ul>
 */
public class StAndrewsCrossBlock extends Block {
    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final EnumProperty<DoubleBlockHalf> PART = BlockStateProperties.DOUBLE_BLOCK_HALF;
    public static final EnumProperty<CrossPose> POSE = EnumProperty.create("pose", CrossPose.class);
    public static final BooleanProperty OCCUPIED = BlockStateProperties.OCCUPIED;

    // Oriented thin X-frame collision/selection shapes so players standing in front never snag.
    private static final VoxelShape SHAPE_NS = Block.box(0.0, 0.0, 3.0, 16.0, 16.0, 13.0);
    private static final VoxelShape SHAPE_EW = Block.box(3.0, 0.0, 0.0, 13.0, 16.0, 16.0);
    private static final VoxelShape COLLISION_NS = Block.box(2.0, 0.0, 5.0, 14.0, 16.0, 11.0);
    private static final VoxelShape COLLISION_EW = Block.box(5.0, 0.0, 2.0, 11.0, 16.0, 14.0);
    private static final DustParticleOptions CUFF_LATCH_SPARK = new DustParticleOptions(0xC8D2DE, 0.55F);

    public StAndrewsCrossBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(PART, DoubleBlockHalf.LOWER)
                .setValue(POSE, CrossPose.X_SPREAD)
                .setValue(OCCUPIED, false));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, PART, POSE, OCCUPIED);
    }

    @Override
    @Nullable
    public BlockState getStateForPlacement(BlockPlaceContext context) {
        BlockPos pos = context.getClickedPos();
        Level level = context.getLevel();
        if (pos.getY() >= level.getMaxY() - 1) {
            return null;
        }
        if (!level.getBlockState(pos.above()).canBeReplaced(context)) {
            return null;
        }
        return this.defaultBlockState()
                .setValue(FACING, context.getHorizontalDirection().getOpposite())
                .setValue(PART, DoubleBlockHalf.LOWER)
                .setValue(POSE, CrossPose.X_SPREAD)
                .setValue(OCCUPIED, false);
    }

    @Override
    public void setPlacedBy(
            Level level,
            BlockPos pos,
            BlockState state,
            @Nullable LivingEntity placer,
            ItemStack stack
    ) {
        super.setPlacedBy(level, pos, state, placer, stack);
        if (!level.isClientSide() && state.getValue(PART) == DoubleBlockHalf.LOWER) {
            BlockPos upperPos = pos.above();
            if (level.getBlockState(upperPos).canBeReplaced()) {
                level.setBlock(
                        upperPos,
                        state.setValue(PART, DoubleBlockHalf.UPPER).setValue(OCCUPIED, false),
                        Block.UPDATE_ALL
                );
            }
        }
    }

    @Override
    protected BlockState updateShape(
            BlockState state,
            LevelReader level,
            ScheduledTickAccess scheduledTickAccess,
            BlockPos pos,
            Direction direction,
            BlockPos neighborPos,
            BlockState neighborState,
            RandomSource random
    ) {
        DoubleBlockHalf half = state.getValue(PART);
        Direction partnerDir = half == DoubleBlockHalf.LOWER ? Direction.UP : Direction.DOWN;
        if (direction == partnerDir) {
            if (neighborState.is(this) && neighborState.getValue(PART) != half) {
                return state;
            }
            return Blocks.AIR.defaultBlockState();
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    public BlockState playerWillDestroy(Level level, BlockPos pos, BlockState state, Player player) {
        if (!level.isClientSide()) {
            BlockPos lowerPos = resolveLowerPos(pos, state);
            releaseSeatsAt(level, lowerPos);
            // Mirror vanilla DoorBlock.playerWillDestroy: only suppress LOWER partner drops when
            // breaking UPPER in Creative mode; Survival UPPER break drops the single LOWER cross.
            if (state.getValue(PART) == DoubleBlockHalf.UPPER && player.preventsBlockDrops()) {
                BlockPos partnerPos = pos.below();
                if (level.isLoaded(partnerPos)) {
                    BlockState partnerState = level.getBlockState(partnerPos);
                    if (partnerState.is(this) && partnerState.getValue(PART) == DoubleBlockHalf.LOWER) {
                        level.setBlock(
                                partnerPos,
                                Blocks.AIR.defaultBlockState(),
                                Block.UPDATE_SUPPRESS_DROPS | Block.UPDATE_ALL
                        );
                        level.levelEvent(player, 2001, partnerPos, Block.getId(partnerState));
                    }
                }
            }
        }
        return super.playerWillDestroy(level, pos, state, player);
    }

    @Override
    protected void affectNeighborsAfterRemoval(
            BlockState state,
            ServerLevel level,
            BlockPos pos,
            boolean movedByPiston
    ) {
        BlockPos lowerPos = resolveLowerPos(pos, state);
        releaseSeatsAt(level, lowerPos);
        if (state.getValue(PART) == DoubleBlockHalf.LOWER) {
            BlockPos upperPos = pos.above();
            if (level.isLoaded(upperPos)) {
                BlockState partnerState = level.getBlockState(upperPos);
                if (partnerState.is(this) && partnerState.getValue(PART) == DoubleBlockHalf.UPPER) {
                    level.setBlock(
                            upperPos,
                            Blocks.AIR.defaultBlockState(),
                            Block.UPDATE_ALL | Block.UPDATE_SUPPRESS_DROPS
                    );
                }
            }
        }
        super.affectNeighborsAfterRemoval(state, level, pos, movedByPiston);
    }

    @Override
    protected InteractionResult useItemOn(
            ItemStack stack,
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            InteractionHand hand,
            BlockHitResult hitResult
    ) {
        // If the player is already mounted on this cross, right-clicking cycles the pose even when holding an item.
        if (isMountedOnThisCross(player, pos, state)) {
            return cyclePose(level, pos, state, player);
        }
        // Let players place blocks adjacent to the cross without accidentally mounting or cycling.
        if (stack.getItem() instanceof BlockItem) {
            return InteractionResult.PASS;
        }
        // Allow Sneak + Right-click to cycle poses when holding a non-block item.
        if (player.isShiftKeyDown()) {
            return cyclePose(level, pos, state, player);
        }
        // Non-block items in either hand mount cleanly without triggering unrelated item use.
        return mountOrInteract(level, pos, state, player);
    }

    private static boolean isMountedOnThisCross(
            @Nullable Player player,
            BlockPos clickedPos,
            BlockState clickedState
    ) {
        if (player == null || !(player.getVehicle() instanceof CrossSeatEntity currentSeat)) {
            return false;
        }
        return currentSeat.getCrossPos().equals(resolveLowerPos(clickedPos, clickedState));
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        if (player.isShiftKeyDown()) {
            return cyclePose(level, pos, state, player);
        }
        return mountOrInteract(level, pos, state, player);
    }

    /** Cycles the active {@link CrossPose} preset on both halves and any mounted seat. */
    private InteractionResult cyclePose(Level level, BlockPos clickedPos, BlockState clickedState, Player player) {
        if (player == null || player.isSpectator() || !player.isAlive() || player.isRemoved()) {
            return InteractionResult.PASS;
        }
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        BlockPos lowerPos = resolveLowerPos(clickedPos, clickedState);
        BlockPos upperPos = lowerPos.above();
        if (!level.isLoaded(lowerPos) || !level.isLoaded(upperPos)) {
            return InteractionResult.PASS;
        }
        BlockState lowerState = level.getBlockState(lowerPos);
        BlockState upperState = level.getBlockState(upperPos);
        if (!(lowerState.getBlock() instanceof StAndrewsCrossBlock)
                || lowerState.getValue(PART) != DoubleBlockHalf.LOWER
                || !(upperState.getBlock() instanceof StAndrewsCrossBlock)
                || upperState.getValue(PART) != DoubleBlockHalf.UPPER) {
            return InteractionResult.PASS;
        }

        CrossPose nextPose = CrossPoseMath.nextPose(lowerState.getValue(POSE));
        Direction facing = lowerState.getValue(FACING);
        setPoseState(level, lowerPos, nextPose);

        // Live-update any active seat entity bound to this cross.
        for (CrossSeatEntity seat : findSeatsAt(level, lowerPos)) {
            seat.updatePose(nextPose, facing);
        }

        level.playSound(
                null,
                lowerPos,
                ModSoundsV2.CROSS_LATCH.get(),
                SoundSource.BLOCKS,
                0.65F,
                1.14F
        );
        if (level instanceof ServerLevel serverLevel) {
            spawnCuffLatchParticles(serverLevel, lowerPos, facing, 4);
        }
        player.sendOverlayMessage(Component.translatable(
                "block.latexcraft.st_andrews_cross.pose_changed",
                Component.translatable(nextPose.translationKey())
        ));
        return InteractionResult.CONSUME;
    }

    /** Mounts the player onto the cross in its active preset pose, or notifies if occupied. */
    private InteractionResult mountOrInteract(Level level, BlockPos clickedPos, BlockState clickedState, Player player) {
        if (player == null || player.isSpectator() || !player.isAlive() || player.isRemoved()) {
            return InteractionResult.PASS;
        }
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.CONSUME;
        }
        BlockPos lowerPos = resolveLowerPos(clickedPos, clickedState);
        BlockPos upperPos = lowerPos.above();
        if (!serverLevel.isLoaded(lowerPos) || !serverLevel.isLoaded(upperPos)) {
            return InteractionResult.PASS;
        }
        BlockState lowerState = serverLevel.getBlockState(lowerPos);
        BlockState upperState = serverLevel.getBlockState(upperPos);
        if (!(lowerState.getBlock() instanceof StAndrewsCrossBlock)
                || lowerState.getValue(PART) != DoubleBlockHalf.LOWER
                || !(upperState.getBlock() instanceof StAndrewsCrossBlock)
                || upperState.getValue(PART) != DoubleBlockHalf.UPPER) {
            return InteractionResult.PASS;
        }

        // If the player is already mounted on this cross, cycle their pose cleanly.
        if (player.getVehicle() instanceof CrossSeatEntity currentSeat
                && currentSeat.getCrossPos().equals(lowerPos)) {
            return cyclePose(serverLevel, lowerPos, lowerState, player);
        }

        // Sweep existing seat entities: block only for a live connected occupant, clean all stale seats.
        List<CrossSeatEntity> existingSeats = findSeatsAt(serverLevel, lowerPos);
        boolean occupiedByOther = false;
        for (CrossSeatEntity seat : existingSeats) {
            if (seat.getFirstPassenger() == player) {
                return cyclePose(serverLevel, lowerPos, lowerState, player);
            }
            if (CrossSeatEntity.isValidActivePassenger(seat.getFirstPassenger())) {
                occupiedByOther = true;
            } else {
                seat.releaseAndDiscard(serverLevel, !seat.getPassengers().isEmpty());
            }
        }
        if (occupiedByOther) {
            player.sendOverlayMessage(Component.translatable("block.latexcraft.st_andrews_cross.occupied"));
            return InteractionResult.CONSUME;
        }

        // Auto-recover stale OCCUPIED flag after chunk reload / crash so cross never locks out.
        if (lowerState.getValue(OCCUPIED) || upperState.getValue(OCCUPIED)) {
            setOccupiedState(serverLevel, lowerPos, false);
        }

        if (player.isPassenger()) {
            player.stopRiding();
        }

        Direction facing = lowerState.getValue(FACING);
        CrossPose activePose = lowerState.getValue(POSE);
        CrossSeatEntity seat = new CrossSeatEntity(serverLevel, lowerPos, facing, activePose);
        if (!serverLevel.addFreshEntity(seat)) {
            return InteractionResult.CONSUME;
        }

        if (player.startRiding(seat, true, true)) {
            setOccupiedState(serverLevel, lowerPos, true);
            player.setYBodyRot(CrossPoseMath.facingToYawDeg(facing));
            player.resetFallDistance();
            serverLevel.playSound(
                    null,
                    lowerPos,
                    ModSoundsV2.CROSS_LATCH.get(),
                    SoundSource.BLOCKS,
                    0.75F,
                    1.0F
            );
            spawnCuffLatchParticles(serverLevel, lowerPos, facing, 6);
            player.sendOverlayMessage(Component.translatable(
                    "block.latexcraft.st_andrews_cross.mounted",
                    Component.translatable(activePose.translationKey())
            ));
        } else {
            seat.releaseAndDiscard(serverLevel, false);
        }
        return InteractionResult.CONSUME;
    }

    private static void spawnCuffLatchParticles(ServerLevel level, BlockPos lowerPos, Direction facing, int count) {
        double cx = lowerPos.getX() + 0.5 + facing.getStepX() * CrossPoseMath.CUFF_FORWARD_BLOCKS;
        double cz = lowerPos.getZ() + 0.5 + facing.getStepZ() * CrossPoseMath.CUFF_FORWARD_BLOCKS;
        double cy = lowerPos.getY() + CrossPoseMath.X_HUB_HEIGHT_BLOCKS;
        level.sendParticles(CUFF_LATCH_SPARK, cx, cy, cz, count, 0.35, 0.48, 0.35, 0.015);
    }

    /** Updates {@link #POSE} on the lower half and matching upper half if loaded and present. */
    public static void setPoseState(Level level, BlockPos lowerPos, CrossPose pose) {
        if (level == null || lowerPos == null || pose == null) {
            return;
        }
        if (level.isLoaded(lowerPos)) {
            BlockState lower = level.getBlockState(lowerPos);
            if (lower.getBlock() instanceof StAndrewsCrossBlock && lower.getValue(POSE) != pose) {
                level.setBlock(lowerPos, lower.setValue(POSE, pose), Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
            }
        }
        BlockPos upperPos = lowerPos.above();
        if (level.isLoaded(upperPos)) {
            BlockState upper = level.getBlockState(upperPos);
            if (upper.getBlock() instanceof StAndrewsCrossBlock
                    && upper.getValue(PART) == DoubleBlockHalf.UPPER
                    && upper.getValue(POSE) != pose) {
                level.setBlock(upperPos, upper.setValue(POSE, pose), Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
            }
        }
    }

    /** Updates {@link #OCCUPIED} on the lower half and matching upper half if loaded and present. */
    public static void setOccupiedState(Level level, BlockPos lowerPos, boolean occupied) {
        if (level == null || lowerPos == null) {
            return;
        }
        if (level.isLoaded(lowerPos)) {
            BlockState lower = level.getBlockState(lowerPos);
            if (CrossPoseMath.shouldClearOccupiedOnRemoval(true, lower.getBlock() instanceof StAndrewsCrossBlock)
                    && lower.getValue(OCCUPIED) != occupied) {
                level.setBlock(lowerPos, lower.setValue(OCCUPIED, occupied), Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
            }
        }
        BlockPos upperPos = lowerPos.above();
        if (level.isLoaded(upperPos)) {
            BlockState upper = level.getBlockState(upperPos);
            if (CrossPoseMath.shouldClearOccupiedOnRemoval(true, upper.getBlock() instanceof StAndrewsCrossBlock)
                    && upper.getValue(PART) == DoubleBlockHalf.UPPER
                    && upper.getValue(OCCUPIED) != occupied) {
                level.setBlock(upperPos, upper.setValue(OCCUPIED, occupied), Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
            }
        }
    }

    /** Finds all {@link CrossSeatEntity} instances anchored to {@code lowerPos}. */
    public static List<CrossSeatEntity> findSeatsAt(Level level, BlockPos lowerPos) {
        AABB searchBox = new AABB(lowerPos).inflate(1.25, 2.25, 1.25);
        return level.getEntitiesOfClass(
                CrossSeatEntity.class,
                searchBox,
                seat -> seat.isAlive() && seat.getCrossPos().equals(lowerPos)
        );
    }

    /** Ejects passengers cleanly and discards any {@link CrossSeatEntity} anchored at {@code lowerPos}. */
    public static void releaseSeatsAt(Level level, BlockPos lowerPos) {
        for (CrossSeatEntity seat : findSeatsAt(level, lowerPos)) {
            if (level instanceof ServerLevel serverLevel) {
                seat.releaseAndDiscard(serverLevel, true);
            } else {
                seat.ejectPassengers();
                seat.discard();
            }
        }
    }

    public static BlockPos resolveLowerPos(BlockPos pos, BlockState state) {
        if (state.hasProperty(PART) && state.getValue(PART) == DoubleBlockHalf.UPPER) {
            return pos.below();
        }
        return pos;
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        Direction facing = state.getValue(FACING);
        return (facing == Direction.EAST || facing == Direction.WEST) ? SHAPE_EW : SHAPE_NS;
    }

    @Override
    protected VoxelShape getCollisionShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        Direction facing = state.getValue(FACING);
        return (facing == Direction.EAST || facing == Direction.WEST) ? COLLISION_EW : COLLISION_NS;
    }

    @Override
    protected VoxelShape getOcclusionShape(BlockState state) {
        return Shapes.empty();
    }

    @Override
    protected boolean useShapeForLightOcclusion(BlockState state) {
        return false;
    }

    @Override
    protected BlockState rotate(BlockState state, Rotation rotation) {
        return state.setValue(FACING, rotation.rotate(state.getValue(FACING)));
    }

    @Override
    protected BlockState mirror(BlockState state, Mirror mirror) {
        return state.rotate(mirror.getRotation(state.getValue(FACING)));
    }

    @Override
    protected boolean isPathfindable(BlockState state, PathComputationType pathComputationType) {
        return false;
    }
}
