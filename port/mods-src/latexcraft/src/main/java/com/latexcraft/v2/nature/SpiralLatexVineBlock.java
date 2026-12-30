package com.latexcraft.v2.nature;

import com.latexcraft.v2.flora.HangingGooTendrilBlock;
import com.latexcraft.v2.flora.LatexFloraSoils;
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
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Climbable, hanging-or-twisting surreal vine ({@code latexcraft:spiral_latex_vine}) that can
 * drape downward from tree canopies, mushroom caps, and ceilings or climb upward from Latex
 * Dimension terrain. Tagged in {@code #minecraft:climbable}.
 *
 * <p>Tracks {@code part=single|bottom|middle|top} (default {@code single}) and performs a bounded
 * zero-GC anchor check in {@link #canSurvive} so disconnected midair vine chains cannot mutually
 * support each other.
 */
public class SpiralLatexVineBlock extends Block {
    public static final EnumProperty<VerticalPart> PART = EnumProperty.create("part", VerticalPart.class);

    private static final int MAX_CHAIN_SCAN = 128;
    private static final VoxelShape SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 16.0, 14.0);

    public SpiralLatexVineBlock(BlockBehaviour.Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any().setValue(PART, VerticalPart.SINGLE));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(PART);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return SHAPE;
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
        if (level.isOutsideBuildHeight(pos)) {
            return false;
        }
        final int x = pos.getX();
        final int z = pos.getZ();
        final BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();

        // Walk upward to verify a real ceiling/canopy anchor (rejects mutual vine loops).
        for (int step = 1; step <= MAX_CHAIN_SCAN; step++) {
            cursor.set(x, pos.getY() + step, z);
            if (level.isOutsideBuildHeight(cursor)) {
                break;
            }
            BlockState above = level.getBlockState(cursor);
            if (above.is(this)) {
                continue;
            }
            if (!(above.getBlock() instanceof HangingGooTendrilBlock)
                    && LatexFloraSoils.canSupportHangingTendril(above, level, cursor)) {
                return true;
            }
            break;
        }

        // Otherwise walk downward to verify a real floor/soil anchor.
        for (int step = 1; step <= MAX_CHAIN_SCAN; step++) {
            cursor.set(x, pos.getY() - step, z);
            if (level.isOutsideBuildHeight(cursor)) {
                break;
            }
            BlockState below = level.getBlockState(cursor);
            if (below.is(this)) {
                continue;
            }
            if (LatexFloraSoils.isValidPropSupport(below, level, cursor)) {
                return true;
            }
            break;
        }

        return false;
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        Level level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        BlockState candidate = this.defaultBlockState().setValue(PART, computePart(level, pos));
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
        if (direction == Direction.UP || direction == Direction.DOWN) {
            if (!state.canSurvive(level, pos)) {
                return Blocks.AIR.defaultBlockState();
            }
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
