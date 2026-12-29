package com.latexcraft.block;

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
 * Super-elastic industrial rubber block: negates all fall damage and rebounds landing entities
 * upward via MC 26.4 native {@code bounceRestitution} physics. Sneaking suppresses bounce.
 */
public class BounceRubberBlock extends Block {
    /** Higher elastic restitution than vanilla slime (1.0F) for snappy high rebound. */
    public static final float BOUNCE_RESTITUTION = BlockTrapMath.BOUNCE_RESTITUTION;
    public static final float FALL_DAMAGE_MULTIPLIER = BlockTrapMath.BOUNCE_FALL_DAMAGE_MULTIPLIER;
    public static final float FRICTION = BlockTrapMath.BOUNCE_FRICTION;
    public static final double MIN_IMPACT_SPEED_FOR_BOUNCE = BlockTrapMath.MIN_IMPACT_SPEED_FOR_BOUNCE;
    public static final double MIN_REBOUND_VELOCITY = BlockTrapMath.MIN_REBOUND_VELOCITY;
    public static final double MAX_REBOUND_VELOCITY = BlockTrapMath.MAX_REBOUND_VELOCITY;

    public BounceRubberBlock(Properties properties) {
        super(properties);
    }

    /**
     * Pure-Java elastic rebound calculation for unit tests.
     *
     * @param downwardImpactSpeed positive downward speed magnitude on impact (blocks/tick)
     * @param sneaking            whether the entity is sneaking / suppressing bounce
     * @return upward rebound velocity (blocks/tick), or {@code 0.0} when sneaking or below threshold
     */
    public static double computeReboundVelocity(double downwardImpactSpeed, boolean sneaking) {
        return BlockTrapMath.computeBounceReboundVelocity(downwardImpactSpeed, sneaking);
    }

    /**
     * Pure-Java fall damage helper: always returns {@code 0.0} for {@link BounceRubberBlock}.
     */
    public static double computeFallDamage(double rawFallDamage) {
        return BlockTrapMath.computeBounceFallDamage(rawFallDamage);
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
        float volume = (float) Math.min(1.0, 0.45 + fallDistance * 0.08);
        float pitch = 0.85F + level.getRandom().nextFloat() * 0.25F;
        level.playSound(
                entity instanceof Player ? entity : null,
                pos,
                ModSounds.RUBBER_BOUNCE.get(),
                SoundSource.BLOCKS,
                volume,
                pitch
        );
        if (level instanceof ServerLevel serverLevel && fallDistance >= 1.5) {
            serverLevel.sendParticles(
                    ParticleTypes.POOF,
                    entity.getX(),
                    pos.getY() + 1.05,
                    entity.getZ(),
                    5,
                    0.22,
                    0.04,
                    0.22,
                    0.03
            );
        }
    }
}
