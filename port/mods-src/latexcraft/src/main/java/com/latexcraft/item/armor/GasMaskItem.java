package com.latexcraft.item.armor;

import com.latexcraft.ModConfig;
import com.latexcraft.ModDataComponents;
import com.latexcraft.ModIds;
import java.util.Set;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.Holder;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.SlotAccess;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.ClickAction;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;

/**
 * Glossy respirator mask granting gas-debuff immunity (Poison, Wither, Nausea, Blindness, Darkness)
 * and underwater Water Breathing powered by a rechargeable {@link ModDataComponents#FILTER_CHARGE}.
 *
 * <p>Wearable in the vanilla helmet slot or optional Curios {@code head} slot. Recharges by
 * crafting with {@code filter_cartridge}, combining in an anvil, or right-clicking a cartridge onto
 * the mask in inventory.
 */
public class GasMaskItem extends LatexWearableArmorItem {
    /** Canonical status effect IDs blocked by an active gas mask filter. */
    public static final Set<String> IMMUNE_EFFECT_IDS = WearableLogic.GAS_MASK_IMMUNE_EFFECT_IDS;

    /** Filter charge drained when actively neutralizing/cleansing an incoming toxic effect. */
    public static final int DEBUFF_CLEANSE_DRAIN = 20;

    /** Filter charge drained per tick while supplying underwater breathing. */
    public static final int UNDERWATER_DRAIN_PER_TICK = 1;

    /** Ticks between subtle respirator breathing audio cues. */
    public static final int BREATH_SOUND_INTERVAL_TICKS = 70;

    public GasMaskItem(Properties properties) {
        super(properties);
    }

    /**
     * Maximum filter charge capacity for this mask variant.
     */
    public int getMaxFilterCharge() {
        return ModDataComponents.clampFilterCharge(
                ModConfig.gasMaskFilterDurationTicks(),
                ModDataComponents.MAX_FILTER_CHARGE_STORAGE
        );
    }

    /**
     * Filter charge restored by a single {@code filter_cartridge}.
     */
    public int getCartridgeRestoreAmount() {
        return ModDataComponents.clampFilterCharge(
                ModConfig.gasMaskFilterDurationTicks(),
                ModDataComponents.MAX_FILTER_CHARGE_STORAGE
        );
    }

    // -------------------------------------------------------------------------
    // Pure-Java logic helpers (delegated to WearableLogic)
    // -------------------------------------------------------------------------

    /**
     * Returns the immutable set of canonical Minecraft effect IDs blocked by gas masks.
     */
    public static Set<String> getImmuneEffectIds() {
        return WearableLogic.getGasMaskImmuneEffectIds();
    }

    /**
     * Checks whether an effect identifier (e.g., {@code "poison"} or {@code "minecraft:poison"}) is
     * blocked by an active gas mask filter.
     */
    public static boolean isBlockedEffectId(String effectId) {
        return WearableLogic.isGasMaskBlockedEffectId(effectId);
    }

    /**
     * Computes remaining filter charge after draining {@code drainTicks}, clamped to {@code >= 0}.
     */
    public static int computeRemainingCharge(int currentCharge, int drainTicks) {
        return WearableLogic.computeRemainingFilterCharge(currentCharge, drainTicks);
    }

    /**
     * Computes filter charge after applying one or more cartridges, clamped to {@code [0, maxCharge]}.
     */
    public static int computeRechargedAmount(int currentCharge, int maxCharge, int restoreAmount) {
        return WearableLogic.computeRechargedFilterAmount(currentCharge, maxCharge, restoreAmount);
    }

    /**
     * Returns normalized filter charge ratio in {@code [0.0f, 1.0f]}.
     */
    public static float computeChargeRatio(int currentCharge, int maxCharge) {
        return WearableLogic.computeFilterChargeRatio(currentCharge, maxCharge);
    }

    /**
     * Computes vanilla item durability bar width in {@code [0, 13]}.
     */
    public static int computeBarWidth(int currentCharge, int maxCharge) {
        return WearableLogic.computeFilterBarWidth(currentCharge, maxCharge);
    }

    /**
     * Computes durability bar RGB color shifting from cyan/emerald (full) to amber (mid) to red (low).
     */
    public static int computeBarColor(int currentCharge, int maxCharge) {
        return WearableLogic.computeFilterBarColor(currentCharge, maxCharge);
    }

    /**
     * Returns {@code true} if the given filter charge can actively protect the wearer.
     */
    public static boolean isFilterActive(int charge) {
        return WearableLogic.isFilterActive(charge);
    }

    // -------------------------------------------------------------------------
    // Runtime ItemStack / MobEffect helpers
    // -------------------------------------------------------------------------

    /**
     * Runtime check against MC 26.4 {@link MobEffects} holders (kept outside {@code <clinit>}).
     */
    public static boolean isImmuneEffect(Holder<MobEffect> effect) {
        if (effect == null) {
            return false;
        }
        return effect.equals(MobEffects.POISON)
                || effect.equals(MobEffects.WITHER)
                || effect.equals(MobEffects.NAUSEA)
                || effect.equals(MobEffects.BLINDNESS)
                || effect.equals(MobEffects.DARKNESS);
    }

    public static int getMaxFilterCharge(ItemStack stack) {
        if (stack != null && stack.getItem() instanceof GasMaskItem mask) {
            return mask.getMaxFilterCharge();
        }
        return ModConfig.gasMaskFilterDurationTicks();
    }

    public static int getFilterCharge(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return 0;
        }
        int max = getMaxFilterCharge(stack);
        Integer stored = stack.get(ModDataComponents.FILTER_CHARGE.get());
        if (stored == null) {
            return max;
        }
        return ModDataComponents.clampFilterCharge(stored, max);
    }

    public static void setFilterCharge(ItemStack stack, int charge) {
        if (stack == null || stack.isEmpty()) {
            return;
        }
        int max = getMaxFilterCharge(stack);
        stack.set(ModDataComponents.FILTER_CHARGE.get(), ModDataComponents.clampFilterCharge(charge, max));
    }

    public static boolean hasActiveFilter(ItemStack stack) {
        return stack != null && !stack.isEmpty() && stack.getItem() instanceof GasMaskItem && isFilterActive(getFilterCharge(stack));
    }

    public static int consumeFilterCharge(ItemStack stack, int drainTicks) {
        int current = getFilterCharge(stack);
        int next = computeRemainingCharge(current, drainTicks);
        if (next != current) {
            setFilterCharge(stack, next);
        }
        return next;
    }

    public static int rechargeFilter(ItemStack stack, int cartridgeCount) {
        if (stack == null || stack.isEmpty() || cartridgeCount <= 0) {
            return getFilterCharge(stack);
        }
        int max = getMaxFilterCharge(stack);
        int perCartridge = (stack.getItem() instanceof GasMaskItem mask)
                ? mask.getCartridgeRestoreAmount()
                : ModConfig.gasMaskFilterDurationTicks();
        long totalRestore = (long) perCartridge * cartridgeCount;
        int restored = computeRechargedAmount(
                getFilterCharge(stack),
                max,
                (int) Math.min(Integer.MAX_VALUE, totalRestore)
        );
        setFilterCharge(stack, restored);
        return restored;
    }

    /**
     * Checks whether {@code stack} is a {@code latexcraft:filter_cartridge} without hard-coupling
     * to {@code MachineRegistry}.
     */
    public static boolean isFilterCartridge(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return ModIds.MOD_ID.equals(key.getNamespace()) && ModIds.FILTER_CARTRIDGE.equals(key.getPath());
    }

    // -------------------------------------------------------------------------
    // Item overrides (bar display, inventory click-reload, tooltip)
    // -------------------------------------------------------------------------

    @Override
    public boolean isBarVisible(ItemStack stack) {
        return true;
    }

    @Override
    public int getBarWidth(ItemStack stack) {
        return computeBarWidth(getFilterCharge(stack), getMaxFilterCharge(stack));
    }

    @Override
    public int getBarColor(ItemStack stack) {
        return computeBarColor(getFilterCharge(stack), getMaxFilterCharge(stack));
    }

    @Override
    public boolean overrideOtherStackedOnMe(
            ItemStack stack,
            ItemStack other,
            Slot slot,
            ClickAction action,
            Player player,
            SlotAccess access
    ) {
        if (action == ClickAction.SECONDARY && isFilterCartridge(other)) {
            int current = getFilterCharge(stack);
            int max = getMaxFilterCharge(stack);
            if (current < max) {
                rechargeFilter(stack, 1);
                other.shrink(1);
                player.playSound(SoundEvents.ARMOR_EQUIP_IRON.value(), 0.7f, 1.3f);
                return true;
            }
        }
        return super.overrideOtherStackedOnMe(stack, other, slot, action, player, access);
    }

    @Override
    public void appendHoverText(
            ItemStack stack,
            TooltipContext context,
            TooltipDisplay tooltipDisplay,
            Consumer<Component> tooltipAdder,
            TooltipFlag flag
    ) {
        int charge = getFilterCharge(stack);
        int max = getMaxFilterCharge(stack);
        int pct = Math.round(computeChargeRatio(charge, max) * 100.0f);
        ChatFormatting color = pct > 50 ? ChatFormatting.AQUA : (pct > 20 ? ChatFormatting.YELLOW : ChatFormatting.RED);
        tooltipAdder.accept(
                Component.translatableWithFallback(
                                "tooltip.latexcraft.gas_mask.filter",
                                "Filter Charge: %s%% (%s/%s)",
                                pct,
                                charge,
                                max
                        )
                        .withStyle(color)
        );
        tooltipAdder.accept(
                Component.translatableWithFallback(
                                "tooltip.latexcraft.gas_mask.immunity",
                                "Blocks Poison, Wither, Nausea, Blindness & Darkness; grants Water Breathing"
                        )
                        .withStyle(ChatFormatting.DARK_GRAY)
        );
        super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
    }
}
