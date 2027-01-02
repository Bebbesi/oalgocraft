package com.latexcraft.v3.boss.inquisitor;

import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.particles.DustParticleOptions;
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
 * Guaranteed Boss Relic / Core Drop ({@code latexcraft:v3_inquisitor_seal_relic}) from
 * Giant Boss #2: Arch-Zealot High Inquisitor of Latex.
 *
 * <p>Epic fire-resistant cathedral ward seal that grants a brief Sanctum Aegis blessing
 * (Resistance II, Fire Resistance, Absorption I) on right-click with a 25-second cooldown.
 */
public class InquisitorSealRelicItem extends Item {

    public static final int COOLDOWN_TICKS = 500;

    private static final DustParticleOptions CRIMSON_SEAL_DUST =
            new DustParticleOptions(ArchInquisitorBossMath.CRIMSON_SEAL_RGB, 1.15F);
    private static final DustParticleOptions GOLD_SEAL_DUST =
            new DustParticleOptions(ArchInquisitorBossMath.LITURGICAL_GOLD_RGB, 1.05F);

    public InquisitorSealRelicItem(Properties properties) {
        super(properties);
    }

    public static Properties applyProperties(Properties properties) {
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
            player.addEffect(new MobEffectInstance(MobEffects.RESISTANCE, 160, 1));
            player.addEffect(new MobEffectInstance(MobEffects.FIRE_RESISTANCE, 300, 0));
            player.addEffect(new MobEffectInstance(MobEffects.ABSORPTION, 300, 1));

            float vol = LatexSoundThrottle.clampBossVolume(0.82F);
            serverLevel.playSound(
                    null,
                    player.getX(),
                    player.getY(),
                    player.getZ(),
                    ModArchInquisitorBossV3.SOUND_CHANT.get(),
                    SoundSource.PLAYERS,
                    vol,
                    1.12F
            );

            double px = player.getX();
            double py = player.getY() + 1.0;
            double pz = player.getZ();
            for (int i = 0; i < 12; i++) {
                double ang = (Math.PI * 2.0 * i) / 12.0;
                serverLevel.sendParticles(
                        (i & 1) == 0 ? CRIMSON_SEAL_DUST : GOLD_SEAL_DUST,
                        px + Math.cos(ang) * 1.35,
                        py + 0.15,
                        pz + Math.sin(ang) * 1.35,
                        1, 0.06, 0.10, 0.06, 0.02
                );
            }

            player.sendOverlayMessage(
                    Component.translatable("message.latexcraft.v3_inquisitor_seal_relic.activated")
                            .withStyle(ChatFormatting.GOLD, ChatFormatting.BOLD)
            );
            player.awardStat(Stats.ITEM_USED.get(this));
            player.getCooldowns().addCooldown(stack, COOLDOWN_TICKS);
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
        super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
        tooltipAdder.accept(
                Component.translatable("tooltip.latexcraft.v3_inquisitor_seal_relic.lore")
                        .withStyle(ChatFormatting.DARK_RED, ChatFormatting.ITALIC)
        );
        tooltipAdder.accept(
                Component.translatable("tooltip.latexcraft.v3_inquisitor_seal_relic.usage")
                        .withStyle(ChatFormatting.GOLD)
        );
    }
}
