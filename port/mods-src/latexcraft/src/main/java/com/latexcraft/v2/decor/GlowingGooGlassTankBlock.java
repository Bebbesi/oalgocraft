package com.latexcraft.v2.decor;

import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.TransparentBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Translucent, luminous reinforced glass containment tank block ({@code glowing_goo_glass_tank_block},
 * light level 12) filled with swirling bioluminescent cyan-magenta latex goo.
 *
 * <p>Extends {@link TransparentBlock} so adjacent tank glass blocks cleanly cull internal faces
 * while remaining dedicated-server safe with zero-GC static particle options.
 */
public class GlowingGooGlassTankBlock extends TransparentBlock {
    public static final int LIGHT_LEVEL = 12;
    public static final float HARDNESS = 3.8F;
    public static final float BLAST_RESISTANCE = 16.0F;

    private static final DustParticleOptions CYAN_GOO_MOTE = new DustParticleOptions(0x4EE8FF, 0.58F);
    private static final DustParticleOptions ROSE_GOO_MOTE = new DustParticleOptions(0xF078D8, 0.52F);

    public GlowingGooGlassTankBlock(Properties properties) {
        super(properties);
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
        if (random.nextInt(10) != 0) {
            return;
        }
        double x = pos.getX() + 0.22 + random.nextDouble() * 0.56;
        double y = pos.getY() + 0.20 + random.nextDouble() * 0.65;
        double z = pos.getZ() + 0.22 + random.nextDouble() * 0.56;
        DustParticleOptions particle = random.nextBoolean() ? CYAN_GOO_MOTE : ROSE_GOO_MOTE;
        level.addParticle(particle, x, y, z, 0.0, 0.018, 0.0);
    }
}
