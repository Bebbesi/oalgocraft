package com.latexcraft.block;

import com.latexcraft.ModSounds;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.InsideBlockEffectApplier;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.pathfinder.PathComputationType;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.EntityCollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Viscous quicksand-style rubber cube. Entities slowly sink into it unless wearing goo-immune
 * latex/rubber-steel footwear (which allows walking across the top surface) or jumping repeatedly
 * to struggle upward.
 */
public class SolidGooBlock extends Block {
    public static final double SINK_HORIZONTAL_FACTOR = BlockTrapMath.SOLID_GOO_SINK_HORIZONTAL_FACTOR;
    public static final double SINK_VERTICAL_FACTOR = BlockTrapMath.SOLID_GOO_SINK_VERTICAL_FACTOR;
    public static final double SINK_DOWNWARD_PULL = BlockTrapMath.SOLID_GOO_DOWNWARD_PULL;
    public static final double MAX_SINK_SPEED = BlockTrapMath.SOLID_GOO_MAX_SINK_SPEED;
    public static final double JUMP_ESCAPE_BOOST_Y = BlockTrapMath.SOLID_GOO_JUMP_ESCAPE_BOOST_Y;
    public static final float FALL_DAMAGE_MULTIPLIER = BlockTrapMath.SOLID_GOO_FALL_DAMAGE_MULTIPLIER;
    public static final double FALLING_COLLISION_THRESHOLD = 2.5;
    public static final int SQUELCH_INTERVAL_TICKS = 24;

    private static final VoxelShape FALLING_COLLISION_SHAPE = Block.box(0.0, 0.0, 0.0, 16.0, 14.4, 16.0);
    private static final Vec3 SINK_STUCK_MULTIPLIER =
            new Vec3(SINK_HORIZONTAL_FACTOR, SINK_VERTICAL_FACTOR, SINK_HORIZONTAL_FACTOR);
    private static final int EFFECT_REFRESH_THRESHOLD_TICKS = 15;

    public SolidGooBlock(Properties properties) {
        super(properties);
    }

    /** Pure-Java horizontal sink resistance factor: {@code 1.0} if immune, {@link #SINK_HORIZONTAL_FACTOR} otherwise. */
    public static double getSinkHorizontalFactor(boolean immune) {
        return BlockTrapMath.getSolidGooHorizontalFactor(immune);
    }

    /** Pure-Java vertical sink resistance factor: {@code 1.0} if immune, {@link #SINK_VERTICAL_FACTOR} otherwise. */
    public static double getSinkVerticalFactor(boolean immune) {
        return BlockTrapMath.getSolidGooVerticalFactor(immune);
    }

    /** Pure-Java walk-on-top check for entities wearing immune footwear. */
    public static boolean canWalkOnTop(boolean immune, boolean descending) {
        return BlockTrapMath.canWalkOnSolidGoo(immune, descending);
    }

    /**
     * Pure-Java vertical velocity update inside viscous solid goo.
     *
     * @param currentVy current Y velocity (blocks/tick)
     * @param immune    whether entity wears goo-immune footwear
     * @param jumping   whether entity is actively jumping upward
     */
    public static double computeVerticalVelocityInGoo(double currentVy, boolean immune, boolean jumping) {
        return BlockTrapMath.computeSolidGooVerticalVelocity(currentVy, immune, jumping);
    }

    @Override
    protected boolean skipRendering(BlockState state, BlockState adjacentState, Direction side) {
        return adjacentState.is(this) || super.skipRendering(state, adjacentState, side);
    }

    @Override
    protected VoxelShape getVisualShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return Shapes.empty();
    }

    @Override
    protected VoxelShape getCollisionShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        if (context.isPlacement()) {
            return Shapes.block();
        }
        if (context instanceof EntityCollisionContext entityContext) {
            Entity entity = entityContext.getEntity();
            if (entity != null) {
                if (entity.fallDistance > FALLING_COLLISION_THRESHOLD) {
                    return FALLING_COLLISION_SHAPE;
                }
                if (canWalkOnTop(GooImmunityHelper.hasGooImmunity(entity), context.isDescending())
                        && context.isAbove(Shapes.block(), pos, false)) {
                    return Shapes.block();
                }
            }
        }
        return Shapes.empty();
    }

    @Override
    public void fallOn(Level level, BlockState state, BlockPos pos, Entity entity, double fallDistance) {
        entity.causeFallDamage(fallDistance, FALL_DAMAGE_MULTIPLIER, level.damageSources().fall());
    }

    @Override
    protected void entityInside(
            BlockState state,
            Level level,
            BlockPos pos,
            Entity entity,
            InsideBlockEffectApplier effectApplier,
            boolean isPrecise
    ) {
        if (GooImmunityHelper.hasGooImmunity(entity)) {
            return;
        }

        entity.makeStuckInBlock(state, SINK_STUCK_MULTIPLIER);

        Vec3 motion = entity.getDeltaMovement();
        boolean jumping = motion.y > 0.01;
        double nextY = computeVerticalVelocityInGoo(motion.y, false, jumping);
        entity.setDeltaMovement(motion.x, nextY, motion.z);

        if (!level.isClientSide()) {
            entity.resetFallDistance();
            if (entity instanceof LivingEntity living) {
                MobEffectInstance slowness = living.getEffect(MobEffects.SLOWNESS);
                if (slowness == null
                        || slowness.getAmplifier() < 1
                        || slowness.getDuration() <= EFFECT_REFRESH_THRESHOLD_TICKS) {
                    living.addEffect(new MobEffectInstance(MobEffects.SLOWNESS, 30, 1, false, true, true));
                }
            }
            if (entity.getDeltaMovement().lengthSqr() > 0.0005
                    && LatexSoundThrottle.tryAcquireEntityCooldown(
                            entity,
                            LatexSoundThrottle.CHANNEL_SOLID_GOO_SQUELCH,
                            LatexSoundThrottle.SOLID_GOO_SQUELCH_COOLDOWN_TICKS)) {
                float pitch = 0.72F + level.getRandom().nextFloat() * 0.22F;
                level.playSound(null, pos, ModSounds.GOO_SQUELCH.get(), SoundSource.BLOCKS, 0.32F, pitch);
            }
        }
    }

    @Override
    protected boolean isPathfindable(BlockState state, PathComputationType pathComputationType) {
        return false;
    }
}
