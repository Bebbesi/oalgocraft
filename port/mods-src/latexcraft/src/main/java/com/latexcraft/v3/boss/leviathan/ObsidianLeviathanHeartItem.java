package com.latexcraft.v3.boss.leviathan;

import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;

/**
 * Boss Trophy / Core Drop ({@code latexcraft:v3_obsidian_leviathan_heart}) harvested upon
 * defeating <b>The Obsidian Latex Leviathan</b>.
 *
 * <p>Fireproof volcanic obsidian-latex heart pulsing with pressurized crimson magma; used to forge
 * the Leviathan's endgame signature weapon ({@code v3_leviathan_magma_cleaver}).
 */
public class ObsidianLeviathanHeartItem extends Item {

    public ObsidianLeviathanHeartItem(Item.Properties properties) {
        super(properties);
    }

    @Override
    public boolean isFoil(ItemStack stack) {
        return true;
    }

    @Override
    public void appendHoverText(
            ItemStack stack,
            Item.TooltipContext context,
            TooltipDisplay tooltipDisplay,
            Consumer<Component> tooltipAdder,
            TooltipFlag flag
    ) {
        tooltipAdder.accept(
                Component.translatable("tooltip.latexcraft.v3_obsidian_leviathan_heart.lore")
                        .withStyle(ChatFormatting.DARK_RED)
        );
        tooltipAdder.accept(
                Component.translatable("tooltip.latexcraft.v3_obsidian_leviathan_heart.forge")
                        .withStyle(ChatFormatting.GOLD)
        );
    }
}
