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
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Floating bioluminescent resin lotus ({@code latexcraft:resin_lotus}) resting on top of liquid
 * latex pools, liquid goo basins, and water.
 */
public class ResinLotusBlock extends VegetationBlock {
    private static final VoxelShape SHAPE = Block.box(1.0, 0.0, 1.0, 15.0, 2.0, 15.0);
    private static final DustParticleOptions LOTUS_GLOW = new DustParticleOptions(0xF898BE, 0.6f);

    public ResinLotusBlock(BlockBehaviour.Properties properties) {
        super(properties);
    }

    @Override
    protected boolean mayPlaceOn(BlockState state, BlockGetter level, BlockPos pos) {
        FluidState belowFluid = level.getFluidState(pos);
        FluidState aboveFluid = level.getFluidState(pos.above());
        return aboveFluid.isEmpty() && LatexFloraSoils.isValidLotusSurface(state, belowFluid);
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
        if (random.nextInt(18) == 0) {
            double x = pos.getX() + 0.3 + random.nextDouble() * 0.4;
            double y = pos.getY() + 0.28;
            double z = pos.getZ() + 0.3 + random.nextDouble() * 0.4;
            level.addParticle(LOTUS_GLOW, x, y, z, 0.0, 0.012, 0.0);
        }
    }
}
