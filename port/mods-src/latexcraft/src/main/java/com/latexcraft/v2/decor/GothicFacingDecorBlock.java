package com.latexcraft.v2.decor;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.util.RandomSource;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.pathfinder.PathComputationType;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Waterloggable horizontal-facing sculpted gothic cathedral decor block
 * ({@code obsidian_gargoyle_statue}, {@code carved_obsidian_arch_trim},
 * {@code gilded_basalt_candelabra}) with per-direction {@link VoxelShape} rotation and optional
 * zero-GC candle flame flicker particles.
 */
public class GothicFacingDecorBlock extends Block implements SimpleWaterloggedBlock {
    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    private static final DustParticleOptions WARM_GOLD_EMBER = new DustParticleOptions(0xFFBE62, 0.50F);

    private final VoxelShape shapeNorth;
    private final VoxelShape shapeEast;
    private final VoxelShape shapeSouth;
    private final VoxelShape shapeWest;
    private final boolean emitTripleCandleFlames;

    public GothicFacingDecorBlock(
            VoxelShape shapeNorth,
            VoxelShape shapeEast,
            VoxelShape shapeSouth,
            VoxelShape shapeWest,
            boolean emitTripleCandleFlames,
            BlockBehaviour.Properties properties
    ) {
        super(properties);
        this.shapeNorth = shapeNorth;
        this.shapeEast = shapeEast;
        this.shapeSouth = shapeSouth;
        this.shapeWest = shapeWest;
        this.emitTripleCandleFlames = emitTripleCandleFlames;
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, WATERLOGGED);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluid = context.getLevel().getFluidState(context.getClickedPos());
        return this.defaultBlockState()
                .setValue(FACING, context.getHorizontalDirection().getOpposite())
                .setValue(WATERLOGGED, fluid.isSourceOfType(Fluids.WATER));
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return switch (state.getValue(FACING)) {
            case EAST -> this.shapeEast;
            case SOUTH -> this.shapeSouth;
            case WEST -> this.shapeWest;
            default -> this.shapeNorth;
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
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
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
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (!this.emitTripleCandleFlames || state.getValue(WATERLOGGED)) {
            return;
        }
        if (random.nextInt(3) != 0) {
            return;
        }
        Direction facing = state.getValue(FACING);
        boolean alongZ = facing == Direction.EAST || facing == Direction.WEST;
        int branch = random.nextInt(3) - 1; // -1 left, 0 center, +1 right
        double offset = branch * 0.28125; // 4.5 px lateral spacing matching 3-branch candelabra
        double px = pos.getX() + 0.5 + (alongZ ? 0.0 : offset);
        double pz = pos.getZ() + 0.5 + (alongZ ? offset : 0.0);
        double py = pos.getY() + (branch == 0 ? 0.96 : 0.87);

        level.addParticle(ParticleTypes.SMALL_FLAME, px, py, pz, 0.0, 0.004, 0.0);
        if (random.nextInt(5) == 0) {
            level.addParticle(WARM_GOLD_EMBER, px, py + 0.05, pz, 0.0, 0.015, 0.0);
        }
    }

    @Override
    protected boolean isPathfindable(BlockState state, PathComputationType type) {
        return false;
    }
}
