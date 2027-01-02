package com.latexcraft.block;

import com.latexcraft.ModConfig;
import com.latexcraft.ModSounds;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.InsideBlockEffectApplier;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Thin glossy latex goo puddle that heavily snares non-immune entities (Slowness IV, Mining Fatigue,
 * strong horizontal damping, and squelch audio). Completely bypassed by {@code latex_boots},
 * {@code latex_heels}, and {@code rubber_steel_boots}. Supports optional timed decay via {@link #TEMPORARY}.
 */
public class LatexGooTrapBlock extends Block {
    public static final BooleanProperty TEMPORARY = BooleanProperty.create("temporary");

    public static final double SNARE_HORIZONTAL_DAMPING = BlockTrapMath.GOO_SNARE_HORIZONTAL_DAMPING;
    public static final double SNARE_VERTICAL_DAMPING = BlockTrapMath.GOO_SNARE_VERTICAL_DAMPING;
    /** 0-indexed amplifier 3 corresponds to Slowness IV. */
    public static final int SLOWNESS_AMPLIFIER = BlockTrapMath.GOO_SLOWNESS_AMPLIFIER;
    /** 0-indexed amplifier 0 corresponds to Mining Fatigue I. */
    public static final int MINING_FATIGUE_AMPLIFIER = BlockTrapMath.GOO_MINING_FATIGUE_AMPLIFIER;
    public static final int EFFECT_DURATION_TICKS = BlockTrapMath.GOO_EFFECT_DURATION_TICKS;
    public static final int SQUELCH_INTERVAL_TICKS = 18;

    private static final VoxelShape SHAPE = Block.box(0.0, 0.0, 0.0, 16.0, 2.0, 16.0);
    private static final Vec3 SNARE_STUCK_MULTIPLIER =
            new Vec3(SNARE_HORIZONTAL_DAMPING, SNARE_VERTICAL_DAMPING, SNARE_HORIZONTAL_DAMPING);
    private static final int EFFECT_REFRESH_THRESHOLD_TICKS = 20;

    public LatexGooTrapBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any().setValue(TEMPORARY, false));
    }

    /** Pure-Java horizontal snare multiplier: {@code 1.0} when immune, {@link #SNARE_HORIZONTAL_DAMPING} otherwise. */
    public static double getHorizontalDampingFactor(boolean immune) {
        return BlockTrapMath.getGooHorizontalDamping(immune);
    }

    /** Pure-Java vertical snare multiplier: {@code 1.0} when immune, {@link #SNARE_VERTICAL_DAMPING} otherwise. */
    public static double getVerticalDampingFactor(boolean immune) {
        return BlockTrapMath.getGooVerticalDamping(immune);
    }

    /** Pure-Java velocity damping helper for unit tests. */
    public static double applySnareHorizontalVelocity(double velocityComponent, boolean immune) {
        return BlockTrapMath.applyGooSnareVelocity(velocityComponent, immune);
    }

    /** Pure-Java helper indicating whether Slowness IV / Mining Fatigue should be applied. */
    public static boolean shouldApplySnareEffects(boolean immune) {
        return BlockTrapMath.shouldApplyGooSnareEffects(immune);
    }

    /**
     * Checks whether a temporary goo puddle can be placed at {@code pos} (replaceable space above a sturdy top face).
     */
    public static boolean canPlacePuddleAt(LevelReader level, BlockPos pos) {
        if (level.isOutsideBuildHeight(pos)) {
            return false;
        }
        if (level instanceof Level lvl && !lvl.isLoaded(pos)) {
            return false;
        }
        BlockState existing = level.getBlockState(pos);
        if (!existing.isAir() && !existing.canBeReplaced()) {
            return false;
        }
        if (existing.is(BlockRegistry.LATEX_GOO_TRAP.get()) || existing.is(BlockRegistry.PRESSURE_GOO_MINE.get())) {
            return false;
        }
        BlockPos below = pos.below();
        return level.getBlockState(below).isFaceSturdy(level, below, Direction.UP);
    }

    /**
     * Places a decaying temporary {@code latex_goo_trap} puddle at {@code pos} if valid.
     * Intended for use by {@link PressureGooMineBlock} and {@code LatexGooProjectileEntity}.
     */
    public static boolean placeTemporaryPuddle(Level level, BlockPos pos) {
        if (level.isClientSide() || !canPlacePuddleAt(level, pos)) {
            return false;
        }
        LatexGooTrapBlock trap = BlockRegistry.LATEX_GOO_TRAP.get();
        BlockState state = trap.defaultBlockState().setValue(TEMPORARY, true);
        boolean placed = level.setBlock(pos, state, Block.UPDATE_ALL);
        if (placed) {
            level.scheduleTick(pos, trap, ModConfig.gooTemporaryDecayTicks());
        }
        return placed;
    }

    /**
     * Returns {@code true} if the entity is currently inside a goo trap or solid goo block and NOT immune.
     * Used by weapons such as {@code LatexWhipItem} for bonus damage against goo-snared targets.
     */
    public static boolean isEntitySnaredInGoo(Entity entity) {
        if (entity == null || GooImmunityHelper.hasGooImmunity(entity)) {
            return false;
        }
        Level level = entity.level();
        BlockPos feetPos = BlockPos.containing(entity.getX(), entity.getY() + 0.1, entity.getZ());
        BlockState feetState = level.getBlockState(feetPos);
        if (feetState.getBlock() instanceof LatexGooTrapBlock || feetState.getBlock() instanceof SolidGooBlock) {
            return true;
        }
        BlockState blockPosState = level.getBlockState(entity.blockPosition());
        return blockPosState.getBlock() instanceof LatexGooTrapBlock
                || blockPosState.getBlock() instanceof SolidGooBlock;
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(TEMPORARY);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return SHAPE;
    }

    @Override
    protected VoxelShape getCollisionShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return Shapes.empty();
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
    protected boolean canSurvive(BlockState state, LevelReader level, BlockPos pos) {
        BlockPos below = pos.below();
        return level.getBlockState(below).isFaceSturdy(level, below, Direction.UP);
    }

    @Override
    protected BlockState updateShape(
            BlockState state,
            LevelReader level,
            ScheduledTickAccess scheduledTickAccess,
            BlockPos pos,
            Direction direction,
            BlockPos neighborPos,
            BlockState neighborState,
            RandomSource random
    ) {
        if (!state.canSurvive(level, pos)) {
            return Blocks.AIR.defaultBlockState();
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    protected void onPlace(BlockState state, Level level, BlockPos pos, BlockState oldState, boolean movedByPiston) {
        super.onPlace(state, level, pos, oldState, movedByPiston);
        if (!level.isClientSide() && state.getValue(TEMPORARY)) {
            level.scheduleTick(pos, this, ModConfig.gooTemporaryDecayTicks());
        }
    }

    @Override
    protected void tick(BlockState state, ServerLevel level, BlockPos pos, RandomSource random) {
        if (state.getValue(TEMPORARY)) {
            level.removeBlock(pos, false);
        }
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

        entity.makeStuckInBlock(state, SNARE_STUCK_MULTIPLIER);

        if (!level.isClientSide()) {
            if (entity instanceof LivingEntity living) {
                MobEffectInstance slowness = living.getEffect(MobEffects.SLOWNESS);
                if (slowness == null
                        || slowness.getAmplifier() < SLOWNESS_AMPLIFIER
                        || slowness.getDuration() <= EFFECT_REFRESH_THRESHOLD_TICKS) {
                    living.addEffect(new MobEffectInstance(
                            MobEffects.SLOWNESS,
                            EFFECT_DURATION_TICKS,
                            SLOWNESS_AMPLIFIER,
                            false,
                            true,
                            true
                    ));
                }
                MobEffectInstance fatigue = living.getEffect(MobEffects.MINING_FATIGUE);
                if (fatigue == null
                        || fatigue.getAmplifier() < MINING_FATIGUE_AMPLIFIER
                        || fatigue.getDuration() <= EFFECT_REFRESH_THRESHOLD_TICKS) {
                    living.addEffect(new MobEffectInstance(
                            MobEffects.MINING_FATIGUE,
                            EFFECT_DURATION_TICKS,
                            MINING_FATIGUE_AMPLIFIER,
                            false,
                            true,
                            true
                    ));
                }
            }
            if (entity.getDeltaMovement().horizontalDistanceSqr() > 0.0004
                    && LatexSoundThrottle.tryAcquireEntityCooldown(
                            entity,
                            LatexSoundThrottle.CHANNEL_GOO_TRAP_SQUELCH,
                            LatexSoundThrottle.GOO_TRAP_SQUELCH_COOLDOWN_TICKS)) {
                float pitch = 0.85F + level.getRandom().nextFloat() * 0.30F;
                level.playSound(null, pos, ModSounds.GOO_SQUELCH.get(), SoundSource.BLOCKS, 0.36F, pitch);
            }
        }
    }
}
