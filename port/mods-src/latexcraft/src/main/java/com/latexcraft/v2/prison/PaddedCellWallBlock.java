package com.latexcraft.v2.prison;

import com.latexcraft.ModSounds;
import net.minecraft.core.BlockPos;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Sound-dampening soft cushioned padded cell wall with high blast resistance and fall reduction.
 */
public class PaddedCellWallBlock extends Block {
    /** Retains 35% of incoming fall damage (65% cushion reduction). */
    public static final float FALL_DAMAGE_MULTIPLIER = 0.35F;
    public static final float FALL_DAMAGE_ABSORPTION = 0.65F;
    public static final float SPEED_FACTOR = 0.92F;
    public static final double MIN_FALL_FOR_SOUND = 2.0;

    public PaddedCellWallBlock(Properties properties) {
        super(properties);
    }

    /** Pure-Java fall damage helper for unit testing. */
    public static double computeCushionedFallDamage(double rawFallDamage) {
        return Math.max(0.0, rawFallDamage) * FALL_DAMAGE_MULTIPLIER;
    }

    @Override
    public void fallOn(Level level, BlockState state, BlockPos pos, Entity entity, double fallDistance) {
        entity.causeFallDamage(fallDistance, FALL_DAMAGE_MULTIPLIER, level.damageSources().fall());
        if (!level.isClientSide() && fallDistance >= MIN_FALL_FOR_SOUND) {
            float volume = (float) Math.min(0.45, 0.14 + fallDistance * 0.03);
            float pitch = 0.65F + level.getRandom().nextFloat() * 0.10F;
            level.playSound(null, pos, ModSounds.LATEX_SQUEAK.get(), SoundSource.BLOCKS, volume, pitch);
        }
    }
}
