package com.latexcraft.v2.weapon.bolas;

import com.latexcraft.v2.ModSoundsV2;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;

/**
 * Chain Bolas ({@code latexcraft:chain_bolas}).
 *
 * <p>Right-click hurls a spinning three-weight chained rubber-steel bolas
 * ({@link ChainBolasProjectileEntity}) that plays {@link ModSoundsV2#BOLAS_THROW}, deals
 * {@code 5.0F} impact damage, inflicts {@code rubber_caged} ({@code 5s}), and slams a scaled
 * {@link RubberCageEntity} prison around the struck target.
 */
public class ChainBolasItem extends Item {

    public ChainBolasItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return properties
                .stacksTo(16)
                .rarity(Rarity.UNCOMMON);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            ItemStack projectileStack = stack.copyWithCount(1);
            ChainBolasProjectileEntity projectile =
                    new ChainBolasProjectileEntity(serverLevel, player, projectileStack);
            projectile.shootFromRotation(
                    player,
                    player.getXRot(),
                    player.getYRot(),
                    0.0f,
                    BolasCageMath.BOLAS_THROW_SPEED,
                    BolasCageMath.BOLAS_THROW_INACCURACY
            );
            serverLevel.addFreshEntity(projectile);

            serverLevel.playSound(
                    null,
                    player.getX(),
                    player.getY(),
                    player.getZ(),
                    ModSoundsV2.BOLAS_THROW.get(),
                    SoundSource.PLAYERS,
                    0.95f,
                    0.92f + serverLevel.getRandom().nextFloat() * 0.16f
            );

            player.awardStat(Stats.ITEM_USED.get(this));
            player.getCooldowns().addCooldown(stack, BolasCageMath.BOLAS_COOLDOWN_TICKS);
            if (!player.hasInfiniteMaterials()) {
                stack.shrink(1);
            }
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
                "tooltip.latexcraft.chain_bolas.desc",
                "Right-click to hurl spinning chained rubber-steel bolas"
        ).withStyle(ChatFormatting.GRAY));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.chain_bolas.cage",
                "On hit: 5.0 damage + 5s Vulcanized Rubber Prison Cage (attack cage to rescue)"
        ).withStyle(ChatFormatting.DARK_PURPLE));
    }
}
