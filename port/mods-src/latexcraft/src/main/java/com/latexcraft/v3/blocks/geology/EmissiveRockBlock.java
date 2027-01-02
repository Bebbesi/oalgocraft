package com.latexcraft.v3.blocks.geology;

import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import org.jetbrains.annotations.Nullable;

/**
 * Natural vulcanized or volcanic terrain rock block with optional subtle ambient shimmer or ember
 * motes for glowing molten-veined and emissive-cracked variants.
 */
public class EmissiveRockBlock extends Block {

    private final @Nullable DustParticleOptions ambientParticle;
    private final int particleRarity;

    public EmissiveRockBlock(int particleRgb, int particleRarity, BlockBehaviour.Properties properties) {
        super(properties);
        this.ambientParticle = particleRgb > 0 ? new DustParticleOptions(particleRgb, 0.58F) : null;
        this.particleRarity = Math.max(4, particleRarity);
    }

    private static final ThreadLocal<BlockPos.MutableBlockPos> ANIMATE_ABOVE_CURSOR =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (this.ambientParticle == null || random.nextInt(this.particleRarity) != 0) {
            return;
        }
        BlockPos.MutableBlockPos abovePos = ANIMATE_ABOVE_CURSOR.get().set(pos.getX(), pos.getY() + 1, pos.getZ());
        BlockState above = level.getBlockState(abovePos);
        if (above.isSolidRender()) {
            return;
        }
        double x = pos.getX() + 0.16 + random.nextDouble() * 0.68;
        double y = pos.getY() + 1.03;
        double z = pos.getZ() + 0.16 + random.nextDouble() * 0.68;
        level.addParticle(this.ambientParticle, x, y, z, 0.0, 0.018 + random.nextDouble() * 0.012, 0.0);
    }
}
