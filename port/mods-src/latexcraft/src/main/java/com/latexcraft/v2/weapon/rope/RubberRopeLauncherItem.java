package com.latexcraft.v2.weapon.rope;

import com.latexcraft.ModIds;
import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModSoundsV2;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;

/**
 * Pneumatic Rubber Rope Launcher ({@code latexcraft:rubber_rope_launcher}).
 *
 * <p>Right-click fires a fast glossy-black {@link RubberRopeProjectileEntity} that deals impact
 * damage, inflicts {@code rubber_bound}, and drives a radial ring of 5 angled steel
 * {@link RubberStakeEntity} anchors around the target with taut stretched latex cords.
 */
public class RubberRopeLauncherItem extends Item {

    public static final ResourceKey<Item> GOO_BALL_KEY =
            ResourceKey.create(Registries.ITEM, ModIds.id(ModIds.LATEX_GOO_BALL));

    public RubberRopeLauncherItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.durability(RopeStakeMath.LAUNCHER_DURABILITY);
        properties.rarity(Rarity.UNCOMMON);
        properties.enchantable(12);
        return RubberSteelMaterial.applyRubberSteelRepairable(properties);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack launcher = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(launcher)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            boolean infinite = player.hasInfiniteMaterials();
            ItemStack ammo = infinite ? ItemStack.EMPTY : findAmmo(player);

            RubberRopeProjectileEntity projectile = new RubberRopeProjectileEntity(serverLevel, player);
            projectile.shootFromRotation(
                    player,
                    player.getXRot(),
                    player.getYRot(),
                    0.0f,
                    RopeStakeMath.PROJECTILE_SPEED,
                    RopeStakeMath.PROJECTILE_INACCURACY
            );
            serverLevel.addFreshEntity(projectile);

            serverLevel.playSound(
                    null,
                    player.getX(),
                    player.getY(),
                    player.getZ(),
                    ModSoundsV2.ROPE_LAUNCH.get(),
                    SoundSource.PLAYERS,
                    1.0f,
                    0.94f + serverLevel.getRandom().nextFloat() * 0.14f
            );

            if (!infinite) {
                int durabilityCost;
                if (!ammo.isEmpty()) {
                    ammo.shrink(1);
                    durabilityCost = 1;
                } else {
                    // Internal pressurized reserve fallback costs extra wear when out of spare ammo
                    durabilityCost = 2;
                }
                launcher.hurtAndBreak(
                        durabilityCost,
                        player,
                        hand == InteractionHand.MAIN_HAND ? EquipmentSlot.MAINHAND : EquipmentSlot.OFFHAND
                );
            }

            player.getCooldowns().addCooldown(launcher, RopeStakeMath.LAUNCHER_COOLDOWN_TICKS);
            player.awardStat(Stats.ITEM_USED.get(this));
        }

        return InteractionResult.SUCCESS;
    }

    private static ItemStack findAmmo(Player player) {
        ItemStack offhand = player.getOffhandItem();
        if (isAmmoStack(offhand)) {
            return offhand;
        }
        Inventory inventory = player.getInventory();
        int size = inventory.getContainerSize();
        for (int i = 0; i < size; i++) {
            ItemStack stack = inventory.getItem(i);
            if (isAmmoStack(stack)) {
                return stack;
            }
        }
        return ItemStack.EMPTY;
    }

    private static boolean isAmmoStack(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        return stack.is(GOO_BALL_KEY) || stack.is(Items.STRING);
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
                "tooltip.latexcraft.rubber_rope_launcher.use",
                "Right-click: Fires a high-tension glossy black rubber rope anchor"
        ).withStyle(ChatFormatting.GRAY));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.rubber_rope_launcher.stakes",
                "Pins targets with 5 steel ground stakes + taut latex cords (6.0 dmg, 6s bind)"
        ).withStyle(ChatFormatting.AQUA));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.rubber_rope_launcher.ammo",
                "Uses Latex Goo Ball or String (or 2x durability from internal drum)"
        ).withStyle(ChatFormatting.DARK_GRAY));
    }
}
