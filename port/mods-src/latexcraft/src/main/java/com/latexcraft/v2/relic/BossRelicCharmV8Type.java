package com.latexcraft.v2.relic;

import java.util.function.Predicate;
import net.minecraft.ChatFormatting;
import net.minecraft.world.item.ItemStack;

/**
 * Metadata and zero-GC stack matchers for Wave v1.0.66 Boss 9 &amp; Boss 10 Relic Charms
 * (completing all 10/10 Boss Relic Charms).
 */
public enum BossRelicCharmV8Type {
    ARCHON_ECLIPSE_CHARM(
            ModRelicPantheonV8.ARCHON_ECLIPSE_CHARM_ID,
            ModRelicPantheonV8.ARCHON_ECLIPSE_HALO_ID,
            ChatFormatting.GOLD,
            ChatFormatting.LIGHT_PURPLE,
            "Eclipsed twilight sigil suspended from the Obsidian Eclipse Archon's fractured halo.",
            "Passive: Slow-Fall Glide (hold Shift to dive), Speed II & Twilight Eclipse Aura.",
            "Active in Curios Charm slot, offhand, or inventory."
    ),
    HYDRA_REGENERATION_CHARM(
            ModRelicPantheonV8.HYDRA_REGENERATION_CHARM_ID,
            ModRelicPantheonV8.HYDRA_VELVET_CROWN_ID,
            ChatFormatting.LIGHT_PURPLE,
            ChatFormatting.GREEN,
            "Pulsing velvet-abyssal heart crystallized from the Velvet Abyss Hydra Queen's crown.",
            "Passive: Permanent Regeneration I & Full Poison and Wither Immunity.",
            "Active in Curios Charm slot, offhand, or inventory."
    );

    public static final BossRelicCharmV8Type[] VALUES = values();

    private final String itemId;
    private final String sourceTrophyId;
    private final ChatFormatting loreColor;
    private final ChatFormatting passiveColor;
    private final String fallbackLore;
    private final String fallbackPassive;
    private final String fallbackSlot;
    private final Predicate<ItemStack> stackMatcher = this::matchesStack;

    BossRelicCharmV8Type(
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
                && stack.getItem() instanceof BossRelicCharmV8Item charm
                && charm.getCharmType() == this;
    }
}
