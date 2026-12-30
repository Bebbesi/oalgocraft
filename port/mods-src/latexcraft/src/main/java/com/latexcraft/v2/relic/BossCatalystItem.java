package com.latexcraft.v2.relic;

import com.latexcraft.v2.relic.SovereignSummonAltarBlock.BossSummonTarget;
import java.util.Objects;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;

/**
 * Fire-resistant {@link Item} representing one of the 6 craftable Boss Summoning Catalysts used on
 * {@link SovereignSummonAltarBlock} inside {@code latexcraft:latex_dimension}.
 */
public class BossCatalystItem extends Item {
    private final BossSummonTarget target;

    public BossCatalystItem(Properties properties, BossSummonTarget target) {
        super(properties);
        this.target = Objects.requireNonNull(target, "target must not be null");
    }

    public BossSummonTarget getTarget() {
        return this.target;
    }

    @Override
    public boolean isFoil(ItemStack stack) {
        return true;
    }

    @Override
    public void appendHoverText(
            ItemStack stack,
            TooltipContext context,
            TooltipDisplay tooltipDisplay,
            Consumer<Component> tooltipAdder,
            TooltipFlag flag
    ) {
        String id = this.target.catalystItemId();
        tooltipAdder.accept(
                Component.translatable("tooltip.latexcraft." + id + ".lore").withStyle(this.target.chatColor())
        );
        tooltipAdder.accept(
                Component.translatable("tooltip.latexcraft." + id + ".usage").withStyle(ChatFormatting.GRAY)
        );
    }
}
