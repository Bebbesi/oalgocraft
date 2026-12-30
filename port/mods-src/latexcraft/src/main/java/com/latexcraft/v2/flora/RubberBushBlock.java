package com.latexcraft.v2.flora;

import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.VegetationBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Lush multi-layer 3D rubber foliage shrub ({@code rubber_bush} and {@code glowing_resin_bush}).
 *
 * <p>Survives on all 8 Latex Dimension soils and vanilla dirt; non-occluding so neighboring ground
 * faces never cull. Glowing resin bushes emit soft rose-amber shimmer particles.
 */
public class RubberBushBlock extends VegetationBlock {
    private static final VoxelShape SHAPE = Block.box(1.5, 0.0, 1.5, 14.5, 14.5, 14.5);
    private static final DustParticleOptions RESIN_GLOW_PARTICLE = new DustParticleOptions(0xF57EA6, 0.72f);

    private final boolean glowing;

    public RubberBushBlock(boolean glowing, BlockBehaviour.Properties properties) {
        super(properties);
        this.glowing = glowing;
    }

    @Override
    protected boolean mayPlaceOn(BlockState state, BlockGetter level, BlockPos pos) {
        return super.mayPlaceOn(state, level, pos) || LatexFloraSoils.isValidPlantingSoil(state);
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
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (this.glowing && random.nextInt(12) == 0) {
            double x = pos.getX() + 0.2 + random.nextDouble() * 0.6;
            double y = pos.getY() + 0.35 + random.nextDouble() * 0.5;
            double z = pos.getZ() + 0.2 + random.nextDouble() * 0.6;
            level.addParticle(RESIN_GLOW_PARTICLE, x, y, z, 0.0, 0.015, 0.0);
        }
    }
}
