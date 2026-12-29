package com.latexcraft.item.weapon;

import com.latexcraft.ModDataComponents;
import com.latexcraft.ModIds;
import com.latexcraft.ModSounds;
import com.latexcraft.entity.LatexGooProjectileEntity;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.Level;

/**
 * Pressurized Goo Sprayer ({@code latexcraft:goo_sprayer}).
 *
 * <p>Consumes {@code latexcraft:latex_goo_ball} (free in Creative mode) and fires a pressurized
 * {@link LatexGooProjectileEntity} that snares entities and splatters temporary
 * {@code latex_goo_trap} puddles on block impact.
 */
public class LatexGooSprayerItem extends Item {
    public static final ResourceKey<Item> GOO_BALL_KEY =
            ResourceKey.create(Registries.ITEM, ModIds.id(ModIds.LATEX_GOO_BALL));

    public LatexGooSprayerItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.durability(WeaponMechanics.SPRAYER_DURABILITY);
        properties.enchantable(WeaponMechanics.SPRAYER_ENCHANTABILITY);
        return RubberSteelMaterial.applyRubberSteelRepairable(properties);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack sprayer = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(sprayer)) {
            return InteractionResult.PASS;
        }

        boolean infinite = player.hasInfiniteMaterials();
        ItemStack ammoStack = infinite ? ItemStack.EMPTY : findGooAmmo(player);
        if (!infinite && ammoStack.isEmpty()) {
            if (!level.isClientSide()) {
                level.playSound(
                        null,
                        player.getX(),
                        player.getY(),
                        player.getZ(),
                        SoundEvents.DISPENSER_FAIL,
                        SoundSource.PLAYERS,
                        0.7f,
                        1.2f
                );
            }
            return InteractionResult.FAIL;
        }

        if (level instanceof ServerLevel serverLevel) {
            ItemStack visualGlob = createVisualGooStack(ammoStack);
            LatexGooProjectileEntity projectile = new LatexGooProjectileEntity(serverLevel, player, visualGlob);
            Integer tint = sprayer.get(ModDataComponents.LATEX_COLOR.get());
            if (tint != null) {
                projectile.setGooColorArgb(ModDataComponents.normalizeArgb(tint));
            }

            float speed = WeaponMechanics.clampGooSprayerSpeed(WeaponMechanics.SPRAYER_DEFAULT_SPEED);
            float spread = WeaponMechanics.clampGooSprayerSpread(WeaponMechanics.SPRAYER_DEFAULT_SPREAD);
            projectile.shootFromRotation(player, player.getXRot(), player.getYRot(), 0.0f, speed, spread);
            serverLevel.addFreshEntity(projectile);

            serverLevel.playSound(
                    null,
                    player.getX(),
                    player.getY(),
                    player.getZ(),
                    ModSounds.GOO_SQUELCH.get(),
                    SoundSource.PLAYERS,
                    0.9f,
                    0.95f + serverLevel.getRandom().nextFloat() * 0.25f
            );

            if (!infinite) {
                ammoStack.shrink(1);
            }
            sprayer.hurtAndBreak(
                    1,
                    player,
                    hand == InteractionHand.MAIN_HAND ? EquipmentSlot.MAINHAND : EquipmentSlot.OFFHAND
            );
            player.getCooldowns().addCooldown(sprayer, WeaponMechanics.SPRAYER_COOLDOWN_TICKS);
        }

        return InteractionResult.SUCCESS;
    }

    private static ItemStack findGooAmmo(Player player) {
        ItemStack offhand = player.getOffhandItem();
        if (!offhand.isEmpty() && offhand.is(GOO_BALL_KEY)) {
            return offhand;
        }
        Inventory inventory = player.getInventory();
        int size = inventory.getContainerSize();
        for (int i = 0; i < size; i++) {
            ItemStack candidate = inventory.getItem(i);
            if (!candidate.isEmpty() && candidate.is(GOO_BALL_KEY)) {
                return candidate;
            }
        }
        return ItemStack.EMPTY;
    }

    private static ItemStack createVisualGooStack(ItemStack ammoStack) {
        if (!ammoStack.isEmpty()) {
            return ammoStack.copyWithCount(1);
        }
        Item gooBall = BuiltInRegistries.ITEM.getOptional(ModIds.id(ModIds.LATEX_GOO_BALL))
                .orElse(Items.SLIME_BALL);
        return new ItemStack(gooBall);
    }
}
