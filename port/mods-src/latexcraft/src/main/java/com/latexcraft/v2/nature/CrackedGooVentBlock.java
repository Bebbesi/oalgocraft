package com.latexcraft.v2.nature;

import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Pressurized geothermal basalt vent ({@code latexcraft:cracked_goo_vent}) emitting subtle rising
 * magenta and violet mist particles in {@link #animateTick} with soft ambient bioluminescence.
 */
public class CrackedGooVentBlock extends Block {
    public static final int LIGHT_LEVEL = 8;
    public static final int MIST_COLOR_MAGENTA = 0xE05CE6;
    public static final int MIST_COLOR_VIOLET = 0x9E54F5;

    private static final DustParticleOptions MAGENTA_MIST = new DustParticleOptions(MIST_COLOR_MAGENTA, 0.85F);
    private static final DustParticleOptions VIOLET_MIST = new DustParticleOptions(MIST_COLOR_VIOLET, 0.75F);

    public CrackedGooVentBlock(BlockBehaviour.Properties properties) {
        super(properties);
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (random.nextInt(4) != 0) {
            return;
        }
        BlockState above = level.getBlockState(pos.above());
        if (above.isSolidRender()) {
            return;
        }
        double x = pos.getX() + 0.22 + random.nextDouble() * 0.56;
        double y = pos.getY() + 1.03;
        double z = pos.getZ() + 0.22 + random.nextDouble() * 0.56;
        double vx = (random.nextDouble() - 0.5) * 0.012;
        double vy = 0.045 + random.nextDouble() * 0.030;
        double vz = (random.nextDouble() - 0.5) * 0.012;
        DustParticleOptions particle = random.nextBoolean() ? MAGENTA_MIST : VIOLET_MIST;
        level.addParticle(particle, x, y, z, vx, vy, vz);
    }
}
