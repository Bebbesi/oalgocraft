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
 * Fire-resistant {@link BlockItem} for {@link RelicPedestalV5Block} displaying localized EN/IT lore
 * and reversible disassembly tooltips, with {@code obsidian_relic_pedestal} bound as its crafting
 * remainder for lossless crafting-grid unmounting.
 */
public class RelicPedestalV5BlockItem extends BlockItem {
    private final RelicPedestalV5Block.PedestalV5Variant variant;

    public RelicPedestalV5BlockItem(
            Block block,
            Properties properties,
            RelicPedestalV5Block.PedestalV5Variant variant
    ) {
        super(block, properties);
        this.variant = variant;
    }

    public RelicPedestalV5Block.PedestalV5Variant getVariant() {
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
        boolean isEmpress = this.variant == RelicPedestalV5Block.PedestalV5Variant.EMPRESS_DIADEM;
        ChatFormatting accent = isEmpress ? ChatFormatting.DARK_PURPLE : ChatFormatting.RED;
        String fallbackLore = isEmpress
                ? "Enshrines a radiant miniature of the Empress Obsidian Diadem over a violet-rose containment ring."
                : "Enshrines a glowing miniature of the Colossus Vulcan Heart locked inside hydraulic chrome clamps.";
        String fallbackUsage = isEmpress
                ? "Place to illuminate your gallery, sneak-right-click to reclaim the diadem, or disassemble in crafting."
                : "Place to illuminate your gallery, sneak-right-click to reclaim the heart, or disassemble in crafting.";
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
