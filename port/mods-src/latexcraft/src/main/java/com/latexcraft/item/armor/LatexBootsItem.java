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
import net.minecraft.world.item.equipment.ArmorType;

/**
 * Knee-high glossy latex boots.
 *
 * <p>Wearable in the vanilla boots slot OR optional Curios {@code feet} slot. Provides {@code -50%}
 * fall damage absorption, full goo trap immunity, and controlled water-slide sprint propulsion.
 */
public class LatexBootsItem extends LatexWearableArmorItem {
    public static final float FALL_DAMAGE_MULTIPLIER = 0.50f;
    public static final double WATER_MOVEMENT_BONUS = 0.45;
    public static final double WATER_SLIDE_ACCEL = 0.045;
    public static final double WATER_SLIDE_MAX_SPEED = 0.55;
    public static final double CURIO_ARMOR_BONUS = 2.0;

    public static final Identifier WATER_MOVEMENT_MODIFIER_ID = ModIds.id("latex_boots_water_movement");
    public static final Identifier CURIO_ARMOR_MODIFIER_ID = ModIds.id("latex_boots_curio_armor");

    public LatexBootsItem(Properties properties) {
        super(properties);
    }

    public static ItemAttributeModifiers createBootsAttributes() {
        return copyMaterialAttributes(ModArmorMaterials.LATEX, ArmorType.BOOTS)
                .add(
                        Attributes.WATER_MOVEMENT_EFFICIENCY,
                        new AttributeModifier(
                                WATER_MOVEMENT_MODIFIER_ID,
                                WATER_MOVEMENT_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.FEET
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
                                "tooltip.latexcraft.boots.perk",
                                "Goo trap immunity, -50% fall damage & water-slide sprint control"
                        )
                        .withStyle(ChatFormatting.AQUA)
        );
        super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
    }
}
