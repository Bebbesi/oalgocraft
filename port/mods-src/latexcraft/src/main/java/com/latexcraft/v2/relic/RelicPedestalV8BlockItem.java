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
 * Fire-resistant {@link BlockItem} for {@link RelicPedestalV8Block} displaying localized EN/IT lore
 * and reversible disassembly tooltips, with {@code obsidian_relic_pedestal} bound as its crafting
 * remainder for lossless crafting-grid unmounting.
 */
public class RelicPedestalV8BlockItem extends BlockItem {
    private final RelicPedestalV8Block.PedestalV8Variant variant;

    public RelicPedestalV8BlockItem(
            Block block,
            Properties properties,
            RelicPedestalV8Block.PedestalV8Variant variant
    ) {
        super(block, properties);
        this.variant = variant;
    }

    public RelicPedestalV8Block.PedestalV8Variant getVariant() {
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
        boolean isArchon = this.variant == RelicPedestalV8Block.PedestalV8Variant.ARCHON_HALO;
        ChatFormatting accent = isArchon ? ChatFormatting.GOLD : ChatFormatting.LIGHT_PURPLE;
        String fallbackLore = isArchon
                ? "Enshrines a levitating eclipse halo miniature flanked by twin obsidian-gold crescent arcs."
                : "Enshrines a tri-spired velvet hydra crown cradling a bioluminescent abyssal jewel.";
        String fallbackUsage = isArchon
                ? "Place to illuminate your gallery, sneak-right-click to reclaim the halo, or disassemble in crafting."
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
