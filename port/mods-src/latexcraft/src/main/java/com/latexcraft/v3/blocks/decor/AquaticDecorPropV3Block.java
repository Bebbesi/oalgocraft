package com.latexcraft.v3.blocks.decor;

import com.latexcraft.v2.nature.LatexFluidLoggable;
import com.latexcraft.v2.nature.SubmergedLatexFluid;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.util.RandomSource;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.material.FluidState;
import org.jetbrains.annotations.Nullable;

/**
 * Multi-fluid-loggable sculpted 3D aquatic &amp; abyssal decorative prop implementing
 * {@link LatexFluidLoggable}.
 *
 * <p>Supports native placement underwater AND submerged inside Black Liquid Latex, White Liquid
 * Latex, and Liquid Goo with zero air-pocket artifacts (Jelly-Lantern, Abyssal Sonar Buoy,
 * Sunken Anchor Pillar, Glowing Tide-Brazier).
 */
public final class AquaticDecorPropV3Block extends DecorPropV3Block implements LatexFluidLoggable {

    public AquaticDecorPropV3Block(Properties properties, DecorV3Archetype archetype) {
        super(properties, archetype);
    }

    @Override
    protected void registerDefaultBlockState() {
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(LatexFluidLoggable.WATERLOGGED, false)
                .setValue(LatexFluidLoggable.LATEX_FLUID, SubmergedLatexFluid.NONE)
                .setValue(MODE, archetype.defaultMode()));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, LatexFluidLoggable.WATERLOGGED, LatexFluidLoggable.LATEX_FLUID, MODE);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluid = context.getLevel().getFluidState(context.getClickedPos());
        Direction facing = context.getHorizontalDirection().getOpposite();
        BlockState placed = this.defaultBlockState()
                .setValue(FACING, facing)
                .setValue(MODE, archetype.defaultMode());
        return LatexFluidLoggable.applyFluidState(placed, fluid);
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
        return state;
    }
}
