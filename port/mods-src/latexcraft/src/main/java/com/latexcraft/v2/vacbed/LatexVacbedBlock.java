package com.latexcraft.v2.vacbed;

import com.latexcraft.v2.ModSoundsV2;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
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
import net.minecraft.world.level.block.state.properties.BedPart;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.pathfinder.PathComputationType;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * 2-block horizontal Latex Vacbed ({@code head} &amp; {@code foot}).
 *
 * <p>Blockstate properties:
 * <ul>
 *   <li>{@code facing}: {@code north|south|east|west} (foot -&gt; head, matching vanilla BedBlock)</li>
 *   <li>{@code part}: {@code head|foot}</li>
 *   <li>{@code occupied}: {@code true|false}</li>
 *   <li>{@code sealed}: {@code true|false} (switches to sealed contour models)</li>
 * </ul>
 */
public class LatexVacbedBlock extends Block {
    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final EnumProperty<BedPart> PART = BlockStateProperties.BED_PART;
    public static final BooleanProperty OCCUPIED = BlockStateProperties.OCCUPIED;
    public static final BooleanProperty SEALED = BooleanProperty.create("sealed");

    // Inset non-full shapes so adjacent/floor faces underneath are never culled.
    private static final VoxelShape SHAPE_UNSEALED = Block.box(1.0, 0.0, 1.0, 15.0, VacbedLogic.UNSEALED_HEIGHT_PX, 15.0);
    private static final VoxelShape SHAPE_SEALED = Block.box(1.0, 0.0, 1.0, 15.0, VacbedLogic.SEALED_HEIGHT_PX, 15.0);
    // Slightly recessed collision while sealed so a mounted player at MOUNT_Y_OFFSET never clips into the frame.
    private static final VoxelShape COLLISION_SEALED = Block.box(1.0, 0.0, 1.0, 15.0, 6.5, 15.0);

    // Pre-allocated particle options (zero GC allocation on animateTick / seal transitions).
    private static final DustParticleOptions GAUGE_PULSE_DUST =
            new DustParticleOptions(VacbedLogic.GAUGE_PULSE_COLOR_RGB, 0.5f);
    private static final DustParticleOptions SEAL_SHEEN_DUST =
            new DustParticleOptions(0x1E222B, 0.65f);

    public LatexVacbedBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(PART, BedPart.FOOT)
                .setValue(OCCUPIED, false)
                .setValue(SEALED, false));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, PART, OCCUPIED, SEALED);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return state.getValue(SEALED) ? SHAPE_SEALED : SHAPE_UNSEALED;
    }

    @Override
    protected VoxelShape getCollisionShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return state.getValue(SEALED) ? COLLISION_SEALED : SHAPE_UNSEALED;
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
    @Nullable
    public BlockState getStateForPlacement(BlockPlaceContext context) {
        Direction facing = context.getHorizontalDirection();
        BlockPos footPos = context.getClickedPos();
        BlockPos headPos = footPos.relative(facing);
        Level level = context.getLevel();
        if (level.getBlockState(headPos).canBeReplaced(context) && level.getWorldBorder().isWithinBounds(headPos)) {
            return this.defaultBlockState()
                    .setValue(FACING, facing)
                    .setValue(PART, BedPart.FOOT)
                    .setValue(OCCUPIED, false)
                    .setValue(SEALED, false);
        }
        return null;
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
        if (!level.isClientSide()) {
            BlockPos headPos = pos.relative(state.getValue(FACING));
            level.setBlock(
                    headPos,
                    state.setValue(PART, BedPart.HEAD).setValue(OCCUPIED, false).setValue(SEALED, false),
                    Block.UPDATE_ALL
            );
            level.updateNeighborsAt(pos, Blocks.AIR);
            state.updateNeighbourShapes(level, pos, Block.UPDATE_ALL);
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
        Direction partnerDir = getPartnerDirection(state.getValue(PART), state.getValue(FACING));
        if (direction == partnerDir) {
            if (neighborState.is(this) && neighborState.getValue(PART) != state.getValue(PART)) {
                // Keep state untouched here; setVacbedOccupiedState updates both halves atomically
                // with UPDATE_KNOWN_SHAPE so there is zero updateShape neighbor feedback loop.
                return state;
            }
            return Blocks.AIR.defaultBlockState();
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    public BlockState playerWillDestroy(Level level, BlockPos pos, BlockState state, Player player) {
        if (level instanceof ServerLevel serverLevel) {
            BlockPos partnerPos = pos.relative(getPartnerDirection(state.getValue(PART), state.getValue(FACING)));
            releaseSeatsForBed(serverLevel, pos, partnerPos);
            BedPart part = state.getValue(PART);
            if (part == BedPart.FOOT && player.preventsBlockDrops() && serverLevel.isLoaded(partnerPos)) {
                BlockState headState = serverLevel.getBlockState(partnerPos);
                if (headState.is(this) && headState.getValue(PART) == BedPart.HEAD) {
                    serverLevel.setBlock(partnerPos, Blocks.AIR.defaultBlockState(), Block.UPDATE_ALL | Block.UPDATE_SUPPRESS_DROPS);
                    serverLevel.levelEvent(player, 2001, partnerPos, Block.getId(headState));
                }
            }
        }
        return super.playerWillDestroy(level, pos, state, player);
    }

    @Override
    protected void affectNeighborsAfterRemoval(BlockState state, ServerLevel level, BlockPos pos, boolean movedByPiston) {
        BlockPos partnerPos = pos.relative(getPartnerDirection(state.getValue(PART), state.getValue(FACING)));
        releaseSeatsForBed(level, pos, partnerPos);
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
        if (player != null && player.getVehicle() instanceof VacbedSeatEntity ridingSeat
                && isSeatForThisBed(ridingSeat, state, pos)) {
            if (level instanceof ServerLevel serverLevel) {
                ridingSeat.releaseAndDiscard(serverLevel, true);
                return InteractionResult.CONSUME;
            }
            return InteractionResult.SUCCESS;
        }
        // Let players place blocks adjacent to the vacbed without accidentally entering.
        if (stack.getItem() instanceof BlockItem) {
            return InteractionResult.PASS;
        }
        if (player != null && player.isShiftKeyDown()) {
            return InteractionResult.PASS;
        }
        return InteractionResult.TRY_WITH_EMPTY_HAND;
    }

    private static boolean isSeatForThisBed(VacbedSeatEntity seat, BlockState state, BlockPos pos) {
        Direction facing = state.getValue(FACING);
        boolean isHead = state.getValue(PART) == BedPart.HEAD;
        BlockPos partnerPos = pos.relative(getPartnerDirection(state.getValue(PART), facing));
        BlockPos headPos = isHead ? pos : partnerPos;
        BlockPos footPos = isHead ? partnerPos : pos;
        return seat.ownsBlockPos(headPos) || seat.ownsBlockPos(footPos);
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        if (player == null || player.isSpectator() || !player.isAlive() || player.isRemoved()) {
            return InteractionResult.PASS;
        }
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.CONSUME;
        }

        Direction facing = state.getValue(FACING);
        boolean isHead = state.getValue(PART) == BedPart.HEAD;
        int[] headCoords = VacbedLogic.headPos(pos.getX(), pos.getY(), pos.getZ(), facing.getStepX(), facing.getStepZ(), isHead);
        int[] footCoords = VacbedLogic.footPos(pos.getX(), pos.getY(), pos.getZ(), facing.getStepX(), facing.getStepZ(), isHead);
        BlockPos headPos = new BlockPos(headCoords[0], headCoords[1], headCoords[2]);
        BlockPos footPos = new BlockPos(footCoords[0], footCoords[1], footCoords[2]);

        if (!serverLevel.isLoaded(headPos) || !serverLevel.isLoaded(footPos)) {
            return InteractionResult.PASS;
        }

        BlockState headState = serverLevel.getBlockState(headPos);
        BlockState footState = serverLevel.getBlockState(footPos);
        if (!headState.is(this) || !footState.is(this)) {
            return InteractionResult.PASS;
        }

        // If the clicking player is already mounted on this vacbed, second right-click releases cleanly.
        if (player.getVehicle() instanceof VacbedSeatEntity ridingSeat
                && (ridingSeat.ownsBlockPos(headPos) || ridingSeat.ownsBlockPos(footPos))) {
            ridingSeat.releaseAndDiscard(serverLevel, true);
            return InteractionResult.CONSUME;
        }

        // Sweep all existing seat entities for this bed; auto-recover stale/orphan seats & occupied flags.
        List<VacbedSeatEntity> existingSeats = findSeatsForBed(serverLevel, headPos, footPos);
        boolean occupiedByOther = false;
        for (VacbedSeatEntity existingSeat : existingSeats) {
            if (existingSeat.getFirstPassenger() == player) {
                existingSeat.releaseAndDiscard(serverLevel, true);
                return InteractionResult.CONSUME;
            }
            if (VacbedSeatEntity.isValidActivePassenger(existingSeat.getFirstPassenger())) {
                occupiedByOther = true;
            } else {
                existingSeat.releaseAndDiscard(serverLevel, !existingSeat.getPassengers().isEmpty());
            }
        }
        if (occupiedByOther) {
            player.sendOverlayMessage(Component.translatableWithFallback(
                    "block.latexcraft.latex_vacbed.occupied",
                    "This Latex Vacbed is already occupied."
            ));
            return InteractionResult.CONSUME;
        }
        if (headState.getValue(OCCUPIED) || headState.getValue(SEALED)
                || footState.getValue(OCCUPIED) || footState.getValue(SEALED)) {
            setVacbedOccupiedState(serverLevel, headPos, footPos, false, false);
        }

        // If player is currently riding something else, cleanly dismount first.
        if (player.isPassenger()) {
            player.stopRiding();
        }

        VacbedSeatEntity seat = new VacbedSeatEntity(ModVacbedV2.VACBED_SEAT.get(), serverLevel);
        seat.configureVacbed(headPos, footPos, facing);
        if (!serverLevel.addFreshEntity(seat)) {
            return InteractionResult.CONSUME;
        }

        boolean mounted = player.startRiding(seat, true, true);
        if (!mounted) {
            seat.releaseAndDiscard(serverLevel, false);
            return InteractionResult.CONSUME;
        }

        // Seal both halves in a single state transition (zero updateShape loop, zero forced-pose fight).
        setVacbedOccupiedState(serverLevel, headPos, footPos, true, true);
        float yaw = seat.getYRot();
        player.setYRot(yaw);
        player.setYHeadRot(yaw);
        player.setYBodyRot(yaw);
        player.resetFallDistance();

        serverLevel.playSound(
                null,
                seat.getX(),
                seat.getY(),
                seat.getZ(),
                ModSoundsV2.VACBED_HISS.get(),
                SoundSource.BLOCKS,
                0.55f,
                1.0f
        );
        serverLevel.playSound(
                null,
                seat.getX(),
                seat.getY(),
                seat.getZ(),
                ModSoundsV2.VACBED_SEAL.get(),
                SoundSource.BLOCKS,
                0.78f,
                1.0f
        );
        serverLevel.playSound(
                null,
                seat.getX(),
                seat.getY(),
                seat.getZ(),
                ModSoundsV2.VACBED_PUMP.get(),
                SoundSource.BLOCKS,
                0.36f,
                1.0f
        );
        // Subtle vacuum-seal mist & satin sheen burst along the bed contour on inflate/seal.
        double sealY = headPos.getY() + VacbedLogic.SEALED_HEIGHT_PX / 16.0 + 0.04;
        serverLevel.sendParticles(ParticleTypes.WHITE_SMOKE, seat.getX(), sealY, seat.getZ(), 5, 0.35, 0.05, 0.35, 0.012);
        serverLevel.sendParticles(SEAL_SHEEN_DUST, seat.getX(), sealY, seat.getZ(), 4, 0.32, 0.04, 0.32, 0.008);
        serverLevel.sendParticles(GAUGE_PULSE_DUST, headPos.getX() + 0.5 + facing.getStepX() * 0.44,
                headPos.getY() + 9.4 / 16.0, headPos.getZ() + 0.5 + facing.getStepZ() * 0.44,
                2, 0.04, 0.03, 0.04, 0.006);
        return InteractionResult.CONSUME;
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (!state.getValue(SEALED) || random.nextInt(3) != 0) {
            return;
        }
        Direction facing = state.getValue(FACING);
        boolean isHead = state.getValue(PART) == BedPart.HEAD;
        double offsetScale = isHead ? 0.44 : -0.42;
        double gy = isHead ? (9.4 / 16.0) : (4.4 / 16.0);
        double gx = pos.getX() + 0.5 + facing.getStepX() * offsetScale + (random.nextDouble() - 0.5) * 0.08;
        double gz = pos.getZ() + 0.5 + facing.getStepZ() * offsetScale + (random.nextDouble() - 0.5) * 0.08;
        level.addParticle(
                GAUGE_PULSE_DUST,
                gx,
                pos.getY() + gy,
                gz,
                0.0,
                0.012,
                0.0
        );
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

    /** Returns the direction from this vacbed half to its partner half. */
    public static Direction getPartnerDirection(BedPart part, Direction facing) {
        return part == BedPart.FOOT ? facing : facing.getOpposite();
    }

    /** Updates both vacbed halves' {@code occupied} and {@code sealed} blockstate properties safely. */
    public static void setVacbedOccupiedState(
            ServerLevel level,
            BlockPos headPos,
            BlockPos footPos,
            boolean occupied,
            boolean sealed
    ) {
        updateHalfState(level, headPos, occupied, sealed);
        updateHalfState(level, footPos, occupied, sealed);
    }

    private static void updateHalfState(ServerLevel level, BlockPos pos, boolean occupied, boolean sealed) {
        if (level == null || pos == null || !level.isLoaded(pos)) {
            return;
        }
        BlockState state = level.getBlockState(pos);
        if (VacbedLogic.shouldClearOccupiedOnRemoval(true, state.getBlock() instanceof LatexVacbedBlock)) {
            if (state.getValue(OCCUPIED) != occupied || state.getValue(SEALED) != sealed) {
                level.setBlock(
                        pos,
                        state.setValue(OCCUPIED, occupied).setValue(SEALED, sealed),
                        Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE
                );
            }
        }
    }

    private static List<VacbedSeatEntity> findSeatsForBed(ServerLevel level, BlockPos headPos, BlockPos footPos) {
        AABB box = new AABB(
                Math.min(headPos.getX(), footPos.getX()) - 0.5,
                Math.min(headPos.getY(), footPos.getY()) - 0.5,
                Math.min(headPos.getZ(), footPos.getZ()) - 0.5,
                Math.max(headPos.getX(), footPos.getX()) + 1.5,
                Math.max(headPos.getY(), footPos.getY()) + 1.5,
                Math.max(headPos.getZ(), footPos.getZ()) + 1.5
        );
        return level.getEntitiesOfClass(
                VacbedSeatEntity.class,
                box,
                seat -> seat.ownsBlockPos(headPos) || seat.ownsBlockPos(footPos)
        );
    }

    private static void releaseSeatsForBed(ServerLevel level, BlockPos pos, BlockPos partnerPos) {
        for (VacbedSeatEntity seat : findSeatsForBed(level, pos, partnerPos)) {
            seat.releaseAndDiscard(level, true);
        }
    }
}
