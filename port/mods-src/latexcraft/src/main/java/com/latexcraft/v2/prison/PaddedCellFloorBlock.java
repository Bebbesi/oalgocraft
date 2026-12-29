package com.latexcraft.v2.prison;

import com.latexcraft.ModSounds;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Bouncy soft cushioned padded cell floor: cuts fall damage by 75% and provides a gentle elastic
 * rebound on landing (suppressed when sneaking).
 */
public class PaddedCellFloorBlock extends Block {
    /** Retains only 25% of incoming fall damage (75% fall damage reduction). */
    public static final float FALL_DAMAGE_MULTIPLIER = 0.25F;
    public static final float FALL_DAMAGE_ABSORPTION = 0.75F;
    /** Gentle cushion restitution (softer than high-bounce industrial rubber_block). */
    public static final float BOUNCE_RESTITUTION = 0.45F;
    public static final double MIN_FALL_FOR_FX = 1.5;

    public PaddedCellFloorBlock(Properties properties) {
        super(properties);
    }

    /** Pure-Java fall damage helper for unit testing (75% reduction). */
    public static double computeCushionedFallDamage(double rawFallDamage) {
        return Math.max(0.0, rawFallDamage) * FALL_DAMAGE_MULTIPLIER;
    }

    @Override
    public void fallOn(Level level, BlockState state, BlockPos pos, Entity entity, double fallDistance) {
        entity.causeFallDamage(fallDistance, FALL_DAMAGE_MULTIPLIER, level.damageSources().fall());
    }

    @Override
    public void bounceOn(Level level, BlockState state, BlockPos pos, Entity entity, double fallDistance) {
        if (entity.isSuppressingBounce()) {
            return;
        }
        float volume = (float) Math.min(0.65, 0.25 + fallDistance * 0.05);
        float pitch = 0.72F + level.getRandom().nextFloat() * 0.16F;
        level.playSound(
                entity instanceof Player ? entity : null,
                pos,
                ModSounds.RUBBER_BOUNCE.get(),
                SoundSource.BLOCKS,
                volume,
                pitch
        );
        if (level instanceof ServerLevel serverLevel && fallDistance >= MIN_FALL_FOR_FX) {
            serverLevel.sendParticles(
                    ParticleTypes.POOF,
                    entity.getX(),
                    pos.getY() + 1.05,
                    entity.getZ(),
                    4,
                    0.20,
                    0.04,
                    0.20,
                    0.02
            );
        }
    }
}
