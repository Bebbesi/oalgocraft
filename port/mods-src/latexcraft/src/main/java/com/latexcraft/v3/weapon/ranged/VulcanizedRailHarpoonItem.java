package com.latexcraft.v3.weapon.ranged;

import com.latexcraft.ModIds;
import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModSoundsV2;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.Vec3;

/**
 * Weapon 1: Vulcanized Rail Harpoon ({@code latexcraft:v3_vulcanized_rail_harpoon}).
 *
 * <p>High-velocity rubber-steel pneumatic rail harpoon launcher that ignores water drag, pierces up
 * to 3 underwater or land targets, coats foes in Black Goo, and forcefully reels pierced enemies
 * back toward the shooter.
 */
public final class VulcanizedRailHarpoonItem extends Item {

    private static final ResourceKey<Item> RUBBER_STEEL_NUGGET_KEY =
            ResourceKey.create(Registries.ITEM, ModIds.id(ModIds.RUBBER_STEEL_NUGGET));

    private static final DustParticleOptions AMBER_RAIL_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.HARPOON_COLOR_AMBER_RGB, 1.0F);

    public VulcanizedRailHarpoonItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.stacksTo(1)
                .durability(RangedWeaponsV3Math.HARPOON_DURABILITY)
                .enchantable(RangedWeaponsV3Math.HARPOON_ENCHANTABILITY)
                .rarity(Rarity.RARE);
        return RubberSteelMaterial.applyRubberSteelRepairable(properties);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            boolean infinite = player.hasInfiniteMaterials();
            ItemStack ammo = infinite ? ItemStack.EMPTY : findSpareAmmo(player);

            RailHarpoonProjectileEntity harpoon = new RailHarpoonProjectileEntity(serverLevel, player, stack.copy());
            harpoon.shootFromRotation(
                    player,
                    player.getXRot(),
                    player.getYRot(),
                    0.0F,
                    RangedWeaponsV3Math.HARPOON_SPEED,
                    RangedWeaponsV3Math.HARPOON_INACCURACY
            );
            serverLevel.addFreshEntity(harpoon);

            Vec3 look = player.getLookAngle();
            double mx = player.getX() + look.x * 0.65;
            double my = player.getEyeY() - 0.14 + look.y * 0.65;
            double mz = player.getZ() + look.z * 0.65;

            serverLevel.sendParticles(AMBER_RAIL_DUST, mx, my, mz, 7, 0.12, 0.12, 0.12, 0.04);
            if (RangedWeaponsV3Support.isSubmergedAquatic(serverLevel, player)) {
                serverLevel.sendParticles(ParticleTypes.BUBBLE_POP, mx, my, mz, 6, 0.18, 0.15, 0.18, 0.06);
            }

            serverLevel.playSound(
                    null,
                    player.getX(),
                    player.getEyeY(),
                    player.getZ(),
                    ModSoundsV2.ROPE_LAUNCH.get(),
                    SoundSource.PLAYERS,
                    0.88F,
                    0.82F + serverLevel.getRandom().nextFloat() * 0.12F
            );

            if (!infinite) {
                int wear = 2;
                if (!ammo.isEmpty()) {
                    ammo.shrink(1);
                    wear = 1;
                }
                stack.hurtAndBreak(wear, player, RangedWeaponsV3Support.slotForHand(hand));
            }

            player.getCooldowns().addCooldown(stack, RangedWeaponsV3Math.HARPOON_COOLDOWN_TICKS);
            player.awardStat(Stats.ITEM_USED.get(this));
            player.swing(hand, SwingAnimation.DEFAULT, true);
        }

        return InteractionResult.SUCCESS;
    }

    private static ItemStack findSpareAmmo(Player player) {
        ItemStack offhand = player.getOffhandItem();
        if (isHarpoonAmmo(offhand)) {
            return offhand;
        }
        Inventory inv = player.getInventory();
        int size = inv.getContainerSize();
        for (int i = 0; i < size; i++) {
            ItemStack candidate = inv.getItem(i);
            if (isHarpoonAmmo(candidate)) {
                return candidate;
            }
        }
        return ItemStack.EMPTY;
    }

    private static boolean isHarpoonAmmo(ItemStack stack) {
        return !stack.isEmpty() && stack.is(RUBBER_STEEL_NUGGET_KEY);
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
                "tooltip.latexcraft.v3_vulcanized_rail_harpoon.lore",
                "High-velocity pneumatic rubber-steel rail cannon engineered for land and trench hunting."
        ).withStyle(ChatFormatting.GOLD, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_vulcanized_rail_harpoon.ability",
                "Right-Click — Rail Harpoon (1.4s CD): Pierces up to 3 targets with zero water drag and reels enemies inward."
        ).withStyle(ChatFormatting.YELLOW));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_vulcanized_rail_harpoon.passive",
                "Deals +25% bonus aquatic damage in water or liquid latex; coats struck foes in Black Goo."
        ).withStyle(ChatFormatting.GRAY));
    }
}
