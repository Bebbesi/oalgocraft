package com.latexcraft.v3.boss.kraken;

import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;

/**
 * Boss Core Relic Drop ({@code latexcraft:v3_kraken_abyssal_pearl}) harvested from the Abyssal
 * Bioluminescent Kraken-Empress.
 *
 * <p>Right-clicking channels the Empress's deep-trench bioluminescence (20s cooldown) to grant
 * Water Breathing, Dolphin's Grace, and Night Vision for 30 seconds without consuming the pearl.
 */
public final class KrakenAbyssalPearlItem extends Item {

    public static final int BLESSING_COOLDOWN_TICKS = 400;
    public static final int BLESSING_DURATION_TICKS = 600;

    private static final DustParticleOptions PEARL_CYAN = new DustParticleOptions(0x26F6FF, 0.95F);
    private static final DustParticleOptions PEARL_VIOLET = new DustParticleOptions(0xC258FF, 0.90F);

    public KrakenAbyssalPearlItem(Properties properties) {
        super(properties);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }
        if (level instanceof ServerLevel serverLevel) {
            player.addEffect(new MobEffectInstance(MobEffects.WATER_BREATHING, BLESSING_DURATION_TICKS, 0, false, true, true));
            player.addEffect(new MobEffectInstance(MobEffects.DOLPHINS_GRACE, BLESSING_DURATION_TICKS, 0, false, true, true));
            player.addEffect(new MobEffectInstance(MobEffects.NIGHT_VISION, BLESSING_DURATION_TICKS, 0, false, true, true));
            player.getCooldowns().addCooldown(stack, BLESSING_COOLDOWN_TICKS);

            serverLevel.playSound(
                    null,
                    player.getX(),
                    player.getY() + 1.0,
                    player.getZ(),
                    ModKrakenBossV3.SOUND_ORB.get(),
                    SoundSource.PLAYERS,
                    0.72F,
                    1.22F
            );
            serverLevel.sendParticles(PEARL_CYAN, player.getX(), player.getY() + 1.1, player.getZ(), 8, 0.55, 0.55, 0.55, 0.06);
            serverLevel.sendParticles(PEARL_VIOLET, player.getX(), player.getY() + 1.1, player.getZ(), 6, 0.45, 0.45, 0.45, 0.05);
            serverLevel.sendParticles(ParticleTypes.GLOW, player.getX(), player.getY() + 1.1, player.getZ(), 6, 0.45, 0.45, 0.45, 0.04);
            player.sendOverlayMessage(
                    Component.translatable("message.latexcraft.v3_kraken_abyssal_pearl.blessing")
                            .withStyle(ChatFormatting.AQUA)
            );
        }
        return InteractionResult.SUCCESS;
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
                Component.translatable("tooltip.latexcraft.v3_kraken_abyssal_pearl.lore")
                        .withStyle(ChatFormatting.AQUA)
        );
        tooltipAdder.accept(
                Component.translatable("tooltip.latexcraft.v3_kraken_abyssal_pearl.usage")
                        .withStyle(ChatFormatting.GRAY)
        );
    }
}
