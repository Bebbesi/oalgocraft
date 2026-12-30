package com.latexcraft.v2.relic;

import java.util.function.Predicate;
import net.minecraft.ChatFormatting;
import net.minecraft.world.item.ItemStack;

/**
 * Metadata and zero-GC stack matchers for Wave v1.0.65 Boss 7 &amp; Boss 8 Relic Charms
 * (completing all 8/8 Boss Relic Charms).
 */
public enum BossRelicCharmV7Type {
    BEHEMOTH_HADAL_GILL_CHARM(
            ModBossCharmsV7.BEHEMOTH_HADAL_GILL_CHARM_ID,
            ModBossTrophiesV6.BEHEMOTH_ABYSSAL_FANG_ID,
            ChatFormatting.AQUA,
            ChatFormatting.DARK_AQUA,
            "Carved from the Abyssal Trench Behemoth's fang and resonant hadal gill filaments.",
            "Passive: Permanent Water Breathing, Dolphin's Grace underwater, Liquid-Latex Swim Boost & Mining Fatigue Cleanse.",
            "Active in Curios Charm slot, offhand, or inventory."
    ),
    MATRIARCH_PRISM_FOCUS_CHARM(
            ModBossCharmsV7.MATRIARCH_PRISM_FOCUS_CHARM_ID,
            ModBossTrophiesV6.MATRIARCH_PRISMATIC_CROWN_ID,
            ChatFormatting.LIGHT_PURPLE,
            ChatFormatting.AQUA,
            "Refractive crystal brooch faceted from the Prismatic Geode Matriarch's crown.",
            "Passive: Haste II, Underground Night Vision & Periodic Absorption Shield Refresh (12s).",
            "Active in Curios Charm slot, offhand, or inventory."
    );

    public static final BossRelicCharmV7Type[] VALUES = values();

    private final String itemId;
    private final String sourceTrophyId;
    private final ChatFormatting loreColor;
    private final ChatFormatting passiveColor;
    private final String fallbackLore;
    private final String fallbackPassive;
    private final String fallbackSlot;
    private final Predicate<ItemStack> stackMatcher = this::matchesStack;

    BossRelicCharmV7Type(
            String itemId,
            String sourceTrophyId,
            ChatFormatting loreColor,
            ChatFormatting passiveColor,
            String fallbackLore,
            String fallbackPassive,
            String fallbackSlot
    ) {
        this.itemId = itemId;
        this.sourceTrophyId = sourceTrophyId;
        this.loreColor = loreColor;
        this.passiveColor = passiveColor;
        this.fallbackLore = fallbackLore;
        this.fallbackPassive = fallbackPassive;
        this.fallbackSlot = fallbackSlot;
    }

    public String itemId() {
        return itemId;
    }

    public String sourceTrophyId() {
        return sourceTrophyId;
    }

    public ChatFormatting loreColor() {
        return loreColor;
    }

    public ChatFormatting passiveColor() {
        return passiveColor;
    }

    public String loreKey() {
        return "tooltip.latexcraft." + itemId + ".lore";
    }

    public String passiveKey() {
        return "tooltip.latexcraft." + itemId + ".passive";
    }

    public String slotKey() {
        return "tooltip.latexcraft." + itemId + ".slot";
    }

    public String fallbackLore() {
        return fallbackLore;
    }

    public String fallbackPassive() {
        return fallbackPassive;
    }

    public String fallbackSlot() {
        return fallbackSlot;
    }

    /** Cached allocation-free stack predicate for {@link com.latexcraft.compat.curios.CuriosCompat}. */
    public Predicate<ItemStack> stackMatcher() {
        return stackMatcher;
    }

    public boolean matchesStack(ItemStack stack) {
        return !stack.isEmpty()
                && stack.getItem() instanceof BossRelicCharmV7Item charm
                && charm.getCharmType() == this;
    }
}
