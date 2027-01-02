package com.latexcraft.v3.trees;

import com.latexcraft.v2.nature.LatexFluidLoggable;
import com.latexcraft.v2.nature.SubmergedLatexFluid;
import com.latexcraft.v2.nature.VerticalPart;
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
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Climbable, water/latex-fluid-loggable hanging canopy vine &amp; aerial root block used by
 * {@code banyan_rubber_aerial_root} and {@code weeping_white_latex_vine}.
 *
 * <p>Implements {@link LatexFluidLoggable} for full PR #1380 submerged rendering with zero air
 * pockets, and overrides NeoForge {@link #isLadder} so players can climb cascading banyan roots
 * and weeping latex curtains naturally.
 */
public final class V3TreeVineBlock extends Block implements LatexFluidLoggable {

    public static final BooleanProperty WATERLOGGED = LatexFluidLoggable.WATERLOGGED;
    public static final EnumProperty<SubmergedLatexFluid> LATEX_FLUID = LatexFluidLoggable.LATEX_FLUID;
    public static final EnumProperty<VerticalPart> PART = EnumProperty.create("part", VerticalPart.class);

    private static final VoxelShape SHAPE = Block.box(3.0, 0.0, 3.0, 13.0, 16.0, 13.0);

    private final DustParticleOptions dripParticle;
    private final int particleChance;

    public V3TreeVineBlock(int particleRgb, int particleChance, BlockBehaviour.Properties properties) {
        super(properties);
        this.dripParticle = new DustParticleOptions(particleRgb, 0.52F);
        this.particleChance = Math.max(10, particleChance);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(WATERLOGGED, false)
                .setValue(LATEX_FLUID, SubmergedLatexFluid.NONE)
                .setValue(PART, VerticalPart.SINGLE));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(WATERLOGGED, LATEX_FLUID, PART);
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
        BlockState candidate = LatexFluidLoggable.applyFluidState(this.defaultBlockState(), level.getFluidState(pos))
                .setValue(PART, computePart(level, pos));
        return candidate.canSurvive(level, pos) ? candidate : null;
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
        if (direction == Direction.UP && !state.canSurvive(level, pos)) {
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
        boolean hasBelow = (updatedDir == Direction.DOWN)
                ? updatedNeighborState.is(this)
                : (!level.isOutsideBuildHeight(pos.below()) && level.getBlockState(pos.below()).is(this));
        boolean hasAbove = (updatedDir == Direction.UP)
                ? updatedNeighborState.is(this)
                : (!level.isOutsideBuildHeight(pos.above()) && level.getBlockState(pos.above()).is(this));
        return VerticalPart.fromNeighbors(hasBelow, hasAbove);
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (random.nextInt(this.particleChance) == 0) {
            double x = pos.getX() + 0.25 + random.nextDouble() * 0.50;
            double y = pos.getY() + 0.15 + random.nextDouble() * 0.65;
            double z = pos.getZ() + 0.25 + random.nextDouble() * 0.50;
            level.addParticle(this.dripParticle, x, y, z, 0.0, -0.024, 0.0);
        }
    }
}
