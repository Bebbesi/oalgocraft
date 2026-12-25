package com.oalgocraft.core.resources;

import java.util.Map;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.tags.ItemTags;
import net.minecraft.tags.TagKey;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.enchantment.Enchantable;
import net.minecraft.world.item.enchantment.Repairable;
import net.minecraft.world.item.equipment.ArmorMaterial;
import net.minecraft.world.item.equipment.ArmorType;
import net.minecraft.world.item.equipment.EquipmentAssets;
import net.minecraft.world.item.equipment.Equippable;
import net.neoforged.neoforge.event.ModifyDefaultComponentsEvent;

/**
 * Makes the space suits of Ad Astra armor again. Since 1.21.2 armor is made of item components. The port of the mod does
 * not set them, so the suits gave no armor points and could not be put on with a right click, and nothing drew them.
 */
public final class AdAstraSuits {
    private static final String MOD = "ad_astra";
    /** The numbers are the ones of the 1.21.1 mod. */
    static final Map<String, ArmorMaterial> MATERIALS = Map.of(
            "space", material("space_suit", 37, 2, 6, 5, 2, 14, SoundEvents.ARMOR_EQUIP_LEATHER, 0, 0,
                    tag("ad_astra:steel_ingots")),
            "netherite_space", material("netherite_space_suit", 37, 3, 8, 7, 3, 15, SoundEvents.ARMOR_EQUIP_NETHERITE,
                    3, 0.1F, ItemTags.NETHERITE_TOOL_MATERIALS),
            "jet_suit", material("jet_suit", 42, 4, 9, 7, 4, 15, SoundEvents.ARMOR_EQUIP_NETHERITE, 5, 0.1F,
                    tag("ad_astra:calorite_ingots")));

    private AdAstraSuits() {}

    private static TagKey<Item> tag(String id) {
        return TagKey.create(Registries.ITEM, Identifier.parse(id));
    }

    private static ArmorMaterial material(String name, int durability, int helmet, int chest, int legs, int boots,
                                          int enchantability, Holder<SoundEvent> sound, float toughness,
                                          float knockbackResistance, TagKey<Item> repair) {
        return new ArmorMaterial(durability, Map.of(ArmorType.HELMET, helmet, ArmorType.CHESTPLATE, chest,
                ArmorType.LEGGINGS, legs, ArmorType.BOOTS, boots), enchantability, sound, toughness,
                knockbackResistance, repair,
                ResourceKey.create(EquipmentAssets.ROOT_ID, Identifier.fromNamespaceAndPath(MOD, name)));
    }

    /** {@return the name of an item without namespace, for example space_helmet} */
    static String item(String material, ArmorType type) {
        if (type == ArmorType.CHESTPLATE) return material.equals("jet_suit") ? material : material + "_suit";
        return material + switch (type) {
            case HELMET -> "_helmet";
            case LEGGINGS -> "_pants";
            case BOOTS -> "_boots";
            default -> throw new IllegalArgumentException(type.getName());
        };
    }

    public static void onModifyDefaultComponents(ModifyDefaultComponentsEvent event) {
        MATERIALS.forEach((name, material) -> material.defense().keySet().forEach(type ->
                BuiltInRegistries.ITEM.getOptional(Identifier.fromNamespaceAndPath(MOD, item(name, type)))
                        .ifPresent(item -> modify(event, item, material, type))));
    }

    /** Does nothing if a later version of the mod sets the components itself. */
    private static void modify(ModifyDefaultComponentsEvent event, Item suit, ArmorMaterial material, ArmorType type) {
        event.modifyMatching((item, components) -> item == suit && !components.has(DataComponents.EQUIPPABLE),
                (components, registries, _) -> {
                    components.set(DataComponents.EQUIPPABLE, Equippable.builder(type.getSlot())
                            .setEquipSound(material.equipSound()).setAsset(material.assetId()).build());
                    components.set(DataComponents.ATTRIBUTE_MODIFIERS, material.createAttributes(type));
                    components.set(DataComponents.ENCHANTABLE, new Enchantable(material.enchantmentValue()));
                    registries.lookupOrThrow(Registries.ITEM).get(material.repairIngredient())
                            .ifPresent(items -> components.set(DataComponents.REPAIRABLE, new Repairable(items)));
                });
    }
}
