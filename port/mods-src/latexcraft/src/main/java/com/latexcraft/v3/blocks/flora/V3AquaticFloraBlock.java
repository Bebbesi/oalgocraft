package com.latexcraft.v3.blocks.flora;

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
 * PR #1380-compliant multi-fluid-loggable bioluminescent aquatic flora block.
 *
 * <p>Implements {@link LatexFluidLoggable} ({@code waterlogged=false|true} alongside
 * {@code latex_fluid=none|black_latex|white_latex|liquid_goo}) so underwater reefs, lagoons, kelp
 * forests, and hydrothermal vents in water, Black Liquid Latex, White Liquid Latex, and Liquid Goo
 * render with ZERO underwater air-pocket boxes and restore their exact enclosing fluid on break.
 */
public class V3AquaticFloraBlock extends Block implements LatexFluidLoggable {
    public static final BooleanProperty WATERLOGGED = LatexFluidLoggable.WATERLOGGED;
    public static final EnumProperty<SubmergedLatexFluid> LATEX_FLUID = LatexFluidLoggable.LATEX_FLUID;

    private final VoxelShape shape;
    private final boolean stackable;
    private final @Nullable DustParticleOptions shimmerParticle;

    public V3AquaticFloraBlock(
            VoxelShape shape,
            boolean stackable,
            int shimmerRgb,
            BlockBehaviour.Properties properties
    ) {
        super(properties);
        this.shape = shape;
        this.stackable = stackable;
        this.shimmerParticle = shimmerRgb > 0 ? new DustParticleOptions(shimmerRgb, 0.58F) : null;
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(WATERLOGGED, false)
                .setValue(LATEX_FLUID, SubmergedLatexFluid.NONE));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(WATERLOGGED, LATEX_FLUID);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return this.shape;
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
        BlockPos belowPos = pos.below();
        if (level.isOutsideBuildHeight(belowPos)) {
            return false;
        }
        BlockState below = level.getBlockState(belowPos);
        if (this.stackable && below.is(this)) {
            return true;
        }
        return LatexFloraSoils.isValidPropSupport(below, level, belowPos)
                || LatexFloraSoils.isValidPlantingSoil(below);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        Level level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        BlockState candidate = LatexFluidLoggable.applyFluidState(this.defaultBlockState(), level.getFluidState(pos));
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
        if (direction == Direction.DOWN && !state.canSurvive(level, pos)) {
            return LatexFluidLoggable.getReplacementStateOnBreak(state);
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (this.shimmerParticle != null && random.nextInt(16) == 0) {
            double x = pos.getX() + 0.22 + random.nextDouble() * 0.56;
            double y = pos.getY() + 0.25 + random.nextDouble() * 0.55;
            double z = pos.getZ() + 0.22 + random.nextDouble() * 0.56;
            double rise = LatexFluidLoggable.isFluidLogged(state) ? 0.026 : 0.014;
            level.addParticle(this.shimmerParticle, x, y, z, 0.0, rise, 0.0);
        }
    }
}
