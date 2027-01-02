package com.latexcraft.v3.blocks.structure;

import net.minecraft.world.level.block.TransparentBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Deep-sea reinforced geodesic dome glass ({@code latexcraft:v3_struct_abyssal_dome_glass})
 * engineered for sunken Abyssal Sanctuaries and underwater observation vaults.
 *
 * <p>Extends {@link TransparentBlock} for seamless multi-block dome culling and provides gentle
 * ambient phosphor seal illumination (light level 3) without blinding underwater scenes.
 */
public class AbyssalDomeGlassBlock extends TransparentBlock {
    public static final float HARDNESS = 5.5F;
    public static final float BLAST_RESISTANCE = 42.0F;
    public static final int LIGHT_LEVEL = 3;

    public AbyssalDomeGlassBlock(Properties properties) {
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
