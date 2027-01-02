package com.latexcraft.block;

import com.latexcraft.ModSounds;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import net.minecraft.core.BlockPos;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Glossy decorative latex and industrial rubber building block with a subtle rubber step squeak.
 */
public class LatexDecorativeBlock extends Block {
    public static final int SQUEAK_INTERVAL_TICKS = 16;
    public static final double MIN_SQUEAK_HORIZONTAL_SPEED_SQR = 0.0036;
    public static final float SQUEAK_VOLUME = 0.14F;

    public LatexDecorativeBlock(Properties properties) {
        super(properties);
    }

    @Override
    public void stepOn(Level level, BlockPos pos, BlockState state, Entity entity) {
        if (!level.isClientSide()
                && entity instanceof LivingEntity
                && !entity.isSteppingCarefully()
                && entity.getDeltaMovement().horizontalDistanceSqr() > MIN_SQUEAK_HORIZONTAL_SPEED_SQR
                && LatexSoundThrottle.tryAcquireEntityCooldown(
                        entity,
                        LatexSoundThrottle.CHANNEL_DECOR_LATEX_SQUEAK,
                        LatexSoundThrottle.DECOR_SQUEAK_COOLDOWN_TICKS)) {
            float pitch = 0.92F + level.getRandom().nextFloat() * 0.18F;
            level.playSound(null, pos, ModSounds.LATEX_SQUEAK.get(), SoundSource.BLOCKS, SQUEAK_VOLUME, pitch);
        }
        super.stepOn(level, pos, state, entity);
    }
}
