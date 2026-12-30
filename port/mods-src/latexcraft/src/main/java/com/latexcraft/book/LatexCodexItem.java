package com.latexcraft.book;

import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.stats.Stats;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;

/**
 * The Latex Codex ({@code latexcraft:latex_codex}) — illustrated interactive double-page guidebook.
 */
public class LatexCodexItem extends Item {

    public LatexCodexItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return properties
                .stacksTo(1)
                .rarity(Rarity.RARE);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        if (level.isClientSide()) {
            LatexCodexOpener.open();
        } else {
            player.awardStat(Stats.ITEM_USED.get(this));
        }
        return InteractionResult.SUCCESS;
    }

    @Override
    @SuppressWarnings("deprecation")
    public void appendHoverText(
            ItemStack stack,
            TooltipContext context,
            TooltipDisplay tooltipDisplay,
            Consumer<Component> tooltipAdder,
            TooltipFlag flag
    ) {
        super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.latex_codex.desc",
                "Centennial guide to LatexCraft crafting, 3D FBX outfits, 8 sovereign bosses, 6 weapons & charms, alchemy, paintings, and 100 landmarks."
        ).withStyle(ChatFormatting.GRAY));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.latex_codex.hint",
                "Right-click to open  |  18 Chapters · 96 Pages · 20 Live Recipes"
        ).withStyle(ChatFormatting.LIGHT_PURPLE));
    }
}
