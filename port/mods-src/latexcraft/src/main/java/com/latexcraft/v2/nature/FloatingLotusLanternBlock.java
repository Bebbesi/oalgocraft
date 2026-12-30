package com.latexcraft.v2.nature;

import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Floating bioluminescent lantern-lotus ({@code latexcraft:floating_lotus_lantern}) gliding on
 * liquid black/white latex, liquid goo, and water surfaces while illuminating lagoon horizons with
 * warm rose-gold lantern light.
 */
public class FloatingLotusLanternBlock extends RubberLilyClusterBlock {
    private static final VoxelShape SHAPE = Block.box(1.0, 0.0, 1.0, 15.0, 6.5, 15.0);
    private static final DustParticleOptions LANTERN_SPARK = new DustParticleOptions(0xFFC2E8, 0.62F);

    public FloatingLotusLanternBlock(BlockBehaviour.Properties properties) {
        super(properties);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return SHAPE;
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (random.nextInt(12) == 0) {
            double x = pos.getX() + 0.32 + random.nextDouble() * 0.36;
            double y = pos.getY() + 0.35 + random.nextDouble() * 0.25;
            double z = pos.getZ() + 0.32 + random.nextDouble() * 0.36;
            level.addParticle(LANTERN_SPARK, x, y, z, 0.0, 0.028, 0.0);
        }
    }
}
