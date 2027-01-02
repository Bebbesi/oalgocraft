package com.latexcraft.v3.boss.goomother;

import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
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
 * Guaranteed Boss Core relic drop from Giant Boss #6 — <b>The Primordial Goo-Mother Hive</b>
 * ({@code latexcraft:v3_goomother_brood_core}).
 *
 * <p>Fire-resistant {@link Rarity#EPIC} bioluminescent hive core that both serves as an endgame
 * trophy/re-summoning offering and channels <b>Primordial Hive Resonance</b> on right-click
 * (45-second cooldown, non-consumed): grants Regeneration II, Absorption III, Resistance I, and
 * Night Vision with a pulsing magenta-cyan particle halo.
 */
public class GooMotherBroodCoreItem extends Item {

    public static final int COOLDOWN_TICKS = 900; // 45 seconds
    public static final int REGEN_DURATION_TICKS = 300; // 15s Regen II
    public static final int RESISTANCE_DURATION_TICKS = 600; // 30s Resistance I
    public static final int ABSORPTION_DURATION_TICKS = 900; // 45s Absorption III
    public static final int NIGHT_VISION_DURATION_TICKS = 1_200; // 60s Night Vision

    public GooMotherBroodCoreItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyDefaultProperties(Item.Properties properties) {
        return properties
                .stacksTo(16)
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
            player.addEffect(new MobEffectInstance(MobEffects.REGENERATION, REGEN_DURATION_TICKS, 1, false, true, true));
            player.addEffect(new MobEffectInstance(MobEffects.ABSORPTION, ABSORPTION_DURATION_TICKS, 2, false, true, true));
            player.addEffect(new MobEffectInstance(MobEffects.RESISTANCE, RESISTANCE_DURATION_TICKS, 0, false, true, true));
            player.addEffect(new MobEffectInstance(MobEffects.NIGHT_VISION, NIGHT_VISION_DURATION_TICKS, 0, false, true, true));

            serverLevel.playSound(
                    null,
                    player.getX(),
                    player.getY(),
                    player.getZ(),
                    SoundEvents.BEACON_POWER_SELECT,
                    SoundSource.PLAYERS,
                    0.78F,
                    0.92F
            );
            serverLevel.playSound(
                    null,
                    player.getX(),
                    player.getY(),
                    player.getZ(),
                    ModGooMotherBossV3.SOUND_FLOODWAVE.get(),
                    SoundSource.PLAYERS,
                    0.62F,
                    1.24F
            );

            spawnResonanceHalo(serverLevel, player);

            player.sendOverlayMessage(Component.translatable(
                    "message.latexcraft.v3_goomother_brood_core.pulse"
            ).withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.BOLD));

            player.awardStat(Stats.ITEM_USED.get(this));
            player.getCooldowns().addCooldown(stack, COOLDOWN_TICKS);
        }

        return InteractionResult.SUCCESS;
    }

    private static void spawnResonanceHalo(ServerLevel level, Player player) {
        double baseY = player.getY() + 1.05;
        for (int i = 0; i < 20; i++) {
            double angle = (Math.PI * 2.0 * i) / 20.0;
            double px = player.getX() + Math.cos(angle) * 1.45;
            double pz = player.getZ() + Math.sin(angle) * 1.45;
            double py = baseY + Math.sin(angle * 2.0) * 0.25;
            level.sendParticles(
                    (i & 1) == 0 ? CoreParticles.MAGENTA : CoreParticles.CYAN,
                    px, py, pz, 2, 0.06, 0.08, 0.06, 0.02
            );
            if ((i % 4) == 0) {
                level.sendParticles(ParticleTypes.GLOW, px, py + 0.30, pz, 1, 0.08, 0.12, 0.08, 0.02);
            }
        }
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
        tooltipAdder.accept(Component.translatable("tooltip.latexcraft.v3_goomother_brood_core.lore")
                .withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatable("tooltip.latexcraft.v3_goomother_brood_core.buff")
                .withStyle(ChatFormatting.AQUA));
        tooltipAdder.accept(Component.translatable("tooltip.latexcraft.v3_goomother_brood_core.use")
                .withStyle(ChatFormatting.GRAY));
    }

    private static final class CoreParticles {
        private static final DustParticleOptions MAGENTA = new DustParticleOptions(0xDC38C0, 1.30F);
        private static final DustParticleOptions CYAN = new DustParticleOptions(0x34D8E0, 1.15F);
    }
}
