package com.oalgocraft.core.mixin;

import net.minecraft.core.BlockPos;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.BlockHitResult;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;

/**
 * The nephrite fountain of Spelunkery and the monster cake with a candle of Dungeon's Delight still implement
 * {@code use}, which the game no longer calls: the fountain filled no bottle and nobody could eat the cake.
 */
@Pseudo
@Mixin(
        targets = {
            "com.ordana.spelunkery.blocks.nephrite.NephriteFountainBlock",
            "net.yirmiri.dungeonsdelight.common.block.food.CandleMonsterCakeBlock"
        },
        remap = false)
abstract class LegacyUseMixin extends Block {
    LegacyUseMixin(Properties properties) {
        super(properties);
    }

    @Shadow(remap = false)
    public abstract InteractionResult use(
            BlockState state, Level level, BlockPos pos, Player player, InteractionHand hand, BlockHitResult hit);

    @Override
    protected InteractionResult useItemOn(
            ItemStack stack,
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            InteractionHand hand,
            BlockHitResult hit) {
        return this.use(state, level, pos, player, hand, hit);
    }
}
