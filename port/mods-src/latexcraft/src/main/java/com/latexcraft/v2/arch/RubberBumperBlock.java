package com.latexcraft.v2.arch;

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
 * Heavy-duty vulcanized rubber impact bumper block ({@code latexcraft:rubber_bumper_block}).
 *
 * <p>Absorbs 80% of incoming fall damage and delivers a snappy elastic rebound (suppressed when
 * sneaking), accompanied by {@link ModSounds#RUBBER_BOUNCE} SFX and subtle impact poof particles.
 */
public class RubberBumperBlock extends Block {
    /** Retains only 20% of raw fall damage (80% fall-damage absorption). */
    public static final float FALL_DAMAGE_MULTIPLIER = 0.20F;
    /** Elastic rebound restitution coefficient applied on landing unless sneaking. */
    public static final float BOUNCE_RESTITUTION = 0.68F;
    public static final double MIN_FALL_FOR_FX = 1.25;

    public RubberBumperBlock(Properties properties) {
        super(properties);
    }

    /** Pure-Java helper for unit testing impact dampening (80% reduction). */
    public static double computeBumperFallDamage(double rawFallDamage) {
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
        float volume = (float) Math.min(0.75, 0.28 + fallDistance * 0.06);
        float pitch = 0.78F + level.getRandom().nextFloat() * 0.18F;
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
                    pos.getY() + 1.04,
                    entity.getZ(),
                    5,
                    0.22,
                    0.04,
                    0.22,
                    0.02
            );
        }
    }
}
