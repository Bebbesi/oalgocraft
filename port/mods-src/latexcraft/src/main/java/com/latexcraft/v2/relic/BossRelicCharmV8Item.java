package com.latexcraft.v2.relic;

import java.util.Objects;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.Holder;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import org.jspecify.annotations.Nullable;

/**
 * Passive fireproof {@link Rarity#EPIC} Boss 9 &amp; Boss 10 Relic Charm item
 * ({@link ModRelicPantheonV8}).
 *
 * <p>Operates via throttled 20-tick {@link #inventoryTick} in inventory/hotbar/offhand AND shares
 * the exact same zero-GC passive pulse with {@link BossCharmEventsV8} when equipped inside the
 * optional Curios {@code charm} slot.
 */
public class BossRelicCharmV8Item extends Item {

    private static final DustParticleOptions ARCHON_GOLD_AURA =
            new DustParticleOptions(PantheonV8Math.SCYTHE_GOLD_RGB, 0.78F);
    private static final DustParticleOptions ARCHON_TWILIGHT_MOTE =
            new DustParticleOptions(PantheonV8Math.SCYTHE_VIOLET_RGB, 0.68F);
    private static final DustParticleOptions HYDRA_VITALITY_AURA =
            new DustParticleOptions(0x52DE98, 0.76F);
    private static final DustParticleOptions HYDRA_VELVET_MOTE =
            new DustParticleOptions(PantheonV8Math.GLAIVE_VELVET_RGB, 0.68F);

    private final BossRelicCharmV8Type charmType;

    public BossRelicCharmV8Item(Item.Properties properties, BossRelicCharmV8Type charmType) {
        super(properties);
        this.charmType = Objects.requireNonNull(charmType, "charmType must not be null");
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return properties
                .stacksTo(1)
                .rarity(Rarity.EPIC)
                .fireResistant();
    }

    public BossRelicCharmV8Type getCharmType() {
        return charmType;
    }

    @Override
    public boolean isFoil(ItemStack stack) {
        return true;
    }

    @Override
    public void inventoryTick(
            ItemStack stack,
            ServerLevel level,
            Entity entity,
            @Nullable EquipmentSlot slot
    ) {
        if (!(entity instanceof Player player) || !player.isAlive() || player.isSpectator()) {
            return;
        }
        if (!PantheonV8Math.shouldTickPassive(level.getGameTime(), player.getId())) {
            return;
        }
        applyPassiveEffect(level, player, charmType);
    }

    /** Zero-GC server passive pulse shared between inventory/offhand and optional Curios {@code charm} slot. */
    public static void applyPassiveEffect(
            ServerLevel level,
            Player player,
            BossRelicCharmV8Type type
    ) {
        switch (type) {
            case ARCHON_ECLIPSE_CHARM -> applyArchonEclipsePassive(level, player);
            case HYDRA_REGENERATION_CHARM -> applyHydraRegenPassive(level, player);
        }
    }

    private static void applyArchonEclipsePassive(ServerLevel level, Player player) {
        // 1. Permanent Speed II
        refreshPassiveEffect(
                player,
                MobEffects.SPEED,
                PantheonV8Math.STANDARD_BUFF_DURATION_TICKS,
                PantheonV8Math.ARCHON_SPEED_AMPLIFIER,
                PantheonV8Math.STANDARD_BUFF_REFRESH_THRESHOLD_TICKS
        );

        // 2. Slow-Fall glide check (also polled at 4-tick cadence in BossCharmEventsV8 when airborne)
        applyEclipseGlideIfFalling(player);

        // 3. Subtle orbiting eclipse gold & twilight violet aura motes
        if (level.hasNearbyAlivePlayer(player.getX(), player.getY(), player.getZ(), 48.0)) {
            double angle = (level.getGameTime() * 0.16) + (player.getId() * 0.8);
            double px = player.getX() + Math.cos(angle) * 0.64;
            double py = player.getY() + 1.05 + Math.sin(angle * 1.3) * 0.24;
            double pz = player.getZ() + Math.sin(angle) * 0.64;
            level.sendParticles(ARCHON_GOLD_AURA, px, py, pz, 1, 0.06, 0.08, 0.06, 0.01);
            level.sendParticles(
                    ARCHON_TWILIGHT_MOTE,
                    player.getX() - Math.cos(angle) * 0.58,
                    player.getY() + 0.62,
                    player.getZ() - Math.sin(angle) * 0.58,
                    1, 0.05, 0.08, 0.05, 0.01
            );
        }
    }

    /** Applies feathered eclipse Slow-Fall glide when airborne &amp; descending (shift cancels to fast-drop). */
    static void applyEclipseGlideIfFalling(Player player) {
        if (PantheonV8Math.shouldGrantEclipseSlowFall(
                player.onGround(),
                player.isShiftKeyDown(),
                player.getDeltaMovement().y,
                player.fallDistance,
                player.isInWater())) {
            refreshPassiveEffect(
                    player,
                    MobEffects.SLOW_FALLING,
                    PantheonV8Math.ARCHON_SLOW_FALL_DURATION_TICKS,
                    0,
                    PantheonV8Math.ARCHON_SLOW_FALL_REFRESH_THRESHOLD_TICKS
            );
        }
    }

    private static void applyHydraRegenPassive(ServerLevel level, Player player) {
        // 1. Permanent Regeneration I (120t duration / 55t refresh threshold preserves 50t MC heal cadence!)
        refreshPassiveEffect(
                player,
                MobEffects.REGENERATION,
                PantheonV8Math.HYDRA_REGEN_DURATION_TICKS,
                0,
                PantheonV8Math.HYDRA_REGEN_REFRESH_THRESHOLD_TICKS
        );

        // 2. Cleanse Poison & Wither immediately (also blocked at application time in BossCharmEventsV8)
        if (player.hasEffect(MobEffects.POISON)) {
            player.removeEffect(MobEffects.POISON);
        }
        if (player.hasEffect(MobEffects.WITHER)) {
            player.removeEffect(MobEffects.WITHER);
        }

        // 3. Subtle emerald-velvet vitality shimmer while actively regenerating HP
        if (player.getHealth() < player.getMaxHealth()
                && level.hasNearbyAlivePlayer(player.getX(), player.getY(), player.getZ(), 48.0)) {
            double angle = (level.getGameTime() * 0.20) + (player.getId() * 0.6);
            double px = player.getX() + Math.cos(angle) * 0.56;
            double py = player.getY() + 0.95;
            double pz = player.getZ() + Math.sin(angle) * 0.56;
            level.sendParticles(HYDRA_VITALITY_AURA, px, py, pz, 1, 0.06, 0.10, 0.06, 0.01);
            level.sendParticles(HYDRA_VELVET_MOTE, px, py - 0.25, pz, 1, 0.05, 0.08, 0.05, 0.01);
        }
    }

    private static void refreshPassiveEffect(
            Player player,
            Holder<MobEffect> effect,
            int durationTicks,
            int amplifier,
            int refreshThresholdTicks
    ) {
        MobEffectInstance existing = player.getEffect(effect);
        int currentDuration = existing != null ? existing.getDuration() : -1;
        int currentAmplifier = existing != null ? existing.getAmplifier() : -1;
        if (PantheonV8Math.shouldRefreshEffect(
                currentDuration,
                currentAmplifier,
                amplifier,
                refreshThresholdTicks
        )) {
            player.addEffect(new MobEffectInstance(effect, durationTicks, amplifier, true, false, true));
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
        tooltipAdder.accept(Component.translatableWithFallback(
                charmType.loreKey(),
                charmType.fallbackLore()
        ).withStyle(charmType.loreColor(), ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                charmType.passiveKey(),
                charmType.fallbackPassive()
        ).withStyle(charmType.passiveColor()));
        tooltipAdder.accept(Component.translatableWithFallback(
                charmType.slotKey(),
                charmType.fallbackSlot()
        ).withStyle(ChatFormatting.GRAY));
    }
}
