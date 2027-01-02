package com.latexcraft.v3.blocks.decor;

import com.latexcraft.v2.ModSoundsV2;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.pathfinder.PathComputationType;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Interactive industrial emergency shutoff lockout lever
 * ({@code latexcraft:v3_decor_emergency_shutoff_lever}).
 *
 * <p>Emits strong and weak redstone power ({@code 15}) plus full comparator signal when pulled,
 * switches integrated warning lamp light ({@code 4 -> 11}), and supports waterlogging.
 */
public final class EmergencyShutoffLeverV3Block extends Block implements SimpleWaterloggedBlock {

    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;
    public static final BooleanProperty POWERED = BlockStateProperties.POWERED;

    public static final int LIGHT_STANDBY = 4;
    public static final int LIGHT_ENGAGED = 11;

    private static final DustParticleOptions SHUTOFF_RED_DUST = new DustParticleOptions(0xEE2C34, 0.78F);

    private final VoxelShape shapeNorth;
    private final VoxelShape shapeEast;
    private final VoxelShape shapeSouth;
    private final VoxelShape shapeWest;

    public EmergencyShutoffLeverV3Block(Properties properties) {
        super(properties);
        var boxes = DecorV3Archetype.EMERGENCY_SHUTOFF_LEVER.northBoxes();
        this.shapeNorth = DecorBoxBounds.composeShape(boxes, Direction.NORTH);
        this.shapeEast = DecorBoxBounds.composeShape(boxes, Direction.EAST);
        this.shapeSouth = DecorBoxBounds.composeShape(boxes, Direction.SOUTH);
        this.shapeWest = DecorBoxBounds.composeShape(boxes, Direction.WEST);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false)
                .setValue(POWERED, false));
    }

    /** Deterministic light level for armed vs engaged lockout state. */
    public static int computeLightLevel(boolean powered) {
        return powered ? LIGHT_ENGAGED : LIGHT_STANDBY;
    }

    /** Deterministic redstone output strength (0 or 15). */
    public static int computeRedstoneSignal(boolean powered) {
        return powered ? 15 : 0;
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, WATERLOGGED, POWERED);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluid = context.getLevel().getFluidState(context.getClickedPos());
        Direction clicked = context.getClickedFace();
        Direction facing = clicked.getAxis().isHorizontal()
                ? clicked
                : context.getHorizontalDirection().getOpposite();
        return this.defaultBlockState()
                .setValue(FACING, facing)
                .setValue(WATERLOGGED, fluid.isSourceOfType(Fluids.WATER))
                .setValue(POWERED, false);
    }

    @Override
    protected VoxelShape getShape(
            BlockState state, BlockGetter level, BlockPos pos, CollisionContext context
    ) {
        return switch (state.getValue(FACING)) {
            case EAST -> shapeEast;
            case SOUTH -> shapeSouth;
            case WEST -> shapeWest;
            default -> shapeNorth;
        };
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
    protected boolean isSignalSource(BlockState state) {
        return true;
    }

    @Override
    protected int getSignal(BlockState state, BlockGetter level, BlockPos pos, Direction direction) {
        return computeRedstoneSignal(state.getValue(POWERED));
    }

    @Override
    protected int getDirectSignal(BlockState state, BlockGetter level, BlockPos pos, Direction direction) {
        return state.getValue(POWERED) && state.getValue(FACING) == direction ? 15 : 0;
    }

    @Override
    protected boolean hasAnalogOutputSignal(BlockState state) {
        return true;
    }

    @Override
    protected int getAnalogOutputSignal(BlockState state, Level level, BlockPos pos, Direction direction) {
        return computeRedstoneSignal(state.getValue(POWERED));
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
        if (stack.getItem() instanceof BlockItem) {
            return InteractionResult.PASS;
        }
        return toggleShutoff(state, level, pos, player);
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state, Level level, BlockPos pos, Player player, BlockHitResult hitResult
    ) {
        return toggleShutoff(state, level, pos, player);
    }

    private InteractionResult toggleShutoff(
            BlockState state, Level level, BlockPos pos, Player player
    ) {
        if (player == null || player.isSpectator() || !player.isAlive()) {
            return InteractionResult.PASS;
        }
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        boolean next = !state.getValue(POWERED);
        BlockState updated = state.setValue(POWERED, next);
        level.setBlock(pos, updated, Block.UPDATE_ALL);
        updateConnectedRedstone(level, pos, updated);
        level.playSound(null, pos, ModSoundsV2.CROSS_LATCH.get(), SoundSource.BLOCKS, 0.56F, next ? 0.78F : 1.18F);
        level.playSound(null, pos, SoundEvents.LEVER_CLICK, SoundSource.BLOCKS, 0.42F, next ? 0.62F : 0.74F);
        if (next && level instanceof ServerLevel sl) {
            sl.sendParticles(SHUTOFF_RED_DUST, pos.getX() + 0.5, pos.getY() + 0.6, pos.getZ() + 0.5, 8, 0.22, 0.20, 0.22, 0.02);
        }
        player.sendOverlayMessage(Component.translatable(
                next
                        ? "block.latexcraft.v3_decor_emergency_shutoff_lever.engaged"
                        : "block.latexcraft.v3_decor_emergency_shutoff_lever.reset"
        ));
        return InteractionResult.CONSUME;
    }

    private void updateConnectedRedstone(Level level, BlockPos pos, BlockState state) {
        level.updateNeighborsAt(pos, this);
        Direction attachedWall = state.getValue(FACING).getOpposite();
        level.updateNeighborsAt(pos.relative(attachedWall), this);
        level.updateNeighbourForOutputSignal(pos, this);
    }

    @Override
    protected void affectNeighborsAfterRemoval(
            BlockState state, ServerLevel level, BlockPos pos, boolean movedByPiston
    ) {
        if (!movedByPiston && state.getValue(POWERED)) {
            updateConnectedRedstone(level, pos, state);
        }
        super.affectNeighborsAfterRemoval(state, level, pos, movedByPiston);
    }

    @Override
    protected FluidState getFluidState(BlockState state) {
        return state.getValue(WATERLOGGED) ? Fluids.WATER.getSource() : super.getFluidState(state);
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
        if (state.getValue(WATERLOGGED)) {
            scheduledTickAccess.scheduleTick(pos, Fluids.WATER, Fluids.WATER.getTickDelay(level));
        }
        return super.updateShape(
                state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random
        );
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (state.getValue(POWERED) && random.nextInt(4) == 0) {
            double cx = pos.getX() + 0.35 + random.nextDouble() * 0.30;
            double cy = pos.getY() + 0.65 + random.nextDouble() * 0.22;
            double cz = pos.getZ() + 0.35 + random.nextDouble() * 0.30;
            level.addParticle(SHUTOFF_RED_DUST, cx, cy, cz, 0.0, 0.014, 0.0);
        }
    }

    @Override
    protected BlockState rotate(BlockState state, Rotation rotation) {
        return state.setValue(FACING, rotation.rotate(state.getValue(FACING)));
    }

    @Override
    protected BlockState mirror(BlockState state, Mirror mirror) {
        return state.setValue(FACING, mirror.mirror(state.getValue(FACING)));
    }

    @Override
    protected boolean isPathfindable(BlockState state, PathComputationType type) {
        return false;
    }
}
