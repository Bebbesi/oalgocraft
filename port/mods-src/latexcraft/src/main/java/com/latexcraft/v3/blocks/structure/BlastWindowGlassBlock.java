package com.latexcraft.v3.blocks.structure;

import net.minecraft.world.level.block.TransparentBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Heavy armored blast-window glass ({@code latexcraft:v3_struct_armored_blast_window}) used in
 * Rubber-Steel Industrial Citadels, containment observation decks, and high-pressure tunnels.
 *
 * <p>Extends {@link TransparentBlock} so adjacent panes cleanly cull internal faces while
 * delivering reinforced blast resistance and non-occluding light transmission.
 */
public class BlastWindowGlassBlock extends TransparentBlock {
    public static final float HARDNESS = 7.5F;
    public static final float BLAST_RESISTANCE = 64.0F;

    public BlastWindowGlassBlock(Properties properties) {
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
