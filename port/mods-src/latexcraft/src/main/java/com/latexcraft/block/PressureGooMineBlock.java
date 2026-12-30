package com.latexcraft.block;

import com.latexcraft.ModConfig;
import com.latexcraft.ModSounds;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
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
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Sleek pressure-sensitive goo mine pad. Detonates on non-sneaking living entity contact,
 * consuming itself cleanly to splat a 3x3 patch of temporary {@link LatexGooTrapBlock} puddles
 * with minor upward bounce knockback and squelch SFX.
 */
public class PressureGooMineBlock extends Block {
    /** Radius 1 produces a full 3x3 (9-block) splat footprint. */
    public static final int SPLAT_RADIUS = BlockTrapMath.MINE_SPLAT_RADIUS;
    public static final double MINE_POP_VELOCITY_Y = BlockTrapMath.MINE_POP_VELOCITY_Y;
    public static final double MINE_KNOCKBACK_HORIZONTAL = BlockTrapMath.MINE_KNOCKBACK_HORIZONTAL;

    private static final VoxelShape SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 2.0, 14.0);

    public PressureGooMineBlock(Properties properties) {
        super(properties);
    }

    /**
     * Pure-Java helper returning the exact 3x3 (9-block) splat coordinates centered on {@code center}.
     */
    public static List<BlockPos> getSplatPositions(BlockPos center) {
        List<int[]> offsets = BlockTrapMath.getPressureMineSplatOffsets();
        List<BlockPos> positions = new ArrayList<>(offsets.size());
        for (int[] off : offsets) {
            positions.add(center.offset(off[0], 0, off[1]));
        }
        return Collections.unmodifiableList(positions);
    }

    /**
     * Pure-Java trigger rule: only non-sneaking living entities detonate the mine.
     */
    public static boolean shouldTrigger(boolean isLivingEntity, boolean isSneaking) {
        return BlockTrapMath.shouldPressureMineTrigger(isLivingEntity, isSneaking);
    }

    /**
     * Pure-Java bounce-knockback vector helper when detonated.
     */
    public static Vec3 computeTriggerKnockback(Vec3 entityPos, BlockPos minePos) {
        double dx = entityPos.x - (minePos.getX() + 0.5);
        double dz = entityPos.z - (minePos.getZ() + 0.5);
        double horizLen = Math.hypot(dx, dz);
        if (horizLen < 1.0e-4) {
            return new Vec3(0.0, MINE_POP_VELOCITY_Y, 0.0);
        }
        return new Vec3(
                (dx / horizLen) * MINE_KNOCKBACK_HORIZONTAL,
                MINE_POP_VELOCITY_Y,
                (dz / horizLen) * MINE_KNOCKBACK_HORIZONTAL
        );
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
    protected void entityInside(
            BlockState state,
            Level level,
            BlockPos pos,
            Entity entity,
            InsideBlockEffectApplier effectApplier,
            boolean isPrecise
    ) {
        if (level.isClientSide()) {
            return;
        }
        boolean isSneaking = entity.isSteppingCarefully() || entity.isShiftKeyDown();
        if (!shouldTrigger(entity instanceof LivingEntity, isSneaking)) {
            return;
        }
        detonate(level, pos, entity);
    }

    private void detonate(Level level, BlockPos pos, Entity trigger) {
        // Consume the mine immediately at center and replace with a temporary goo puddle so it cannot double-trigger.
        LatexGooTrapBlock trapBlock = BlockRegistry.LATEX_GOO_TRAP.get();
        BlockState tempGoo = trapBlock.defaultBlockState().setValue(LatexGooTrapBlock.TEMPORARY, true);
        if (level.getBlockState(pos.below()).isFaceSturdy(level, pos.below(), Direction.UP)) {
            level.setBlock(pos, tempGoo, Block.UPDATE_ALL);
            level.scheduleTick(pos, trapBlock, ModConfig.gooTemporaryDecayTicks());
        } else {
            level.removeBlock(pos, false);
        }

        // Splat the surrounding cells of the 3x3 footprint.
        for (BlockPos target : getSplatPositions(pos)) {
            if (!target.equals(pos)) {
                LatexGooTrapBlock.placeTemporaryPuddle(level, target);
            }
        }

        // Minor elastic pop knockback.
        Vec3 pop = computeTriggerKnockback(trigger.position(), pos);
        Vec3 current = trigger.getDeltaMovement();
        trigger.setDeltaMovement(current.x + pop.x, Math.max(current.y, pop.y), current.z + pop.z);
        trigger.syncVelocity = true;

        float pitch = 0.85F + level.getRandom().nextFloat() * 0.25F;
        level.playSound(null, pos, ModSounds.GOO_SQUELCH.get(), SoundSource.BLOCKS, 1.0F, pitch);

        if (level instanceof ServerLevel serverLevel) {
            serverLevel.sendParticles(
                    ParticleTypes.ITEM_SLIME,
                    pos.getX() + 0.5,
                    pos.getY() + 0.25,
                    pos.getZ() + 0.5,
                    22,
                    0.95,
                    0.25,
                    0.95,
                    0.08
            );
        }
    }
}
