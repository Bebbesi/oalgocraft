package com.latexcraft.fluid;

import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.InsideBlockEffectApplier;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.LiquidBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FlowingFluid;

/**
 * In-world liquid block for {@link LiquidLatexFluid} ({@code latexcraft:liquid_latex_block}).
 *
 * <p>Cushions entity falls cleanly and intentionally avoids {@code makeStuckInBlock} cobweb traps,
 * relying on {@link LiquidLatexFluid#move} for smooth ~80% normal movement speed and gentle buoyancy.
 */
public class LiquidLatexBlock extends LiquidBlock {
    public LiquidLatexBlock(FlowingFluid fluid, BlockBehaviour.Properties properties) {
        super(fluid, properties);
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
        entity.resetFallDistance();
    }
}
