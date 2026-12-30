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
 * Fire-resistant {@link BlockItem} for {@link RelicPedestalV6Block} displaying localized EN/IT lore
 * and reversible disassembly tooltips, with {@code obsidian_relic_pedestal} bound as its crafting
 * remainder for lossless crafting-grid unmounting.
 */
public class RelicPedestalV6BlockItem extends BlockItem {
    private final RelicPedestalV6Block.PedestalV6Variant variant;

    public RelicPedestalV6BlockItem(
            Block block,
            Properties properties,
            RelicPedestalV6Block.PedestalV6Variant variant
    ) {
        super(block, properties);
        this.variant = variant;
    }

    public RelicPedestalV6Block.PedestalV6Variant getVariant() {
        return this.variant;
    }

    @Override
    public boolean isFoil(ItemStack stack) {
        return true;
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
        String key = this.variant.blockId();
        boolean isBehemoth = this.variant == RelicPedestalV6Block.PedestalV6Variant.BEHEMOTH_FANG;
        ChatFormatting accent = isBehemoth ? ChatFormatting.AQUA : ChatFormatting.LIGHT_PURPLE;
        String fallbackLore = isBehemoth
                ? "Enshrines a gleaming miniature of the Behemoth Abyssal Fang ringed in bioluminescent abyssal runes."
                : "Enshrines a hovering miniature of the Matriarch Prismatic Crown framed by orbiting amethyst prisms.";
        String fallbackUsage = isBehemoth
                ? "Place to illuminate your gallery, sneak-right-click to reclaim the fang, or disassemble in crafting."
                : "Place to illuminate your gallery, sneak-right-click to reclaim the crown, or disassemble in crafting.";
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft." + key + ".lore",
                fallbackLore
        ).withStyle(accent));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft." + key + ".usage",
                fallbackUsage
        ).withStyle(ChatFormatting.GRAY));
    }
}
