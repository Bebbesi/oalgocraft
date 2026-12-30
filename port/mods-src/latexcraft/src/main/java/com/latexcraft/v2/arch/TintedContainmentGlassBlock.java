package com.latexcraft.v2.arch;

import net.minecraft.world.level.block.TintedGlassBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Heavy blast-resistant dark-tinted containment glass ({@code latexcraft:tinted_containment_glass}).
 *
 * <p>Extends vanilla {@link TintedGlassBlock} so it remains translucent to players while blocking
 * all sky and block light transmission cleanly.
 */
public class TintedContainmentGlassBlock extends TintedGlassBlock {
    public static final float HARDNESS = 8.0F;
    public static final float BLAST_RESISTANCE = 48.0F;

    public TintedContainmentGlassBlock(Properties properties) {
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
}
