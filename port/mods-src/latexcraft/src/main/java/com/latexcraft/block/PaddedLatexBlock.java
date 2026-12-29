package com.latexcraft.block;

import com.latexcraft.ModSounds;
import net.minecraft.core.BlockPos;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Soft cushioned latex block that absorbs 80% of fall damage and slightly dampens movement and jump height.
 */
public class PaddedLatexBlock extends Block {
    /** Retains only 20% of incoming fall damage (80% absorption). */
    public static final float FALL_DAMAGE_MULTIPLIER = BlockTrapMath.PADDED_FALL_DAMAGE_MULTIPLIER;
    public static final float FALL_DAMAGE_ABSORPTION = BlockTrapMath.PADDED_FALL_DAMAGE_ABSORPTION;
    public static final float SPEED_FACTOR = BlockTrapMath.PADDED_SPEED_FACTOR;
    public static final float JUMP_FACTOR = BlockTrapMath.PADDED_JUMP_FACTOR;
    public static final double MIN_FALL_FOR_CUSHION_SOUND = 2.0;

    public PaddedLatexBlock(Properties properties) {
        super(properties);
    }

    /**
     * Pure-Java fall damage helper used for unit testing cushion absorption math.
     */
    public static double computeCushionedFallDamage(double rawFallDamage) {
        return BlockTrapMath.computeCushionedFallDamage(rawFallDamage);
    }

    @Override
    public void fallOn(Level level, BlockState state, BlockPos pos, Entity entity, double fallDistance) {
        entity.causeFallDamage(fallDistance, FALL_DAMAGE_MULTIPLIER, level.damageSources().fall());
        if (!level.isClientSide() && fallDistance >= MIN_FALL_FOR_CUSHION_SOUND) {
            float volume = (float) Math.min(0.65, 0.2 + fallDistance * 0.04);
            float pitch = 0.70F + level.getRandom().nextFloat() * 0.12F;
            level.playSound(null, pos, ModSounds.LATEX_SQUEAK.get(), SoundSource.BLOCKS, volume, pitch);
        }
    }
}
