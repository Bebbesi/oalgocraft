package com.latexcraft.item.armor;

import com.latexcraft.ModDataComponents;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.item.equipment.ArmorMaterial;
import net.minecraft.world.item.equipment.ArmorType;

/**
 * Shared base class for dyeable, glossy latex wearables.
 *
 * <p>Stores default {@link ModDataComponents#LATEX_COLOR} and {@link ModDataComponents#LATEX_GLOSS}
 * metadata and renders consistent color/gloss tooltips.
 */
public abstract class LatexWearableArmorItem extends Item {
    protected LatexWearableArmorItem(Properties properties) {
        super(properties);
    }

    /**
     * Copies all default attribute modifiers produced by {@link ArmorMaterial#createAttributes}
     * into a mutable builder so subclasses can append additional wearable attributes cleanly.
     */
    public static ItemAttributeModifiers.Builder copyMaterialAttributes(ArmorMaterial material, ArmorType type) {
        ItemAttributeModifiers base = material.createAttributes(type);
        ItemAttributeModifiers.Builder builder = ItemAttributeModifiers.builder();
        for (ItemAttributeModifiers.Entry entry : base.modifiers()) {
            builder.add(entry.attribute(), entry.modifier(), entry.slot(), entry.display());
        }
        return builder;
    }

    /**
     * Applies default glossy latex components ({@code LATEX_COLOR} and {@code LATEX_GLOSS}) to
     * {@link Properties}. Must be called during item registration once data components are bound.
     */
    public static Properties withLatexDefaults(Properties properties) {
        return properties
                .component(ModDataComponents.LATEX_COLOR.get(), ModDataComponents.DEFAULT_LATEX_COLOR)
                .component(ModDataComponents.LATEX_GLOSS.get(), ModDataComponents.DEFAULT_LATEX_GLOSS);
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
        int argb = WearableHelper.getEquippedColor(stack);
        int rgb = WearableHelper.extractRgb(argb);
        int glossPct = Math.round(WearableHelper.getEquippedGloss(stack) * 100.0f);
        if (argb != ModDataComponents.DEFAULT_LATEX_COLOR || flag.isAdvanced()) {
            tooltipAdder.accept(
                    Component.translatableWithFallback(
                                    "tooltip.latexcraft.latex_color",
                                    "Tint: #%s",
                                    String.format("%06X", rgb)
                            )
                            .withStyle(style -> style.withColor(rgb))
            );
        }
        tooltipAdder.accept(
                Component.translatableWithFallback(
                                "tooltip.latexcraft.latex_gloss",
                                "Gloss: %s%%",
                                glossPct
                        )
                        .withStyle(ChatFormatting.GRAY)
        );
    }
}
