package com.latexcraft.v2.alchemy;

import java.util.List;
import net.minecraft.ChatFormatting;
import net.minecraft.world.item.Rarity;

/**
 * Pure-Java specification catalog for all 6 Wave v1.0.63 Latex Alchemy Elixirs &amp; Delicacies.
 *
 * <p>Strictly bootstrap-free and dedicated-server safe so unit tests can verify every buff
 * duration, amplifier, nutrition value, and localization contract without launching Minecraft.
 */
public enum LatexAlchemyType {
    ELIXIR_VELVET_SWIFTNESS(
            "elixir_velvet_swiftness",
            Rarity.UNCOMMON,
            true,
            true,
            1.4F,
            16,
            0,
            0.0F,
            0.0F,
            false,
            0xE858C8,
            0x9E42F5,
            ChatFormatting.LIGHT_PURPLE,
            ChatFormatting.AQUA,
            List.of(
                    new EffectSpec("minecraft:speed", 3 * 60 * 20, 1),
                    new EffectSpec("minecraft:jump_boost", 3 * 60 * 20, 1)
            ),
            "Distilled from velvet blossoms and spring-steel sap.",
            "Drink: Speed II & Jump Boost II (3:00)"
    ),
    ELIXIR_ABYSSAL_DEPTHS(
            "elixir_abyssal_depths",
            Rarity.UNCOMMON,
            true,
            true,
            1.4F,
            16,
            0,
            0.0F,
            0.0F,
            false,
            0x3CF4FF,
            0x3A6CF4,
            ChatFormatting.AQUA,
            ChatFormatting.BLUE,
            List.of(
                    new EffectSpec("minecraft:water_breathing", 4 * 60 * 20, 0),
                    new EffectSpec("minecraft:night_vision", 4 * 60 * 20, 0)
            ),
            "Bioluminescent abyssal reef essence bottled under pressure.",
            "Drink: Water Breathing & Night Vision (4:00)"
    ),
    ELIXIR_OBSIDIAN_AEGIS(
            "elixir_obsidian_aegis",
            Rarity.RARE,
            true,
            true,
            1.5F,
            16,
            0,
            0.0F,
            0.0F,
            false,
            0x7A42D8,
            0xE8B44A,
            ChatFormatting.DARK_PURPLE,
            ChatFormatting.GOLD,
            List.of(
                    new EffectSpec("minecraft:resistance", 2 * 60 * 20, 1),
                    new EffectSpec("minecraft:absorption", 2 * 60 * 20, 1)
            ),
            "Tempered vulcanized resin fortified with obsidian crystal dust.",
            "Drink: Resistance II & Absorption II (2:00)"
    ),
    ELIXIR_SERAPH_LEVITATION(
            "elixir_seraph_levitation",
            Rarity.RARE,
            true,
            true,
            1.5F,
            16,
            0,
            0.0F,
            0.0F,
            false,
            0xF2445C,
            0xF6C452,
            ChatFormatting.RED,
            ChatFormatting.GOLD,
            List.of(
                    new EffectSpec("minecraft:slow_falling", 2 * 60 * 20, 0),
                    new EffectSpec("minecraft:regeneration", 2 * 60 * 20, 1)
            ),
            "Radiant crimson-gold nectar imbued with buoyant seraph spores.",
            "Drink: Slow Falling & Regeneration II (2:00)"
    ),
    CANDIED_RESIN_AMBER(
            "candied_resin_amber",
            Rarity.UNCOMMON,
            false,
            false,
            0.8F,
            64,
            6,
            0.8F,
            0.0F,
            false,
            0xF4A62A,
            0xFFE27A,
            ChatFormatting.GOLD,
            ChatFormatting.YELLOW,
            List.of(
                    new EffectSpec("minecraft:haste", 60 * 20, 0)
            ),
            "Crisp honey-amber resin crystals glazed in dimension sugar.",
            "Fast Eat: +6 Hunger, High Saturation & Haste I (1:00)"
    ),
    LUMINOUS_LOTUS_TEA(
            "luminous_lotus_tea",
            Rarity.UNCOMMON,
            true,
            false,
            1.3F,
            16,
            2,
            0.4F,
            6.0F,
            true,
            0xF89CE6,
            0x76F8E8,
            ChatFormatting.LIGHT_PURPLE,
            ChatFormatting.GREEN,
            List.of(),
            "Fragrant glowing lotus petal infusion that soothes body and mind.",
            "Drink: Heals 6 HP & cures negative goo, Slowness, and Poison"
    );

    /** Immutable pure-Java status effect specification (duration in ticks, 0-based amplifier). */
    public record EffectSpec(String effectId, int durationTicks, int amplifier) {}

    private final String itemId;
    private final Rarity rarity;
    private final boolean drinkable;
    private final boolean foil;
    private final float consumeSeconds;
    private final int maxStackSize;
    private final int nutrition;
    private final float saturationModifier;
    private final float healAmount;
    private final boolean curesNegativeEffects;
    private final int primaryRgb;
    private final int secondaryRgb;
    private final ChatFormatting loreColor;
    private final ChatFormatting effectColor;
    private final List<EffectSpec> effects;
    private final String fallbackLore;
    private final String fallbackEffect;

    LatexAlchemyType(
            String itemId,
            Rarity rarity,
            boolean drinkable,
            boolean foil,
            float consumeSeconds,
            int maxStackSize,
            int nutrition,
            float saturationModifier,
            float healAmount,
            boolean curesNegativeEffects,
            int primaryRgb,
            int secondaryRgb,
            ChatFormatting loreColor,
            ChatFormatting effectColor,
            List<EffectSpec> effects,
            String fallbackLore,
            String fallbackEffect
    ) {
        this.itemId = itemId;
        this.rarity = rarity;
        this.drinkable = drinkable;
        this.foil = foil;
        this.consumeSeconds = consumeSeconds;
        this.maxStackSize = maxStackSize;
        this.nutrition = nutrition;
        this.saturationModifier = saturationModifier;
        this.healAmount = healAmount;
        this.curesNegativeEffects = curesNegativeEffects;
        this.primaryRgb = primaryRgb;
        this.secondaryRgb = secondaryRgb;
        this.loreColor = loreColor;
        this.effectColor = effectColor;
        this.effects = effects;
        this.fallbackLore = fallbackLore;
        this.fallbackEffect = fallbackEffect;
    }

    public String itemId() {
        return itemId;
    }

    public Rarity rarity() {
        return rarity;
    }

    public boolean isDrinkable() {
        return drinkable;
    }

    public boolean hasFoil() {
        return foil;
    }

    public float consumeSeconds() {
        return consumeSeconds;
    }

    public int maxStackSize() {
        return maxStackSize;
    }

    public int nutrition() {
        return nutrition;
    }

    public float saturationModifier() {
        return saturationModifier;
    }

    public float healAmount() {
        return healAmount;
    }

    public boolean curesNegativeEffects() {
        return curesNegativeEffects;
    }

    public int primaryRgb() {
        return primaryRgb;
    }

    public int secondaryRgb() {
        return secondaryRgb;
    }

    public ChatFormatting loreColor() {
        return loreColor;
    }

    public ChatFormatting effectColor() {
        return effectColor;
    }

    public List<EffectSpec> effects() {
        return effects;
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
}
