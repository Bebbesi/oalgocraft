package com.latexcraft.v2.tree;

import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;

/**
 * Glossy stark-white rubberized trunk of the unique Latex Tree ({@code latexcraft:latex_tree_log}).
 *
 * <p>Tagged in {@code #minecraft:logs} so {@code LatexTapBlock} mounts on it natively, and
 * recognized via {@link LatexTreeConstants#getTapYieldMultiplier} for {@code 30x} latex tap yield.
 */
public class LatexTreeLogBlock extends RotatedPillarBlock {
    public LatexTreeLogBlock(BlockBehaviour.Properties properties) {
        super(properties);
    }
}
