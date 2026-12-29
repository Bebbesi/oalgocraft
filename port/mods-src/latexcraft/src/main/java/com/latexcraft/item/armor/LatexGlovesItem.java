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
 * High-grip glossy opera-length latex gloves.
 *
 * <p>Wearable in the optional Curios {@code hands} slot (with automatic Curio-less fallback when
 * held in the offhand). Grants increased attack speed and mining speed / haste.
 */
public class LatexGlovesItem extends LatexWearableArmorItem {
    public static final int GLOVES_DURABILITY = 240;
    public static final double ATTACK_SPEED_BONUS = 0.15;
    public static final double MINING_SPEED_BONUS = 0.20;

    public static final Identifier ATTACK_SPEED_MODIFIER_ID = ModIds.id("latex_gloves_attack_speed");
    public static final Identifier MINING_SPEED_MODIFIER_ID = ModIds.id("latex_gloves_mining_speed");

    public LatexGlovesItem(Properties properties) {
        super(properties);
    }

    /**
     * Offhand Curio-less fallback attribute modifiers; Curios {@code hands} uses identical
     * modifier IDs so the two never stack twice.
     */
    public static ItemAttributeModifiers createOffhandAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                ATTACK_SPEED_MODIFIER_ID,
                                ATTACK_SPEED_BONUS,
                                AttributeModifier.Operation.ADD_MULTIPLIED_BASE
                        ),
                        EquipmentSlotGroup.OFFHAND
                )
                .add(
                        Attributes.BLOCK_BREAK_SPEED,
                        new AttributeModifier(
                                MINING_SPEED_MODIFIER_ID,
                                MINING_SPEED_BONUS,
                                AttributeModifier.Operation.ADD_MULTIPLIED_BASE
                        ),
                        EquipmentSlotGroup.OFFHAND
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
                                "tooltip.latexcraft.gloves.perk",
                                "Equip in Curios Hands slot or Offhand: +15% Attack Speed & Mining Haste"
                        )
                        .withStyle(ChatFormatting.YELLOW)
        );
        super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
    }
}
