package com.latexcraft.v3.boss.seraph;

import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;

/**
 * Guaranteed Boss #5 Core / Trophy drop ({@code latexcraft:v3_seraph_prism_crown}) claimed from the
 * Prismatic Resin Seraph. Fire-resistant, Epic rarity, foil-glinting celestial prism crown that
 * grants a Prismatic Resonance Fanfare on right-click (60s cooldown).
 */
public final class SeraphPrismCrownItem extends Item {

    public static final int FANFARE_COOLDOWN_TICKS = 1_200;

    private static final DustParticleOptions VIOLET_DUST =
            new DustParticleOptions(PrismaticSeraphMath.PRISM_VIOLET_RGB, 1.25F);
    private static final DustParticleOptions CYAN_DUST =
            new DustParticleOptions(PrismaticSeraphMath.PRISM_CYAN_RGB, 1.15F);

    public SeraphPrismCrownItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return properties
                .stacksTo(1)
                .rarity(Rarity.EPIC)
                .fireResistant();
    }

    @Override
    public boolean isFoil(ItemStack stack) {
        return true;
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }
        if (level instanceof ServerLevel serverLevel) {
            player.addEffect(new MobEffectInstance(MobEffects.SLOW_FALLING, 1_200, 0, false, true, true));
            player.addEffect(new MobEffectInstance(MobEffects.SPEED, 900, 1, false, true, true));
            player.addEffect(new MobEffectInstance(MobEffects.NIGHT_VISION, 900, 0, false, true, true));
            player.addEffect(new MobEffectInstance(MobEffects.RESISTANCE, 600, 1, false, true, true));
            player.addEffect(new MobEffectInstance(MobEffects.ABSORPTION, 600, 2, false, true, true));

            serverLevel.playSound(
                    null,
                    player.getX(),
                    player.getY(),
                    player.getZ(),
                    ModPrismaticSeraphBossV3.SOUND_PHASE_SHIFT.get(),
                    SoundSource.PLAYERS,
                    LatexSoundThrottle.clampBossVolume(0.76F),
                    1.22F
            );

            if (serverLevel.hasNearbyAlivePlayer(player.getX(), player.getY(), player.getZ(), 64.0)) {
                double baseY = player.getY() + 1.15;
                for (int i = 0; i < 16; i++) {
                    double ang = (Math.PI * 2.0 * i) / 16.0;
                    double px = player.getX() + Math.cos(ang) * 1.4;
                    double pz = player.getZ() + Math.sin(ang) * 1.4;
                    serverLevel.sendParticles(
                            (i & 1) == 0 ? VIOLET_DUST : CYAN_DUST,
                            px, baseY + Math.sin(ang * 2.0) * 0.25, pz,
                            2, 0.06, 0.08, 0.06, 0.02
                    );
                    if ((i % 4) == 0) {
                        serverLevel.sendParticles(ParticleTypes.END_ROD, px, baseY + 0.4, pz, 1, 0.06, 0.12, 0.06, 0.03);
                    }
                }
            }

            player.sendOverlayMessage(Component.translatableWithFallback(
                    "message.latexcraft.v3_seraph_prism_crown.fanfare",
                    "The Seraph Prism Crown refracts celestial grace around you!"
            ).withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.BOLD));

            player.awardStat(Stats.ITEM_USED.get(this));
            player.getCooldowns().addCooldown(stack, FANFARE_COOLDOWN_TICKS);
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
                "tooltip.latexcraft.v3_seraph_prism_crown.lore",
                "Crystalline boss core claimed from the Prismatic Resin Seraph of the Prismatic Spire Sanctum."
        ).withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_seraph_prism_crown.buff",
                "Resonance Buff: Slow Falling (60s), Speed II & Night Vision (45s), Resistance II & Absorption III (30s)."
        ).withStyle(ChatFormatting.AQUA));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_seraph_prism_crown.use",
                "Right-click to invoke the prismatic resonance fanfare (60s cooldown)."
        ).withStyle(ChatFormatting.GRAY));
    }
}
