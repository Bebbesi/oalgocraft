package com.latexcraft.v3.weapon.tactical;

import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModSoundsV2;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.HolderSet;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.item.enchantment.Repairable;
import net.minecraft.world.level.Level;

/**
 * High-Mobility Elastomer Grappling Hook ({@code latexcraft:v3_elastomer_grappling_hook}).
 *
 * <p>Fires an elastic rubber tether ({@link ElastomerGrappleHookEntity}) up to {@code 44} blocks
 * across spire chasms and tall cavern vaults, smoothly pulling the user toward the anchor with
 * fall-damage cushioning on landing (and mid-swing release on second Right-Click or Sneak).
 */
public final class ElastomerGrapplingHookItem extends Item {

    public ElastomerGrapplingHookItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return properties
                .durability(TacticalGearMath.GRAPPLE_HOOK_DURABILITY)
                .rarity(Rarity.RARE)
                .enchantable(12)
                .fireResistant()
                .delayedComponent(DataComponents.REPAIRABLE, registries -> {
                    var itemLookup = registries.lookupOrThrow(Registries.ITEM);
                    return itemLookup.get(TacticalGearIds.ELASTIUM_INGOT_KEY)
                            .<Repairable>map(holder -> new Repairable(HolderSet.direct(holder)))
                            .or(() -> itemLookup.get(TacticalGearIds.RUBBER_STEEL_INGOT_KEY)
                                    .map(holder -> new Repairable(HolderSet.direct(holder))))
                            .orElseGet(() -> new Repairable(itemLookup.getOrThrow(RubberSteelMaterial.REPAIR_ITEMS_TAG)));
                });
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            // If an active hook is already deployed, retract/release it cleanly with vault boost
            ElastomerGrappleHookEntity active = TacticalGearEventsV3.findActiveHook(serverLevel, player.getUUID());
            if (active != null && !active.isRemoved()) {
                active.releaseWithVault(player, true);
                player.getCooldowns().addCooldown(stack, TacticalGearMath.GRAPPLE_RELEASE_COOLDOWN_TICKS);
                return InteractionResult.SUCCESS;
            }

            // Fire a new high-velocity elastomer grappling hook
            ElastomerGrappleHookEntity hook = new ElastomerGrappleHookEntity(serverLevel, player);
            hook.shootFromRotation(
                    player,
                    player.getXRot(),
                    player.getYRot(),
                    0.0F,
                    TacticalGearMath.GRAPPLE_LAUNCH_SPEED,
                    TacticalGearMath.GRAPPLE_LAUNCH_INACCURACY
            );
            serverLevel.addFreshEntity(hook);
            TacticalGearEventsV3.registerActiveHook(player.getUUID(), hook.getId());
            TacticalGearEventsV3.grantGrappleCushion(player);

            serverLevel.playSound(
                    null,
                    player.getX(),
                    player.getY(),
                    player.getZ(),
                    ModSoundsV2.ROPE_LAUNCH.get(),
                    SoundSource.PLAYERS,
                    0.72F,
                    1.08F + serverLevel.getRandom().nextFloat() * 0.14F
            );

            if (!player.hasInfiniteMaterials()) {
                stack.hurtAndBreak(
                        1,
                        player,
                        hand == InteractionHand.MAIN_HAND ? EquipmentSlot.MAINHAND : EquipmentSlot.OFFHAND
                );
            }
            player.getCooldowns().addCooldown(stack, TacticalGearMath.GRAPPLE_FIRE_COOLDOWN_TICKS);
            player.awardStat(Stats.ITEM_USED.get(this));
        }

        return InteractionResult.SUCCESS;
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
                "tooltip.latexcraft.v3_elastomer_grappling_hook.use",
                "Right-click: Fires an elastic rubber tether (44m range); right-click/sneak to vault-release."
        ).withStyle(ChatFormatting.AQUA));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_elastomer_grappling_hook.cushion",
                "Elastic Fall Cushioning: Negates falls up to 24 blocks after grappling (heavy reduction beyond)."
        ).withStyle(ChatFormatting.GRAY));
    }
}
