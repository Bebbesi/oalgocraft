package com.latexcraft.v2.relic;

import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.block.Block;

/**
 * Fire-resistant {@link BlockItem} for {@link RelicPedestalBlock} displaying rich localized EN/IT
 * lore and usage tooltips.
 *
 * <p>Mounted trophy pedestal items also register {@code obsidian_relic_pedestal} as their crafting
 * remainder so reversible 1-item disassembly in any crafting grid returns both the boss trophy and
 * the blank obsidian pedestal losslessly.
 */
public class RelicPedestalBlockItem extends BlockItem {
    private final RelicPedestalBlock.PedestalVariant variant;

    public RelicPedestalBlockItem(
            Block block,
            Properties properties,
            RelicPedestalBlock.PedestalVariant variant
    ) {
        super(block, properties);
        this.variant = variant;
    }

    public RelicPedestalBlock.PedestalVariant getVariant() {
        return this.variant;
    }

    @Override
    public boolean isFoil(ItemStack stack) {
        return this.variant.hasTrophy() || super.isFoil(stack);
    }

    @Override
    public void appendHoverText(
            ItemStack stack,
            TooltipContext context,
            TooltipDisplay tooltipDisplay,
            Consumer<Component> tooltipAdder,
            TooltipFlag flag
    ) {
        String key = this.variant.blockId();
        ChatFormatting accent = switch (this.variant) {
            case BLANK -> ChatFormatting.AQUA;
            case SOVEREIGN_CROWN -> ChatFormatting.DARK_PURPLE;
            case BROODMOTHER_HEART -> ChatFormatting.LIGHT_PURPLE;
            case ARCHITECT_CORE -> ChatFormatting.AQUA;
            case SERAPH_HALO -> ChatFormatting.RED;
        };
        tooltipAdder.accept(Component.translatable("tooltip.latexcraft." + key + ".lore").withStyle(accent));
        tooltipAdder.accept(
                Component.translatable("tooltip.latexcraft." + key + ".usage").withStyle(ChatFormatting.GRAY)
        );
    }
}
