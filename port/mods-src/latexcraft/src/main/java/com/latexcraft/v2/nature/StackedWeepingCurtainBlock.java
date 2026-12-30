package com.latexcraft.v2.nature;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.util.RandomSource;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Vertically stackable, waterloggable ceiling-hanging curtain block
 * ({@code weeping_crystal_curtain}, {@code weeping_rose_willow_vines}) tracking
 * {@code part=single|bottom|middle|top} (default {@code single}) so hanging strands join
 * seamlessly with distinct ceiling crowns, bodies, and terminal tips.
 */
public class StackedWeepingCurtainBlock extends WeepingCrystalCurtainBlock {
    public static final EnumProperty<VerticalPart> PART = EnumProperty.create("part", VerticalPart.class);

    public StackedWeepingCurtainBlock(
            VoxelShape shape,
            int particleRgb,
            BlockBehaviour.Properties properties
    ) {
        super(shape, particleRgb, properties);
        this.registerDefaultState(this.defaultBlockState().setValue(PART, VerticalPart.SINGLE));
    }

    public StackedWeepingCurtainBlock(BlockBehaviour.Properties properties) {
        super(properties);
        this.registerDefaultState(this.defaultBlockState().setValue(PART, VerticalPart.SINGLE));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        super.createBlockStateDefinition(builder);
        builder.add(PART);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        Level level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        boolean waterlogged = level.getFluidState(pos).isSourceOfType(Fluids.WATER);
        BlockState candidate = this.defaultBlockState()
                .setValue(WATERLOGGED, waterlogged)
                .setValue(PART, computePart(level, pos));
        return candidate.canSurvive(level, pos) ? candidate : null;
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
        if (direction == Direction.UP && !state.canSurvive(level, pos)) {
            return state.getValue(WATERLOGGED) ? Blocks.WATER.defaultBlockState() : Blocks.AIR.defaultBlockState();
        }
        if (direction == Direction.UP || direction == Direction.DOWN) {
            VerticalPart nextPart = computePart(level, pos, direction, neighborState);
            if (state.getValue(PART) != nextPart) {
                return state.setValue(PART, nextPart);
            }
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    private VerticalPart computePart(LevelReader level, BlockPos pos) {
        BlockPos belowPos = pos.below();
        BlockPos abovePos = pos.above();
        boolean hasBelow = !level.isOutsideBuildHeight(belowPos) && level.getBlockState(belowPos).is(this);
        boolean hasAbove = !level.isOutsideBuildHeight(abovePos) && level.getBlockState(abovePos).is(this);
        return VerticalPart.fromNeighbors(hasBelow, hasAbove);
    }

    private VerticalPart computePart(
            LevelReader level,
            BlockPos pos,
            Direction updatedDir,
            BlockState updatedNeighborState
    ) {
        boolean hasBelow;
        if (updatedDir == Direction.DOWN) {
            hasBelow = updatedNeighborState.is(this);
        } else {
            BlockPos belowPos = pos.below();
            hasBelow = !level.isOutsideBuildHeight(belowPos) && level.getBlockState(belowPos).is(this);
        }
        boolean hasAbove;
        if (updatedDir == Direction.UP) {
            hasAbove = updatedNeighborState.is(this);
        } else {
            BlockPos abovePos = pos.above();
            hasAbove = !level.isOutsideBuildHeight(abovePos) && level.getBlockState(abovePos).is(this);
        }
        return VerticalPart.fromNeighbors(hasBelow, hasAbove);
    }
}
