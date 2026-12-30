package com.latexcraft.v2.flora;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Sculpted non-occluding natural dimension props: emissive {@code rose_crystal_spire} and
 * Blockbench-sculpted vulcanized {@code rubber_boulder}.
 *
 * <p>Overrides {@link #getOcclusionShape(BlockState)} to {@link Shapes#empty()} so adjacent ground
 * faces are never culled under Vulkan/Sodium.
 */
public class SculptedNaturalPropBlock extends Block {
    private static final DustParticleOptions ROSE_CRYSTAL_SPARK = new DustParticleOptions(0xFF9EC4, 0.7f);

    private final VoxelShape shape;
    private final boolean emissiveCrystal;

    public SculptedNaturalPropBlock(VoxelShape shape, boolean emissiveCrystal, BlockBehaviour.Properties properties) {
        super(properties);
        this.shape = shape;
        this.emissiveCrystal = emissiveCrystal;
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
        return LatexFloraSoils.isValidPropSupport(level.getBlockState(belowPos), level, belowPos);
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
        if (direction == Direction.DOWN && !state.canSurvive(level, pos)) {
            return Blocks.AIR.defaultBlockState();
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (this.emissiveCrystal && random.nextInt(14) == 0) {
            double x = pos.getX() + 0.25 + random.nextDouble() * 0.5;
            double y = pos.getY() + 0.4 + random.nextDouble() * 0.55;
            double z = pos.getZ() + 0.25 + random.nextDouble() * 0.5;
            level.addParticle(ROSE_CRYSTAL_SPARK, x, y, z, 0.0, 0.02, 0.0);
        }
    }
}
