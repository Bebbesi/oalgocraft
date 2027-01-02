package com.latexcraft.v3.blocks.flora;

import com.latexcraft.v2.nature.LatexFluidLoggable;
import com.latexcraft.v2.nature.SubmergedLatexFluid;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.tags.BlockTags;
import net.minecraft.util.RandomSource;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Horizontal trunk- and wall-mounted bioluminescent bracket fungus implementing
 * {@link LatexFluidLoggable} ({@code v3_flora_fungi_crimson_shelf}).
 */
public class V3ShelfFungusBlock extends Block implements LatexFluidLoggable {
    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = LatexFluidLoggable.WATERLOGGED;
    public static final EnumProperty<SubmergedLatexFluid> LATEX_FLUID = LatexFluidLoggable.LATEX_FLUID;

    private static final VoxelShape SHAPE_NORTH = Block.box(1.5, 2.5, 8.5, 14.5, 13.5, 16.0);
    private static final VoxelShape SHAPE_SOUTH = Block.box(1.5, 2.5, 0.0, 14.5, 13.5, 7.5);
    private static final VoxelShape SHAPE_WEST = Block.box(8.5, 2.5, 1.5, 16.0, 13.5, 14.5);
    private static final VoxelShape SHAPE_EAST = Block.box(0.0, 2.5, 1.5, 7.5, 13.5, 14.5);

    private final @Nullable DustParticleOptions sporeParticle;

    public V3ShelfFungusBlock(int sporeRgb, BlockBehaviour.Properties properties) {
        super(properties);
        this.sporeParticle = sporeRgb > 0 ? new DustParticleOptions(sporeRgb, 0.58F) : null;
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false)
                .setValue(LATEX_FLUID, SubmergedLatexFluid.NONE));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, WATERLOGGED, LATEX_FLUID);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return switch (state.getValue(FACING)) {
            case SOUTH -> SHAPE_SOUTH;
            case WEST -> SHAPE_WEST;
            case EAST -> SHAPE_EAST;
            default -> SHAPE_NORTH;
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
    protected boolean canSurvive(BlockState state, LevelReader level, BlockPos pos) {
        Direction facing = state.getValue(FACING);
        BlockPos supportPos = pos.relative(facing.getOpposite());
        if (level.isOutsideBuildHeight(supportPos)) {
            return false;
        }
        BlockState support = level.getBlockState(supportPos);
        return support.is(BlockTags.LOGS) || support.isFaceSturdy(level, supportPos, facing);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        Level level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        BlockState base = LatexFluidLoggable.applyFluidState(this.defaultBlockState(), level.getFluidState(pos));
        Direction clicked = context.getClickedFace();
        if (clicked.getAxis().isHorizontal()) {
            BlockState candidate = base.setValue(FACING, clicked);
            if (candidate.canSurvive(level, pos)) {
                return candidate;
            }
        }
        for (Direction dir : context.getNearestLookingDirections()) {
            if (dir.getAxis().isHorizontal()) {
                BlockState candidate = base.setValue(FACING, dir.getOpposite());
                if (candidate.canSurvive(level, pos)) {
                    return candidate;
                }
            }
        }
        return null;
    }

    @Override
    protected FluidState getFluidState(BlockState state) {
        return LatexFluidLoggable.resolveFluidState(state);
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
        LatexFluidLoggable.scheduleLoggedFluidTick(state, level, scheduledTickAccess, pos);
        if (direction == state.getValue(FACING).getOpposite() && !state.canSurvive(level, pos)) {
            return LatexFluidLoggable.getReplacementStateOnBreak(state);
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
        if (this.sporeParticle != null && random.nextInt(18) == 0) {
            double x = pos.getX() + 0.25 + random.nextDouble() * 0.50;
            double y = pos.getY() + 0.30 + random.nextDouble() * 0.40;
            double z = pos.getZ() + 0.25 + random.nextDouble() * 0.50;
            level.addParticle(this.sporeParticle, x, y, z, 0.0, 0.012, 0.0);
        }
    }
}
