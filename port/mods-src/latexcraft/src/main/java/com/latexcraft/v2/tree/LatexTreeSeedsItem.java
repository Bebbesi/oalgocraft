package com.latexcraft.v2.tree;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.context.UseOnContext;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Boss-exclusive seed pod dropped by the {@code latex_leviathan} ({@code latexcraft:latex_tree_seeds}).
 *
 * <p>Right-clicking on dirt, grass, or Latex Dimension {@code dim_rubber_grass} /
 * {@code latex_basin_mud} plants a {@link LatexTreeSaplingBlock}.
 */
public class LatexTreeSeedsItem extends Item {
    public LatexTreeSeedsItem(Item.Properties properties) {
        super(properties);
    }

    @Override
    public InteractionResult useOn(UseOnContext context) {
        if (context.getClickedFace() != Direction.UP) {
            return InteractionResult.PASS;
        }

        Level level = context.getLevel();
        BlockPos soilPos = context.getClickedPos();
        BlockState soilState = level.getBlockState(soilPos);
        if (!LatexTreeConstants.isValidPlantingSoil(soilState)) {
            return InteractionResult.PASS;
        }

        BlockPos plantPos = soilPos.above();
        BlockState targetState = level.getBlockState(plantPos);
        if (!targetState.isAir() && !targetState.canBeReplaced()) {
            return InteractionResult.PASS;
        }

        BlockState saplingState = ModLatexTreeV2.LATEX_TREE_SAPLING.get().defaultBlockState();
        if (!saplingState.canSurvive(level, plantPos)) {
            return InteractionResult.PASS;
        }

        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }

        level.setBlock(plantPos, saplingState, Block.UPDATE_ALL);
        level.playSound(
                null,
                plantPos,
                SoundEvents.CROP_PLANTED,
                SoundSource.BLOCKS,
                1.0f,
                0.95f
        );

        Player player = context.getPlayer();
        ItemStack stack = context.getItemInHand();
        if (player == null || !player.getAbilities().instabuild) {
            stack.shrink(1);
        }
        return InteractionResult.SUCCESS_SERVER;
    }
}
