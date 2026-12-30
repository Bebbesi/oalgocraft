package com.latexcraft.v2.nature;

import com.latexcraft.v2.flora.LatexFloraSoils;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.tags.BlockTags;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.VegetationBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Exotic surreal ground flora block thriving on all 13 Latex Dimension soils as well as vanilla
 * dirt, grass, and moss via {@link LatexFloraSoils#isValidPlantingSoil(BlockState)}.
 */
public class ExoticLatexPlantBlock extends VegetationBlock {
    private final VoxelShape shape;
    private final @Nullable DustParticleOptions ambientParticle;
    private final boolean allowLogs;

    public ExoticLatexPlantBlock(VoxelShape shape, int ambientRgb, BlockBehaviour.Properties properties) {
        this(shape, ambientRgb, false, properties);
    }

    public ExoticLatexPlantBlock(
            VoxelShape shape,
            int ambientRgb,
            boolean allowLogs,
            BlockBehaviour.Properties properties
    ) {
        super(properties);
        this.shape = shape;
        this.ambientParticle = ambientRgb > 0 ? new DustParticleOptions(ambientRgb, 0.58F) : null;
        this.allowLogs = allowLogs;
    }

    @Override
    protected boolean mayPlaceOn(BlockState state, BlockGetter level, BlockPos pos) {
        return super.mayPlaceOn(state, level, pos)
                || LatexFloraSoils.isValidPlantingSoil(state)
                || (this.allowLogs && state.is(BlockTags.LOGS));
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return this.shape;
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
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (this.ambientParticle != null && random.nextInt(15) == 0) {
            double x = pos.getX() + 0.25 + random.nextDouble() * 0.50;
            double y = pos.getY() + 0.28 + random.nextDouble() * 0.45;
            double z = pos.getZ() + 0.25 + random.nextDouble() * 0.50;
            level.addParticle(this.ambientParticle, x, y, z, 0.0, 0.014, 0.0);
        }
    }
}
