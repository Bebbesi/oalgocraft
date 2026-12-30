package com.latexcraft.v2.relic;

import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.Objects;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.Holder;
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
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.item.equipment.ArmorType;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.living.MobEffectEvent;
import org.jspecify.annotations.Nullable;

/**
 * Endgame fireproof {@code Rarity.EPIC} Sovereign Abyssal Armor piece ({@link ModSovereignArmorV5}).
 *
 * <p>Wearing the full 4-piece set grants a throttled 20-tick zero-GC passive aura:
 * <ul>
 *   <li><b>Resistance I</b> &amp; <b>Speed I</b> (ambient, steady-state refreshed with zero churn)</li>
 *   <li>Full immunity to {@code latexcraft:goo_coated_black} and {@code latexcraft:rubber_bound}</li>
 * </ul>
 *
 * <p>Strictly dedicated-server safe (zero client imports, zero static entity/level caches).
 */
public final class SovereignAbyssalArmorItem extends Item {

    private static final AtomicBoolean EVENTS_REGISTERED = new AtomicBoolean(false);

    private final ArmorType armorType;

    public SovereignAbyssalArmorItem(ArmorType armorType, Item.Properties properties) {
        super(properties);
        this.armorType = Objects.requireNonNull(armorType, "armorType must not be null");
    }

    /**
     * Idempotently registers the full-set {@link MobEffectEvent.Applicable} immunity listener on
     * {@code gameEventBus} so {@code goo_coated_black} and {@code rubber_bound} are blocked
     * immediately on application instead of waiting up to 19 ticks for {@link #inventoryTick}.
     */
    public static void registerEvents(IEventBus gameEventBus) {
        if (gameEventBus != null && EVENTS_REGISTERED.compareAndSet(false, true)) {
            gameEventBus.addListener(SovereignAbyssalArmorItem::onMobEffectApplicable);
        }
    }

    public static boolean isEventsRegistered() {
        return EVENTS_REGISTERED.get();
    }

    static void onMobEffectApplicable(MobEffectEvent.Applicable event) {
        if (!(event.getEntity() instanceof Player player)
                || player.level().isClientSide()
                || !player.isAlive()
                || player.isSpectator()) {
            return;
        }
        MobEffectInstance effectInstance = event.getEffectInstance();
        if (effectInstance == null) {
            return;
        }
        if ((effectInstance.is(ModEffectsV2.GOO_COATED_BLACK)
                || effectInstance.is(ModEffectsV2.RUBBER_BOUND))
                && SovereignArmorMath.isFullSet(countEquippedPieces(player))) {
            event.setResult(MobEffectEvent.Applicable.Result.DO_NOT_APPLY);
        }
    }

    public ArmorType getArmorType() {
        return armorType;
    }

    @Override
    public void inventoryTick(
            ItemStack stack,
            ServerLevel level,
            Entity entity,
            @Nullable EquipmentSlot slot
    ) {
        // Execute once per full set on the equipped chestplate slot to avoid 4x redundant work
        if (this.armorType != ArmorType.CHESTPLATE || slot != EquipmentSlot.CHEST) {
            return;
        }
        if (!(entity instanceof Player player) || !player.isAlive() || player.isSpectator()) {
            return;
        }
        if (!SovereignArmorMath.shouldTickPassive(level.getGameTime(), player.getId())) {
            return;
        }
        if (!SovereignArmorMath.isFullSet(countEquippedPieces(player))) {
            return;
        }
        applyFullSetPassive(player);
    }

    /** Counts how many armor slots on {@code player} hold a {@link SovereignAbyssalArmorItem}. */
    public static int countEquippedPieces(Player player) {
        int count = 0;
        if (player.getItemBySlot(EquipmentSlot.HEAD).getItem() instanceof SovereignAbyssalArmorItem) {
            count++;
        }
        if (player.getItemBySlot(EquipmentSlot.CHEST).getItem() instanceof SovereignAbyssalArmorItem) {
            count++;
        }
        if (player.getItemBySlot(EquipmentSlot.LEGS).getItem() instanceof SovereignAbyssalArmorItem) {
            count++;
        }
        if (player.getItemBySlot(EquipmentSlot.FEET).getItem() instanceof SovereignAbyssalArmorItem) {
            count++;
        }
        return count;
    }

    /**
     * Applies the full 4-piece Sovereign Abyssal set bonus with zero steady-state allocations:
     * Resistance I, Speed I, and cleansing immunity to {@code goo_coated_black} &amp;
     * {@code rubber_bound}.
     */
    public static void applyFullSetPassive(Player player) {
        refreshPassiveEffect(
                player,
                MobEffects.RESISTANCE,
                SovereignArmorMath.SET_BUFF_DURATION_TICKS,
                0,
                SovereignArmorMath.SET_BUFF_REFRESH_THRESHOLD_TICKS
        );
        refreshPassiveEffect(
                player,
                MobEffects.SPEED,
                SovereignArmorMath.SET_BUFF_DURATION_TICKS,
                0,
                SovereignArmorMath.SET_BUFF_REFRESH_THRESHOLD_TICKS
        );
        if (player.hasEffect(ModEffectsV2.GOO_COATED_BLACK)) {
            player.removeEffect(ModEffectsV2.GOO_COATED_BLACK);
        }
        if (player.hasEffect(ModEffectsV2.RUBBER_BOUND)) {
            player.removeEffect(ModEffectsV2.RUBBER_BOUND);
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
        if (SovereignArmorMath.shouldRefreshEffect(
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
                "tooltip.latexcraft.sovereign_abyssal.lore",
                "Forged from obsidian-alloy plates and Abyssal Sovereign crystals."
        ).withStyle(ChatFormatting.DARK_PURPLE, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.sovereign_abyssal.set_bonus",
                "Full Set (4/4): Resistance I, Speed I & Black Goo / Rubber Bound immunity."
        ).withStyle(ChatFormatting.AQUA));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.sovereign_abyssal.fireproof",
                "Fireproof Relic Armor — Repairable with Rubber-Steel Ingots."
        ).withStyle(ChatFormatting.GRAY));
    }
}
