package com.latexcraft.v2.relic;

import java.util.Objects;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;

/**
 * Endgame Netherite+ Sovereign Abyssal tool item ({@code pickaxe}, {@code axe}, {@code shovel},
 * {@code hoe}) using MC 26.4 native data-component tool properties with rich EN/IT hover tooltips.
 */
public class SovereignAbyssalToolItem extends Item {

    /** Tool archetype metadata & localization fallback keys. */
    public enum ToolKind {
        PICKAXE(
                SovereignToolsMath.PICKAXE_ID,
                "Tempered in volcanic latex and crowned with cyan crystal edges.",
                "Netherite+ tier — shatters vulcanized basalt and crystal veins rapidly."
        ),
        AXE(
                SovereignToolsMath.AXE_ID,
                "Forged from gilded obsidian and deep abyssal crystal.",
                "Netherite+ tier — cleaves hardened timber and shields effortlessly."
        ),
        SHOVEL(
                SovereignToolsMath.SHOVEL_ID,
                "Sculpted obsidian-crystal spade forged for deep dimension excavation.",
                "Netherite+ tier — carves glossy turf and basin mud at extreme speed."
        ),
        HOE(
                SovereignToolsMath.HOE_ID,
                "Balanced with violet crystal counterweights for rapid harvesting.",
                "Netherite+ tier — sweeps dimension flora and tilled soil with ease."
        );

        private final String itemId;
        private final String fallbackLore;
        private final String fallbackTrait;

        ToolKind(String itemId, String fallbackLore, String fallbackTrait) {
            this.itemId = itemId;
            this.fallbackLore = fallbackLore;
            this.fallbackTrait = fallbackTrait;
        }

        public String itemId() {
            return itemId;
        }

        public String loreKey() {
            return "tooltip.latexcraft." + itemId + ".lore";
        }

        public String traitKey() {
            return "tooltip.latexcraft." + itemId + ".trait";
        }

        public String fallbackLore() {
            return fallbackLore;
        }

        public String fallbackTrait() {
            return fallbackTrait;
        }
    }

    private final ToolKind toolKind;

    public SovereignAbyssalToolItem(ToolKind toolKind, Item.Properties properties) {
        super(properties);
        this.toolKind = Objects.requireNonNull(toolKind, "toolKind must not be null");
    }

    public ToolKind getToolKind() {
        return toolKind;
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
                toolKind.loreKey(),
                toolKind.fallbackLore()
        ).withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                toolKind.traitKey(),
                toolKind.fallbackTrait()
        ).withStyle(ChatFormatting.AQUA));
    }
}
