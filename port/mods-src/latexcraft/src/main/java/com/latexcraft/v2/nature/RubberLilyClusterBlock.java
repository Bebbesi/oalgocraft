package com.latexcraft.v2.nature;

import com.latexcraft.v2.flora.LatexFloraSoils;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.VegetationBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Glossy surface lily-pad cluster ({@code latexcraft:rubber_lily_cluster}) resting cleanly on
 * liquid latex/goo/water pools as well as damp Latex Basin shorelines and dimension soils.
 */
public class RubberLilyClusterBlock extends VegetationBlock {
    private static final VoxelShape SHAPE = Block.box(0.5, 0.0, 0.5, 15.5, 4.0, 15.5);

    public RubberLilyClusterBlock(BlockBehaviour.Properties properties) {
        super(properties);
    }

    @Override
    protected boolean mayPlaceOn(BlockState state, BlockGetter level, BlockPos pos) {
        FluidState belowFluid = level.getFluidState(pos);
        FluidState aboveFluid = level.getFluidState(pos.above());
        if (!aboveFluid.isEmpty()) {
            return false;
        }
        return LatexFloraSoils.isValidLotusSurface(state, belowFluid)
                || super.mayPlaceOn(state, level, pos)
                || LatexFloraSoils.isValidPlantingSoil(state);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return SHAPE;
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
