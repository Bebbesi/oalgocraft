package com.latexcraft.item.weapon;

import com.latexcraft.ModIds;
import net.minecraft.core.HolderSet;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.ResourceKey;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.TagKey;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ToolMaterial;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.Weapon;
import net.minecraft.world.item.enchantment.Repairable;

/**
 * Rubber-Steel weapon material definition: high durability (~1850), strong attack damage bonus,
 * fast enchantability, and anvil repair via {@code latexcraft:rubber_steel_ingot}.
 */
public final class RubberSteelMaterial {
    public static final int DURABILITY = WeaponMechanics.RUBBER_STEEL_DURABILITY;
    public static final float MINING_SPEED = WeaponMechanics.RUBBER_STEEL_MINING_SPEED;
    public static final float ATTACK_DAMAGE_BONUS = WeaponMechanics.RUBBER_STEEL_ATTACK_DAMAGE_BONUS;
    public static final int ENCHANTMENT_VALUE = WeaponMechanics.RUBBER_STEEL_ENCHANTABILITY;

    public static final TagKey<Item> REPAIR_ITEMS_TAG =
            TagKey.create(Registries.ITEM, ModIds.id("repairs_rubber_steel"));

    public static final ResourceKey<Item> REPAIR_ITEM_KEY =
            ResourceKey.create(Registries.ITEM, ModIds.id(ModIds.RUBBER_STEEL_INGOT));

    /**
     * MC 26.4 {@link ToolMaterial} record for Rubber-Steel weapons.
     */
    public static final ToolMaterial MATERIAL = new ToolMaterial(
            BlockTags.INCORRECT_FOR_NETHERITE_TOOL,
            DURABILITY,
            MINING_SPEED,
            ATTACK_DAMAGE_BONUS,
            ENCHANTMENT_VALUE,
            REPAIR_ITEMS_TAG
    );

    private RubberSteelMaterial() {}

    /**
     * Attaches a delayed {@link DataComponents#REPAIRABLE} component that resolves
     * {@code latexcraft:rubber_steel_ingot} directly from the item registry, falling back to
     * {@link #REPAIR_ITEMS_TAG} if the direct entry is absent.
     */
    public static Item.Properties applyRubberSteelRepairable(Item.Properties properties) {
        return properties.delayedComponent(DataComponents.REPAIRABLE, registries -> {
            var itemLookup = registries.lookupOrThrow(Registries.ITEM);
            return itemLookup.get(REPAIR_ITEM_KEY)
                    .<Repairable>map(holder -> new Repairable(HolderSet.direct(holder)))
                    .orElseGet(() -> new Repairable(itemLookup.getOrThrow(REPAIR_ITEMS_TAG)));
        });
    }

    /**
     * Applies standard sword/melee components from {@link #MATERIAL}, overrides repairability with
     * {@code rubber_steel_ingot}, and installs custom {@link ItemAttributeModifiers} and
     * {@link Weapon} parameters.
     */
    public static Item.Properties applyMeleeWeaponProperties(
            Item.Properties properties,
            int durability,
            float baseDamageModifier,
            float attackSpeedModifier,
            ItemAttributeModifiers fullAttributes,
            float shieldDisableSeconds
    ) {
        properties.sword(MATERIAL, baseDamageModifier - ATTACK_DAMAGE_BONUS, attackSpeedModifier);
        if (durability != DURABILITY) {
            properties.durability(durability);
        }
        applyRubberSteelRepairable(properties);
        properties.attributes(fullAttributes);
        properties.component(DataComponents.WEAPON, new Weapon(1, shieldDisableSeconds));
        return properties;
    }
}
