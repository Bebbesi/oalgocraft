package com.latexcraft.v2.nature;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.tags.BlockTags;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Climbable, waterloggable glowing hanging banyan aerial roots ({@code latexcraft:glowing_banyan_roots}).
 *
 * <p>Hangs from giant obsidian banyan canopies, amethyst leaves, logs, or cavern ceilings, stacks
 * cleanly downward into climbable aerial root curtains ({@link #isLadder} returns {@code true}),
 * and releases soft rose-amethyst-gold luminous spores with zero per-tick allocations.
 */
public final class GlowingBanyanRootsBlock extends Block implements SimpleWaterloggedBlock {
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;
    public static final EnumProperty<VerticalPart> PART = EnumProperty.create("part", VerticalPart.class);

    private static final VoxelShape SHAPE = Block.box(3.0, 0.0, 3.0, 13.0, 16.0, 13.0);

    private static final DustParticleOptions BANYAN_GOLD_SPORE =
            new DustParticleOptions(0xE8B464, 0.56F);
    private static final DustParticleOptions BANYAN_AMETHYST_SPORE =
            new DustParticleOptions(0xC872E8, 0.54F);

    public GlowingBanyanRootsBlock(BlockBehaviour.Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(WATERLOGGED, false)
                .setValue(PART, VerticalPart.SINGLE));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(WATERLOGGED, PART);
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
    public boolean isLadder(BlockState state, LevelReader level, BlockPos pos, LivingEntity entity) {
        return true;
    }

    @Override
    protected boolean canSurvive(BlockState state, LevelReader level, BlockPos pos) {
        BlockPos abovePos = pos.above();
        if (level.isOutsideBuildHeight(abovePos)) {
            return false;
        }
        BlockState above = level.getBlockState(abovePos);
        return above.is(this)
                || above.is(BlockTags.LEAVES)
                || above.is(BlockTags.LOGS)
                || above.isFaceSturdy(level, abovePos, Direction.DOWN);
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

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (random.nextInt(12) == 0) {
            double x = pos.getX() + 0.22 + random.nextDouble() * 0.56;
            double y = pos.getY() + 0.15 + random.nextDouble() * 0.70;
            double z = pos.getZ() + 0.22 + random.nextDouble() * 0.56;
            level.addParticle(
                    random.nextBoolean() ? BANYAN_GOLD_SPORE : BANYAN_AMETHYST_SPORE,
                    x,
                    y,
                    z,
                    0.0,
                    -0.022,
                    0.0
            );
        }
    }
}
