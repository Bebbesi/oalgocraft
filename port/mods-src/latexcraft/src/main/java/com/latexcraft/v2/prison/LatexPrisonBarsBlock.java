package com.latexcraft.v2.prison;

import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.InsideBlockEffectApplier;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.IronBarsBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Glossy black latex-coated prison bars: slightly slows entities that brush against them due to
 * tacky rubberized surface friction.
 */
public class LatexPrisonBarsBlock extends IronBarsBlock {
    public static final double HORIZONTAL_SLOW_FACTOR = 0.78;

    public LatexPrisonBarsBlock(Properties properties) {
        super(properties);
    }

    @Override
    protected VoxelShape getOcclusionShape(BlockState state) {
        return Shapes.empty();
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
