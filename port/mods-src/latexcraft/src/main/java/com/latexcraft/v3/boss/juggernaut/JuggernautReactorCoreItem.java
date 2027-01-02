package com.latexcraft.v3.boss.juggernaut;

import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;

/**
 * Epic fire-resistant boss core drop ({@code latexcraft:v3_juggernaut_reactor_core}) guaranteed
 * upon defeating the Ferro-Polymer Juggernaut inside the Titan Foundry Citadel Arena.
 */
public final class JuggernautReactorCoreItem extends Item {

    public JuggernautReactorCoreItem(Item.Properties properties) {
        super(properties);
    }

    @Override
    public void appendHoverText(
            ItemStack stack,
            TooltipContext context,
            TooltipDisplay tooltipDisplay,
            Consumer<Component> tooltipAdder,
            TooltipFlag flag
    ) {
        tooltipAdder.accept(
                Component.translatable("tooltip.latexcraft.v3_juggernaut_reactor_core.lore")
                        .withStyle(ChatFormatting.GOLD)
        );
        tooltipAdder.accept(
                Component.translatable("tooltip.latexcraft.v3_juggernaut_reactor_core.usage")
                        .withStyle(ChatFormatting.GRAY)
        );
    }
}
