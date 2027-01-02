package com.latexcraft.v3.blocks.decor;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.arch.PressurizedLatexPipeBlock;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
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
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.pathfinder.PathComputationType;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * 6-way auto-connecting pressurized latex pipeline ({@code latexcraft:v3_decor_pressurized_pipe})
 * with flanged collars, glowing pressure sight-strip, waterlogging, and O(1) precomputed 64-mask
 * composite {@link VoxelShape} lookup.
 */
public final class PressurizedPipeV3Block extends Block implements SimpleWaterloggedBlock {

    public static final BooleanProperty NORTH = BlockStateProperties.NORTH;
    public static final BooleanProperty EAST = BlockStateProperties.EAST;
    public static final BooleanProperty SOUTH = BlockStateProperties.SOUTH;
    public static final BooleanProperty WEST = BlockStateProperties.WEST;
    public static final BooleanProperty UP = BlockStateProperties.UP;
    public static final BooleanProperty DOWN = BlockStateProperties.DOWN;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;
    public static final BooleanProperty PRESSURIZED = BooleanProperty.create("pressurized");

    public static final int LIGHT_IDLE = 3;
    public static final int LIGHT_PRESSURIZED = 7;

    private static final VoxelShape CORE = Block.box(4.0, 4.0, 4.0, 12.0, 12.0, 12.0);
    private static final VoxelShape ARM_NORTH = Block.box(4.5, 4.5, 0.0, 11.5, 11.5, 4.0);
    private static final VoxelShape ARM_EAST = Block.box(12.0, 4.5, 4.5, 16.0, 11.5, 11.5);
    private static final VoxelShape ARM_SOUTH = Block.box(4.5, 4.5, 12.0, 11.5, 11.5, 16.0);
    private static final VoxelShape ARM_WEST = Block.box(0.0, 4.5, 4.5, 4.0, 11.5, 11.5);
    private static final VoxelShape ARM_UP = Block.box(4.5, 12.0, 4.5, 11.5, 16.0, 11.5);
    private static final VoxelShape ARM_DOWN = Block.box(4.5, 0.0, 4.5, 11.5, 4.0, 11.5);

    private static final VoxelShape[] SHAPE_BY_MASK = buildShapeTable();

    public PressurizedPipeV3Block(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(NORTH, false)
                .setValue(EAST, false)
                .setValue(SOUTH, false)
                .setValue(WEST, false)
                .setValue(UP, false)
                .setValue(DOWN, false)
                .setValue(WATERLOGGED, false)
                .setValue(PRESSURIZED, true));
    }

    private static VoxelShape[] buildShapeTable() {
        VoxelShape[] table = new VoxelShape[64];
        for (int mask = 0; mask < 64; mask++) {
            VoxelShape shape = CORE;
            if ((mask & 1) != 0) shape = Shapes.or(shape, ARM_NORTH);
            if ((mask & 2) != 0) shape = Shapes.or(shape, ARM_EAST);
            if ((mask & 4) != 0) shape = Shapes.or(shape, ARM_SOUTH);
            if ((mask & 8) != 0) shape = Shapes.or(shape, ARM_WEST);
            if ((mask & 16) != 0) shape = Shapes.or(shape, ARM_UP);
            if ((mask & 32) != 0) shape = Shapes.or(shape, ARM_DOWN);
            table[mask] = shape;
        }
        return table;
    }

    /** Pure deterministic light helper for pressurized vs depressurized pipe states. */
    public static int computeLightLevel(boolean pressurized) {
        return pressurized ? LIGHT_PRESSURIZED : LIGHT_IDLE;
    }

    /** Pure deterministic comparator output ({@code 15} pressurized, {@code 4} standby). */
    public static int computeComparatorSignal(boolean pressurized) {
        return pressurized ? 15 : 4;
    }

    /** Computes the 6-bit connection mask (0..63) for {@code state}. */
    public static int computeConnectionMask(BlockState state) {
        int mask = 0;
        if (state.getValue(NORTH)) mask |= 1;
        if (state.getValue(EAST)) mask |= 2;
        if (state.getValue(SOUTH)) mask |= 4;
        if (state.getValue(WEST)) mask |= 8;
        if (state.getValue(UP)) mask |= 16;
        if (state.getValue(DOWN)) mask |= 32;
        return mask;
    }

    /** Returns {@code true} if this pipe should visually connect to {@code neighbor}. */
    public static boolean canConnectTo(BlockState neighbor) {
        Block block = neighbor.getBlock();
        if (block instanceof PressurizedPipeV3Block || block instanceof PressurizedLatexPipeBlock) {
            return true;
        }
        if (block instanceof DecorPropV3Block prop) {
            DecorV3Archetype arch = prop.getArchetype();
            return arch == DecorV3Archetype.PRESSURIZED_PIPE_STRAIGHT
                    || arch == DecorV3Archetype.PRESSURIZED_PIPE_ELBOW
                    || arch == DecorV3Archetype.PRESSURIZED_PIPE_VALVE
                    || arch == DecorV3Archetype.FLUID_MANIFOLD_HUB
                    || arch == DecorV3Archetype.SPECIMEN_TUBE
                    || arch == DecorV3Archetype.PRESSURE_GAUGE_PANEL;
        }
        return false;
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(NORTH, EAST, SOUTH, WEST, UP, DOWN, WATERLOGGED, PRESSURIZED);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        Level level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        FluidState fluid = level.getFluidState(pos);
        return this.defaultBlockState()
                .setValue(NORTH, canConnectTo(level.getBlockState(pos.north())))
                .setValue(EAST, canConnectTo(level.getBlockState(pos.east())))
                .setValue(SOUTH, canConnectTo(level.getBlockState(pos.south())))
                .setValue(WEST, canConnectTo(level.getBlockState(pos.west())))
                .setValue(UP, canConnectTo(level.getBlockState(pos.above())))
                .setValue(DOWN, canConnectTo(level.getBlockState(pos.below())))
                .setValue(WATERLOGGED, fluid.isSourceOfType(Fluids.WATER))
                .setValue(PRESSURIZED, true);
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
        BooleanProperty prop = propertyForDirection(direction);
        return state.setValue(prop, canConnectTo(neighborState));
    }

    private static BooleanProperty propertyForDirection(Direction direction) {
        return switch (direction) {
            case NORTH -> NORTH;
            case EAST -> EAST;
            case SOUTH -> SOUTH;
            case WEST -> WEST;
            case UP -> UP;
            case DOWN -> DOWN;
        };
    }

    @Override
    protected VoxelShape getShape(
            BlockState state, BlockGetter level, BlockPos pos, CollisionContext context
    ) {
        return SHAPE_BY_MASK[computeConnectionMask(state)];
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
    protected FluidState getFluidState(BlockState state) {
        return state.getValue(WATERLOGGED) ? Fluids.WATER.getSource() : super.getFluidState(state);
    }

    @Override
    protected boolean hasAnalogOutputSignal(BlockState state) {
        return true;
    }

    @Override
    protected int getAnalogOutputSignal(BlockState state, Level level, BlockPos pos, Direction direction) {
        return computeComparatorSignal(state.getValue(PRESSURIZED));
    }

    @Override
    protected void affectNeighborsAfterRemoval(
            BlockState state, ServerLevel level, BlockPos pos, boolean movedByPiston
    ) {
        super.affectNeighborsAfterRemoval(state, level, pos, movedByPiston);
        level.updateNeighbourForOutputSignal(pos, state.getBlock());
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
        return togglePressurized(state, level, pos, player);
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state, Level level, BlockPos pos, Player player, BlockHitResult hitResult
    ) {
        return togglePressurized(state, level, pos, player);
    }

    private InteractionResult togglePressurized(
            BlockState state, Level level, BlockPos pos, Player player
    ) {
        if (player == null || player.isSpectator() || !player.isAlive()) {
            return InteractionResult.PASS;
        }
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        boolean next = !state.getValue(PRESSURIZED);
        level.setBlock(pos, state.setValue(PRESSURIZED, next), Block.UPDATE_ALL);
        level.updateNeighbourForOutputSignal(pos, this);
        level.playSound(null, pos, ModSoundsV2.VALVE_WHEEL_TURN.get(), SoundSource.BLOCKS, 0.50F, next ? 1.15F : 0.85F);
        player.sendOverlayMessage(Component.translatable(
                next
                        ? "block.latexcraft.v3_decor_pressurized_pipe.pressurized"
                        : "block.latexcraft.v3_decor_pressurized_pipe.depressurized"
        ));
        return InteractionResult.CONSUME;
    }

    @Override
    protected BlockState rotate(BlockState state, Rotation rotation) {
        return switch (rotation) {
            case CLOCKWISE_180 -> state
                    .setValue(NORTH, state.getValue(SOUTH))
                    .setValue(EAST, state.getValue(WEST))
                    .setValue(SOUTH, state.getValue(NORTH))
                    .setValue(WEST, state.getValue(EAST));
            case COUNTERCLOCKWISE_90 -> state
                    .setValue(NORTH, state.getValue(EAST))
                    .setValue(EAST, state.getValue(SOUTH))
                    .setValue(SOUTH, state.getValue(WEST))
                    .setValue(WEST, state.getValue(NORTH));
            case CLOCKWISE_90 -> state
                    .setValue(NORTH, state.getValue(WEST))
                    .setValue(EAST, state.getValue(NORTH))
                    .setValue(SOUTH, state.getValue(EAST))
                    .setValue(WEST, state.getValue(SOUTH));
            default -> state;
        };
    }

    @Override
    protected BlockState mirror(BlockState state, Mirror mirror) {
        return switch (mirror) {
            case LEFT_RIGHT -> state
                    .setValue(NORTH, state.getValue(SOUTH))
                    .setValue(SOUTH, state.getValue(NORTH));
            case FRONT_BACK -> state
                    .setValue(EAST, state.getValue(WEST))
                    .setValue(WEST, state.getValue(EAST));
            default -> state;
        };
    }

    @Override
    protected boolean isPathfindable(BlockState state, PathComputationType type) {
        return false;
    }
}
