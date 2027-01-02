package com.latexcraft.v3.blocks.geology;

import com.latexcraft.v2.flora.LatexFloraSoils;
import com.latexcraft.v2.nature.LatexFluidLoggable;
import com.latexcraft.v2.nature.SubmergedLatexFluid;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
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
 * Six-directional crystal bud or resonant gem cluster mounting cleanly onto floors
 * ({@code facing=up}), ceilings ({@code facing=down}), and all four vertical walls
 * ({@code north}, {@code south}, {@code east}, {@code west}), with full {@link LatexFluidLoggable}
 * water and liquid-latex logging support.
 */
public class DirectionalCrystalClusterBlock extends Block implements LatexFluidLoggable {

    public static final EnumProperty<Direction> FACING = BlockStateProperties.FACING;
    public static final BooleanProperty WATERLOGGED = LatexFluidLoggable.WATERLOGGED;
    public static final EnumProperty<SubmergedLatexFluid> LATEX_FLUID = LatexFluidLoggable.LATEX_FLUID;

    private final VoxelShape shapeUp;
    private final VoxelShape shapeDown;
    private final VoxelShape shapeNorth;
    private final VoxelShape shapeSouth;
    private final VoxelShape shapeEast;
    private final VoxelShape shapeWest;
    private final @Nullable DustParticleOptions shimmerParticle;
    private final int shimmerRarity;

    public DirectionalCrystalClusterBlock(
            double height,
            double xzInset,
            int shimmerRgb,
            int shimmerRarity,
            BlockBehaviour.Properties properties
    ) {
        super(properties);
        double min = Math.max(0.5, Math.min(7.5, xzInset));
        double max = 16.0 - min;
        double h = Math.max(2.0, Math.min(16.0, height));
        this.shapeUp = Block.box(min, 0.0, min, max, h, max);
        this.shapeDown = Block.box(min, 16.0 - h, min, max, 16.0, max);
        this.shapeNorth = Block.box(min, min, 16.0 - h, max, max, 16.0);
        this.shapeSouth = Block.box(min, min, 0.0, max, max, h);
        this.shapeWest = Block.box(16.0 - h, min, min, 16.0, max, max);
        this.shapeEast = Block.box(0.0, min, min, h, max, max);
        this.shimmerParticle = shimmerRgb > 0 ? new DustParticleOptions(shimmerRgb, 0.56F) : null;
        this.shimmerRarity = Math.max(5, shimmerRarity);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.UP)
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
            case DOWN -> this.shapeDown;
            case NORTH -> this.shapeNorth;
            case SOUTH -> this.shapeSouth;
            case EAST -> this.shapeEast;
            case WEST -> this.shapeWest;
            default -> this.shapeUp;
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
        if (support.isFaceSturdy(level, supportPos, facing)) {
            return true;
        }
        return facing == Direction.UP && LatexFloraSoils.isValidPropSupport(support, level, supportPos);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        Level level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        BlockState base = LatexFluidLoggable.applyFluidState(this.defaultBlockState(), level.getFluidState(pos));

        Direction clicked = context.getClickedFace();
        BlockState primary = base.setValue(FACING, clicked);
        if (primary.canSurvive(level, pos)) {
            return primary;
        }
        for (Direction dir : context.getNearestLookingDirections()) {
            BlockState candidate = base.setValue(FACING, dir.getOpposite());
            if (candidate.canSurvive(level, pos)) {
                return candidate;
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
        if (this.shimmerParticle == null || random.nextInt(this.shimmerRarity) != 0) {
            return;
        }
        Direction facing = state.getValue(FACING);
        double x = pos.getX() + 0.25 + random.nextDouble() * 0.50;
        double y = pos.getY() + 0.25 + random.nextDouble() * 0.50;
        double z = pos.getZ() + 0.25 + random.nextDouble() * 0.50;
        level.addParticle(
                this.shimmerParticle,
                x, y, z,
                facing.getStepX() * 0.012,
                facing.getStepY() * 0.012 + 0.008,
                facing.getStepZ() * 0.012
        );
    }
}
