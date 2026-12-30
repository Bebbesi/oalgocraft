package com.latexcraft.v2.prison;

import net.minecraft.core.BlockPos;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.InsideBlockEffectApplier;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.IronBarsBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Glossy black latex-coated prison bars: slightly slows entities that brush against them due to
 * tacky rubberized surface friction and emits damped metallic clanks when placed or struck.
 */
public class LatexPrisonBarsBlock extends IronBarsBlock {
    public static final double HORIZONTAL_SLOW_FACTOR = 0.78;
    private static final float LATEX_BAR_PITCH = 0.80F;

    public LatexPrisonBarsBlock(Properties properties) {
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
    public void setPlacedBy(
            Level level,
            BlockPos pos,
            BlockState state,
            @Nullable LivingEntity placer,
            ItemStack stack
    ) {
        super.setPlacedBy(level, pos, state, placer, stack);
        ModPrisonBlocksV2.playGrateClank(level, pos, 0.56F, LATEX_BAR_PITCH);
    }

    @Override
    protected void attack(BlockState state, Level level, BlockPos pos, Player player) {
        super.attack(state, level, pos, player);
        ModPrisonBlocksV2.playGrateClank(level, pos, 0.40F, LATEX_BAR_PITCH);
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        if (!player.isSecondaryUseActive()) {
            ModPrisonBlocksV2.playGrateClank(level, pos, 0.34F, LATEX_BAR_PITCH);
            return InteractionResult.SUCCESS;
        }
        return super.useWithoutItem(state, level, pos, player, hitResult);
    }

    @Override
    public void stepOn(Level level, BlockPos pos, BlockState state, Entity entity) {
        super.stepOn(level, pos, state, entity);
        ModPrisonBlocksV2.playGrateStepClank(level, pos, entity, LATEX_BAR_PITCH);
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
        super.entityInside(state, level, pos, entity, effectApplier, isPrecise);
        if (entity instanceof LivingEntity && !entity.isSpectator()) {
            Vec3 delta = entity.getDeltaMovement();
            entity.setDeltaMovement(delta.x * HORIZONTAL_SLOW_FACTOR, delta.y, delta.z * HORIZONTAL_SLOW_FACTOR);
        }
    }
}
