package com.latexcraft.item.armor;

import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.item.equipment.ArmorType;

/**
 * Heavy industrial Rubber-Steel composite armor set ({@code rubber_steel_helmet},
 * {@code rubber_steel_chestplate}, {@code rubber_steel_leggings}, {@code rubber_steel_boots}).
 *
 * <p>Provides high protection between Diamond and Netherite, strong knockback resistance &
 * toughness, electrical insulation per piece, elastic melee knockback rebound (2+ pieces), and
 * full goo trap immunity on the boots.
 */
public class RubberSteelArmorItem extends Item {
    public static final float ELECTRICITY_REDUCTION_PER_PIECE = 0.20f;
    public static final int REBOUND_MIN_PIECES = 2;
    public static final int REBOUND_COOLDOWN_TICKS = 15;

    private final ArmorType armorType;

    public RubberSteelArmorItem(ArmorType armorType, Properties properties) {
        super(properties);
        this.armorType = armorType;
    }

    public ArmorType getArmorType() {
        return armorType;
    }

    /**
     * Computes incoming lightning/shock damage multiplier based on equipped Rubber-Steel piece
     * count ({@code 0..4}).
     */
    public static float computeElectricityDamageMultiplier(int pieces) {
        return WearableLogic.computeRubberSteelElectricityMultiplier(pieces);
    }

    /**
     * Computes elastic attacker knockback rebound velocity scalar when struck in melee.
     * Requires at least {@link #REBOUND_MIN_PIECES} equipped pieces.
     */
    public static double computeReboundStrength(int pieces) {
        return WearableLogic.computeRubberSteelReboundStrength(pieces);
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
        tooltipAdder.accept(
                Component.translatableWithFallback(
                                "tooltip.latexcraft.rubber_steel.perk",
                                "Electricity insulation (-20%/pc) & melee knockback rebound (2+ pcs)"
                        )
                        .withStyle(ChatFormatting.AQUA)
        );
        if (armorType == ArmorType.BOOTS) {
            tooltipAdder.accept(
                    Component.translatableWithFallback(
                                    "tooltip.latexcraft.rubber_steel.boots_goo",
                                    "Grants full immunity to latex goo traps"
                            )
                            .withStyle(ChatFormatting.GREEN)
            );
        }
    }
}
