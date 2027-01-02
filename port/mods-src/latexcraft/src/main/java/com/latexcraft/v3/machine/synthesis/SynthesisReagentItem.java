package com.latexcraft.v3.machine.synthesis;

import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;

/**
 * Specialty reagent, conduit core, weapon blank, and condensed pearl item produced by or used in
 * the Wave 1 V3 Synthesis Machines.
 */
public class SynthesisReagentItem extends Item {
    private final String tooltipKey;
    private final String fallbackTooltip;
    private final ChatFormatting accentColor;

    public SynthesisReagentItem(
            Item.Properties properties,
            String tooltipKey,
            String fallbackTooltip,
            ChatFormatting accentColor
    ) {
        super(properties);
        this.tooltipKey = tooltipKey;
        this.fallbackTooltip = fallbackTooltip;
        this.accentColor = accentColor;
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
        tooltipAdder.accept(
                Component.translatableWithFallback(tooltipKey, fallbackTooltip).withStyle(accentColor)
        );
    }
}
