package com.latexcraft.item.armor;

import com.latexcraft.ModIds;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.TooltipDisplay;

/**
 * Reinforced glossy latex strap harness with steel O-rings and D-rings.
 *
 * <p>Wearable in the vanilla chest armor slot OR the optional Curios {@code body} slot. Grants
 * knockback resistance and extra armor toughness, plus attachment synergy when worn alongside a
 * {@code latex_collar} or {@code reinforced_collar}.
 */
public class LatexHarnessItem extends LatexWearableArmorItem {
    public static final double HARNESS_ARMOR = 4.0;
    public static final double HARNESS_TOUGHNESS = 2.0;
    public static final double HARNESS_KNOCKBACK_RESISTANCE = 0.15;

    public static final double COLLAR_SYNERGY_KNOCKBACK_BONUS = 0.15;
    public static final double COLLAR_SYNERGY_TOUGHNESS_BONUS = 1.0;

    public static final Identifier ARMOR_MODIFIER_ID = ModIds.id("latex_harness_armor");
    public static final Identifier TOUGHNESS_MODIFIER_ID = ModIds.id("latex_harness_toughness");
    public static final Identifier KNOCKBACK_MODIFIER_ID = ModIds.id("latex_harness_knockback_resistance");
    public static final Identifier COLLAR_SYNERGY_KB_ID = ModIds.id("latex_harness_collar_synergy_kb");
    public static final Identifier COLLAR_SYNERGY_TOUGHNESS_ID = ModIds.id("latex_harness_collar_synergy_toughness");

    public LatexHarnessItem(Properties properties) {
        super(properties);
    }

    /**
     * Builds harness attributes using fixed mod-scoped modifier IDs shared with Curios {@code body}
     * integration so equipping in both chest and body slots never double-stacks.
     */
    public static ItemAttributeModifiers createHarnessAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ARMOR,
                        new AttributeModifier(ARMOR_MODIFIER_ID, HARNESS_ARMOR, AttributeModifier.Operation.ADD_VALUE),
                        EquipmentSlotGroup.CHEST
                )
                .add(
                        Attributes.ARMOR_TOUGHNESS,
                        new AttributeModifier(TOUGHNESS_MODIFIER_ID, HARNESS_TOUGHNESS, AttributeModifier.Operation.ADD_VALUE),
                        EquipmentSlotGroup.CHEST
                )
                .add(
                        Attributes.KNOCKBACK_RESISTANCE,
                        new AttributeModifier(
                                KNOCKBACK_MODIFIER_ID,
                                HARNESS_KNOCKBACK_RESISTANCE,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.CHEST
                )
                .build();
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
                Component.translatableWithFallback(
                                "tooltip.latexcraft.harness.perk",
                                "Wear in Chest or Curios Body slot; collar synergy adds stability"
                        )
                        .withStyle(ChatFormatting.AQUA)
        );
        super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
    }
}
