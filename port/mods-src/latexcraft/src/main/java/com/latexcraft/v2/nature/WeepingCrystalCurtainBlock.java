package com.latexcraft.v2.nature;

import com.latexcraft.v2.flora.LatexFloraSoils;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.tags.BlockTags;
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
 * Waterloggable ceiling-hanging luminescent crystal curtain ({@code weeping_crystal_curtain},
 * {@code crimson_hanging_lantern_vine}, {@code glowing_spore_blossom_hanging},
 * {@code weeping_rose_willow_vines}) draping cleanly from canyon overhangs, tree canopies, logs,
 * mushroom caps, and flooded subterranean vaults with zero air pockets.
 */
public class WeepingCrystalCurtainBlock extends Block implements SimpleWaterloggedBlock {
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    private static final VoxelShape DEFAULT_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 16.0, 14.0);
    private static final int DEFAULT_PARTICLE_RGB = 0xC896FF;

    private final VoxelShape shape;
    private final @Nullable DustParticleOptions moteParticle;

    public WeepingCrystalCurtainBlock(BlockBehaviour.Properties properties) {
        this(DEFAULT_SHAPE, DEFAULT_PARTICLE_RGB, properties);
    }

    public WeepingCrystalCurtainBlock(
            VoxelShape shape,
            int particleRgb,
            BlockBehaviour.Properties properties
    ) {
        super(properties);
        this.shape = shape;
        this.moteParticle = particleRgb > 0 ? new DustParticleOptions(particleRgb, 0.56F) : null;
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
        BlockPos abovePos = pos.above();
        if (level.isOutsideBuildHeight(abovePos)) {
            return false;
        }
        BlockState above = level.getBlockState(abovePos);
        return above.getBlock() instanceof WeepingCrystalCurtainBlock
                || above.is(BlockTags.LEAVES)
                || above.is(BlockTags.LOGS)
                || LatexFloraSoils.canSupportHangingTendril(above, level, abovePos);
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
        if (direction == Direction.UP && !state.canSurvive(level, pos)) {
            return state.getValue(WATERLOGGED) ? Blocks.WATER.defaultBlockState() : Blocks.AIR.defaultBlockState();
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (this.moteParticle != null && random.nextInt(14) == 0) {
            double x = pos.getX() + 0.25 + random.nextDouble() * 0.50;
            double y = pos.getY() + 0.15 + random.nextDouble() * 0.70;
            double z = pos.getZ() + 0.25 + random.nextDouble() * 0.50;
            level.addParticle(this.moteParticle, x, y, z, 0.0, -0.025, 0.0);
        }
    }
}
