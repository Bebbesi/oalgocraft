package com.latexcraft.item.armor;

import com.latexcraft.ModConfig;
import com.latexcraft.ModDataComponents;
import com.latexcraft.ModIds;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.item.equipment.ArmorType;
import net.minecraft.world.level.Level;

/**
 * Reinforced Rubber-Steel tactical respirator with higher armor, double filter capacity, and a
 * toggleable integrated Night Vision optic.
 *
 * <p>Sneak + Right-Click while holding the mask to toggle Night Vision mode on/off.
 */
public class TacticalGasMaskItem extends GasMaskItem {
    public static final double BONUS_VISOR_ARMOR = 0.0;
    public static final int FILTER_CAPACITY_MULTIPLIER = 2;
    public static final int NIGHT_VISION_DRAIN_INTERVAL_TICKS = 4;
    public static final Identifier VISOR_ARMOR_MODIFIER_ID = ModIds.id("tactical_gas_mask_visor_armor");

    public TacticalGasMaskItem(Properties properties) {
        super(properties);
    }

    /**
     * Builds attributes from {@link ModArmorMaterials#RUBBER_STEEL} helmet base (3 armor,
     * 2.5 toughness, 0.08 knockback resistance), strictly upgrading over standard {@code gas_mask}
     * without exceeding Diamond/Netherite helmet defense.
     */
    public static ItemAttributeModifiers createTacticalAttributes() {
        ItemAttributeModifiers.Builder builder =
                copyMaterialAttributes(ModArmorMaterials.RUBBER_STEEL, ArmorType.HELMET);
        if (BONUS_VISOR_ARMOR > 0.0) {
            builder.add(
                    Attributes.ARMOR,
                    new AttributeModifier(
                            VISOR_ARMOR_MODIFIER_ID,
                            BONUS_VISOR_ARMOR,
                            AttributeModifier.Operation.ADD_VALUE
                    ),
                    EquipmentSlotGroup.HEAD
            );
        }
        return builder.build();
    }

    @Override
    public int getMaxFilterCharge() {
        long scaled = (long) ModConfig.gasMaskFilterDurationTicks() * FILTER_CAPACITY_MULTIPLIER;
        return ModDataComponents.clampFilterCharge(
                (int) Math.min(Integer.MAX_VALUE, scaled),
                ModDataComponents.MAX_FILTER_CHARGE_STORAGE
        );
    }

    public static boolean isNightVisionEnabled(ItemStack stack) {
        if (stack == null || stack.isEmpty() || !(stack.getItem() instanceof TacticalGasMaskItem)) {
            return false;
        }
        return Boolean.TRUE.equals(stack.get(WearableRegistry.TACTICAL_NIGHT_VISION.get()));
    }

    public static void setNightVisionEnabled(ItemStack stack, boolean enabled) {
        if (stack == null || stack.isEmpty() || !(stack.getItem() instanceof TacticalGasMaskItem)) {
            return;
        }
        stack.set(WearableRegistry.TACTICAL_NIGHT_VISION.get(), enabled);
    }

    public static boolean toggleNightVision(ItemStack stack) {
        boolean next = !isNightVisionEnabled(stack);
        setNightVisionEnabled(stack, next);
        return next;
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.isShiftKeyDown()) {
            if (!level.isClientSide()) {
                boolean enabled = toggleNightVision(stack);
                level.playSound(
                        null,
                        player.getX(),
                        player.getY(),
                        player.getZ(),
                        SoundEvents.UI_BUTTON_CLICK.value(),
                        SoundSource.PLAYERS,
                        0.45f,
                        enabled ? 1.35f : 0.85f
                );
                player.sendOverlayMessage(
                        enabled
                                ? Component.translatableWithFallback(
                                        "tooltip.latexcraft.tactical_nv.enabled",
                                        "Tactical Night Vision: ON"
                                ).withStyle(ChatFormatting.GREEN)
                                : Component.translatableWithFallback(
                                        "tooltip.latexcraft.tactical_nv.disabled",
                                        "Tactical Night Vision: OFF"
                                ).withStyle(ChatFormatting.GRAY)
                );
            }
            return InteractionResult.SUCCESS;
        }
        return super.use(level, player, hand);
    }

    @Override
    public void appendHoverText(
            ItemStack stack,
            TooltipContext context,
            TooltipDisplay tooltipDisplay,
            Consumer<Component> tooltipAdder,
            TooltipFlag flag
    ) {
        boolean nvOn = isNightVisionEnabled(stack);
        tooltipAdder.accept(
                Component.translatableWithFallback(
                                "tooltip.latexcraft.tactical_nv.status",
                                "Night Vision: %s (Sneak+Use to toggle)",
                                nvOn ? "ON" : "OFF"
                        )
                        .withStyle(nvOn ? ChatFormatting.GREEN : ChatFormatting.GRAY)
        );
        super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
    }
}
