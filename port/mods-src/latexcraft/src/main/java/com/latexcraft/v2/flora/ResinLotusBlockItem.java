package com.latexcraft.v2.flora;

import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.context.UseOnContext;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;

/**
 * {@link BlockItem} for {@link ResinLotusBlock} enabling direct placement on top of liquid latex,
 * liquid goo, and water surfaces (matching vanilla lily-pad raycast behavior).
 */
public class ResinLotusBlockItem extends BlockItem {

    public ResinLotusBlockItem(Block block, Item.Properties properties) {
        super(block, properties);
    }

    @Override
    public InteractionResult useOn(UseOnContext context) {
        return InteractionResult.PASS;
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        BlockHitResult hit = getPlayerPOVHitResult(level, player, ClipContext.Fluid.SOURCE_ONLY);
        if (hit.getType() != HitResult.Type.BLOCK) {
            return InteractionResult.PASS;
        }
        BlockHitResult aboveHit = hit.withPosition(hit.getBlockPos().above());
        return super.useOn(new UseOnContext(player, hand, aboveHit));
    }
}
