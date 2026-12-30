package com.latexcraft.v2.relic;

import java.util.function.Predicate;
import net.minecraft.ChatFormatting;
import net.minecraft.world.item.ItemStack;

/**
 * Metadata and zero-GC stack matchers for Wave v1.0.64 Boss 5 &amp; Boss 6 Relic Charms.
 */
public enum BossRelicCharmV6Type {
    EMPRESS_VELVET_VEIL_CHARM(
            ModBossCharmsV6.EMPRESS_VELVET_VEIL_CHARM_ID,
            "empress_obsidian_diadem",
            ChatFormatting.LIGHT_PURPLE,
            ChatFormatting.DARK_PURPLE,
            "Woven from the Abyssal Obsidian Empress's diadem and nocturnal amethyst filigree.",
            "Passive: Nocturnal Night Vision, full Fall Damage Negation & Amethyst Aura.",
            "Active in Curios Charm slot, offhand, or inventory."
    ),
    COLOSSUS_MAGMA_CORE_CHARM(
            ModBossCharmsV6.COLOSSUS_MAGMA_CORE_CHARM_ID,
            "colossus_vulcan_heart",
            ChatFormatting.GOLD,
            ChatFormatting.RED,
            "Pressurized volcanic furnace medallion forged from the Vulcanized Titan Colossus's heart.",
            "Passive: Fire & Lava Immunity, 80% Knockback Resistance & Burning Melee Retaliation.",
            "Active in Curios Charm slot, offhand, or inventory."
    );

    public static final BossRelicCharmV6Type[] VALUES = values();

    private final String itemId;
    private final String sourceTrophyId;
    private final ChatFormatting loreColor;
    private final ChatFormatting passiveColor;
    private final String fallbackLore;
    private final String fallbackPassive;
    private final String fallbackSlot;
    private final Predicate<ItemStack> stackMatcher = this::matchesStack;

    BossRelicCharmV6Type(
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
                && stack.getItem() instanceof BossRelicCharmV6Item charm
                && charm.getCharmType() == this;
    }
}
