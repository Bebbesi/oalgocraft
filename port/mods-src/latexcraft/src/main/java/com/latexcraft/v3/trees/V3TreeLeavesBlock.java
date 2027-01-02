package com.latexcraft.v3.trees;

import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.LeavesBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;

/**
 * LatexCraft V3 species canopy leaves block.
 *
 * <p>Emits gentle, non-spammy species-tinted canopy shimmer/spore/petal/ember droplets from open
 * undersides while inheriting standard vanilla decay, waterlogging, and shear/silk-touch behavior.
 */
public final class V3TreeLeavesBlock extends LeavesBlock {

    private final DustParticleOptions canopyParticle;
    private final int particleChance;

    public V3TreeLeavesBlock(
            int particleRgb,
            float particleScale,
            int particleChance,
            BlockBehaviour.Properties properties
    ) {
        super(Optional.empty(), properties);
        this.canopyParticle = new DustParticleOptions(particleRgb, particleScale);
        this.particleChance = Math.max(8, particleChance);
    }

    private static final ThreadLocal<BlockPos.MutableBlockPos> ANIMATE_BELOW_CURSOR =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        super.animateTick(state, level, pos, random);
        if (random.nextInt(this.particleChance) == 0) {
            BlockPos.MutableBlockPos belowPos = ANIMATE_BELOW_CURSOR.get().set(pos.getX(), pos.getY() - 1, pos.getZ());
            if (level.getBlockState(belowPos).isAir()) {
                double x = pos.getX() + 0.14 + random.nextDouble() * 0.72;
                double y = pos.getY() - 0.04;
                double z = pos.getZ() + 0.14 + random.nextDouble() * 0.72;
                level.addParticle(this.canopyParticle, x, y, z, 0.0, -0.028, 0.0);
            }
        }
    }
}
