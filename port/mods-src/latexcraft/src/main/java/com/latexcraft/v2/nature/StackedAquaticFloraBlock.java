package com.latexcraft.v2.nature;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.util.RandomSource;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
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
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Vertically stackable, waterloggable aquatic flora block ({@code abyssal_kelp_frond},
 * {@code abyssal_sea_fan_tall}, {@code crystal_reed_stalk}) tracking
 * {@code part=single|bottom|middle|top} (default {@code single}) so stacked columns connect
 * seamlessly from {@code y=0..16} with distinct base, body, and crown geometry.
 */
public class StackedAquaticFloraBlock extends AquaticFloraBlock {
    public static final EnumProperty<VerticalPart> PART = EnumProperty.create("part", VerticalPart.class);

    private final VoxelShape connectedShape;

    public StackedAquaticFloraBlock(
            VoxelShape tipShape,
            VoxelShape connectedShape,
            int shimmerRgb,
            BlockBehaviour.Properties properties
    ) {
        super(tipShape, true, shimmerRgb, properties);
        this.connectedShape = connectedShape;
        this.registerDefaultState(this.defaultBlockState().setValue(PART, VerticalPart.SINGLE));
    }

    public StackedAquaticFloraBlock(
            VoxelShape shape,
            int shimmerRgb,
            BlockBehaviour.Properties properties
    ) {
        this(shape, shape, shimmerRgb, properties);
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
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        Level level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        boolean waterlogged = level.getFluidState(pos).isSourceOfType(Fluids.WATER);
        VerticalPart part = computePart(level, pos);
        BlockState candidate = this.defaultBlockState()
                .setValue(WATERLOGGED, waterlogged)
                .setValue(PART, part);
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
        if (direction == Direction.DOWN && !state.canSurvive(level, pos)) {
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
