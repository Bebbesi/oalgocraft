package com.latexcraft.leash;

import com.latexcraft.ModConfig;
import com.latexcraft.ModDataComponents;
import net.minecraft.ChatFormatting;
import net.minecraft.core.component.DataComponents;
import net.minecraft.network.chat.Component;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.DyedItemColor;
import net.minecraft.world.item.component.TooltipDisplay;

import java.util.Locale;
import java.util.function.Consumer;

/**
 * Glossy latex collar wearable ({@code latex_collar} and {@code reinforced_collar}).
 * <p>
 * Can be equipped in the optional Curios {@code necklace} slot, or worn in the vanilla head/helmet
 * slot or held in offhand as a Curios-free fallback. Supports {@link ModDataComponents#LATEX_COLOR}
 * tinting and 3D steel D-ring rendering via {@code lc-fbx-engine}.
 */
public class LatexCollarItem extends Item {

    public static final int STANDARD_DURABILITY = 256;
    public static final int REINFORCED_DURABILITY = 1024;

    private final boolean reinforced;

    public LatexCollarItem(Properties properties, boolean reinforced) {
        super(properties);
        this.reinforced = reinforced;
    }

    public boolean isReinforced() {
        return reinforced;
    }

    /**
     * Returns the configured elastic slack length granted by this collar variant.
     */
    public double getMaxLeashLength() {
        double configured = reinforced ? ModConfig.leashReinforcedLength() : ModConfig.leashDefaultLength();
        return LeashPhysics.clampMaxLength(configured);
    }

    /**
     * Resolves the ARGB color tint of a collar stack, falling back to vanilla dye or default obsidian.
     */
    public static int getCollarColor(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return ModDataComponents.DEFAULT_LATEX_COLOR;
        }
        Integer custom = stack.get(ModDataComponents.LATEX_COLOR.get());
        if (custom != null) {
            return ModDataComponents.normalizeArgb(custom);
        }
        DyedItemColor dyed = stack.get(DataComponents.DYED_COLOR);
        if (dyed != null) {
            return ModDataComponents.normalizeArgb(dyed.rgb());
        }
        return ModDataComponents.DEFAULT_LATEX_COLOR;
    }

    public static float getCollarGloss(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return ModDataComponents.DEFAULT_LATEX_GLOSS;
        }
        Float gloss = stack.get(ModDataComponents.LATEX_GLOSS.get());
        return gloss != null ? ModDataComponents.clampGloss(gloss) : ModDataComponents.DEFAULT_LATEX_GLOSS;
    }

    /**
     * Finds the first collar equipped by {@code entity} across Curios ({@code necklace} / any slot),
     * vanilla {@link EquipmentSlot#HEAD}, or offhand fallback.
     */
    public static ItemStack findWornCollar(LivingEntity entity) {
        if (entity == null) {
            return ItemStack.EMPTY;
        }
        ItemStack curio = CollarCuriosBridge.findEquippedCollar(entity);
        if (!curio.isEmpty() && curio.getItem() instanceof LatexCollarItem) {
            return curio;
        }
        ItemStack head = entity.getItemBySlot(EquipmentSlot.HEAD);
        if (!head.isEmpty() && head.getItem() instanceof LatexCollarItem) {
            return head;
        }
        ItemStack offhand = entity.getOffhandItem();
        if (!offhand.isEmpty() && offhand.getItem() instanceof LatexCollarItem) {
            return offhand;
        }
        return ItemStack.EMPTY;
    }

    public static boolean hasCollar(LivingEntity entity) {
        return !findWornCollar(entity).isEmpty();
    }

    public static boolean isReinforcedCollar(LivingEntity entity) {
        ItemStack stack = findWornCollar(entity);
        return stack.getItem() instanceof LatexCollarItem collar && collar.isReinforced();
    }

    public static int getWornCollarColor(LivingEntity entity) {
        return getCollarColor(findWornCollar(entity));
    }

    public static double resolveMaxLeashLength(LivingEntity entity) {
        ItemStack stack = findWornCollar(entity);
        if (stack.getItem() instanceof LatexCollarItem collar) {
            return collar.getMaxLeashLength();
        }
        return LeashPhysics.clampMaxLength(ModConfig.leashDefaultLength());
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
        String rangeText = String.format(Locale.ROOT, "%.1f", getMaxLeashLength());
        if (reinforced) {
            tooltipAdder.accept(Component.translatableWithFallback(
                    "tooltip.latexcraft.reinforced_collar.range",
                    "Reinforced D-ring: %s-block elastic tug range & anti-break durability",
                    rangeText
            ).withStyle(ChatFormatting.AQUA));
        } else {
            tooltipAdder.accept(Component.translatableWithFallback(
                    "tooltip.latexcraft.latex_collar.range",
                    "Glossy latex collar with steel D-ring (%s-block range)",
                    rangeText
            ).withStyle(ChatFormatting.GRAY));
        }
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.collar.slots",
                "Equip in Curios Necklace, Head slot, or Offhand"
        ).withStyle(ChatFormatting.DARK_GRAY));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.collar.safety",
                "Opt-in only: /latexcraft leash allow | Shift+K always breaks free"
        ).withStyle(ChatFormatting.GREEN));
    }
}
