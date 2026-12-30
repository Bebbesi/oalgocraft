package com.latexcraft.v2.nature;

import com.latexcraft.v2.flora.LatexFloraSoils;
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
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Waterloggable underwater and shoreline aquatic flora block ({@code glowing_latex_coral_fan},
 * {@code bioluminescent_sea_anemone}, {@code abyssal_kelp_frond},
 * {@code pearlescent_shell_cluster}).
 *
 * <p>Implements {@link SimpleWaterloggedBlock} so lagoon beds have zero air pockets, supports
 * optional vertical stacking (for {@code abyssal_kelp_frond}), and emits gentle bioluminescent
 * shimmer motes.
 */
public class AquaticFloraBlock extends Block implements SimpleWaterloggedBlock {
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    private final VoxelShape shape;
    private final boolean stackable;
    private final @Nullable DustParticleOptions shimmerParticle;

    public AquaticFloraBlock(
            VoxelShape shape,
            boolean stackable,
            int shimmerRgb,
            BlockBehaviour.Properties properties
    ) {
        super(properties);
        this.shape = shape;
        this.stackable = stackable;
        this.shimmerParticle = shimmerRgb > 0 ? new DustParticleOptions(shimmerRgb, 0.58F) : null;
        this.registerDefaultState(this.stateDefinition.any().setValue(WATERLOGGED, false));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(WATERLOGGED);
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
        boolean waterlogged = level.getFluidState(pos).isSourceOfType(Fluids.WATER);
        BlockState candidate = this.defaultBlockState().setValue(WATERLOGGED, waterlogged);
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
        if (direction == Direction.DOWN && !state.canSurvive(level, pos)) {
            return state.getValue(WATERLOGGED) ? Blocks.WATER.defaultBlockState() : Blocks.AIR.defaultBlockState();
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (this.shimmerParticle != null && random.nextInt(15) == 0) {
            double x = pos.getX() + 0.22 + random.nextDouble() * 0.56;
            double y = pos.getY() + 0.25 + random.nextDouble() * 0.55;
            double z = pos.getZ() + 0.22 + random.nextDouble() * 0.56;
            level.addParticle(this.shimmerParticle, x, y, z, 0.0, 0.022, 0.0);
        }
    }
}
