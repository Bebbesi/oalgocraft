package com.latexcraft.v2.decor;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.util.RandomSource;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.pathfinder.PathComputationType;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Waterloggable 4-fold symmetric gothic crystal light fixture ({@code latex_crystal_chandelier},
 * {@code crimson_crystal_brazier}, {@code amethyst_crystal_brazier}) with zero-GC ambient crystal
 * sparkle particles.
 */
public class GothicCrystalFixtureBlock extends Block implements SimpleWaterloggedBlock {
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    private final VoxelShape shape;
    private final @Nullable DustParticleOptions auraParticle;
    private final double particleBaseY;
    private final boolean emitEndRodSparks;

    public GothicCrystalFixtureBlock(
            VoxelShape shape,
            int auraRgb,
            double particleBaseY,
            boolean emitEndRodSparks,
            BlockBehaviour.Properties properties
    ) {
        super(properties);
        this.shape = shape;
        this.auraParticle = auraRgb > 0 ? new DustParticleOptions(auraRgb, 0.72F) : null;
        this.particleBaseY = particleBaseY;
        this.emitEndRodSparks = emitEndRodSparks;
        this.registerDefaultState(this.stateDefinition.any().setValue(WATERLOGGED, false));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(WATERLOGGED);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluid = context.getLevel().getFluidState(context.getClickedPos());
        return this.defaultBlockState().setValue(WATERLOGGED, fluid.isSourceOfType(Fluids.WATER));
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
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (this.auraParticle == null || state.getValue(WATERLOGGED)) {
            return;
        }
        if (random.nextInt(5) == 0) {
            double x = pos.getX() + 0.28 + random.nextDouble() * 0.44;
            double y = pos.getY() + this.particleBaseY + random.nextDouble() * 0.14;
            double z = pos.getZ() + 0.28 + random.nextDouble() * 0.44;
            level.addParticle(this.auraParticle, x, y, z, 0.0, 0.022, 0.0);
        }
        if (this.emitEndRodSparks && random.nextInt(14) == 0) {
            double x = pos.getX() + 0.34 + random.nextDouble() * 0.32;
            double y = pos.getY() + this.particleBaseY + 0.08;
            double z = pos.getZ() + 0.34 + random.nextDouble() * 0.32;
            level.addParticle(ParticleTypes.END_ROD, x, y, z, 0.0, 0.016, 0.0);
        }
    }

    @Override
    protected boolean isPathfindable(BlockState state, PathComputationType type) {
        return false;
    }
}
