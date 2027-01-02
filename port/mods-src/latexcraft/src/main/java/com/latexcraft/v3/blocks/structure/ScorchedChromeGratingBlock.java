package com.latexcraft.v3.blocks.structure;

import net.minecraft.core.BlockPos;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.block.WaterloggedTransparentBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Heat-blued, soot-scorched heavy chrome walkway grating
 * ({@code latexcraft:v3_struct_scorched_chrome_grating}) for Volcanic Calderas, molten latex
 * bridges, and Boss Mega-Arena catwalks.
 *
 * <p>Extends {@link WaterloggedTransparentBlock} so underwater and fluid-logged placements never
 * leave ugly air pockets while still providing full structural walkability and open sightlines.
 */
public class ScorchedChromeGratingBlock extends WaterloggedTransparentBlock {
    public static final float HARDNESS = 6.5F;
    public static final float BLAST_RESISTANCE = 36.0F;

    public ScorchedChromeGratingBlock(Properties properties) {
        super(properties);
    }

    @Override
    protected VoxelShape getBlockSupportShape(BlockState state, BlockGetter level, BlockPos pos) {
        return Shapes.block();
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
