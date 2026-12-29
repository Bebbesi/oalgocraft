package com.latexcraft.item.armor;

import com.latexcraft.ModIds;
import java.util.EnumMap;
import java.util.Map;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.ResourceKey;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.tags.TagKey;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.equipment.ArmorMaterial;
import net.minecraft.world.item.equipment.ArmorType;
import net.minecraft.world.item.equipment.EquipmentAsset;
import net.minecraft.world.item.equipment.EquipmentAssets;

/**
 * Armor materials, repair tags, and equipment asset keys for LatexCraft wearables.
 *
 * <p>Numeric tier constants are exposed as plain primitives so unit tests can validate balance
 * bounds without triggering Minecraft registry bootstrapping.
 */
public final class ModArmorMaterials {
    // Pure-Java balance constants (safe in unit tests without MC bootstrap)
    public static final int LATEX_DURABILITY = 18;
    public static final int LATEX_ENCHANTABILITY = 22;
    public static final float LATEX_TOUGHNESS = 0.5f;
    public static final float LATEX_KNOCKBACK_RESISTANCE = 0.0f;

    public static final int RUBBER_STEEL_DURABILITY = 35;
    public static final int RUBBER_STEEL_ENCHANTABILITY = 16;
    public static final float RUBBER_STEEL_TOUGHNESS = 2.5f;
    public static final float RUBBER_STEEL_KNOCKBACK_RESISTANCE = 0.08f;

    public static final int RUBBER_STEEL_HELMET_DEFENSE = 3;
    public static final int RUBBER_STEEL_CHEST_DEFENSE = 8;
    public static final int RUBBER_STEEL_LEGS_DEFENSE = 6;
    public static final int RUBBER_STEEL_BOOTS_DEFENSE = 3;
    public static final int RUBBER_STEEL_BODY_DEFENSE = 15;

    /** Repair tag for flexible latex wearables ({@code latex_sheet}, {@code vulcanized_rubber}). */
    public static final TagKey<Item> REPAIRS_LATEX_ARMOR =
            TagKey.create(Registries.ITEM, ModIds.id("repairs_latex_armor"));

    /** Repair tag for rubber-steel armor ({@code rubber_steel_ingot}). */
    public static final TagKey<Item> REPAIRS_RUBBER_STEEL_ARMOR =
            TagKey.create(Registries.ITEM, ModIds.id("repairs_rubber_steel_armor"));

    /** Equipment asset key for {@code assets/latexcraft/equipment/latex.json}. */
    public static final ResourceKey<EquipmentAsset> LATEX_ASSET =
            ResourceKey.create(EquipmentAssets.ROOT_ID, ModIds.id("latex"));

    /** Equipment asset key for {@code assets/latexcraft/equipment/rubber_steel.json}. */
    public static final ResourceKey<EquipmentAsset> RUBBER_STEEL_ASSET =
            ResourceKey.create(EquipmentAssets.ROOT_ID, ModIds.id("rubber_steel"));

    /** Equipment asset key for {@code assets/latexcraft/equipment/gas_mask.json}. */
    public static final ResourceKey<EquipmentAsset> GAS_MASK_ASSET =
            ResourceKey.create(EquipmentAssets.ROOT_ID, ModIds.id(ModIds.GAS_MASK));

    /** Equipment asset key for {@code assets/latexcraft/equipment/tactical_gas_mask.json}. */
    public static final ResourceKey<EquipmentAsset> TACTICAL_GAS_MASK_ASSET =
            ResourceKey.create(EquipmentAssets.ROOT_ID, ModIds.id(ModIds.TACTICAL_GAS_MASK));

    /**
     * Flexible, lightweight, high-enchantability glossy latex material.
     */
    public static final ArmorMaterial LATEX = new ArmorMaterial(
            LATEX_DURABILITY,
            makeDefense(2, 4, 5, 2, 4),
            LATEX_ENCHANTABILITY,
            SoundEvents.ARMOR_EQUIP_LEATHER,
            LATEX_TOUGHNESS,
            LATEX_KNOCKBACK_RESISTANCE,
            REPAIRS_LATEX_ARMOR,
            LATEX_ASSET
    );

    /**
     * Heavy reinforced rubber-steel alloy positioned between Diamond and Netherite with strong
     * toughness and high knockback resistance.
     */
    public static final ArmorMaterial RUBBER_STEEL = new ArmorMaterial(
            RUBBER_STEEL_DURABILITY,
            makeDefense(
                    RUBBER_STEEL_BOOTS_DEFENSE,
                    RUBBER_STEEL_LEGS_DEFENSE,
                    RUBBER_STEEL_CHEST_DEFENSE,
                    RUBBER_STEEL_HELMET_DEFENSE,
                    RUBBER_STEEL_BODY_DEFENSE
            ),
            RUBBER_STEEL_ENCHANTABILITY,
            SoundEvents.ARMOR_EQUIP_NETHERITE,
            RUBBER_STEEL_TOUGHNESS,
            RUBBER_STEEL_KNOCKBACK_RESISTANCE,
            REPAIRS_RUBBER_STEEL_ARMOR,
            RUBBER_STEEL_ASSET
    );

    private ModArmorMaterials() {}

    private static Map<ArmorType, Integer> makeDefense(int boots, int legs, int chest, int helmet, int body) {
        EnumMap<ArmorType, Integer> map = new EnumMap<>(ArmorType.class);
        map.put(ArmorType.BOOTS, boots);
        map.put(ArmorType.LEGGINGS, legs);
        map.put(ArmorType.CHESTPLATE, chest);
        map.put(ArmorType.HELMET, helmet);
        map.put(ArmorType.BODY, body);
        return map;
    }
}
