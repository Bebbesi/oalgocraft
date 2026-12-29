package com.latexcraft.item.armor;

import com.latexcraft.ModIds;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.item.equipment.ArmorType;

/**
 * Form-fitting dyeable glossy latex catsuit pieces ({@code latex_catsuit_chest} and
 * {@code latex_catsuit_leggings}).
 *
 * <p>Provides insulating lightning/shock resistance per piece, a paired agility speed & jump boost
 * when both chest and leggings are worn together, and a subtle sprint squeak sound cue on cooldown.
 */
public class LatexCatsuitItem extends LatexWearableArmorItem {
    public static final float LIGHTNING_REDUCTION_PER_PIECE = 0.35f;
    public static final double PAIR_MOVEMENT_SPEED_BONUS = 0.10;
    public static final double PAIR_JUMP_STRENGTH_BONUS = 0.04;
    public static final int SQUEAK_COOLDOWN_TICKS = 32;

    public static final Identifier PAIR_SPEED_MODIFIER_ID = ModIds.id("latex_catsuit_pair_speed");
    public static final Identifier PAIR_JUMP_MODIFIER_ID = ModIds.id("latex_catsuit_pair_jump");

    private final ArmorType armorType;

    public LatexCatsuitItem(ArmorType armorType, Properties properties) {
        super(properties);
        this.armorType = armorType;
    }

    public ArmorType getArmorType() {
        return armorType;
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
                                "tooltip.latexcraft.catsuit.perk",
                                "Insulates against lightning; wear chest + leggings for +10% agility"
                        )
                        .withStyle(ChatFormatting.LIGHT_PURPLE)
        );
        super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
    }
}
