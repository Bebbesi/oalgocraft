package com.latexcraft.v3.blocks.flora;

import com.latexcraft.v2.nature.LatexFluidLoggable;
import com.latexcraft.v2.nature.VerticalPart;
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
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Vertically stackable, multi-fluid-loggable reed/stalk block tracking
 * {@code part=single|bottom|middle|top} (e.g. {@code v3_flora_spire_sulfur_reed}).
 */
public class V3StackedFloraBlock extends V3GroundFloraBlock {
    public static final EnumProperty<VerticalPart> PART = EnumProperty.create("part", VerticalPart.class);

    private final VoxelShape connectedShape;

    public V3StackedFloraBlock(
            VoxelShape tipShape,
            VoxelShape connectedShape,
            boolean allowSturdyRock,
            int particleRgb,
            int particleChance,
            BlockBehaviour.Properties properties
    ) {
        super(tipShape, allowSturdyRock, false, particleRgb, particleChance, properties);
        this.connectedShape = connectedShape;
        this.registerDefaultState(this.defaultBlockState().setValue(PART, VerticalPart.SINGLE));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        super.createBlockStateDefinition(builder);
        builder.add(PART);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        VerticalPart part = state.getValue(PART);
        if (part == VerticalPart.BOTTOM || part == VerticalPart.MIDDLE) {
            return this.connectedShape;
        }
        return super.getShape(state, level, pos, context);
    }

    @Override
    protected boolean canSurvive(BlockState state, LevelReader level, BlockPos pos) {
        BlockPos belowPos = pos.below();
        if (level.isOutsideBuildHeight(belowPos)) {
            return false;
        }
        BlockState below = level.getBlockState(belowPos);
        if (below.is(this)) {
            return true;
        }
        return canSurviveOnSupport(below, level, belowPos);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        Level level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        BlockState candidate = LatexFluidLoggable.applyFluidState(this.defaultBlockState(), level.getFluidState(pos))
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
        LatexFluidLoggable.scheduleLoggedFluidTick(state, level, scheduledTickAccess, pos);
        if (direction == Direction.DOWN && !state.canSurvive(level, pos)) {
            return LatexFluidLoggable.getReplacementStateOnBreak(state);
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
        boolean hasBelow = updatedDir == Direction.DOWN
                ? updatedNeighborState.is(this)
                : (!level.isOutsideBuildHeight(pos.below()) && level.getBlockState(pos.below()).is(this));
        boolean hasAbove = updatedDir == Direction.UP
                ? updatedNeighborState.is(this)
                : (!level.isOutsideBuildHeight(pos.above()) && level.getBlockState(pos.above()).is(this));
        return VerticalPart.fromNeighbors(hasBelow, hasAbove);
    }
}
