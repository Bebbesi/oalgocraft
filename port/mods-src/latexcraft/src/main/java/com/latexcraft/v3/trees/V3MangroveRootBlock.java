package com.latexcraft.v3.trees;

import com.latexcraft.v2.nature.LatexFluidLoggable;
import com.latexcraft.v2.nature.SubmergedLatexFluid;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.util.RandomSource;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Glossy tangled aquatic stilt-root lattice block ({@code latexcraft:tendril_mangrove_roots}).
 *
 * <p>Implements {@link LatexFluidLoggable} so submerged stilt roots in water, liquid latex, or
 * liquid goo render cleanly with zero underwater air pockets (PR #1380 compliant), while remaining
 * walkable and non-occluding.
 */
public final class V3MangroveRootBlock extends Block implements LatexFluidLoggable {

    public static final BooleanProperty WATERLOGGED = LatexFluidLoggable.WATERLOGGED;
    public static final EnumProperty<SubmergedLatexFluid> LATEX_FLUID = LatexFluidLoggable.LATEX_FLUID;

    public V3MangroveRootBlock(BlockBehaviour.Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(WATERLOGGED, false)
                .setValue(LATEX_FLUID, SubmergedLatexFluid.NONE));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(WATERLOGGED, LATEX_FLUID);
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
    protected boolean skipRendering(BlockState state, BlockState adjacentState, Direction side) {
        return adjacentState.is(this) && side.getAxis() == Direction.Axis.Y;
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        Level level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        return LatexFluidLoggable.applyFluidState(this.defaultBlockState(), level.getFluidState(pos));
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
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    protected boolean propagatesSkylightDown(BlockState state) {
        return !state.getValue(WATERLOGGED) && state.getValue(LATEX_FLUID) == SubmergedLatexFluid.NONE;
    }
}
