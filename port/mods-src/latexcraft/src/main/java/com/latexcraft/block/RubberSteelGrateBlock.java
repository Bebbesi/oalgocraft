package com.latexcraft.block;

import com.latexcraft.v2.prison.ModPrisonBlocksV2;
import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.WaterloggedTransparentBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Blast-resistant cutout/translucent rubber-coated steel grating block with full 0..16 structural
 * support, waterlogging support, light-passing occlusion overrides, and metallic grate clank
 * feedback.
 */
public class RubberSteelGrateBlock extends WaterloggedTransparentBlock {
    public static final float HARDNESS = 5.0F;
    public static final float BLAST_RESISTANCE = 24.0F;
    private static final float GRATE_PITCH = 0.94F;

    public RubberSteelGrateBlock(Properties properties) {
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

    @Override
    public void setPlacedBy(
            Level level,
            BlockPos pos,
            BlockState state,
            @Nullable LivingEntity placer,
            ItemStack stack
    ) {
        super.setPlacedBy(level, pos, state, placer, stack);
        ModPrisonBlocksV2.playGrateClank(level, pos, 0.62F, GRATE_PITCH);
    }

    @Override
    public void stepOn(Level level, BlockPos pos, BlockState state, Entity entity) {
        super.stepOn(level, pos, state, entity);
        ModPrisonBlocksV2.playGrateStepClank(level, pos, entity, GRATE_PITCH);
    }

    @Override
    public void fallOn(Level level, BlockState state, BlockPos pos, Entity entity, double fallDistance) {
        super.fallOn(level, state, pos, entity, fallDistance);
        ModPrisonBlocksV2.playGrateFallClank(level, pos, fallDistance, GRATE_PITCH);
    }
}
