package com.latexcraft.v2.relic;

import com.latexcraft.v2.mob.v3.ModBossTrophiesV3;
import java.util.function.Predicate;
import net.minecraft.ChatFormatting;
import net.minecraft.world.item.ItemStack;

/**
 * Canonical descriptors for Wave v1.0.62's 4 craftable Boss Relic Charms.
 *
 * <p>Pure-Java and bootstrap-free so unit tests can verify all IDs, trophy links, tooltip keys,
 * and pre-allocated Curios predicates without touching Minecraft registries.
 */
public enum BossRelicCharmType {
    ABYSSAL_TIDE_AMULET(
            ModBossCharmsV4.ABYSSAL_TIDE_AMULET_ID,
            ModBossTrophiesV3.SOVEREIGN_ABYSSAL_CROWN_ID,
            ChatFormatting.DARK_PURPLE,
            ChatFormatting.AQUA,
            "Forged from the Abyssal Tentacle Sovereign's crown and pearlescent ocean shells.",
            "Passive: Grants Water Breathing & Dolphin's Grace while in water or liquid latex."
    ),
    BROODMOTHER_CHITIN_SIGIL(
            ModBossCharmsV4.BROODMOTHER_CHITIN_SIGIL_ID,
            ModBossTrophiesV3.BROODMOTHER_CRYSTAL_HEART_ID,
            ChatFormatting.LIGHT_PURPLE,
            ChatFormatting.GREEN,
            "Carved from the Cavern Brood Mother's crystal heart and obsidian amethyst chitin.",
            "Passive: Grants Night Vision below Y=56 and full immunity to Poison & Slowness."
    ),
    ARCHITECT_KINETIC_CAPACITOR(
            ModBossCharmsV4.ARCHITECT_KINETIC_CAPACITOR_ID,
            ModBossTrophiesV3.ARCHITECT_PRIME_CORE_ID,
            ChatFormatting.AQUA,
            ChatFormatting.BLUE,
            "Distilled from the Chrome Architect Warden's prime containment core and neon coils.",
            "Passive: Grants Speed I and reduces fall damage by 50%% (+2 safe fall blocks)."
    ),
    SERAPH_RADIANT_SIGNET(
            ModBossCharmsV4.SERAPH_RADIANT_SIGNET_ID,
            ModBossTrophiesV3.CRIMSON_SERAPH_HALO_ID,
            ChatFormatting.RED,
            ChatFormatting.GOLD,
            "Bound from the Crimson Seraph Hydra's radiant halo and rose-crystal gold.",
            "Passive: Grants Fire Resistance and Regeneration I while below 50%% HP."
    );

    /** Cached array avoiding {@code values()} cloning in hot Curios tick loops. */
    public static final BossRelicCharmType[] VALUES = values();

    public static final String SHARED_CARRY_HINT_KEY = "tooltip.latexcraft.boss_charm.carry_hint";
    public static final String SHARED_CARRY_HINT_FALLBACK =
            "Active passively in your inventory, hotbar, or Curios Charm slot.";

    private final String itemId;
    private final String sourceTrophyId;
    private final ChatFormatting loreColor;
    private final ChatFormatting effectColor;
    private final String fallbackLore;
    private final String fallbackEffect;
    private final Predicate<ItemStack> stackMatcher;

    BossRelicCharmType(
            String itemId,
            String sourceTrophyId,
            ChatFormatting loreColor,
            ChatFormatting effectColor,
            String fallbackLore,
            String fallbackEffect
    ) {
        this.itemId = itemId;
        this.sourceTrophyId = sourceTrophyId;
        this.loreColor = loreColor;
        this.effectColor = effectColor;
        this.fallbackLore = fallbackLore;
        this.fallbackEffect = fallbackEffect;
        this.stackMatcher = this::matchesStack;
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

    public ChatFormatting effectColor() {
        return effectColor;
    }

    public String loreKey() {
        return "tooltip.latexcraft." + itemId + ".lore";
    }

    public String effectKey() {
        return "tooltip.latexcraft." + itemId + ".effect";
    }

    public String fallbackLore() {
        return fallbackLore;
    }

    public String fallbackEffect() {
        return fallbackEffect;
    }

    /** Pre-allocated predicate matching stacks of this charm type (zero lambda allocation per tick). */
    public Predicate<ItemStack> stackMatcher() {
        return stackMatcher;
    }

    /** Returns {@code true} if {@code stack} is a non-empty stack of this exact charm type. */
    public boolean matchesStack(ItemStack stack) {
        return stack != null
                && !stack.isEmpty()
                && stack.getItem() instanceof BossRelicCharmItem charm
                && charm.getCharmType() == this;
    }
}
