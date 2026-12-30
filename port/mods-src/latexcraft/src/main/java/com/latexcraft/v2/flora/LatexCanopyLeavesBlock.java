package com.latexcraft.v2.flora;

import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.LeavesBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Glossy surreal canopy foliage for giant Latex Dimension trees
 * ({@code chrome_latex_leaves} and {@code crimson_resin_leaves}).
 *
 * <p>Emits subtle bioluminescent shimmer droplets beneath open canopy undersides.
 */
public class LatexCanopyLeavesBlock extends LeavesBlock {
    private final DustParticleOptions shimmerParticle;
    private final int particleChance;

    public LatexCanopyLeavesBlock(int particleRgb, float particleScale, int particleChance, BlockBehaviour.Properties properties) {
        super(Optional.empty(), properties);
        this.shimmerParticle = new DustParticleOptions(particleRgb, particleScale);
        this.particleChance = Math.max(4, particleChance);
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        super.animateTick(state, level, pos, random);
        if (random.nextInt(this.particleChance) == 0 && level.getBlockState(pos.below()).isAir()) {
            double x = pos.getX() + 0.15 + random.nextDouble() * 0.7;
            double y = pos.getY() - 0.05;
            double z = pos.getZ() + 0.15 + random.nextDouble() * 0.7;
            level.addParticle(this.shimmerParticle, x, y, z, 0.0, -0.035, 0.0);
        }
    }
}
