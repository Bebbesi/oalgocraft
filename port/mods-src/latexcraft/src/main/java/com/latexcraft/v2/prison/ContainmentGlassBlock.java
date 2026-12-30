package com.latexcraft.v2.prison;

import net.minecraft.world.level.block.TransparentBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Heavy blast-resistant transparent security glass for containment cells and observation booths.
 */
public class ContainmentGlassBlock extends TransparentBlock {
    public static final float HARDNESS = 8.0F;
    public static final float BLAST_RESISTANCE = 48.0F;

    public ContainmentGlassBlock(Properties properties) {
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
